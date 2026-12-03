"""Which zones an entry exposes."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry

from .const import (
    CONF_HIDE_UNUSED,
    CONF_POLL_INTERVAL,
    CONF_ZONE_COUNT,
    DATA_DETECTED_ZONES,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_ZONE_COUNT,
)


def zone_list(entry: ConfigEntry) -> list[int]:
    """Zones to create entities for.

    When "hide unused zones" is on (the default) and the panel has reported which
    zones are assigned to a partition, only those are exposed. Otherwise zones
    1..zone_count are.
    """
    opts = {**entry.data, **entry.options}
    detected = entry.data.get(DATA_DETECTED_ZONES) or []
    if opts.get(CONF_HIDE_UNUSED, True) and detected:
        return sorted(int(z) for z in detected)
    return list(range(1, int(opts.get(CONF_ZONE_COUNT, DEFAULT_ZONE_COUNT)) + 1))


def online_timeout(entry: ConfigEntry) -> float:
    """Seconds without a module message before it counts as offline."""
    interval = {**entry.data, **entry.options}.get(
        CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL
    )
    if not interval:
        return 180.0  # no polling: rely on the module's own status messages
    return max(3 * interval, 15)
