"""MQTT client / state coordinator for ids_hyyp_local."""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
import ssl
import time
from collections import deque
from typing import Any, Callable

import paho.mqtt.client as mqtt

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send

from . import protocol as proto
from .const import (
    CONF_BROKER,
    CONF_CODE,
    CONF_DEVICE_ID,
    CONF_ENABLE_PROXY,
    CONF_PARTITION,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_PROFILES,
    CONF_STAY_NAMES,
    CONF_UPSTREAM_CLIENTID,
    CONF_UPSTREAM_HOST,
    CONF_UPSTREAM_PASSWORD,
    CONF_UPSTREAM_PORT,
    CONF_UPSTREAM_SNI,
    CONF_UPSTREAM_USERNAME,
    CONF_USERNAME,
    CONF_ZONE_NAMES,
    DATA_DETECTED_ZONES,
    DEFAULT_PARTITION,
    DEFAULT_PORT,
    DEFAULT_UPSTREAM_HOST,
    DEFAULT_UPSTREAM_PORT,
    OVERRIDDEN_UPSTREAM_HOST,
    PROFILE_MODE_AWAY,
    SIGNAL_UPDATE,
    UPSTREAM_USERNAME_PREFIX,
)
from .zones import zone_list

# Seconds after a command to re-read state (arming can take a moment to land).
REFRESH_AFTER_COMMAND = (1.0, 4.0)

_LOGGER = logging.getLogger(__name__)

# Armed-state strings (align with HA alarm_control_panel states)
STATE_DISARMED = "disarmed"
STATE_ARMED_AWAY = "armed_away"
STATE_ARMED_HOME = "armed_home"

LOG_SIZE = 300
EVENT_HISTORY = 30
BYPASS_SPACING = 0.4  # seconds between commands when running a profile
POLL_REPLY_TIMEOUT = 5.0  # give up on an unanswered poll after this long
HEARTBEAT_DISPATCH = 10.0  # update HA at least this often while polls arrive


def _strip_ts(payload: bytes) -> bytes:
    """Drop the leading timestamp of an {"x":[ts,...]} reply, for change checks."""
    head, sep, rest = payload.partition(b",")
    return rest if sep and head.startswith(b'{"x":[') else payload


def _make_client(
    client_id: str, protocol: int = mqtt.MQTTv311, clean_session: bool = True
) -> mqtt.Client:
    """Construct a paho Client that works on both paho-mqtt 1.x and 2.x."""
    try:
        return mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION1,  # paho 2.x
            client_id=client_id,
            clean_session=clean_session,
            protocol=protocol,
        )
    except AttributeError:
        return mqtt.Client(  # paho 1.x
            client_id=client_id, clean_session=clean_session, protocol=protocol
        )


