from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_EFFECT,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol as p
from .coordinator import GS5ConfigEntry
from .entity import GS5Entity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: GS5ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    if coordinator.data.has(p.Feature.LED):
        async_add_entities([GS5Lighting(coordinator, "lighting")])


def _effect(preset: int) -> str:
    return f"Preset {preset}"


class GS5Lighting(GS5Entity, LightEntity):
    """The RGB lighting: on/off, brightness, and the six stored presets as effects."""

    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    _attr_supported_features = LightEntityFeature.EFFECT

    @property
    def is_on(self) -> bool | None:
        return self.state_data.led_on

    @property
    def brightness(self) -> int | None:
        return self.state_data.led_brightness

    @property
    def effect_list(self) -> list[str]:
        return [_effect(i) for i in range(1, (self.state_data.led_preset_count or 6) + 1)]

    @property
    def effect(self) -> str | None:
        preset = self.state_data.led_preset
        return _effect(preset) if preset else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        requests = [p.set_led_on(True)]
        if (brightness := kwargs.get(ATTR_BRIGHTNESS)) is not None:
            requests.append(p.set_led_brightness(brightness))
        if (effect := kwargs.get(ATTR_EFFECT)) in self.effect_list:
            requests.append(p.set_led_preset(self.effect_list.index(effect) + 1))
        # The bar doesn't announce every change, so read back what was set.
        requests += [
            p.get_led(p.Led.GET_ON),
            p.get_led(p.Led.GET_BRIGHTNESS),
            p.get_led(p.Led.GET_PRESET),
        ]
        await self.coordinator.async_execute(*requests)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_execute(p.set_led_on(False), p.get_led(p.Led.GET_ON))
