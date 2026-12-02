"""Per-zone binary sensors (open/closed) for ids_hyyp_local."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CONF_ZONE_COUNT,
    CONF_ZONE_NAMES,
    DATA_CLIENT,
    DEFAULT_ZONE_COUNT,
    DOMAIN,
)
from .coordinator import IdsLocalClient
from .entity import IdsLocalEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    client: IdsLocalClient = hass.data[DOMAIN][entry.entry_id][DATA_CLIENT]
    opts = {**entry.data, **entry.options}
    count = opts.get(CONF_ZONE_COUNT, DEFAULT_ZONE_COUNT)
    names: dict[str, str] = opts.get(CONF_ZONE_NAMES, {})
    async_add_entities(
        IdsLocalZoneSensor(client, entry, zone, names.get(str(zone)))
        for zone in range(1, count + 1)
    )


class IdsLocalZoneSensor(IdsLocalEntity, BinarySensorEntity):
    """A single zone's open/closed state, read from the zone bitfield."""

    def __init__(
        self, client: IdsLocalClient, entry: ConfigEntry, zone: int, name: str | None
    ) -> None:
        super().__init__(client, entry)
        self._zone = zone
        self._attr_name = name or f"Zone {zone}"
        self._attr_unique_id = f"{client.device_id}_zone_{zone}"

    @property
    def is_on(self) -> bool:
        z = self._client.zones.get(self._zone)
        return bool(z and z.get("open"))

    @property
    def extra_state_attributes(self) -> dict:
        z = self._client.zones.get(self._zone) or {}
        return {"zone": self._zone, "bypassed": z.get("bypassed", False)}
