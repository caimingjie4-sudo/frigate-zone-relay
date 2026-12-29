"""Shared constants for Zone Relay."""

from homeassistant.const import Platform

DOMAIN = "zone_relay"
PLATFORMS = (Platform.BINARY_SENSOR, Platform.EVENT)
ENTRY_EVENT = f"{DOMAIN}_entry"
DEFAULT_PREFIX = "frigate"
DEFAULTS = {"grace": 4, "max_age": 15, "stale": 180}
LIMITS = {"grace": (0, 30), "max_age": (1, 120), "stale": (10, 3600)}
