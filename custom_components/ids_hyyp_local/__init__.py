"""The IDS Hyyp Local (MQTT) integration."""
from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.typing import ConfigType

from .const import (
    CARD_FILENAME,
    CARD_URL,
    CONF_POLL_INTERVAL,
    DATA_CLIENT,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    PANEL_URL_PATH,
)
from .coordinator import IdsLocalClient
from .websocket import async_register_websocket
from .zones import zone_list

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.ALARM_CONTROL_PANEL,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SENSOR,
    Platform.SWITCH,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

SERVICE_ARM_PROFILE = "arm_profile"
SERVICE_REFRESH = "refresh"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the dashboard card, websocket API and services (once)."""
    hass.data.setdefault(DOMAIN, {})
    await _async_register_card(hass)
    async_register_websocket(hass)

    def _clients_for(call: ServiceCall) -> list[IdsLocalClient]:
        entry_id = call.data.get("entry_id")
        clients = [
            d[DATA_CLIENT]
            for eid, d in hass.data.get(DOMAIN, {}).items()
            if isinstance(d, dict) and DATA_CLIENT in d and (not entry_id or eid == entry_id)
        ]
        if not clients:
            raise HomeAssistantError("No IDS Hyyp Local panel found")
        return clients

    async def _arm_profile(call: ServiceCall) -> None:
        for client in _clients_for(call):
            if client.get_profile(call.data["profile"]):
                await client.async_run_profile(call.data["profile"])
                return
        raise HomeAssistantError(f"Unknown arming profile: {call.data['profile']}")

    async def _refresh(call: ServiceCall) -> None:
        for client in _clients_for(call):
            client.request_full_state()

    hass.services.async_register(
        DOMAIN,
        SERVICE_ARM_PROFILE,
        _arm_profile,
        schema=vol.Schema(
            {vol.Required("profile"): cv.string, vol.Optional("entry_id"): cv.string}
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_REFRESH,
        _refresh,
        schema=vol.Schema({vol.Optional("entry_id"): cv.string}),
    )
    return True


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve the bundled Lovelace card and load it on every dashboard."""
    path = Path(__file__).parent / "frontend" / CARD_FILENAME
    version = "0"
    try:
        from homeassistant.loader import async_get_integration

        version = str((await async_get_integration(hass, DOMAIN)).version)
    except Exception:  # noqa: BLE001
        pass
    try:
        from homeassistant.components.http import StaticPathConfig

        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARD_URL, str(path), False)]
        )
    except ImportError:  # older Home Assistant
        hass.http.register_static_path(CARD_URL, str(path), False)
    try:
        from homeassistant.components.frontend import add_extra_js_url

        add_extra_js_url(hass, f"{CARD_URL}?v={version}")
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("ids_hyyp_local: could not auto-load the card: %s", err)
    # Admin-only sidebar panel: the card full-page, including its Debug tab.
    try:
        from homeassistant.components import panel_custom

        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_URL_PATH,
            webcomponent_name="ids-hyyp-panel",
            sidebar_title="IDS Alarm",
            sidebar_icon="mdi:shield-home",
            module_url=f"{CARD_URL}?v={version}",
            require_admin=True,
        )
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("ids_hyyp_local: could not register the sidebar panel: %s", err)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up from a config entry."""
    client = IdsLocalClient(hass, entry)
    try:
        await client.async_start()
    except Exception as err:  # noqa: BLE001 - surface any connect error to HA
        _LOGGER.error("ids_hyyp_local: failed to start MQTT client: %s", err)
        raise

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {DATA_CLIENT: client}
    _async_remove_stale_entities(hass, entry, client)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))

    # Periodic state refresh (0 = rely on events / cloud polling only).
    interval = {**entry.data, **entry.options}.get(
        CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL
    )
    if interval and interval > 0:
        async def _poll(_now) -> None:
            await client.async_refresh()

        entry.async_on_unload(
            async_track_time_interval(hass, _poll, timedelta(seconds=interval))
        )
    return True


def _async_remove_stale_entities(
    hass: HomeAssistant, entry: ConfigEntry, client: IdsLocalClient
) -> None:
    """Drop zone/profile entities that are no longer exposed (hidden zones etc.)."""
    registry = er.async_get(hass)
    keep_zones = set(zone_list(entry))
    keep_profiles = {p.get("id") for p in client.profiles}
    prefix = f"{client.device_id}_"
    for ent in er.async_entries_for_config_entry(registry, entry.entry_id):
        uid = ent.unique_id or ""
        if not uid.startswith(prefix):
            continue
        rest = uid[len(prefix):]
        if rest == "seed_session":  # removed in 0.2.6
            registry.async_remove(ent.entity_id)
        elif rest.startswith("zone_"):
            try:
                zone = int(rest.split("_")[1])
            except (IndexError, ValueError):
                continue
            if zone not in keep_zones:
                registry.async_remove(ent.entity_id)
        elif rest.startswith("profile_") and rest[len("profile_"):] not in keep_profiles:
            registry.async_remove(ent.entity_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        data = hass.data[DOMAIN].pop(entry.entry_id)
        await data[DATA_CLIENT].async_stop()
    return unloaded


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload when options (or detected zones) change."""
    await hass.config_entries.async_reload(entry.entry_id)
