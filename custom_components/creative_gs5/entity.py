from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import MANUFACTURER, MODEL, MODEL_ID
from .coordinator import GS5Coordinator
from .protocol import GS5State


class GS5Entity(CoordinatorEntity[GS5Coordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: GS5Coordinator, key: str) -> None:
        super().__init__(coordinator)
        address = coordinator.device.address
        self._attr_unique_id = f"{address}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, address)},
            manufacturer=MANUFACTURER,
            model=MODEL,
            model_id=MODEL_ID,
            name=coordinator.config_entry.title,
        )

    @property
    def state_data(self) -> GS5State:
        return self.coordinator.data
