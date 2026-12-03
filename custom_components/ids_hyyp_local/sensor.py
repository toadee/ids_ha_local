"""Status sensors for ids_hyyp_local."""
from __future__ import annotations

from datetime import datetime, timezone

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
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
        [
            IdsLastEvent(client, entry),
            IdsLastSeen(client, entry),
            IdsConnectedSince(client, entry),
        ]
    )


def _ts(value: float | None) -> datetime | None:
    return datetime.fromtimestamp(value, tz=timezone.utc) if value else None


class IdsLastEvent(IdsLocalEntity, SensorEntity):
    """The most recent panel event."""

    _attr_name = "Last event"
    _attr_icon = "mdi:history"

    def __init__(self, client: IdsLocalClient, entry: ConfigEntry) -> None:
        super().__init__(client, entry)
        self._attr_unique_id = f"{client.device_id}_last_event"

    @property
    def native_value(self) -> str | None:
        ev = self._client.last_event
        if not ev:
            return None
        return ev.get("name") or f"event_{ev.get('event_num')}"

    @property
    def extra_state_attributes(self) -> dict:
        ev = self._client.last_event or {}
        data = ev.get("data")
        attrs = {
            "event_num": ev.get("event_num"),
            "partition": ev.get("partition"),
            "data": data,
            "event_time": _ts(ev.get("event_ts")),
        }
        if ev.get("name") in ("zone_bypassed", "zone_unbypassed") and isinstance(data, int):
            attrs["zone_name"] = self._client.zone_name(data)
        return attrs


class IdsLastSeen(IdsLocalEntity, SensorEntity):
    """When the module last sent anything (a liveness indicator)."""

    _attr_name = "Last seen"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, client: IdsLocalClient, entry: ConfigEntry) -> None:
        super().__init__(client, entry)
        self._attr_unique_id = f"{client.device_id}_last_seen"

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> datetime | None:
        return _ts(self._client.last_seen)


class IdsConnectedSince(IdsLocalEntity, SensorEntity):
    """When Home Assistant's broker connection last came up."""

    _attr_name = "Connected since"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, client: IdsLocalClient, entry: ConfigEntry) -> None:
        super().__init__(client, entry)
        self._attr_unique_id = f"{client.device_id}_connected_since"

    @property
    def native_value(self) -> datetime | None:
        return _ts(self._client.connected_since)