def _resolves_to_private(host: str) -> bool:
    """True if host resolves only to LAN/loopback addresses (i.e. DNS-overridden)."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    addrs = {ipaddress.ip_address(i[4][0]) for i in infos}
    return bool(addrs) and all(a.is_private or a.is_loopback for a in addrs)


PUBLIC_DNS = ("1.1.1.1", "8.8.8.8", "9.9.9.9")


def _public_resolve(host: str) -> list[str]:
    """Resolve host's IPv4 addresses via public DNS, bypassing any LAN override.

    The DNS override that sends the module to the local broker usually covers the
    whole Trintel domain, so the system resolver can't find the real cloud.
    """
    import random
    import struct

    query = struct.pack(">HHHHHH", random.randint(0, 65535), 0x0100, 1, 0, 0, 0)
    query += b"".join(bytes([len(p)]) + p.encode() for p in host.split(".")) + b"\0"
    query += struct.pack(">HH", 1, 1)
    for server in PUBLIC_DNS:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(3)
                sock.sendto(query, (server, 53))
                data = sock.recv(1024)
            answers = struct.unpack(">H", data[6:8])[0]
            i = 12
            while data[i]:
                i += data[i] + 1
            i += 5
            ips: list[str] = []
            for _ in range(answers):
                if data[i] & 0xC0 == 0xC0:
                    i += 2
                else:
                    while data[i]:
                        i += data[i] + 1
                    i += 1
                rtype, _cls, _ttl, rlen = struct.unpack(">HHIH", data[i : i + 10])
                i += 10
                if rtype == 1 and rlen == 4:
                    ips.append(socket.inet_ntoa(data[i : i + 4]))
                i += rlen
            ips = [ip for ip in ips if ipaddress.ip_address(ip).is_global]
            if ips:
                return ips
        except (OSError, IndexError, struct.error):
            continue
    return []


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
        self.zone_names: dict[str, str] = cfg.get(CONF_ZONE_NAMES, {}) or {}
        self.stay_names: dict[str, str] = cfg.get(CONF_STAY_NAMES, {}) or {}
        self.profiles: list[dict[str, Any]] = list(cfg.get(CONF_PROFILES, []) or [])
        self.active_zones: list[int] = zone_list(entry)

        # Decoded state
        self.connected = False
        self.zones: dict[int, dict[str, Any]] = {}       # 1-based zone -> {open,bypassed,raw}
        self.armed_state: str = STATE_DISARMED
        self.last_event: dict[str, Any] | None = None
        self.events: deque[dict[str, Any]] = deque(maxlen=EVENT_HISTORY)
        self.site_state: list[int] | None = None
        self.zones_in_partitions: dict[int, list[int]] = {}
        self.zones_in_stayprofiles: dict[int, list[int]] = {}
        self.last_seen: float | None = None             # last message from the module
        self.connected_since: float | None = None
        self.stats: dict[str, int] = {
            "rx": 0, "tx": 0, "bridge_up": 0, "bridge_down": 0,
        }

        # Debug log (ring buffer) + live listeners (websocket subscribers).
        self.log: deque[dict[str, Any]] = deque(maxlen=LOG_SIZE)
        self._log_listeners: set[Callable[[dict[str, Any]], None]] = set()
        self._pending: dict[str, str] = {}               # correlation -> "category key"
        self._refresh_handles: list[asyncio.TimerHandle] = []
        # Fast polling: correlations of outstanding poll requests -> sent time,
        # the last reply payload per poll request (to log only changes), and
        # when HA was last told about an update.
        self._poll_pending: dict[str, float] = {}
        self._poll_last_payload: dict[str, bytes] = {}
        self._last_dispatch = 0.0

        self._client = _make_client(f"ha-ids-{self.device_id}")
        if self.username:
            self._client.username_pw_set(self.username, self.password)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message

        # Optional cloud bridge ("keep Hyyp app active").
        self.enable_proxy: bool = bool(cfg.get(CONF_ENABLE_PROXY, False))
        host = cfg.get(CONF_UPSTREAM_HOST) or DEFAULT_UPSTREAM_HOST
        if host == OVERRIDDEN_UPSTREAM_HOST:
            # That name is DNS-overridden to the local broker; dial its CNAME.
            host = DEFAULT_UPSTREAM_HOST
        self.upstream_host: str = host
        self.upstream_port: int = cfg.get(CONF_UPSTREAM_PORT, DEFAULT_UPSTREAM_PORT)
        self.upstream_user: str = (cfg.get(CONF_UPSTREAM_USERNAME) or "").strip() or (
            UPSTREAM_USERNAME_PREFIX + self.device_id
        )
        self.upstream_pass: str | None = (cfg.get(CONF_UPSTREAM_PASSWORD) or "").strip() or None
        self.upstream_clientid: str = cfg.get(CONF_UPSTREAM_CLIENTID) or self.device_id
        # TLS server name (SNI). The module sends mqtt.trintel.co.za and the cloud
        # uses it to route the login; without it logins are refused (rc=5).
        self.upstream_sni: str = cfg.get(CONF_UPSTREAM_SNI) or OVERRIDDEN_UPSTREAM_HOST
        self._bridge: mqtt.Client | None = None
        self.bridge_connected = False
        self.upstream_ip: str | None = None
        self.bridge_status: str = "disabled" if not self.enable_proxy else "starting"

    # ----------------------------------------------------------- lifecycle

    async def async_start(self) -> None:
        self._log("sys", None, f"connecting to {self.broker}:{self.port}")
        await self.hass.async_add_executor_job(
            self._client.connect, self.broker, self.port, 60
        )
        self._client.loop_start()
        if self.enable_proxy:
            await self._async_start_bridge()

    async def async_stop(self) -> None:
        for handle in self._refresh_handles:
            handle.cancel()
        await self.hass.async_add_executor_job(self._client.loop_stop)
        await self.hass.async_add_executor_job(self._client.disconnect)
        if self._bridge is not None:
            await self.hass.async_add_executor_job(self._bridge.loop_stop)
            await self.hass.async_add_executor_job(self._bridge.disconnect)

    # ----------------------------------------------------------- debug log

    @callback
    def async_add_log_listener(
        self, listener: Callable[[dict[str, Any]], None]
    ) -> Callable[[], None]:
        self._log_listeners.add(listener)
        return lambda: self._log_listeners.discard(listener)

    def _log(self, direction: str, topic: str | None, payload: Any) -> None:
        """Record a line in the debug log. Thread-safe."""
        if isinstance(payload, (bytes, bytearray)):
            payload = payload.decode(errors="replace")
        text = proto.redact(str(payload), self.code, self.upstream_pass or "")
        entry = {"t": time.time(), "dir": direction, "topic": topic, "payload": text}
        _LOGGER.debug("[%s] %s %s", direction, topic or "", text)
        self.hass.loop.call_soon_threadsafe(self._append_log, entry)

    @callback
    def _append_log(self, entry: dict[str, Any]) -> None:
        self.log.append(entry)
        for listener in list(self._log_listeners):
            listener(entry)

    # ----------------------------------------------------------- cloud bridge

    async def _async_start_bridge(self) -> None:
        """Bridge local traffic to the Trintel cloud so the Hyyp app keeps working.

        Connects to the cloud as the module (MQTT 3.1, persistent session, module
        client-id/user/pass) and relays: cloud commands (`/<`) down to the local
        broker, and module responses/events (`/>`) up to the cloud.
        """
        if not self.upstream_pass:
            self.bridge_status = "no cloud password set"
            _LOGGER.warning(
                "ids_hyyp_local: proxy enabled but no upstream password set; "
                "cloud bridge disabled"
            )
            return
        connect_host = self.upstream_host
        if await self.hass.async_add_executor_job(
            _resolves_to_private, self.upstream_host
        ):
            # The LAN DNS override covers this name; ask public DNS instead.
            ips = await self.hass.async_add_executor_job(
                _public_resolve, self.upstream_host
            )
            if not ips:
                self.bridge_status = (
                    f"{self.upstream_host} resolves to a LAN address and public "
                    "DNS lookup failed - enter the cloud IP as the host"
                )
                _LOGGER.error("ids_hyyp_local: %s", self.bridge_status)
                self._log("sys", None, "bridge: " + self.bridge_status)
                return
            connect_host = ips[0]
            self._log(
                "sys",
                None,
                f"bridge: {self.upstream_host} is overridden on the LAN; "
                f"public DNS gives {', '.join(ips)}, using {connect_host}",
            )
        self.upstream_ip = connect_host

        # clean_session=False: the cloud keeps the module's subscription in a
        # persistent session (the module never re-subscribes). A clean session
        # would wipe it.
        bridge = _make_client(
            self.upstream_clientid, protocol=mqtt.MQTTv31, clean_session=False
        )
        bridge.username_pw_set(self.upstream_user, self.upstream_pass)
        # Plain SSLContext: no CA loading (that blocks the event loop), and the
        # cloud's certificate isn't verified anyway, matching the module.
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        bridge.tls_set_context(ctx)
        bridge.reconnect_delay_set(min_delay=5, max_delay=120)
        bridge.on_connect = self._bridge_on_connect
        bridge.on_disconnect = self._bridge_on_disconnect
        bridge.on_message = self._bridge_on_message
        bridge.on_subscribe = self._bridge_on_subscribe

        # Dial connect_host (possibly a public-DNS IP) but present the cloud's
        # hostname in TLS SNI, as the module does: paho uses its `host` for SNI and
        # for the TCP connect, so override just the TCP part.
        port = self.upstream_port

        def _dial() -> socket.socket:
            return socket.create_connection((connect_host, port), timeout=15)

        bridge._create_socket_connection = _dial  # noqa: SLF001
        self._bridge = bridge
        pw = self.upstream_pass
        self._log(
            "sys",
            None,
            f"bridge: connecting to {connect_host}:{port} (SNI {self.upstream_sni}) "
            f"as client '{self.upstream_clientid}', user '{self.upstream_user}', "
            f"password {len(pw)} chars, MQTT 3.1",
        )
        try:
            await self.hass.async_add_executor_job(
                bridge.connect, self.upstream_sni, port, 60
            )
        except Exception as err:  # noqa: BLE001
            self.bridge_status = f"connect failed: {err}"
            self._log("sys", None, "bridge: " + self.bridge_status)
            _LOGGER.error("ids_hyyp_local: cloud bridge connect failed: %s", err)
        # Start the loop either way: paho keeps retrying in the background.
        bridge.loop_start()

    def _bridge_on_connect(self, client, userdata, flags, rc) -> None:
        self.bridge_connected = rc == 0
        if rc == 0:
            self.stats["bridge_up"] += 1
            self.bridge_status = "connected"
            client.subscribe([(t, 1) for t in proto.bridge_down_subs(self.device_id)])
            _LOGGER.info("ids_hyyp_local: cloud bridge up (Hyyp app active)")
        else:
            self.bridge_status = f"rejected rc={rc} ({mqtt.connack_string(rc)})"
            _LOGGER.error("ids_hyyp_local: cloud bridge %s", self.bridge_status)
        self._log("sys", None, f"bridge: {self.bridge_status}")
        self._dispatch()

    def _bridge_on_subscribe(self, client, userdata, mid, granted_qos) -> None:
        self._log("sys", None, f"bridge: subscribe granted {list(granted_qos)}")

    def _bridge_on_disconnect(self, client, userdata, rc) -> None:
        self.bridge_connected = False
        self.stats["bridge_down"] += 1
        self.bridge_status = f"disconnected rc={rc}"
        self._log("sys", None, f"bridge: {self.bridge_status}")
        self._dispatch()

    def _bridge_on_message(self, client, userdata, msg) -> None:
        # A command from the cloud/app: hand it to the module via the local broker.
        self._log("cloud>", msg.topic, msg.payload)
        self._client.publish(msg.topic, msg.payload, qos=0)

    # ----------------------------------------------------------- mqtt callbacks
    # These run on paho's network thread; work is bounced onto the HA loop.

    def _on_connect(self, client, userdata, flags, rc) -> None:
        self.connected = rc == 0
        if rc != 0:
            msg = f"MQTT connect failed rc={rc} ({mqtt.connack_string(rc)})"
            _LOGGER.error("ids_hyyp_local: %s", msg)
            self._log("sys", None, msg)
            self._dispatch()
            return
        self.connected_since = time.time()
        # Panel responses/events (".../>/#" also matches ".../>") plus the
        # module's own status channel, which the bridge must relay too.
        client.subscribe([(t, 0) for t in proto.local_up_subs(self.device_id)])
        _LOGGER.info("ids_hyyp_local: connected to %s:%s", self.broker, self.port)
        self._log("sys", None, f"connected to {self.broker}:{self.port}")
        self.hass.loop.call_soon_threadsafe(self.request_full_state)
        self._dispatch()

    def _on_disconnect(self, client, userdata, rc) -> None:
        self.connected = False
        self.connected_since = None
        self._log("sys", None, f"disconnected rc={rc}")
        self._dispatch()

    def _on_message(self, client, userdata, msg) -> None:
        topic = msg.topic
        # Forward module->cloud traffic up when bridging, except replies to HA's
        # own requests (the cloud never asked for those).
        if (
            self._bridge is not None
            and self.bridge_connected
            and not proto.is_local_correlation(topic)
        ):
            self._bridge.publish(topic, msg.payload, qos=1)
            self._log("^cloud", topic, msg.payload)
        corr = topic.split("/>/", 1)[1] if "/>/" in topic else ""
        if corr in self._poll_pending:
            # Reply to a routine poll: log it only when the answer changed.
            request = self._pending.get(corr, "")
            if self._poll_last_payload.get(request) != _strip_ts(msg.payload):
                self._poll_last_payload[request] = _strip_ts(msg.payload)
                self._log("mod>", topic, msg.payload)
        else:
            self._log("mod>", topic, msg.payload)
        if not proto.is_panel_topic(self.device_id, topic):
            # Module status ("d" messages): still proves the module is alive.
            self.last_seen = time.time()
            self._dispatch()
            return
        self.hass.loop.call_soon_threadsafe(self._process, topic, msg.payload)

    # ----------------------------------------------------------- state handling

    @callback
    def _process(self, topic: str, payload: bytes) -> None:
        self.stats["rx"] += 1
        self.last_seen = time.time()
        parsed = proto.parse_message(payload)
        kind = parsed.get("kind")
        if kind == "response":
            corr = topic.split("/>/", 1)[1] if "/>/" in topic else ""
            polled = self._poll_pending.pop(corr, None) is not None
            before = self._state_key() if polled else None
            self._handle_response(parsed, self._pending.pop(corr, None))
            # A poll that changed nothing doesn't need to wake HA, apart from a
            # periodic heartbeat that keeps "Module online" current.
            if (
                polled
                and self._state_key() == before
                and time.time() - self._last_dispatch < HEARTBEAT_DISPATCH
            ):
                return
        elif kind == "event":
            self._handle_event(parsed)
        self._dispatch()

    def _state_key(self) -> tuple:
        return (
            repr(self.zones),
            repr(self.site_state),
            self.armed_state,
        )

    def _handle_response(self, parsed: dict[str, Any], request: str | None) -> None:
        data = parsed.get("data")
        if request == "state zones" or (request is None and proto.is_zones_state(data)):
            if proto.is_zones_state(data):
                decoded = proto.decode_zones(data)
                self.zones = {i + 1: z for i, z in enumerate(decoded)}
        elif request == "state site" or (request is None and proto.is_site_state(data)):
            if isinstance(data, list):
                self.site_state = data
                idx = self.partition - 1
                if 0 <= idx < len(data) and data[idx] == proto.SITE_STATE_DISARMED:
                    self.armed_state = STATE_DISARMED
        elif isinstance(data, dict) and "zones_in_partitions" in data:
            self.zones_in_partitions = proto.decode_bitmap_map(
                data["zones_in_partitions"]
            )
            self._update_detected_zones()
        elif isinstance(data, dict) and "zones_in_stayprofiles" in data:
            self.zones_in_stayprofiles = proto.decode_bitmap_map(
                data["zones_in_stayprofiles"]
            )

    def _update_detected_zones(self) -> None:
        """Persist the set of in-use zones; the entry reloads if it changed."""
        detected = sorted({z for zs in self.zones_in_partitions.values() for z in zs})
        if not detected or detected == self.entry.data.get(DATA_DETECTED_ZONES):
            return
        _LOGGER.info("ids_hyyp_local: panel reports zones in use: %s", detected)
        self.hass.config_entries.async_update_entry(
            self.entry, data={**self.entry.data, DATA_DETECTED_ZONES: detected}
        )

    def _handle_event(self, parsed: dict[str, Any]) -> None:
        for ev in parsed.get("events", []):
            ev = {**ev, "received": time.time()}
            self.last_event = ev
            self.events.appendleft(ev)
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
        self._last_dispatch = time.time()
        self.hass.loop.call_soon_threadsafe(
            async_dispatcher_send, self.hass, SIGNAL_UPDATE.format(self.entry.entry_id)
        )

    # ----------------------------------------------------------- helpers

    def zone_name(self, zone: int) -> str:
        return self.zone_names.get(str(zone)) or f"Zone {zone}"

    def stay_profile_name(self, profile: int) -> str:
        return self.stay_names.get(str(profile)) or f"Stay {profile}"

    def module_online(self, timeout: float) -> bool:
        return bool(self.last_seen and time.time() - self.last_seen < timeout)

    # ----------------------------------------------------------- outgoing

    def _publish(
        self,
        corr_payload: tuple[str, str],
        request: str | None = None,
        quiet: bool = False,
    ) -> None:
        corr, payload = corr_payload
        if quiet:
            self._poll_pending[corr] = time.time()
        if request:
            self._pending[corr] = request
            if len(self._pending) > 100:  # drop stale correlations
                self._pending.pop(next(iter(self._pending)))
        topic = proto.command_topic(self.device_id)
        self._client.publish(topic, payload, qos=0)
        self.stats["tx"] += 1
        if not quiet:
            self._log("<ha", topic, payload)

    def _report(self, category: str, key: str, quiet: bool = False) -> None:
        self._publish(proto.cmd_report(category, key), f"{category} {key}", quiet)

    @callback
    def request_full_state(self) -> None:
        self._report("state", "site")
        self._report("state", "zones")
        self._report("settings", "zones_in_partitions")
        self._report("settings", "zones_in_stayprofiles")

    async def async_refresh(self) -> None:
        await self.hass.async_add_executor_job(self._report, "state", "site")
        await self.hass.async_add_executor_job(self._report, "state", "zones")

    async def async_poll(self) -> None:
        """Routine state poll. Local only: replies to HA's requests are never
        forwarded to the cloud. Skipped while the previous poll is unanswered,
        so a slow panel can't build up a queue; only changes are logged."""
        now = time.time()
        for corr, sent in list(self._poll_pending.items()):
            if now - sent > POLL_REPLY_TIMEOUT:
                self._poll_pending.pop(corr, None)
                self._pending.pop(corr, None)
        if self._poll_pending or not self.connected:
            return
        await self.hass.async_add_executor_job(self._report, "state", "site", True)
        await self.hass.async_add_executor_job(self._report, "state", "zones", True)

    async def async_raw_report(self, category: str, key: str) -> None:
        """Debug helper: send an arbitrary 'rep <category> <key>' request."""
        await self.hass.async_add_executor_job(self._report, category, key)

    @callback
    def _refresh_soon(self) -> None:
        """Re-read site and zone state shortly after a command.

        The module does not reliably push events on the local broker, so
        without this HA would only notice the change on the next poll.
        """
        for handle in self._refresh_handles:
            handle.cancel()
        self._refresh_handles = [
            self.hass.loop.call_later(
                delay, lambda: self.hass.async_create_task(self.async_refresh())
            )
            for delay in REFRESH_AFTER_COMMAND
        ]

    async def async_arm_away(self) -> None:
        await self.hass.async_add_executor_job(
            self._publish, proto.cmd_arm_away(self.code, self.partition)
        )
        self.armed_state = STATE_ARMED_AWAY
        self._dispatch()
        self._refresh_soon()

    async def async_arm_home(self, profile: int = 1) -> None:
        await self.hass.async_add_executor_job(
            self._publish, proto.cmd_arm_stay(self.code, self.partition, profile)
        )
        self.armed_state = STATE_ARMED_HOME
        self._dispatch()
        self._refresh_soon()

    async def async_disarm(self) -> None:
        await self.hass.async_add_executor_job(
            self._publish, proto.cmd_disarm(self.code, self.partition)
        )
        self.armed_state = STATE_DISARMED
        self._dispatch()
        self._refresh_soon()

    async def async_bypass(self, zone: int, bypass: bool = True) -> None:
        cmd = proto.cmd_bypass(self.code, zone) if bypass else proto.cmd_unbypass(self.code, zone)
        await self.hass.async_add_executor_job(self._publish, cmd)
        self._refresh_soon()

    def get_profile(self, profile_id: str) -> dict[str, Any] | None:
        for p in self.profiles:
            if p.get("id") == profile_id or p.get("name") == profile_id:
                return p
        return None

    async def async_run_profile(self, profile_id: str) -> None:
        """Bypass the profile's zones, then arm in its mode."""
        profile = self.get_profile(profile_id)
        if profile is None:
            raise ValueError(f"unknown arming profile: {profile_id}")
        self._log("sys", None, f"running arming profile '{profile.get('name')}'")
        for zone in profile.get("bypass", []) or []:
            zone = int(zone)
            if not (self.zones.get(zone) or {}).get("bypassed"):
                await self.async_bypass(zone, True)
                await asyncio.sleep(BYPASS_SPACING)
        if profile.get("mode", PROFILE_MODE_AWAY) == PROFILE_MODE_AWAY:
            await self.async_arm_away()
        else:
            await self.async_arm_home(int(profile.get("stay_profile", 1)))

    # ----------------------------------------------------------- snapshot

    def snapshot(self, online_timeout: float) -> dict[str, Any]:
        """Everything the dashboard card needs, as plain JSON."""
        stay_profiles = [
            {
                "number": num,
                "name": self.stay_profile_name(num),
                "zones": zones,
            }
            for num, zones in sorted(self.zones_in_stayprofiles.items())
            if zones
        ]
        return {
            "entry_id": self.entry.entry_id,
            "title": self.entry.title,
            "partition": self.partition,
            "armed_state": self.armed_state,
            "connected": self.connected,
            "module_online": self.module_online(online_timeout),
            "last_seen": self.last_seen,
            "connected_since": self.connected_since,
            "bridge": {
                "enabled": self.enable_proxy,
                "connected": self.bridge_connected,
                "status": self.bridge_status,
                "host": self.upstream_host,
                "ip": self.upstream_ip,
            },
            "zones": [
                {
                    "zone": z,
                    "name": self.zone_name(z),
                    "open": bool((self.zones.get(z) or {}).get("open")),
                    "bypassed": bool((self.zones.get(z) or {}).get("bypassed")),
                    "raw": (self.zones.get(z) or {}).get("raw"),
                }
                for z in self.active_zones
            ],
            "stay_profiles": stay_profiles,
            "profiles": [
                {
                    "id": p.get("id"),
                    "name": p.get("name"),
                    "mode": p.get("mode"),
                    "stay_profile": p.get("stay_profile"),
                    "bypass": p.get("bypass", []),
                }
                for p in self.profiles
            ],
            "events": list(self.events),
            "site_state": self.site_state,
            "zones_in_partitions": {str(k): v for k, v in self.zones_in_partitions.items()},
            "stats": dict(self.stats),
        }
