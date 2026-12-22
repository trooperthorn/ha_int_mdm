"""Config flow: pick the tablet from UniFi (or enter its address) plus its token.

With the UniFi Network integration loaded, every connected client named
Room-Tab (docs/onboarding.md, "Address plan") is offered, so the address,
the MAC, the entry title and the area come from UniFi and only the token
shown on the tablet is typed. Manual entry stays available.

Wi-Fi networks for the configure_wifi action are subentries of the tablet's
entry, so their passwords never travel in an action call.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import probatio
from homeassistant.components import webhook
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlowWithReload,
    SubentryFlowResult,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import LocalMdmAuthError, LocalMdmClient, LocalMdmConnectionError
from .const import (
    CONF_DEVICE_ID,
    CONF_HIDDEN,
    CONF_MAC,
    CONF_SCAN_INTERVAL,
    CONF_SSID,
    CONF_SUGGESTED_AREA,
    CONF_TOKEN,
    CONF_WEBHOOK_ID,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    SSID_MAX_LENGTH,
    SUBENTRY_WIFI_NETWORK,
    WIFI_PASSWORD_MAX_LENGTH,
    WIFI_PASSWORD_MIN_LENGTH,
)
from .unifi import UnifiClient, async_mac_for_ip, async_tablet_candidates

CONF_TABLET = "tablet"

USER_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
        probatio.Required(CONF_PORT, default=DEFAULT_PORT): NumberSelector(
            NumberSelectorConfig(min=1, max=65535, mode=NumberSelectorMode.BOX)
        ),
        probatio.Required(CONF_TOKEN): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
    }
)

REAUTH_SCHEMA = probatio.Schema(
    {probatio.Required(CONF_TOKEN): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))}
)

RECONFIGURE_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
        probatio.Required(CONF_PORT): NumberSelector(
            NumberSelectorConfig(min=1, max=65535, mode=NumberSelectorMode.BOX)
        ),
        probatio.Optional(CONF_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)

OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): NumberSelector(
            NumberSelectorConfig(
                min=MIN_SCAN_INTERVAL,
                max=MAX_SCAN_INTERVAL,
                mode=NumberSelectorMode.BOX,
                unit_of_measurement="s",
            )
        )
    }
)

_PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

WIFI_NETWORK_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_SSID): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
        probatio.Optional(CONF_PASSWORD): _PASSWORD_SELECTOR,
        probatio.Required(CONF_HIDDEN, default=False): BooleanSelector(),
    }
)

# The SSID names the subentry, so changing it is adding another network.
WIFI_RECONFIGURE_SCHEMA = probatio.Schema(
    {
        probatio.Optional(CONF_PASSWORD): _PASSWORD_SELECTOR,
        probatio.Required(CONF_HIDDEN, default=False): BooleanSelector(),
    }
)


async def _probe(hass: HomeAssistant, host: str, port: int, token: str) -> str:
    """Return the device id or raise the client's own exceptions."""
    client = LocalMdmClient(async_get_clientsession(hass), host, port, token)
    status = await client.async_get_status()
    return status.device_id


def _paired_macs(hass: HomeAssistant) -> set[str]:
    """MACs of tablets that already have an entry, so UniFi does not offer them."""
    dev_reg = dr.async_get(hass)
    macs: set[str] = set()
    for entry in hass.config_entries.async_entries(DOMAIN, include_ignore=False):
        if mac := entry.data.get(CONF_MAC):
            macs.add(mac)
        for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
            macs.update(
                value for kind, value in device.connections if kind == dr.CONNECTION_NETWORK_MAC
            )
    return macs


def _suggested_area(hass: HomeAssistant, room: str | None) -> str | None:
    """The existing area named like the Room part; never creates an area."""
    if not room:
        return None
    area = ar.async_get(hass).async_get_area_by_name(room)
    return area.name if area else None


class LocalMdmConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the initial setup, reauthentication, and a changed address."""

    VERSION = 1

    def __init__(self) -> None:
        self._candidates: dict[str, UnifiClient] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is None:
            self._candidates = {
                client.mac: client
                for client in async_tablet_candidates(self.hass, _paired_macs(self.hass))
            }
            if self._candidates:
                return self.async_show_menu(step_id="user", menu_options=["unifi", "manual"])
        return await self._async_manual("user", user_input)

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._async_manual("manual", user_input)

    async def _async_manual(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            result = await self._async_pair(
                host,
                int(user_input[CONF_PORT]),
                user_input[CONF_TOKEN].strip(),
                errors,
                mac=async_mac_for_ip(self.hass, host),
            )
            if result is not None:
                return result
        return self.async_show_form(step_id=step_id, data_schema=USER_SCHEMA, errors=errors)

    async def async_step_unifi(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if not self._candidates:
            return self.async_abort(reason="no_unifi_tablets")
        errors: dict[str, str] = {}
        if user_input is not None:
            client = self._candidates.get(user_input[CONF_TABLET])
            if client is None or client.ip is None:
                errors["base"] = "cannot_connect"
            else:
                result = await self._async_pair(
                    client.ip,
                    int(user_input[CONF_PORT]),
                    user_input[CONF_TOKEN].strip(),
                    errors,
                    mac=client.mac,
                    title=client.name,
                    area=_suggested_area(self.hass, client.room),
                )
                if result is not None:
                    return result
        options = [
            SelectOptionDict(value=client.mac, label=f"{client.name} ({client.ip})")
            for client in self._candidates.values()
        ]
        schema = probatio.Schema(
            {
                probatio.Required(CONF_TABLET): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
                ),
                probatio.Required(CONF_TOKEN): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                probatio.Required(CONF_PORT, default=DEFAULT_PORT): NumberSelector(
                    NumberSelectorConfig(min=1, max=65535, mode=NumberSelectorMode.BOX)
                ),
            }
        )
        return self.async_show_form(step_id="unifi", data_schema=schema, errors=errors)

    async def _async_pair(
        self,
        host: str,
        port: int,
        token: str,
        errors: dict[str, str],
        *,
        mac: str | None = None,
        title: str | None = None,
        area: str | None = None,
    ) -> ConfigFlowResult | None:
        """Probe the tablet and create the entry; None, with errors set, redraws the form."""
        try:
            device_id = await _probe(self.hass, host, port, token)
        except LocalMdmAuthError:
            errors["base"] = "invalid_auth"
            return None
        except LocalMdmConnectionError:
            errors["base"] = "cannot_connect"
            return None
        updates: dict[str, Any] = {CONF_HOST: host, CONF_PORT: port}
        if mac:
            updates[CONF_MAC] = mac
        await self.async_set_unique_id(device_id)
        self._abort_if_unique_id_configured(updates=updates)
        data: dict[str, Any] = {
            **updates,
            CONF_TOKEN: token,
            CONF_DEVICE_ID: device_id,
            CONF_WEBHOOK_ID: webhook.async_generate_id(),
        }
        if area:
            data[CONF_SUGGESTED_AREA] = area
        return self.async_create_entry(
            title=title or f"Tablet {device_id}",
            data=data,
            options={CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            token = user_input[CONF_TOKEN].strip()
            try:
                device_id = await _probe(
                    self.hass, entry.data[CONF_HOST], entry.data[CONF_PORT], token
                )
            except LocalMdmAuthError:
                errors["base"] = "invalid_auth"
            except LocalMdmConnectionError:
                errors["base"] = "cannot_connect"
            else:
                if device_id != entry.unique_id:
                    return self.async_abort(reason="wrong_device")
                return self.async_update_reload_and_abort(entry, data_updates={CONF_TOKEN: token})
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=REAUTH_SCHEMA,
            errors=errors,
            description_placeholders={"host": entry.data[CONF_HOST]},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address; an empty token keeps the stored one."""
        errors: dict[str, str] = {}
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = int(user_input[CONF_PORT])
            token = user_input.get(CONF_TOKEN, "").strip() or entry.data[CONF_TOKEN]
            try:
                device_id = await _probe(self.hass, host, port, token)
            except LocalMdmAuthError:
                errors["base"] = "invalid_auth"
            except LocalMdmConnectionError:
                errors["base"] = "cannot_connect"
            else:
                if device_id == entry.unique_id:
                    updates: dict[str, Any] = {
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_TOKEN: token,
                    }
                    if mac := async_mac_for_ip(self.hass, host):
                        updates[CONF_MAC] = mac
                    return self.async_update_reload_and_abort(entry, data_updates=updates)
                errors[CONF_HOST] = "different_tablet"
        # The stored token is never offered back, so it does not travel to the browser.
        suggested = user_input or entry.data
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                RECONFIGURE_SCHEMA, {key: suggested[key] for key in (CONF_HOST, CONF_PORT)}
            ),
            errors=errors,
            description_placeholders={"name": entry.title},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> LocalMdmOptionsFlow:
        return LocalMdmOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_WIFI_NETWORK: WifiNetworkSubentryFlow}


