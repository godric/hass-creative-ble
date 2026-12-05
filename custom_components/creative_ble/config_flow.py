from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS

from .const import CONF_LOCAL_NAME, DOMAIN
from .protocol import MODELS


class CreativeConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._local_name: str | None = None
        self._discovered: dict[str, str] = {}  # address -> local name

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        if discovery_info.name not in MODELS:
            return self.async_abort(reason="not_supported")
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._local_name = discovery_info.name
        self.context["title_placeholders"] = {"name": MODELS[self._local_name].name}
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._local_name is not None
        if user_input is not None:
            return self._create_entry(self.unique_id, self._local_name)
        self._set_confirm_only()
        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={"name": MODELS[self._local_name].name},
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            await self.async_set_unique_id(address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            return self._create_entry(address, self._discovered[address])

        configured = self._async_current_ids(include_ignore=False)
        for info in async_discovered_service_info(self.hass, connectable=True):
            if info.name in MODELS and info.address not in configured:
                self._discovered[info.address] = info.name
        if not self._discovered:
            return self.async_abort(reason="no_devices_found")

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS): vol.In(
                        {
                            address: f"{MODELS[name].name} ({address})"
                            for address, name in self._discovered.items()
                        }
                    )
                }
            ),
        )

    def _create_entry(self, address: str | None, local_name: str) -> ConfigFlowResult:
        return self.async_create_entry(
            title=MODELS[local_name].name,
            data={CONF_ADDRESS: address, CONF_LOCAL_NAME: local_name},
        )
