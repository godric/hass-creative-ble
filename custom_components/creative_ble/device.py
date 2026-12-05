"""BLE client for a Creative device: connect on demand, match replies to requests, drop idle links."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import deque
from collections.abc import AsyncIterator, Callable

from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from .protocol import (
    LED_COLOR_MODES,
    LED_STATIC,
    NOTIFY_UUID,
    WRITE_UUID,
    Cmd,
    CommandError,
    CreativeState,
    Led,
    LedParam,
    ProtocolError,
    ReplyKey,
    Request,
    fit_colors,
    get_features,
    get_led,
    get_led_preset_mode,
    led_preset_param_queries,
    parse,
    reply_key,
    set_led_brightness,
    set_led_colors,
    set_led_direction,
    set_led_preset_mode,
    set_led_speed,
    state_queries,
)

_LOGGER = logging.getLogger(__name__)

REPLY_TIMEOUT = 5.0
OPTIONAL_REPLY_TIMEOUT = 1.5
# The device accepts one client at a time (and a proxy has few slots), so let go shortly
# after the last request; a poll takes about 2 s, leaving the device free in between.
IDLE_DISCONNECT = 5.0


class CreativeDevice:
    def __init__(self, ble_device: BLEDevice) -> None:
        self._ble_device = ble_device
        self.state = CreativeState()
        self._client: BleakClientWithServiceCache | None = None
        # One operation at a time, start to finish: a poll running between the steps of a
        # mode change would mix up what each of them reads. See batch().
        self._lock = asyncio.Lock()
        self._lock_owner: asyncio.Task[object] | None = None
        self._changed = False  # state changed during the operation holding the lock
        # Several requests can wait for the same kind of reply (colours, speed and direction
        # are all ACKed as 2B); the bar answers in order, so they're served first in, first out.
        self._pending: dict[ReplyKey, deque[asyncio.Future[bytes]]] = {}
        self._presets_learned = False
        self._idle_timer: asyncio.TimerHandle | None = None
        self._idle_task: asyncio.Task[None] | None = None
        self._state_callback: Callable[[], None] | None = None

    @property
    def address(self) -> str:
        return self._ble_device.address

    def set_ble_device(self, ble_device: BLEDevice) -> None:
        self._ble_device = ble_device

    def set_state_callback(self, callback: Callable[[], None] | None) -> None:
        self._state_callback = callback

    async def refresh(self) -> None:
        """Read everything. The caller reports the result, so no state callback."""
        async with self.batch(notify=False):
            await self.execute(get_features())
            await self.execute(*state_queries(self.state.features), read_led_preset=True)
            if not self._presets_learned and (count := self.state.led_preset_count):
                # Once: read every preset to learn what each mode has (slots, speed...).
                for preset in range(1, count + 1):
                    if preset != self.state.led_preset:
                        await self.execute(read_led_preset=preset)
                self._presets_learned = True

    @contextlib.asynccontextmanager
    async def batch(self, notify: bool = True) -> AsyncIterator[None]:
        """Run everything inside as one operation, reporting state once at the end if it changed.

        A multi-step change (e.g. a mode change, which resets colours before they're written
        back) would otherwise show its intermediate states in Home Assistant. Nests: only
        the outermost batch of a task locks and reports.
        """
        task = asyncio.current_task()
        if self._lock_owner is task:
            yield
            return
        async with self._lock:
            self._cancel_idle_timer()
            self._lock_owner = task
            self._changed = False
            try:
                yield
            finally:
                self._lock_owner = None
                if self._client:
                    self._schedule_idle_disconnect()
                if notify and self._changed:
                    self._notify_state()

    async def execute(
        self, *requests: Request, read_led_preset: bool | int = False, pipeline: bool = False
    ) -> None:
        """Send requests in order, waiting for each reply, then report state once.

        With pipeline, write them all back to back and only then wait for the replies, so
        the device applies them together. With read_led_preset, finish by reading a preset's
        mode and parameters: the active one for True, or the given preset number.
        """
        async with self.batch():
            if pipeline:
                await self._send_all(list(requests))
            else:
                for request in requests:
                    await self._send_all([request])
            preset = self.state.led_preset if read_led_preset is True else read_led_preset
            if preset:
                await self._send_all([get_led_preset_mode(preset)])
                self.state.forget_led_params(preset)
                mode = self.state.led_preset_modes.get(preset)
                for query in led_preset_param_queries(preset, mode):
                    await self._send_all([query])
                self.state.learn_led_mode(preset)

    async def set_led_mode(self, preset: int, mode: int) -> None:
        """Change a preset's mode, keeping its colours, speed and direction, and the brightness.

        The bar resets a preset's parameters to the new mode's defaults, and the global
        brightness to 175, on any mode change; this writes the last known values back,
        fitting colours to the new mode's slot count.
        """
        state = self.state
        async with self.batch():
            # Fresh values, so nothing stale gets restored.
            await self.execute(get_led(Led.GET_BRIGHTNESS), read_led_preset=preset)
            colors = state.led_remembered_colors.get(preset, [])
            speed = state.led_remembered_speeds.get(preset)
            direction = state.led_remembered_directions.get(preset)
            brightness = self._brightness_restore()

            if (params := state.led_mode_params.get(mode)) is not None:
                # Known mode: send the change and the values together, so the device's
                # defaults only show for an instant.
                requests = [set_led_preset_mode(preset, mode)]
                if LedParam.COLORS in params and colors:
                    requests.append(
                        set_led_colors(preset, fit_colors(colors, state.led_mode_slots[mode]))
                    )
                if LedParam.SPEED in params and speed is not None:
                    requests.append(set_led_speed(preset, speed))
                if LedParam.DIRECTION in params and direction:
                    requests.append(set_led_direction(preset, direction))
                await self.execute(*requests, *brightness, read_led_preset=preset, pipeline=True)
                return

            # Unknown mode: switch, read what it has (which learns it), then write back.
            await self.execute(set_led_preset_mode(preset, mode), read_led_preset=preset)

            restore = [*brightness]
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
                if slots := state.led_mode_slots.get(LED_STATIC):
                    await self.execute(get_led(Led.GET_BRIGHTNESS))
                    await self.execute(
                        set_led_preset_mode(preset, LED_STATIC),
                        set_led_colors(preset, [rgb] * slots),
                        *self._brightness_restore(),
                        read_led_preset=preset,
                        pipeline=True,
                    )
                    return
                await self.set_led_mode(preset, LED_STATIC)
            # The slot count depends on the model and mode (GS5: chasers 1, static 7).
            slots = len(state.led_preset_colors.get(preset, [])) or 1
            await self.execute(set_led_colors(preset, [rgb] * slots), read_led_preset=preset)

    def _brightness_restore(self) -> list[Request]:
        """Writing the current brightness back (mode changes reset it), then reading it."""
        if (brightness := self.state.led_brightness) is None:
            return []
        return [set_led_brightness(brightness), get_led(Led.GET_BRIGHTNESS)]

    async def disconnect(self) -> None:
        self._cancel_idle_timer()
        async with self._lock:  # never cuts an operation short
            await self._disconnect()

    async def _disconnect(self) -> None:
        client, self._client = self._client, None
        if client and client.is_connected:
            await client.disconnect()

    async def _idle_disconnect(self) -> None:
        async with self._lock:
            if not self._idle_timer:  # else something ran since, and set a new timer
                await self._disconnect()

    async def _send_all(self, requests: list[Request]) -> list[bytes | None]:
        """Write the requests back to back, then wait for each reply in turn.

        Optional requests that get no reply give None; a NAK raises CommandError.
        """
        client = await self._ensure_connected()
        loop = asyncio.get_running_loop()
        futures = [loop.create_future() for _ in requests]
        for request, future in zip(requests, futures, strict=True):
            self._pending.setdefault(request.reply, deque()).append(future)
        try:
            for request in requests:
                await client.write_gatt_char(WRITE_UUID, request.data, response=False)
            payloads: list[bytes | None] = []
            for request, future in zip(requests, futures, strict=True):
                timeout = OPTIONAL_REPLY_TIMEOUT if request.optional else REPLY_TIMEOUT
                try:
                    async with asyncio.timeout(timeout):
                        payloads.append(await future)
                except TimeoutError:
                    if not request.optional:
                        raise
                    _LOGGER.debug("No reply to optional %s", request.data.hex(" "))
                    payloads.append(None)
        finally:
            for request, future in zip(requests, futures, strict=True):
                waiting = self._pending.get(request.reply)
                if waiting and future in waiting:
                    waiting.remove(future)
                if not waiting:
                    self._pending.pop(request.reply, None)
                if future.done() and not future.cancelled():
                    future.exception()  # a disconnect fails them all; only the first is awaited
        for request, payload in zip(requests, payloads, strict=True):
            if request.is_set and payload is not None and payload[1] != 0:
                raise CommandError(payload[0], payload[1])
        return payloads

    async def _ensure_connected(self) -> BleakClientWithServiceCache:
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
        waiting = self._pending.get(reply_key(cmd, payload))
        while waiting:
            future = waiting.popleft()
            if not future.done():
                future.set_result(payload)
                break
        if not changed:
            return
        if self._lock_owner:
            self._changed = True  # reported when the operation ends
        else:
            self._notify_state()  # the bar announcing a change made elsewhere

    def _notify_state(self) -> None:
        if self._state_callback:
            self._state_callback()

    def _on_disconnect(self, _client: object) -> None:
        _LOGGER.debug("Disconnected from %s", self.address)
        self._client = None
        self._cancel_idle_timer()
        for waiting in self._pending.values():
            for future in waiting:
                if not future.done():
                    future.set_exception(BleakError("disconnected"))

    def _schedule_idle_disconnect(self) -> None:
        self._cancel_idle_timer()
        self._idle_timer = asyncio.get_running_loop().call_later(IDLE_DISCONNECT, self._on_idle)

    def _on_idle(self) -> None:
        self._idle_timer = None
        self._idle_task = asyncio.get_running_loop().create_task(self._idle_disconnect())

    def _cancel_idle_timer(self) -> None:
        if self._idle_timer:
            self._idle_timer.cancel()
            self._idle_timer = None
