"""Occupancy with unknown and unavailable states kept distinct from clear."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .engine import Snapshot
from .entity import ZoneRelayEntity
from .runtime import RelayConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RelayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([Occupancy(entry)])


class Occupancy(ZoneRelayEntity, BinarySensorEntity):
    """On during observed occupancy and the short track-loss grace period."""

    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY

    def __init__(self, entry: RelayConfigEntry) -> None:
        super().__init__(entry, "occupancy")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.relay.listen(self._update))

    @callback
    def _update(self, snap: Snapshot) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        snap = self.relay.snapshot
        return False not in (snap.broker, snap.available, snap.detect)

    @property
    def is_on(self) -> bool | None:
        state = self.relay.snapshot.state
        return None if state == "unknown" else state != "clear"

    @property
    def extra_state_attributes(self) -> dict:
        snap = self.relay.snapshot
        return {"phase": snap.state, "tracks": snap.count, "decision": snap.reason}
