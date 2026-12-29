"""Zone Relay for Home Assistant."""

from homeassistant.components import mqtt
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import PLATFORMS
from .runtime import RelayConfigEntry, RelayRuntime


async def async_setup_entry(hass: HomeAssistant, entry: RelayConfigEntry) -> bool:
    """Prepare entities first, so the very first live entry can be observed."""
    if not await mqtt.async_wait_for_mqtt_client(hass):
        raise ConfigEntryNotReady("Waiting for the Home Assistant MQTT integration")

    runtime = entry.runtime_data = RelayRuntime(entry)
    entry.async_on_unload(runtime.close)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    try:
        await runtime.start(hass)
    except BaseException:
        runtime.close()
        await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
        raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: RelayConfigEntry) -> bool:
    """HA calls the registered cleanup when the platforms have unloaded."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
