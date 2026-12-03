"""Diagnostics download for ids_hyyp_local (secrets and identifiers redacted)."""
from __future__ import annotations

import json
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import (
    CONF_BROKER,
    CONF_CODE,
    CONF_DEVICE_ID,
    CONF_PASSWORD,
    CONF_UPSTREAM_CLIENTID,
    CONF_UPSTREAM_PASSWORD,
    CONF_UPSTREAM_USERNAME,
    CONF_USERNAME,
    DATA_CLIENT,
    DOMAIN,
)
from .zones import online_timeout

TO_REDACT = {
    CONF_CODE,
    CONF_PASSWORD,
    CONF_USERNAME,
    CONF_BROKER,
    CONF_DEVICE_ID,
    CONF_UPSTREAM_PASSWORD,
    CONF_UPSTREAM_USERNAME,
    CONF_UPSTREAM_CLIENTID,
    "title",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    client = hass.data[DOMAIN][entry.entry_id][DATA_CLIENT]
    snapshot = client.snapshot(online_timeout(entry))
    log = list(client.log)
    # Mask the device ID wherever it appears (topics, payloads), so the file is
    # safe to attach to a public issue.
    text = json.dumps({"state": snapshot, "log": log}, default=str)
    text = text.replace(client.device_id, "<DEVICE_ID>")
    body = json.loads(text)
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": async_redact_data(dict(entry.options), TO_REDACT),
        },
        "state": async_redact_data(body["state"], TO_REDACT),
        "log": body["log"],
    }
