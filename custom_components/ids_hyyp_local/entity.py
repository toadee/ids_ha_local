"""Shared base entity for ids_hyyp_local."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, MANUFACTURER, MODEL, SIGNAL_UPDATE
from .coordinator import IdsLocalClient


class IdsLocalEntity(Entity):
    """Base entity that refreshes on the client's dispatcher signal."""

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, client: IdsLocalClient, entry: ConfigEntry) -> None:
        self._client = client
        self._entry = entry
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, client.device_id)},
            manufacturer=MANUFACTURER,
            model=MODEL,
            name=f"IDS {client.device_id}",
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_UPDATE.format(self._entry.entry_id),
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self._client.connected
