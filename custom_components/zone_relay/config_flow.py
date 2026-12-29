"""Set up one named zone with the broker already configured in Home Assistant."""

from __future__ import annotations

import hashlib
import re
from typing import Any

import probatio
from homeassistant import config_entries
from homeassistant.components import mqtt
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)

from .const import DEFAULT_PREFIX, DEFAULTS, DOMAIN, LIMITS

_NAME = re.compile(r"[\w.-]{1,128}")
_USER = probatio.Schema(
    {
        probatio.Required("camera"): str,
        probatio.Required("zone"): str,
        probatio.Required("prefix", default=DEFAULT_PREFIX): str,
    }
)


def _valid_prefix(value: str) -> bool:
    """Only exact names. Reject wildcards, empty levels, spaces and system topics."""
    return len(value) <= 180 and all(
        _NAME.fullmatch(part) and part not in (".", "..") for part in value.split("/")
    )


class ZoneRelayConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Create a config entry for a single MQTT topic, camera and zone."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> ZoneRelayOptions:
        return ZoneRelayOptions()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        if not self.hass.config_entries.async_has_entries(
            mqtt.DOMAIN, include_disabled=False, include_ignore=False
        ):
            return self.async_abort(reason="mqtt_missing")

        errors: dict[str, str] = {}
        if user_input is not None:
            camera = user_input["camera"].strip()
            zone = user_input["zone"].strip()
            prefix = user_input["prefix"].strip()
            if not _NAME.fullmatch(camera) or camera in (".", ".."):
                errors["camera"] = "name"
            if not _NAME.fullmatch(zone) or zone in (".", ".."):
                errors["zone"] = "name"
            if not _valid_prefix(prefix):
                errors["prefix"] = "prefix"
            if not errors:
                key = f"{prefix}\0{camera}\0{zone}"
                await self.async_set_unique_id(hashlib.sha256(key.encode()).hexdigest())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"{camera} · {zone}",
                    data={"prefix": prefix, "camera": camera, "zone": zone},
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(_USER, user_input),
            errors=errors,
        )


class ZoneRelayOptions(config_entries.OptionsFlowWithReload):
    """Edit finite timeouts. Changes replace the in-memory state."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            values = {name: int(user_input[name]) for name in DEFAULTS}
            if values["stale"] <= max(values["grace"], values["max_age"]):
                errors["stale"] = "stale_too_short"
            else:
                return self.async_create_entry(title="", data=values)

        defaults = {**DEFAULTS, **self.config_entry.options, **(user_input or {})}
        schema = probatio.Schema(
            {
                probatio.Required(key, default=defaults[key]): NumberSelector(
                    NumberSelectorConfig(
                        min=low,
                        max=high,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="s",
                    )
                )
                for key, (low, high) in LIMITS.items()
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
