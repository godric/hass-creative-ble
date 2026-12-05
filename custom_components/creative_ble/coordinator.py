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
from .device import CreativeDevice
from .protocol import CommandError, CreativeState, ProtocolError, Request

_LOGGER = logging.getLogger(__name__)

ERRORS = (BleakError, TimeoutError, CommandError, ProtocolError)

type CreativeConfigEntry = ConfigEntry[CreativeCoordinator]


class CreativeCoordinator(DataUpdateCoordinator[CreativeState]):
    config_entry: CreativeConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: CreativeConfigEntry, device: CreativeDevice
    ) -> None:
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

    async def _async_update_data(self) -> CreativeState:
        try:
            await self.device.refresh()
        except ERRORS as err:
            raise UpdateFailed(f"Can't reach the device: {err}") from err
        return self.device.state

    async def async_execute(self, *requests: Request, read_led_preset: bool | int = False) -> None:
        """Run commands from an entity, surfacing failures in the UI."""
        await self.async_run(self.device.execute(*requests, read_led_preset=read_led_preset))

    async def async_run(self, call: Coroutine[Any, Any, None]) -> None:
        try:
            await call
        except ERRORS as err:
            raise HomeAssistantError(f"Command failed: {err}") from err
