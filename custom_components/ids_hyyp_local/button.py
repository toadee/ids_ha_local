"""Arming-profile and refresh buttons for ids_hyyp_local."""
from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DATA_CLIENT, DOMAIN, PROFILE_MODE_AWAY
from .coordinator import IdsLocalClient
from .entity import IdsLocalEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    client: IdsLocalClient = hass.data[DOMAIN][entry.entry_id][DATA_CLIENT]
    entities: list[ButtonEntity] = [
        IdsRefreshButton(client, entry),
        IdsSeedButton(client, entry),
    ]
    entities += [IdsProfileButton(client, entry, p) for p in client.profiles if p.get("id")]
    async_add_entities(entities)


class IdsProfileButton(IdsLocalEntity, ButtonEntity):
    """Press to run a custom arming profile (bypass zones, then arm)."""

    _attr_icon = "mdi:shield-lock-outline"

    def __init__(
        self, client: IdsLocalClient, entry: ConfigEntry, profile: dict[str, Any]
    ) -> None:
        super().__init__(client, entry)
        self._profile_id = profile["id"]
        self._profile = profile
        self._attr_name = f"Arm {profile.get('name', profile['id'])}"
        self._attr_unique_id = f"{client.device_id}_profile_{profile['id']}"

    @property
    def extra_state_attributes(self) -> dict:
        p = self._profile
        return {
            "mode": p.get("mode", PROFILE_MODE_AWAY),
            "stay_profile": p.get("stay_profile"),
            "bypass_zones": [self._client.zone_name(int(z)) for z in p.get("bypass", [])],
        }

    async def async_press(self) -> None:
        await self._client.async_run_profile(self._profile_id)


class IdsRefreshButton(IdsLocalEntity, ButtonEntity):
    """Ask the module for a full state report."""

    _attr_name = "Refresh state"
    _attr_icon = "mdi:refresh"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, client: IdsLocalClient, entry: ConfigEntry) -> None:
        super().__init__(client, entry)
        self._attr_unique_id = f"{client.device_id}_refresh"

    async def async_press(self) -> None:
        self._client.request_full_state()


class IdsSeedButton(IdsLocalEntity, ButtonEntity):
    """Re-create the module's command subscription on the local broker."""

    _attr_name = "Seed module session"
    _attr_icon = "mdi:sprout"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, client: IdsLocalClient, entry: ConfigEntry) -> None:
        super().__init__(client, entry)
        self._attr_unique_id = f"{client.device_id}_seed_session"

    @property
    def extra_state_attributes(self) -> dict:
        return {"last_result": self._client.seed_status}

    async def async_press(self) -> None:
        await self._client.async_seed_module_session()
