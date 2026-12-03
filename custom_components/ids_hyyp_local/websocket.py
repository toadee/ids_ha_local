"""Websocket API backing the bundled dashboard card (and its debug view)."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DATA_CLIENT, DOMAIN, SIGNAL_UPDATE
from .zones import online_timeout


def _client(hass: HomeAssistant, entry_id: str | None):
    clients = {
        eid: d[DATA_CLIENT]
        for eid, d in hass.data.get(DOMAIN, {}).items()
        if isinstance(d, dict) and DATA_CLIENT in d
    }
    if entry_id:
        return clients.get(entry_id)
    return next(iter(clients.values()), None)


def _snapshot(client) -> dict[str, Any]:
    return client.snapshot(online_timeout(client.entry))


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_list)
    websocket_api.async_register_command(hass, ws_subscribe)
    websocket_api.async_register_command(hass, ws_command)
    websocket_api.async_register_command(hass, ws_debug_subscribe)
    websocket_api.async_register_command(hass, ws_raw_report)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/list"})
@callback
def ws_list(hass, connection, msg) -> None:
    """List configured panels."""
    connection.send_result(
        msg["id"],
        [
            {"entry_id": eid, "title": d[DATA_CLIENT].entry.title}
            for eid, d in hass.data.get(DOMAIN, {}).items()
            if isinstance(d, dict) and DATA_CLIENT in d
        ],
    )


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/subscribe", vol.Optional("entry_id"): str}
)
@callback
def ws_subscribe(hass, connection, msg) -> None:
    """Stream panel snapshots: one now, then one on every update."""
    client = _client(hass, msg.get("entry_id"))
    if client is None:
        connection.send_error(msg["id"], "not_found", "No IDS Hyyp Local panel")
        return

    @callback
    def _send() -> None:
        connection.send_message(
            websocket_api.event_message(msg["id"], _snapshot(client))
        )

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL_UPDATE.format(client.entry.entry_id), _send
    )
    connection.send_result(msg["id"])
    _send()


_ACTIONS = ("arm_away", "arm_stay", "disarm", "bypass", "unbypass", "profile", "refresh", "seed")


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/command",
        vol.Optional("entry_id"): str,
        vol.Required("action"): vol.In(_ACTIONS),
        vol.Optional("zone"): int,
        vol.Optional("stay_profile"): int,
        vol.Optional("profile"): str,
    }
)
@websocket_api.async_response
async def ws_command(hass, connection, msg) -> None:
    """Run a panel action from the card."""
    client = _client(hass, msg.get("entry_id"))
    if client is None:
        connection.send_error(msg["id"], "not_found", "No IDS Hyyp Local panel")
        return
    action = msg["action"]
    try:
        if action == "arm_away":
            await client.async_arm_away()
        elif action == "arm_stay":
            await client.async_arm_home(msg.get("stay_profile", 1))
        elif action == "disarm":
            await client.async_disarm()
        elif action in ("bypass", "unbypass"):
            if "zone" not in msg:
                raise ValueError("zone required")
            await client.async_bypass(msg["zone"], action == "bypass")
        elif action == "profile":
            await client.async_run_profile(msg.get("profile", ""))
        elif action == "refresh":
            client.request_full_state()
        elif action == "seed":
            if not connection.user.is_admin:
                connection.send_error(msg["id"], "unauthorized", "Admin only")
                return
            await client.async_seed_module_session()
    except ValueError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/debug", vol.Optional("entry_id"): str}
)
@callback
def ws_debug_subscribe(hass, connection, msg) -> None:
    """Stream the raw MQTT log (codes masked). Admin only."""
    client = _client(hass, msg.get("entry_id"))
    if client is None:
        connection.send_error(msg["id"], "not_found", "No IDS Hyyp Local panel")
        return

    @callback
    def _forward(entry: dict[str, Any]) -> None:
        connection.send_message(websocket_api.event_message(msg["id"], {"log": [entry]}))

    connection.subscriptions[msg["id"]] = client.async_add_log_listener(_forward)
    connection.send_result(msg["id"])
    connection.send_message(
        websocket_api.event_message(msg["id"], {"log": list(client.log), "initial": True})
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/raw_report",
        vol.Optional("entry_id"): str,
        vol.Required("category"): vol.In(("state", "settings")),
        vol.Required("key"): vol.All(str, vol.Match(r"^[A-Za-z0-9_]{1,40}$")),
    }
)
@websocket_api.async_response
async def ws_raw_report(hass, connection, msg) -> None:
    """Send a 'rep <category> <key>' probe so its reply shows in the debug log."""
    client = _client(hass, msg.get("entry_id"))
    if client is None:
        connection.send_error(msg["id"], "not_found", "No IDS Hyyp Local panel")
        return
    await client.async_raw_report(msg["category"], msg["key"])
    connection.send_result(msg["id"])
