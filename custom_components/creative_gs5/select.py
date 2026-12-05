from __future__ import annotations

from homeassistant.components.select import SelectEntity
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
    entities: list[SelectEntity] = []
    if coordinator.data.has(p.Feature.SUPER_WIDE):
        entities.append(GS5SuperWideMode(coordinator, "super_wide_mode"))
    if coordinator.data.has(p.Feature.OUTPUT_TARGET):
        entities.append(GS5Output(coordinator, "output"))
    async_add_entities(entities)


class GS5SuperWideMode(GS5Entity, SelectEntity):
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


class GS5Output(GS5Entity, SelectEntity):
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
