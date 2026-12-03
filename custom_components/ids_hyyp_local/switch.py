"""Per-zone bypass switches for ids_hyyp_local."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DATA_CLIENT, DOMAIN
from .coordinator import IdsLocalClient
from .entity import IdsLocalEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    client: IdsLocalClient = hass.data[DOMAIN][entry.entry_id][DATA_CLIENT]
    async_add_entities(
        IdsLocalBypassSwitch(client, entry, zone) for zone in client.active_zones
    )


class IdsLocalBypassSwitch(IdsLocalEntity, SwitchEntity):
    """Bypass (on) / unbypass (off) a single zone."""

    _attr_icon = "mdi:shield-off-outline"

    def __init__(self, client: IdsLocalClient, entry: ConfigEntry, zone: int) -> None:
        super().__init__(client, entry)
        self._zone = zone
        self._attr_name = f"{client.zone_name(zone)} bypass"
        self._attr_unique_id = f"{client.device_id}_zone_{zone}_bypass"

    @property
    def is_on(self) -> bool:
        z = self._client.zones.get(self._zone)
        return bool(z and z.get("bypassed"))

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._client.async_bypass(self._zone, bypass=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._client.async_bypass(self._zone, bypass=False)
