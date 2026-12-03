"""Zone and status binary sensors for ids_hyyp_local."""
from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DATA_CLIENT, DOMAIN
from .coordinator import IdsLocalClient
from .entity import IdsLocalEntity
from .zones import online_timeout


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    client: IdsLocalClient = hass.data[DOMAIN][entry.entry_id][DATA_CLIENT]
    entities: list[BinarySensorEntity] = [
        IdsLocalZoneSensor(client, entry, zone) for zone in client.active_zones
    ]
    entities += [
        IdsBrokerConnected(client, entry),
        IdsModuleOnline(client, entry),
    ]
    if client.enable_proxy:
        entities.append(IdsBridgeConnected(client, entry))
    async_add_entities(entities)


class IdsLocalZoneSensor(IdsLocalEntity, BinarySensorEntity):
    """A single zone's open/closed state, read from the zone bitfield."""

    def __init__(self, client: IdsLocalClient, entry: ConfigEntry, zone: int) -> None:
        super().__init__(client, entry)
        self._zone = zone
        self._attr_name = client.zone_name(zone)
        self._attr_unique_id = f"{client.device_id}_zone_{zone}"

    @property
    def is_on(self) -> bool:
        z = self._client.zones.get(self._zone)
        return bool(z and z.get("open"))

    @property
    def extra_state_attributes(self) -> dict:
        z = self._client.zones.get(self._zone) or {}
        return {"zone": self._zone, "bypassed": z.get("bypassed", False)}


class _StatusSensor(IdsLocalEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _key = ""

    def __init__(self, client: IdsLocalClient, entry: ConfigEntry) -> None:
        super().__init__(client, entry)
        self._attr_unique_id = f"{client.device_id}_{self._key}"

    @property
    def available(self) -> bool:
        return True


class IdsBrokerConnected(_StatusSensor):
    """Home Assistant's own connection to the local broker."""

    _key = "broker_connected"
    _attr_name = "Broker connection"

    @property
    def is_on(self) -> bool:
        return self._client.connected


class IdsModuleOnline(_StatusSensor):
    """The module has answered recently (it replies to every state poll)."""

    _key = "module_online"
    _attr_name = "Module online"

    @property
    def is_on(self) -> bool:
        return self._client.module_online(online_timeout(self._entry))

    @property
    def extra_state_attributes(self) -> dict:
        return {"messages_received": self._client.stats["rx"]}


class IdsBridgeConnected(_StatusSensor):
    """The cloud bridge that keeps the Hyyp app working."""

    _key = "bridge_connected"
    _attr_name = "Cloud bridge"

    @property
    def is_on(self) -> bool:
        return self._client.bridge_connected

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "status": self._client.bridge_status,
            "host": self._client.upstream_host,
            "reconnects": self._client.stats["bridge_up"],
        }
