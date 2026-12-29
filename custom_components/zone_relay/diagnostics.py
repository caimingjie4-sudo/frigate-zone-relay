"""Export bounded counters, never the original payload or config entry."""

from homeassistant.core import HomeAssistant

from .runtime import RelayConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: RelayConfigEntry
) -> dict:
    return entry.runtime_data.diagnostics()