class LocalMdmOptionsFlow(OptionsFlowWithReload):
    """Polling interval; the entry reloads on save."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL])}
            )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
        )


def _wifi_errors(ssid: str | None, password: str | None) -> dict[str, str]:
    """The same limits the DPC enforces, so a bad value fails here, not on the tablet."""
    errors: dict[str, str] = {}
    if ssid is not None and not 1 <= len(ssid) <= SSID_MAX_LENGTH:
        errors[CONF_SSID] = "invalid_ssid"
    if password is not None and not (
        WIFI_PASSWORD_MIN_LENGTH <= len(password) <= WIFI_PASSWORD_MAX_LENGTH
    ):
        errors[CONF_PASSWORD] = "invalid_password"
    return errors


class WifiNetworkSubentryFlow(ConfigSubentryFlow):
    """Store a Wi-Fi network, password included, for the configure_wifi action.

    The subentry lives in Home Assistant's config entry store next to the
    pairing token. An action call that names it carries only the name, so the
    password never reaches the call_service event the recorder keeps.
    """

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            ssid = user_input[CONF_SSID]
            # An empty password field means an open network.
            password = user_input.get(CONF_PASSWORD) or None
            errors = _wifi_errors(ssid, password)
            if not errors:
                if any(
                    subentry.unique_id == ssid
                    for subentry in self._get_entry().get_subentries_of_type(SUBENTRY_WIFI_NETWORK)
                ):
                    return self.async_abort(reason="already_configured")
                data: dict[str, Any] = {CONF_SSID: ssid, CONF_HIDDEN: user_input[CONF_HIDDEN]}
                if password is not None:
                    data[CONF_PASSWORD] = password
                return self.async_create_entry(title=ssid, data=data, unique_id=ssid)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                WIFI_NETWORK_SCHEMA,
                {key: value for key, value in (user_input or {}).items() if key != CONF_PASSWORD},
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change the password or the hidden flag; an empty password keeps the stored one."""
        entry = self._get_entry()
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            password = user_input.get(CONF_PASSWORD) or None
            errors = _wifi_errors(None, password)
            if not errors:
                data = {**subentry.data, CONF_HIDDEN: user_input[CONF_HIDDEN]}
                if password is not None:
                    data[CONF_PASSWORD] = password
                return self.async_update_and_abort(entry, subentry, data=data)
        # The stored password is never offered back as a suggested value, so
        # it does not travel to the browser.
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                WIFI_RECONFIGURE_SCHEMA, {CONF_HIDDEN: subentry.data.get(CONF_HIDDEN, False)}
            ),
            errors=errors,
            description_placeholders={"ssid": subentry.data[CONF_SSID]},
        )
