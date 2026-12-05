from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol as p
from .coordinator import CreativeConfigEntry
from .entity import CreativeEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CreativeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    if coordinator.data.has(p.Feature.LED):
        async_add_entities([CreativeAnimationSpeed(coordinator, "animation_speed")])


class CreativeAnimationSpeed(CreativeEntity, NumberEntity):
    """The active preset's animation speed, 1 (slowest, 6 s) to 7 (fastest, 0.25 s)."""

    _attr_native_min_value = 1
    _attr_native_max_value = len(p.LED_SPEEDS)
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    @property
    def available(self) -> bool:
        # Static and peak meter have no speed.
        return super().available and self.state_data.led_speed is not None

    @property
    def native_value(self) -> int | None:
        speed = self.state_data.led_speed
        return None if speed is None else p.led_speed_level(speed)

    async def async_set_native_value(self, value: float) -> None:
        if preset := self.state_data.led_preset:
            period = p.LED_SPEEDS[round(value) - 1]
            await self.coordinator.async_execute(
                p.set_led_speed(preset, period), read_led_preset=True
            )
