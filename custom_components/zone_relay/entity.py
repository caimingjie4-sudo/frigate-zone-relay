"""Shared device identity for the two local entities."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .runtime import RelayConfigEntry


class ZoneRelayEntity(Entity):
    """No polling and no broker credentials outside the MQTT integration."""

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, entry: RelayConfigEntry, key: str) -> None:
        self.relay = entry.runtime_data
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"Zone Relay · {entry.title}",
            manufacturer="Zone Relay",
            model="Frigate zone",
        )
