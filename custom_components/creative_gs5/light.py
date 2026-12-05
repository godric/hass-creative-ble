from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_EFFECT,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol as p
from .coordinator import GS5ConfigEntry, GS5Coordinator
from .entity import GS5Entity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: GS5ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    if coordinator.data.has(p.Feature.LED):
        async_add_entities(
            [
                GS5Lighting(coordinator, "lighting"),
                *(GS5ColorSlot(coordinator, i) for i in range(p.LED_STATIC_SLOTS)),
            ]
        )


def _effect(preset: int) -> str:
    return f"Preset {preset}"


class GS5Lighting(GS5Entity, LightEntity):
    """The RGB lighting: on/off, brightness, colour, and the stored presets as effects.

    Colour applies to the active preset and is saved in it, like in the Creative app.
    """

    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes = {ColorMode.RGB}
    _attr_supported_features = LightEntityFeature.EFFECT

    @property
    def is_on(self) -> bool | None:
        return self.state_data.led_on

    @property
    def brightness(self) -> int | None:
        return self.state_data.led_brightness

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        # Modes with a fixed palette (colour cycle, aurora) have no colour to show.
        colors = self.state_data.led_colors
        return colors[0] if colors and self.state_data.led_mode in p.LED_COLOR_MODES else None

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
        preset = self.state_data.led_preset
        if (effect := kwargs.get(ATTR_EFFECT)) in self.effect_list:
            preset = self.effect_list.index(effect) + 1
            requests.append(p.set_led_preset(preset))
        if (rgb := kwargs.get(ATTR_RGB_COLOR)) is not None and preset:
            # Picking a preset and a colour together: that preset's mode isn't known yet.
            mode = None if effect is not None else self.state_data.led_mode
            requests += self._color_requests(preset, mode, tuple(rgb))
        # The bar doesn't announce every change, so read back what was set.
        requests += [
            p.get_led(p.Led.GET_ON),
            p.get_led(p.Led.GET_BRIGHTNESS),
            p.get_led(p.Led.GET_PRESET),
        ]
        await self.coordinator.async_execute(*requests, read_led_preset=True)

    def _color_requests(
        self, preset: int, mode: int | None, rgb: tuple[int, int, int]
    ) -> list[p.Request]:
        """Paint every colour slot of the preset, keeping its mode when it has colours."""
        if mode in p.LED_COLOR_MODES:
            slots = len(self.state_data.led_colors) or p.LED_STATIC_SLOTS
            return [p.set_led_colors(preset, [rgb] * slots)]
        # No colours to paint (or unknown mode): switch to static, one colour per zone.
        return [
            p.set_led_preset_mode(preset, p.LED_STATIC),
            p.set_led_colors(preset, [rgb] * p.LED_STATIC_SLOTS),
        ]

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_execute(p.set_led_on(False), p.get_led(p.Led.GET_ON))


class GS5ColorSlot(GS5Entity, LightEntity):
    """One colour of the active preset: a segment of the bar in static mode, else a palette entry.

    Brightness is the colour's own intensity (the bar has one overall brightness, on the
    Lighting entity), and off paints the slot black.
    """

    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes = {ColorMode.RGB}

    def __init__(self, coordinator: GS5Coordinator, index: int) -> None:
        super().__init__(coordinator, f"color_{index + 1}")
        self._index = index
        self._attr_translation_key = "color"
        self._attr_translation_placeholders = {"index": str(index + 1)}

    @property
    def _color(self) -> tuple[int, int, int] | None:
        colors = self.state_data.led_colors
        return colors[self._index] if self._index < len(colors) else None

    @property
    def available(self) -> bool:
        # Chasers has 1 colour, peak meter 5, colour cycle and aurora none.
        return super().available and self._color is not None

    @property
    def is_on(self) -> bool | None:
        return None if self._color is None else any(self._color)

    @property
    def brightness(self) -> int | None:
        return None if self._color is None else max(self._color)

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        if not (color := self._color) or not any(color):
            return None
        peak = max(color)
        return tuple(round(c * 255 / peak) for c in color)

    async def async_turn_on(self, **kwargs: Any) -> None:
        rgb = kwargs.get(ATTR_RGB_COLOR) or self.rgb_color or (255, 255, 255)
        brightness = kwargs.get(ATTR_BRIGHTNESS) or self.brightness or 255
        peak = max(rgb) or 255
        await self._paint(tuple(round(c * brightness / peak) for c in rgb))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._paint((0, 0, 0))

    async def _paint(self, color: tuple[int, int, int]) -> None:
        preset = self.state_data.led_preset
        colors = list(self.state_data.led_colors)
        if not preset or self._index >= len(colors):
            return
        colors[self._index] = color
        await self.coordinator.async_execute(p.set_led_colors(preset, colors), read_led_preset=True)
