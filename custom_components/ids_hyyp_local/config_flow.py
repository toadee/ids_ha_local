"""Config and options flow for ids_hyyp_local."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    OptionsFlow,
)
from homeassistant.core import callback
import homeassistant.helpers.config_validation as cv

from .const import (
    CONF_BROKER,
    CONF_CODE,
    CONF_DEVICE_ID,
    CONF_ENABLE_PROXY,
    CONF_PARTITION,
    CONF_PASSWORD,
    CONF_POLL_INTERVAL,
    CONF_PORT,
    CONF_UPSTREAM_CLIENTID,
    CONF_UPSTREAM_HOST,
    CONF_UPSTREAM_PASSWORD,
    CONF_UPSTREAM_PORT,
    CONF_UPSTREAM_USERNAME,
    CONF_USERNAME,
    CONF_ZONE_COUNT,
    CONF_ZONE_NAMES,
    DEFAULT_PARTITION,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_PORT,
    DEFAULT_UPSTREAM_HOST,
    DEFAULT_UPSTREAM_PORT,
    DEFAULT_ZONE_COUNT,
    DOMAIN,
    MAX_ZONES,
)


class IdsLocalConfigFlow(ConfigFlow, domain=DOMAIN):
    """Initial setup: broker, device, code, and the proxy toggle."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> Any:
        errors: dict[str, str] = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_DEVICE_ID])
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=f"IDS {user_input[CONF_DEVICE_ID]}",
                data=user_input,
            )

        schema = vol.Schema(
            {
                vol.Required(CONF_BROKER): str,
                vol.Required(CONF_PORT, default=DEFAULT_PORT): cv.port,
                vol.Optional(CONF_USERNAME, default=""): str,
                vol.Optional(CONF_PASSWORD, default=""): str,
                vol.Required(CONF_DEVICE_ID): str,
                vol.Required(CONF_CODE): str,
                vol.Required(CONF_PARTITION, default=DEFAULT_PARTITION): vol.All(
                    int, vol.Range(min=1, max=8)
                ),
                vol.Required(CONF_ZONE_COUNT, default=DEFAULT_ZONE_COUNT): vol.All(
                    int, vol.Range(min=1, max=MAX_ZONES)
                ),
                vol.Required(CONF_ENABLE_PROXY, default=False): bool,
            }
        )
        return self.async_show_form(
            step_id="user", data_schema=schema, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return IdsLocalOptionsFlow(config_entry)


class IdsLocalOptionsFlow(OptionsFlow):
    """Options: zone names, poll interval, proxy toggle + upstream."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> Any:
        if user_input is not None:
            # Fold the per-zone name fields back into a nested dict.
            zone_names: dict[str, str] = {}
            cleaned: dict[str, Any] = {}
            for key, value in user_input.items():
                if key.startswith("zone_name_"):
                    num = key[len("zone_name_"):]
                    if value:
                        zone_names[num] = value
                else:
                    cleaned[key] = value
            cleaned[CONF_ZONE_NAMES] = zone_names
            return self.async_create_entry(title="", data=cleaned)

        opts = {**self._entry.data, **self._entry.options}
        zone_count = opts.get(CONF_ZONE_COUNT, DEFAULT_ZONE_COUNT)
        zone_names: dict[str, str] = opts.get(CONF_ZONE_NAMES, {})

        schema: dict[Any, Any] = {
            # Broker connection (editable here so credentials can be fixed without
            # removing and re-adding the integration).
            vol.Required(
                CONF_BROKER, default=opts.get(CONF_BROKER, "")
            ): str,
            vol.Required(
                CONF_PORT, default=opts.get(CONF_PORT, DEFAULT_PORT)
            ): cv.port,
            vol.Optional(
                CONF_USERNAME,
                description={"suggested_value": opts.get(CONF_USERNAME, "")},
            ): str,
            vol.Optional(
                CONF_PASSWORD,
                description={"suggested_value": opts.get(CONF_PASSWORD, "")},
            ): str,
            vol.Required(
                CONF_POLL_INTERVAL,
                default=opts.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL),
            ): vol.All(int, vol.Range(min=0, max=3600)),
            vol.Required(
                CONF_ENABLE_PROXY,
                default=opts.get(CONF_ENABLE_PROXY, False),
            ): bool,
            vol.Optional(
                CONF_UPSTREAM_HOST,
                default=opts.get(CONF_UPSTREAM_HOST, DEFAULT_UPSTREAM_HOST),
            ): str,
            vol.Optional(
                CONF_UPSTREAM_PORT,
                default=opts.get(CONF_UPSTREAM_PORT, DEFAULT_UPSTREAM_PORT),
            ): cv.port,
            vol.Optional(
                CONF_UPSTREAM_USERNAME,
                description={
                    "suggested_value": opts.get(CONF_UPSTREAM_USERNAME, "")
                },
            ): str,
            vol.Optional(
                CONF_UPSTREAM_PASSWORD,
                description={
                    "suggested_value": opts.get(CONF_UPSTREAM_PASSWORD, "")
                },
            ): str,
            vol.Optional(
                CONF_UPSTREAM_CLIENTID,
                description={
                    "suggested_value": opts.get(CONF_UPSTREAM_CLIENTID, "")
                },
            ): str,
        }
        # One text field per zone for a friendly name.
        for zone in range(1, zone_count + 1):
            schema[
                vol.Optional(
                    f"zone_name_{zone}",
                    description={"suggested_value": zone_names.get(str(zone), "")},
                )
            ] = str

        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema))
