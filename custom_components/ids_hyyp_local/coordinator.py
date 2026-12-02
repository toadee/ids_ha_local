"""MQTT client / state coordinator for ids_hyyp_local."""
from __future__ import annotations

import logging
from typing import Any

import paho.mqtt.client as mqtt

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.dispatcher import async_dispatcher_send

from . import protocol as proto
from .const import (
    CONF_BROKER,
    CONF_CODE,
    CONF_DEVICE_ID,
    CONF_PARTITION,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_USERNAME,
    CONF_ZONE_COUNT,
    DEFAULT_PARTITION,
    DEFAULT_PORT,
    DEFAULT_ZONE_COUNT,
    SIGNAL_UPDATE,
)

_LOGGER = logging.getLogger(__name__)

# Armed-state strings (align with HA alarm_control_panel states)
STATE_DISARMED = "disarmed"
STATE_ARMED_AWAY = "armed_away"
STATE_ARMED_HOME = "armed_home"


class IdsLocalClient:
    """Owns the MQTT connection and the decoded panel state for one entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        cfg = {**entry.data, **entry.options}
        self.broker: str = cfg[CONF_BROKER]
        self.port: int = cfg.get(CONF_PORT, DEFAULT_PORT)
        self.username: str | None = cfg.get(CONF_USERNAME) or None
        self.password: str | None = cfg.get(CONF_PASSWORD) or None
        self.device_id: str = cfg[CONF_DEVICE_ID]
        self.code: str = cfg[CONF_CODE]
        self.partition: int = cfg.get(CONF_PARTITION, DEFAULT_PARTITION)
        self.zone_count: int = cfg.get(CONF_ZONE_COUNT, DEFAULT_ZONE_COUNT)

        # Decoded state
        self.connected = False
        self.zones: dict[int, dict[str, Any]] = {}       # 1-based zone -> {open,bypassed,raw}
        self.armed_state: str = STATE_DISARMED
        self.last_event: dict[str, Any] | None = None
        self.zones_in_partitions: dict[str, list[int]] = {}
        self.zones_in_stayprofiles: dict[str, list[int]] = {}

        self._client = mqtt.Client(client_id=f"ha-ids-{self.device_id}")
        if self.username:
            self._client.username_pw_set(self.username, self.password)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message

    # ----------------------------------------------------------- lifecycle

    async def async_start(self) -> None:
        await self.hass.async_add_executor_job(
            self._client.connect, self.broker, self.port, 60
        )
        self._client.loop_start()

    async def async_stop(self) -> None:
        await self.hass.async_add_executor_job(self._client.loop_stop)
        await self.hass.async_add_executor_job(self._client.disconnect)

    # ----------------------------------------------------------- mqtt callbacks
    # These run on paho's network thread; bounce state updates onto the HA loop.

    def _on_connect(self, client, userdata, flags, rc) -> None:
        self.connected = rc == 0
        if rc != 0:
            _LOGGER.error("ids_hyyp_local: MQTT connect failed rc=%s", rc)
            return
        client.subscribe(proto.response_sub(self.device_id))
        client.subscribe(proto.event_topic(self.device_id))
        _LOGGER.info("ids_hyyp_local: connected to %s:%s", self.broker, self.port)
        # Ask for a full state snapshot on (re)connect.
        self.hass.loop.call_soon_threadsafe(self._request_initial_state)
        self._dispatch()

    def _on_disconnect(self, client, userdata, rc) -> None:
        self.connected = False
        self._dispatch()

    def _on_message(self, client, userdata, msg) -> None:
        parsed = proto.parse_message(msg.payload)
        kind = parsed.get("kind")
        if kind == "response":
            self._handle_response(parsed)
        elif kind == "event":
            self._handle_event(parsed)
        else:
            return
        self._dispatch()

    # ----------------------------------------------------------- state handling

    def _handle_response(self, parsed: dict[str, Any]) -> None:
        data = parsed.get("data")
        if isinstance(data, list) and len(data) >= 32:
            # 'rep state zones' -> 64-element bitfield
            decoded = proto.decode_zones(data)
            self.zones = {i + 1: z for i, z in enumerate(decoded)}
        elif isinstance(data, dict) and "zones_in_partitions" in data:
            self.zones_in_partitions = data["zones_in_partitions"]
        elif isinstance(data, dict) and "zones_in_stayprofiles" in data:
            self.zones_in_stayprofiles = data["zones_in_stayprofiles"]

    def _handle_event(self, parsed: dict[str, Any]) -> None:
        for ev in parsed.get("events", []):
            self.last_event = ev
            name = ev.get("name")
            if name == "armed_away":
                self.armed_state = STATE_ARMED_AWAY
            elif name == "armed_stay":
                self.armed_state = STATE_ARMED_HOME
            elif name == "disarmed":
                self.armed_state = STATE_DISARMED
            elif name == "zone_bypassed":
                self._set_zone_bit(ev.get("data"), proto.ZONE_BIT_BYPASS, True)
            elif name == "zone_unbypassed":
                self._set_zone_bit(ev.get("data"), proto.ZONE_BIT_BYPASS, False)

    def _set_zone_bit(self, zone: Any, bit: int, on: bool) -> None:
        if not isinstance(zone, int):
            return
        z = self.zones.get(zone, {"open": False, "bypassed": False, "raw": 0})
        raw = z.get("raw", 0)
        raw = raw | bit if on else raw & ~bit
        self.zones[zone] = proto.decode_zone_value(raw)

    def _dispatch(self) -> None:
        # Safe to call from either the paho network thread or the HA loop.
        self.hass.loop.call_soon_threadsafe(
            async_dispatcher_send, self.hass, SIGNAL_UPDATE.format(self.entry.entry_id)
        )

    # ----------------------------------------------------------- outgoing

    def _publish(self, corr_payload: tuple[str, str]) -> None:
        _corr, payload = corr_payload
        self._client.publish(proto.command_topic(self.device_id), payload, qos=0)

    def _request_initial_state(self) -> None:
        self._publish(proto.cmd_report("state", "zones"))
        self._publish(proto.cmd_report("settings", "zones_in_partitions"))
        self._publish(proto.cmd_report("settings", "zones_in_stayprofiles"))

    async def async_refresh(self) -> None:
        await self.hass.async_add_executor_job(
            self._publish, proto.cmd_report("state", "zones")
        )

    async def async_arm_away(self) -> None:
        await self.hass.async_add_executor_job(
            self._publish, proto.cmd_arm_away(self.code, self.partition)
        )
        self.armed_state = STATE_ARMED_AWAY
        self._dispatch()

    async def async_arm_home(self, profile: int = 1) -> None:
        await self.hass.async_add_executor_job(
            self._publish, proto.cmd_arm_stay(self.code, self.partition, profile)
        )
        self.armed_state = STATE_ARMED_HOME
        self._dispatch()

    async def async_disarm(self) -> None:
        await self.hass.async_add_executor_job(
            self._publish, proto.cmd_disarm(self.code, self.partition)
        )
        self.armed_state = STATE_DISARMED
        self._dispatch()

    async def async_bypass(self, zone: int, bypass: bool = True) -> None:
        cmd = proto.cmd_bypass(self.code, zone) if bypass else proto.cmd_unbypass(self.code, zone)
        await self.hass.async_add_executor_job(self._publish, cmd)
