from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_LOCAL_NAME, MANUFACTURER
from .coordinator import CreativeCoordinator
from .protocol import MODELS, CreativeState


class CreativeEntity(CoordinatorEntity[CreativeCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: CreativeCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        address = coordinator.device.address
        model = MODELS[entry.data[CONF_LOCAL_NAME]]
        self._attr_unique_id = f"{address}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, address)},
            manufacturer=MANUFACTURER,
            model=model.name,
            model_id=model.model_id,
            name=entry.title,
        )

    @property
    def state_data(self) -> CreativeState:
        return self.coordinator.data
