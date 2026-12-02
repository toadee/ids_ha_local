"""The IDS Hyyp Local (MQTT) integration."""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_time_interval

from .const import (
    CONF_POLL_INTERVAL,
    DATA_CLIENT,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
)
from .coordinator import IdsLocalClient

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.ALARM_CONTROL_PANEL,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up from a config entry."""
    client = IdsLocalClient(hass, entry)
    try:
        await client.async_start()
    except Exception as err:  # noqa: BLE001 - surface any connect error to HA
        _LOGGER.error("ids_hyyp_local: failed to start MQTT client: %s", err)
        raise

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {DATA_CLIENT: client}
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


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        data = hass.data[DOMAIN].pop(entry.entry_id)
        await data[DATA_CLIENT].async_stop()
    return unloaded


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload when options change."""
    await hass.config_entries.async_reload(entry.entry_id)
