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
from .coordinator import CreativeConfigEntry, CreativeCoordinator
from .entity import CreativeEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CreativeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    if coordinator.data.has(p.Feature.LED):
        async_add_entities(
            [
                CreativeLighting(coordinator, "lighting"),
                *(CreativeColorSlot(coordinator, i) for i in range(p.LED_MAX_SLOTS)),
            ]
        )


class CreativeLighting(CreativeEntity, LightEntity):
    """The device's main entity: lighting on/off, brightness, one colour, and the animation.

    Colour and animation apply to the active preset and are saved in it, like in the
    Creative app; the preset itself is picked with the Lighting preset select.
    """

    _attr_name = None  # the device's main feature, named after the device
    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes = {ColorMode.RGB}
    _attr_supported_features = LightEntityFeature.EFFECT
    _attr_effect_list = list(p.LED_MODES.values())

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
    def effect(self) -> str | None:
        return p.LED_MODES.get(self.state_data.led_mode or 0)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_run(self._turn_on(**kwargs))

    async def _turn_on(self, **kwargs: Any) -> None:
        async with self.coordinator.device.batch():  # one state update in HA, at the end
            await self._apply(**kwargs)

    async def _apply(self, **kwargs: Any) -> None:
        device = self.coordinator.device
        requests = [p.set_led_on(True)]
        if (brightness := kwargs.get(ATTR_BRIGHTNESS)) is not None:
            requests.append(p.set_led_brightness(brightness))
        # The device doesn't announce every change, so read back what was set.
        requests += [p.get_led(p.Led.GET_ON), p.get_led(p.Led.GET_BRIGHTNESS)]
        await device.execute(*requests)
        if not (preset := self.state_data.led_preset):
            return
        if (effect := kwargs.get(ATTR_EFFECT)) in self.effect_list:
            mode = next(k for k, v in p.LED_MODES.items() if v == effect)
            await device.set_led_mode(preset, mode)
        if (rgb := kwargs.get(ATTR_RGB_COLOR)) is not None:
            await device.set_led_color(preset, tuple(rgb))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_execute(p.set_led_on(False), p.get_led(p.Led.GET_ON))


class CreativeColorSlot(CreativeEntity, LightEntity):
    """One colour of the active preset: a segment of the GS5 in static mode, else a palette entry.

    Brightness is the colour's own intensity (the bar has one overall brightness, on the
    Lighting entity), and off paints the slot black.
    """

    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes = {ColorMode.RGB}
    # Fine-grained control for the device page and automations, not for dashboards.
    _attr_entity_registry_visible_default = False

    def __init__(self, coordinator: CreativeCoordinator, index: int) -> None:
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
