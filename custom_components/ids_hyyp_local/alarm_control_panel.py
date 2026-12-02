"""Alarm control panel for ids_hyyp_local."""
from __future__ import annotations

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    AlarmControlPanelState,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DATA_CLIENT, DOMAIN
from .coordinator import (
    STATE_ARMED_AWAY,
    STATE_ARMED_HOME,
    IdsLocalClient,
)
from .entity import IdsLocalEntity

_STATE_MAP = {
    STATE_ARMED_AWAY: AlarmControlPanelState.ARMED_AWAY,
    STATE_ARMED_HOME: AlarmControlPanelState.ARMED_HOME,
    "disarmed": AlarmControlPanelState.DISARMED,
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    client: IdsLocalClient = hass.data[DOMAIN][entry.entry_id][DATA_CLIENT]
    async_add_entities([IdsLocalAlarmPanel(client, entry)])


class IdsLocalAlarmPanel(IdsLocalEntity, AlarmControlPanelEntity):
    """The panel partition this entry controls."""

    _attr_name = None  # use the device name
    _attr_code_arm_required = False
    _attr_supported_features = (
        AlarmControlPanelEntityFeature.ARM_AWAY
        | AlarmControlPanelEntityFeature.ARM_HOME
    )

    def __init__(self, client: IdsLocalClient, entry: ConfigEntry) -> None:
        super().__init__(client, entry)
        self._attr_unique_id = f"{client.device_id}_panel_p{client.partition}"

    @property
    def alarm_state(self) -> AlarmControlPanelState:
        return _STATE_MAP.get(
            self._client.armed_state, AlarmControlPanelState.DISARMED
        )

    @property
    def extra_state_attributes(self) -> dict:
        ev = self._client.last_event or {}
        return {
            "partition": self._client.partition,
            "last_event": ev.get("name"),
            "last_event_num": ev.get("event_num"),
        }

    async def async_alarm_disarm(self, code: str | None = None) -> None:
        await self._client.async_disarm()

    async def async_alarm_arm_away(self, code: str | None = None) -> None:
        await self._client.async_arm_away()

    async def async_alarm_arm_home(self, code: str | None = None) -> None:
        await self._client.async_arm_home()
