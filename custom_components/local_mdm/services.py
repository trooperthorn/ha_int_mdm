"""Integration-level actions."""

from __future__ import annotations

from typing import Any

import probatio
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    issue_registry as ir,
)

from .const import (
    CONF_HIDDEN,
    CONF_SSID,
    DOMAIN,
    ISSUE_DEPRECATED_WIFI_PASSWORD,
    SSID_MAX_LENGTH,
    SUBENTRY_WIFI_NETWORK,
    WIFI_PASSWORD_BREAKS_IN,
    WIFI_PASSWORD_MAX_LENGTH,
    WIFI_PASSWORD_MIN_LENGTH,
)
from .coordinator import LocalMdmCoordinator

SERVICE_INSTALL_PACKAGE = "install_package"
ATTR_DEVICE_ID = "device_id"
ATTR_URL = "url"
ATTR_SHA256 = "sha256"

INSTALL_SCHEMA = probatio.Schema(
    {
        probatio.Required(ATTR_DEVICE_ID): cv.string,
        probatio.Required(ATTR_URL): probatio.All(cv.url, probatio.Match(r"^https?://")),
        probatio.Optional(ATTR_SHA256): probatio.All(
            cv.string,
            probatio.Lower,
            probatio.Match(r"^(sha256:)?[0-9a-f]{64}$"),
            lambda value: value.removeprefix("sha256:"),
        ),
    }
)


def _coordinator_for_device(hass: HomeAssistant, device_id: str) -> LocalMdmCoordinator:
    device, entry = dr.async_get_device_and_config_entry_for_domain(hass, device_id, domain=DOMAIN)
    if device is None:
        raise ServiceValidationError(f"Device {device_id} does not exist")
    if entry is not None and hasattr(entry, "runtime_data"):
        return entry.runtime_data
    raise ServiceValidationError(f"Device {device_id} is not a loaded Local MDM tablet")


async def _install_package(call: ServiceCall) -> None:
    coordinator = _coordinator_for_device(call.hass, call.data[ATTR_DEVICE_ID])
    await coordinator.async_install_package(call.data[ATTR_URL], call.data.get(ATTR_SHA256))


SERVICE_CONFIGURE_WIFI = "configure_wifi"
ATTR_NETWORK = "network"
ATTR_SSID = CONF_SSID
ATTR_PASSWORD = CONF_PASSWORD
ATTR_HIDDEN = CONF_HIDDEN


def _inline_fields_need_ssid(value: dict[str, Any]) -> dict[str, Any]:
    """A stored network brings its own password and hidden flag."""
    if ATTR_NETWORK in value and (ATTR_PASSWORD in value or ATTR_HIDDEN in value):
        raise probatio.Invalid("password and hidden belong to the stored network, not the call")
    return value


# network names a Wi-Fi network stored under the tablet's entry. ssid with
# hidden still hands over an open network directly. password is deprecated:
# core records the call's data before the handler runs (docs/security.md).
WIFI_SCHEMA = probatio.All(
    {
        probatio.Required(ATTR_DEVICE_ID): cv.string,
        probatio.Exclusive(ATTR_NETWORK, "network"): cv.string,
        probatio.Exclusive(ATTR_SSID, "network"): probatio.All(
            cv.string, probatio.Length(min=1, max=SSID_MAX_LENGTH)
        ),
        probatio.Optional(ATTR_PASSWORD): probatio.All(
            cv.string,
            probatio.Length(min=WIFI_PASSWORD_MIN_LENGTH, max=WIFI_PASSWORD_MAX_LENGTH),
        ),
        probatio.Optional(ATTR_HIDDEN): cv.boolean,
    },
    probatio.AtLeastOne(ATTR_NETWORK, ATTR_SSID),
    _inline_fields_need_ssid,
)


def _stored_network(coordinator: LocalMdmCoordinator, name: str) -> dict[str, Any]:
    """The Wi-Fi network subentry of this tablet whose name (title) matches."""
    matches = [
        subentry
        for subentry in coordinator.config_entry.get_subentries_of_type(SUBENTRY_WIFI_NETWORK)
        if subentry.title == name
    ]
    if len(matches) != 1:
        problem = "No Wi-Fi network named" if not matches else "More than one Wi-Fi network named"
        raise ServiceValidationError(
            f"{problem} {name!r} is stored for {coordinator.config_entry.title}; "
            "add or rename it under the tablet's Local MDM entry"
        )
    return dict(matches[0].data)


async def _configure_wifi(call: ServiceCall) -> None:
    coordinator = _coordinator_for_device(call.hass, call.data[ATTR_DEVICE_ID])
    if (name := call.data.get(ATTR_NETWORK)) is not None:
        network = _stored_network(coordinator, name)
        await coordinator.async_configure_wifi(
            network[CONF_SSID], network.get(CONF_PASSWORD), network.get(CONF_HIDDEN, False)
        )
        return
    if ATTR_PASSWORD in call.data:
        # The password is already in the recorded call_service event by now;
        # the issue tells the owner to move it into a stored network. It is
        # not tied to the tablet's entry because the caller, an automation or
        # script, is what has to change.
        ir.async_create_issue(
            call.hass,
            DOMAIN,
            ISSUE_DEPRECATED_WIFI_PASSWORD,
            breaks_in_ha_version=WIFI_PASSWORD_BREAKS_IN,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_DEPRECATED_WIFI_PASSWORD,
        )
    await coordinator.async_configure_wifi(
        call.data[ATTR_SSID], call.data.get(ATTR_PASSWORD), call.data.get(ATTR_HIDDEN, False)
    )


SERVICE_APPLY_POLICY = "apply_policy"
ATTR_POLICY = "policy"

APPLY_SCHEMA = probatio.Schema(
    {
        probatio.Required(ATTR_DEVICE_ID): cv.string,
        probatio.Required(ATTR_POLICY): dict,
    }
)


async def _apply_policy(call: ServiceCall) -> None:
    """Push a whole policy document, the way a security profile is applied.

    Keys left out fall back to their least restrictive value, so a profile is
    complete by construction; the guard in policy.py still runs first.
    """
    coordinator = _coordinator_for_device(call.hass, call.data[ATTR_DEVICE_ID])
    await coordinator.async_apply_policy(dict(call.data[ATTR_POLICY]))


SERVICE_APPROVE_PACKAGE = "approve_package"
ATTR_PACKAGE = "package"

APPROVE_SCHEMA = probatio.Schema(
    {
        probatio.Required(ATTR_DEVICE_ID): cv.string,
        probatio.Required(ATTR_PACKAGE): probatio.All(
            cv.string, probatio.Match(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")
        ),
    }
)


async def _approve_package(call: ServiceCall) -> None:
    """Post-install approval: add a held package to allowed_packages."""
    coordinator = _coordinator_for_device(call.hass, call.data[ATTR_DEVICE_ID])
    await coordinator.async_approve_package(call.data[ATTR_PACKAGE])


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the integration's actions once."""
    hass.services.async_register(DOMAIN, SERVICE_INSTALL_PACKAGE, _install_package, INSTALL_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_CONFIGURE_WIFI, _configure_wifi, WIFI_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_APPLY_POLICY, _apply_policy, APPLY_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_APPROVE_PACKAGE, _approve_package, APPROVE_SCHEMA)
