from __future__ import annotations

from homeassistant.components.select import SelectEntity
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
    entities: list[SelectEntity] = []
    if coordinator.data.has(p.Feature.SUPER_WIDE):
        entities.append(CreativeSuperWideMode(coordinator, "super_wide_mode"))
    if coordinator.data.has(p.Feature.OUTPUT_TARGET):
        entities.append(CreativeOutput(coordinator, "output"))
    if coordinator.data.has(p.Feature.LED):
        entities.append(CreativeLightingPreset(coordinator, "lighting_preset"))
        entities.append(CreativeAnimationDirection(coordinator, "animation_direction"))
    async_add_entities(entities)


class CreativeSuperWideMode(CreativeEntity, SelectEntity):
    _attr_options = list(p.SUPER_WIDE_MODES.values())

    @property
    def current_option(self) -> str | None:
        return p.SUPER_WIDE_MODES.get(self.state_data.super_wide_mode or 0)

    async def async_select_option(self, option: str) -> None:
        mode = next(k for k, v in p.SUPER_WIDE_MODES.items() if v == option)
        # Setting the mode also switches Super Wide on, so read both back.
        await self.coordinator.async_execute(
            p.set_super_wide_mode(mode),
            p.get_super_wide(p.SuperWide.GET_MODE),
            p.get_super_wide(p.SuperWide.GET_ON),
        )


class CreativeOutput(CreativeEntity, SelectEntity):
    """Speakers or headphones."""

    @property
    def options(self) -> list[str]:
        masks = self.state_data.outputs or [0x2, 0x4]
        return [p.OUTPUTS[mask] for mask in masks if mask in p.OUTPUTS]

    @property
    def current_option(self) -> str | None:
        return p.OUTPUTS.get(self.state_data.output or 0)

    async def async_select_option(self, option: str) -> None:
        mask = next(k for k, v in p.OUTPUTS.items() if v == option)
        await self.coordinator.async_execute(p.set_output(mask), p.get_output(p.Output.GET))


class CreativeLightingPreset(CreativeEntity, SelectEntity):
    """Which of the device's stored lighting presets is active (6 on the GS5)."""

    @property
    def options(self) -> list[str]:
        return [str(i) for i in range(1, (self.state_data.led_preset_count or 6) + 1)]

    @property
    def current_option(self) -> str | None:
        preset = self.state_data.led_preset
        return str(preset) if preset else None

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_execute(
            p.set_led_preset(int(option)),
            p.get_led(p.Led.GET_PRESET),
            p.get_led(p.Led.GET_BRIGHTNESS),  # each preset has its own brightness
            read_led_preset=True,
        )


class CreativeAnimationDirection(CreativeEntity, SelectEntity):
    """Which way the active preset's animation runs (chasers and wave only)."""

    _attr_options = list(p.LED_DIRECTIONS)

    @property
    def available(self) -> bool:
        return super().available and self.state_data.led_direction is not None

    @property
    def current_option(self) -> str | None:
        return self.state_data.led_direction

    async def async_select_option(self, option: str) -> None:
        if preset := self.state_data.led_preset:
            await self.coordinator.async_execute(
                p.set_led_direction(preset, option), read_led_preset=True
            )
