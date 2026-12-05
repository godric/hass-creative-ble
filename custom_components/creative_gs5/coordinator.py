from __future__ import annotations

import logging
from collections.abc import Coroutine
from typing import Any

from bleak.exc import BleakError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, UPDATE_INTERVAL
from .device import GS5Device
from .protocol import CommandError, GS5State, ProtocolError, Request

_LOGGER = logging.getLogger(__name__)

ERRORS = (BleakError, TimeoutError, CommandError, ProtocolError)

type GS5ConfigEntry = ConfigEntry[GS5Coordinator]


class GS5Coordinator(DataUpdateCoordinator[GS5State]):
    config_entry: GS5ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: GS5ConfigEntry, device: GS5Device) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.device = device
        device.set_state_callback(self._handle_push)

    @callback
    def _handle_push(self) -> None:
        self.async_set_updated_data(self.device.state)

    async def _async_update_data(self) -> GS5State:
        try:
            await self.device.refresh()
        except ERRORS as err:
            raise UpdateFailed(f"Can't reach the GS5: {err}") from err
        return self.device.state

    async def async_execute(self, *requests: Request, read_led_preset: bool = False) -> None:
        """Run commands from an entity, surfacing failures in the UI."""
        await self._run(self.device.execute(*requests, read_led_preset=read_led_preset))

    async def async_set_led_mode(self, preset: int, mode: int) -> None:
        await self._run(self.device.set_led_mode(preset, mode))

    async def _run(self, call: Coroutine[Any, Any, None]) -> None:
        try:
            await call
        except ERRORS as err:
            raise HomeAssistantError(f"GS5 command failed: {err}") from err
