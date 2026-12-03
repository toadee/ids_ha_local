"""Config and options flow for ids_hyyp_local."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    OptionsFlow,
)
from homeassistant.core import callback
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)
from homeassistant.util import slugify

from .const import (
    CONF_BROKER,
    CONF_CODE,
    CONF_DEVICE_ID,
    CONF_ENABLE_PROXY,
    CONF_HIDE_UNUSED,
    CONF_PARTITION,
    CONF_PASSWORD,
    CONF_POLL_INTERVAL,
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
    CONF_ZONE_COUNT,
    CONF_ZONE_NAMES,
    DEFAULT_PARTITION,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_PORT,
    DEFAULT_UPSTREAM_HOST,
    DEFAULT_UPSTREAM_PORT,
    DEFAULT_ZONE_COUNT,
    DOMAIN,
    MAX_STAY_PROFILES,
    MAX_ZONES,
    OVERRIDDEN_UPSTREAM_HOST,
    PROFILE_MODE_AWAY,
    PROFILE_MODE_STAY,
)
from .zones import zone_list


class IdsLocalConfigFlow(ConfigFlow, domain=DOMAIN):
    """Initial setup: broker, device, code, and the proxy toggle."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> Any:
        errors: dict[str, str] = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_DEVICE_ID])
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=f"IDS {user_input[CONF_DEVICE_ID]}",
                data=user_input,
            )

        schema = vol.Schema(
            {
                vol.Required(CONF_BROKER): str,
                vol.Required(CONF_PORT, default=DEFAULT_PORT): cv.port,
                vol.Optional(CONF_USERNAME, default=""): str,
                vol.Optional(CONF_PASSWORD, default=""): str,
                vol.Required(CONF_DEVICE_ID): str,
                vol.Required(CONF_CODE): str,
                vol.Required(CONF_PARTITION, default=DEFAULT_PARTITION): vol.All(
                    int, vol.Range(min=1, max=8)
                ),
                vol.Required(CONF_ZONE_COUNT, default=DEFAULT_ZONE_COUNT): vol.All(
                    int, vol.Range(min=1, max=MAX_ZONES)
                ),
                vol.Required(CONF_ENABLE_PROXY, default=False): bool,
            }
        )
        return self.async_show_form(
            step_id="user", data_schema=schema, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return IdsLocalOptionsFlow(config_entry)


def _opt(key: str, value: Any) -> vol.Optional:
    """Optional field pre-filled with the current value (blank allowed)."""
    return vol.Optional(key, description={"suggested_value": value})


class IdsLocalOptionsFlow(OptionsFlow):
    """Options menu: connection, bridge, zones, arming profiles."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry
        self._opts: dict[str, Any] = dict(config_entry.options)
        self._editing: str | None = None

    # ------------------------------------------------------------ helpers

    @property
    def _cur(self) -> dict[str, Any]:
        return {**self._entry.data, **self._opts}

    def _save(self) -> Any:
        return self.async_create_entry(title="", data=self._opts)

    def _zone_options(self) -> list[SelectOptionDict]:
        names = self._cur.get(CONF_ZONE_NAMES, {}) or {}
        return [
            SelectOptionDict(value=str(z), label=names.get(str(z)) or f"Zone {z}")
            for z in zone_list(self._entry)
        ]

    def _profiles(self) -> list[dict[str, Any]]:
        return list(self._cur.get(CONF_PROFILES, []) or [])

    # ------------------------------------------------------------ menu

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> Any:
        menu = ["connection", "bridge", "zones", "profile_add"]
        if self._profiles():
            menu += ["profile_edit", "profile_remove"]
        return self.async_show_menu(step_id="init", menu_options=menu)

    # ------------------------------------------------------------ connection

    async def async_step_connection(
        self, user_input: dict[str, Any] | None = None
    ) -> Any:
        if user_input is not None:
            self._opts.update(user_input)
            return self._save()
        cur = self._cur
        schema = vol.Schema(
            {
                vol.Required(CONF_BROKER, default=cur.get(CONF_BROKER, "")): str,
                vol.Required(CONF_PORT, default=cur.get(CONF_PORT, DEFAULT_PORT)): cv.port,
                _opt(CONF_USERNAME, cur.get(CONF_USERNAME, "")): str,
                _opt(CONF_PASSWORD, cur.get(CONF_PASSWORD, "")): str,
                vol.Required(CONF_CODE, default=cur.get(CONF_CODE, "")): str,
                vol.Required(
                    CONF_PARTITION, default=cur.get(CONF_PARTITION, DEFAULT_PARTITION)
                ): vol.All(int, vol.Range(min=1, max=8)),
                vol.Required(
                    CONF_POLL_INTERVAL,
                    default=cur.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL),
                ): vol.All(int, vol.Range(min=0, max=3600)),
            }
        )
        return self.async_show_form(step_id="connection", data_schema=schema)

    # ------------------------------------------------------------ bridge

    async def async_step_bridge(self, user_input: dict[str, Any] | None = None) -> Any:
        if user_input is not None:
            self._opts.update(user_input)
            return self._save()
        cur = self._cur
        host = cur.get(CONF_UPSTREAM_HOST) or DEFAULT_UPSTREAM_HOST
        if host == OVERRIDDEN_UPSTREAM_HOST:
            host = DEFAULT_UPSTREAM_HOST
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_ENABLE_PROXY, default=cur.get(CONF_ENABLE_PROXY, False)
                ): bool,
                vol.Required(CONF_UPSTREAM_HOST, default=host): str,
                vol.Required(
                    CONF_UPSTREAM_PORT,
                    default=cur.get(CONF_UPSTREAM_PORT, DEFAULT_UPSTREAM_PORT),
                ): cv.port,
                _opt(CONF_UPSTREAM_USERNAME, cur.get(CONF_UPSTREAM_USERNAME, "")): str,
                _opt(CONF_UPSTREAM_PASSWORD, cur.get(CONF_UPSTREAM_PASSWORD, "")): str,
                _opt(CONF_UPSTREAM_CLIENTID, cur.get(CONF_UPSTREAM_CLIENTID, "")): str,
                _opt(CONF_UPSTREAM_SNI, cur.get(CONF_UPSTREAM_SNI, "")): str,
            }
        )
        return self.async_show_form(step_id="bridge", data_schema=schema)

    # ------------------------------------------------------------ zones

    async def async_step_zones(self, user_input: dict[str, Any] | None = None) -> Any:
        if user_input is not None:
            zone_names: dict[str, str] = {}
            stay_names: dict[str, str] = {}
            for key, value in user_input.items():
                if key.startswith("zone_name_"):
                    if value:
                        zone_names[key[len("zone_name_"):]] = value
                elif key.startswith("stay_name_"):
                    if value:
                        stay_names[key[len("stay_name_"):]] = value
                else:
                    self._opts[key] = value
            self._opts[CONF_ZONE_NAMES] = zone_names
            self._opts[CONF_STAY_NAMES] = stay_names
            return self._save()

        cur = self._cur
        zone_names = cur.get(CONF_ZONE_NAMES, {}) or {}
        stay_names = cur.get(CONF_STAY_NAMES, {}) or {}
        schema: dict[Any, Any] = {
            vol.Required(
                CONF_HIDE_UNUSED, default=cur.get(CONF_HIDE_UNUSED, True)
            ): bool,
            vol.Required(
                CONF_ZONE_COUNT, default=cur.get(CONF_ZONE_COUNT, DEFAULT_ZONE_COUNT)
            ): vol.All(int, vol.Range(min=1, max=MAX_ZONES)),
        }
        for zone in zone_list(self._entry):
            schema[_opt(f"zone_name_{zone}", zone_names.get(str(zone), ""))] = str
        for num in range(1, MAX_STAY_PROFILES + 1):
            schema[_opt(f"stay_name_{num}", stay_names.get(str(num), ""))] = str
        return self.async_show_form(step_id="zones", data_schema=vol.Schema(schema))

    # ------------------------------------------------------------ profiles

    def _profile_schema(self, p: dict[str, Any]) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required("name", default=p.get("name", "")): str,
                vol.Required("mode", default=p.get("mode", PROFILE_MODE_AWAY)): SelectSelector(
                    SelectSelectorConfig(
                        options=[PROFILE_MODE_AWAY, PROFILE_MODE_STAY],
                        translation_key="profile_mode",
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                vol.Required(
                    "stay_profile", default=int(p.get("stay_profile", 1))
                ): vol.All(int, vol.Range(min=1, max=MAX_STAY_PROFILES)),
                vol.Optional(
                    "bypass", default=[str(z) for z in p.get("bypass", [])]
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=self._zone_options(),
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
            }
        )

    @staticmethod
    def _profile_from_input(user_input: dict[str, Any], pid: str) -> dict[str, Any]:
        return {
            "id": pid,
            "name": user_input["name"].strip(),
            "mode": user_input["mode"],
            "stay_profile": int(user_input["stay_profile"]),
            "bypass": sorted(int(z) for z in user_input.get("bypass", [])),
        }

    async def async_step_profile_add(
        self, user_input: dict[str, Any] | None = None
    ) -> Any:
        errors: dict[str, str] = {}
        if user_input is not None:
            pid = slugify(user_input["name"]) or "profile"
            profiles = self._profiles()
            if not user_input["name"].strip():
                errors["name"] = "name_required"
            elif any(p.get("id") == pid for p in profiles):
                errors["name"] = "name_exists"
            else:
                profiles.append(self._profile_from_input(user_input, pid))
                self._opts[CONF_PROFILES] = profiles
                return self._save()
        return self.async_show_form(
            step_id="profile_add",
            data_schema=self._profile_schema(user_input or {}),
            errors=errors,
        )

    def _profile_picker(self, multiple: bool) -> SelectSelector:
        return SelectSelector(
            SelectSelectorConfig(
                options=[
                    SelectOptionDict(value=p["id"], label=p.get("name", p["id"]))
                    for p in self._profiles()
                ],
                multiple=multiple,
                mode=SelectSelectorMode.LIST,
            )
        )

    async def async_step_profile_edit(
        self, user_input: dict[str, Any] | None = None
    ) -> Any:
        if user_input is not None:
            self._editing = user_input["profile"]
            return await self.async_step_profile_edit_form()
        return self.async_show_form(
            step_id="profile_edit",
            data_schema=vol.Schema({vol.Required("profile"): self._profile_picker(False)}),
        )

    async def async_step_profile_edit_form(
        self, user_input: dict[str, Any] | None = None
    ) -> Any:
        profiles = self._profiles()
        current = next((p for p in profiles if p.get("id") == self._editing), {})
        if user_input is not None and self._editing:
            # Keep the id stable so the button entity survives a rename.
            updated = self._profile_from_input(user_input, self._editing)
            self._opts[CONF_PROFILES] = [
                updated if p.get("id") == self._editing else p for p in profiles
            ]
            return self._save()
        return self.async_show_form(
            step_id="profile_edit_form",
            data_schema=self._profile_schema(current),
            description_placeholders={"profile": current.get("name", "")},
        )

    async def async_step_profile_remove(
        self, user_input: dict[str, Any] | None = None
    ) -> Any:
        if user_input is not None:
            remove = set(user_input.get("profiles", []))
            self._opts[CONF_PROFILES] = [
                p for p in self._profiles() if p.get("id") not in remove
            ]
            return self._save()
        return self.async_show_form(
            step_id="profile_remove",
            data_schema=vol.Schema(
                {vol.Optional("profiles", default=[]): self._profile_picker(True)}
            ),
        )
