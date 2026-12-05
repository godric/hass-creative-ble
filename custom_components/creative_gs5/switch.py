from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol as p
from .coordinator import GS5ConfigEntry, GS5Coordinator
from .entity import GS5Entity

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class GS5SwitchDescription(SwitchEntityDescription):
    feature: p.Feature | None
    value_fn: Callable[[p.GS5State], bool | None]
    set_fn: Callable[[bool], p.Request]
    read_back: p.Request


SWITCHES = (
    GS5SwitchDescription(
        key="super_wide",
        feature=p.Feature.SUPER_WIDE,
        value_fn=lambda s: s.super_wide_on,
        set_fn=p.set_super_wide_on,
        read_back=p.get_super_wide(p.SuperWide.GET_ON),
    ),
    GS5SwitchDescription(
        key="display",
        entity_category=EntityCategory.CONFIG,
        feature=None,  # the GS5 doesn't advertise its display in the feature bits
        value_fn=lambda s: s.display_on,
        set_fn=p.set_display_on,
        read_back=p.get_display(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: GS5ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        GS5Switch(coordinator, description)
        for description in SWITCHES
        if description.feature is None or coordinator.data.has(description.feature)
    )


class GS5Switch(GS5Entity, SwitchEntity):
    entity_description: GS5SwitchDescription

    def __init__(self, coordinator: GS5Coordinator, description: GS5SwitchDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self.state_data)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)

    async def _set(self, on: bool) -> None:
        description = self.entity_description
        await self.coordinator.async_execute(description.set_fn(on), description.read_back)
