"""Entry edges are independent of the level of the occupancy sensor."""

from typing import ClassVar

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import ENTRY_EVENT
from .engine import Snapshot
from .entity import ZoneRelayEntity
from .runtime import RelayConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RelayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([EntryEvent(entry)])


class EntryEvent(ZoneRelayEntity, EventEntity):
    """Expose the last entry and emit a local bus event only on a live edge."""

    _attr_event_types: ClassVar[list[str]] = ["entry"]

    def __init__(self, entry: RelayConfigEntry) -> None:
        super().__init__(entry, "entry")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.relay.listen(self._update))

    @callback
    def _update(self, snap: Snapshot) -> None:
        if not snap.alert:
            return
        details = {"decision": snap.reason, "tracks": snap.count}
        self._trigger_event("entry", details)
        self.async_write_ha_state()
        self.hass.bus.async_fire(ENTRY_EVENT, {"entity_id": self.entity_id, **details})
