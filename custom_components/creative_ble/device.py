"""BLE client for a Creative device: connect on demand, match replies to requests, drop idle links."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Callable

from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from .protocol import (
    LED_COLOR_MODES,
    LED_STATIC,
    NOTIFY_UUID,
    STATE_QUERIES,
    WRITE_UUID,
    Cmd,
    CommandError,
    CreativeState,
    ProtocolError,
    ReplyKey,
    Request,
    fit_colors,
    get_led_preset_mode,
    led_preset_param_queries,
    parse,
    reply_key,
    set_led_colors,
    set_led_direction,
    set_led_preset_mode,
    set_led_speed,
)

_LOGGER = logging.getLogger(__name__)

REPLY_TIMEOUT = 5.0
OPTIONAL_REPLY_TIMEOUT = 1.5
# A proxy has only a few connection slots, so don't sit on one between polls.
IDLE_DISCONNECT = 30.0


class CreativeDevice:
    def __init__(self, ble_device: BLEDevice) -> None:
        self._ble_device = ble_device
        self.state = CreativeState()
        self._client: BleakClientWithServiceCache | None = None
        self._connect_lock = asyncio.Lock()
        self._request_lock = asyncio.Lock()
        self._pending: dict[ReplyKey, asyncio.Future[bytes]] = {}
        self._idle_timer: asyncio.TimerHandle | None = None
        self._state_callback: Callable[[], None] | None = None
        self._batch_depth = 0  # state callbacks wait until the outermost batch ends

    @property
    def address(self) -> str:
        return self._ble_device.address

    def set_ble_device(self, ble_device: BLEDevice) -> None:
        self._ble_device = ble_device

    def set_state_callback(self, callback: Callable[[], None] | None) -> None:
        self._state_callback = callback

    async def refresh(self) -> None:
        await self.execute(*STATE_QUERIES, read_led_preset=True)

    @contextlib.asynccontextmanager
    async def batch(self) -> AsyncIterator[None]:
        """Report state once, at the end, for everything done inside.

        A multi-step change (e.g. a mode change, which resets colours before they're written
        back) would otherwise show its intermediate states in Home Assistant.
        """
        self._batch_depth += 1
        try:
            yield
        finally:
            self._batch_depth -= 1
            self._notify_state()

    async def execute(self, *requests: Request, read_led_preset: bool | int = False) -> None:
        """Send requests in order, waiting for each reply, then report state once.

        With read_led_preset, finish by reading a preset's mode and parameters: the active
        one for True, or the given preset number.
        """
        async with self.batch():
            for request in requests:
                await self._request(request)
            preset = self.state.led_preset if read_led_preset is True else read_led_preset
            if preset:
                await self._request(get_led_preset_mode(preset))
                self.state.forget_led_params(preset)
                mode = self.state.led_preset_modes.get(preset)
                for query in led_preset_param_queries(preset, mode):
                    await self._request(query)

    async def set_led_mode(self, preset: int, mode: int) -> None:
        """Change a preset's mode, keeping its colours, speed and direction.

        The bar resets a preset's parameters to the new mode's defaults; this writes the last
        known ones back where the new mode has them, fitting colours to its slot count.
        """
        state = self.state
        async with self.batch():
            await self.execute(read_led_preset=preset)  # don't restore stale values
            colors = state.led_remembered_colors.get(preset, [])
            speed = state.led_remembered_speeds.get(preset)
            direction = state.led_remembered_directions.get(preset)

            await self.execute(set_led_preset_mode(preset, mode), read_led_preset=preset)

            restore = []
            if colors and (slots := len(state.led_preset_colors.get(preset, []))):
                restore.append(set_led_colors(preset, fit_colors(colors, slots)))
            if speed is not None and state.led_preset_speeds.get(preset) not in (None, speed):
                restore.append(set_led_speed(preset, speed))
            if direction and state.led_preset_directions.get(preset) not in (None, direction):
                restore.append(set_led_direction(preset, direction))
            if restore:
                await self.execute(*restore, read_led_preset=preset)

    async def set_led_color(self, preset: int, rgb: tuple[int, int, int]) -> None:
        """Paint every colour slot of a preset, switching it to static if its mode has none."""
        state = self.state
        async with self.batch():
            await self.execute(read_led_preset=preset)
            if state.led_preset_modes.get(preset) not in LED_COLOR_MODES:
                await self.set_led_mode(preset, LED_STATIC)
            # The slot count depends on the model and mode (GS5: chasers 1, static 7).
            slots = len(state.led_preset_colors.get(preset, [])) or 1
            await self.execute(set_led_colors(preset, [rgb] * slots), read_led_preset=preset)

    async def disconnect(self) -> None:
        self._cancel_idle_timer()
        # Same lock order as _request, so an idle disconnect never cuts a request short.
        async with self._request_lock, self._connect_lock:
            client, self._client = self._client, None
            if client and client.is_connected:
                await client.disconnect()

    async def _request(self, request: Request) -> bytes | None:
        try:
            return await self._send(request)
        except TimeoutError:
            if request.optional:
                _LOGGER.debug("No reply to optional %s", request.data.hex(" "))
                return None
            raise

    async def _send(self, request: Request) -> bytes:
        async with self._request_lock:
            client = await self._ensure_connected()
            future = asyncio.get_running_loop().create_future()
            self._pending[request.reply] = future
            try:
                await client.write_gatt_char(WRITE_UUID, request.data, response=False)
                timeout = OPTIONAL_REPLY_TIMEOUT if request.optional else REPLY_TIMEOUT
                async with asyncio.timeout(timeout):
                    payload = await future
            finally:
                self._pending.pop(request.reply, None)
                self._schedule_idle_disconnect()
        if request.is_set and payload[1] != 0:
            raise CommandError(payload[0], payload[1])
        return payload

    async def _ensure_connected(self) -> BleakClientWithServiceCache:
        if self._client and self._client.is_connected:
            return self._client
        async with self._connect_lock:
            if self._client and self._client.is_connected:
                return self._client
            _LOGGER.debug("Connecting to %s", self.address)
            client = await establish_connection(
                BleakClientWithServiceCache,
                self._ble_device,
                self._ble_device.name or self.address,
                disconnected_callback=self._on_disconnect,
                ble_device_callback=lambda: self._ble_device,
            )
            try:
                await client.start_notify(NOTIFY_UUID, self._on_notify)
            except BleakError:
                await client.disconnect()
                raise
            self._client = client
            return client

    def _on_notify(self, _char: object, data: bytearray) -> None:
        try:
            cmd, payload = parse(bytes(data))
            changed = self.state.apply(cmd, payload)
        except ProtocolError as err:
            _LOGGER.debug("Ignoring notification: %s", err)
            return
        if cmd != Cmd.ACK:
            _LOGGER.debug("State update %#04x: %s", cmd, payload.hex(" "))
        future = self._pending.get(reply_key(cmd, payload))
        if future and not future.done():
            future.set_result(payload)
        if changed:
            self._notify_state()

    def _notify_state(self) -> None:
        if not self._batch_depth and self._state_callback:
            self._state_callback()

    def _on_disconnect(self, _client: object) -> None:
        _LOGGER.debug("Disconnected from %s", self.address)
        self._client = None
        self._cancel_idle_timer()
        for future in self._pending.values():
            if not future.done():
                future.set_exception(BleakError("disconnected"))

    def _schedule_idle_disconnect(self) -> None:
        self._cancel_idle_timer()
        loop = asyncio.get_running_loop()
        self._idle_timer = loop.call_later(
            IDLE_DISCONNECT, lambda: loop.create_task(self.disconnect())
        )

    def _cancel_idle_timer(self) -> None:
        if self._idle_timer:
            self._idle_timer.cancel()
            self._idle_timer = None
