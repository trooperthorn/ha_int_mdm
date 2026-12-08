"""Stored Wi-Fi networks: the password stays out of the recorder.

Home Assistant fires call_service with the caller's raw service data and the
recorder keeps every event it hears by default, so a password passed to the
configure_wifi action ends up in the database. Networks are therefore stored
as subentries of the tablet's config entry, and the action names one.
"""

from __future__ import annotations

from typing import Any

import probatio
import pytest
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.db_schema import Base
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    issue_registry as ir,
)
from homeassistant.helpers.recorder import session_scope
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.local_mdm.const import DOMAIN

from .conftest import DEVICE_ID, FakeClient

SSID = "IoT-Tablets"
# Synthetic, and distinctive enough that a substring match cannot be a fluke.
PASSWORD = "synthetic-wifi-passphrase-7Q2"
SUBENTRY_TYPE = "wifi_network"
DEPRECATION_ISSUE = "deprecated_configure_wifi_password"


def _device_id(hass, entry: MockConfigEntry) -> str:
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, DEVICE_ID), entry.entry_id)
    assert device is not None
    return device.id


async def _add_network(hass, entry: MockConfigEntry, user_input: dict[str, Any]) -> dict[str, Any]:
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE), context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    return await hass.config_entries.subentries.async_configure(result["flow_id"], user_input)


def _dump_database(hass) -> str:
    """Every row of every recorder table, as text."""
    rows: list[str] = []
    with session_scope(hass=hass, read_only=True) as session:
        for table in Base.metadata.sorted_tables:
            rows.extend(repr(tuple(row)) for row in session.execute(table.select()))
    return "\n".join(rows)


async def _recorded(hass) -> str:
    await async_wait_recording_done(hass)
    return await get_instance(hass).async_add_executor_job(_dump_database, hass)


async def test_stored_network_password_is_never_recorded(
    recorder_mock, hass, setup_entry: MockConfigEntry, fake_client: FakeClient
):
    result = await _add_network(
        hass, setup_entry, {"ssid": SSID, "password": PASSWORD, "hidden": False}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY

    await hass.services.async_call(
        DOMAIN,
        "configure_wifi",
        {"device_id": _device_id(hass, setup_entry), "network": SSID},
        blocking=True,
    )
    assert fake_client.wifi_calls == [(SSID, PASSWORD, False)]

    recorded = await _recorded(hass)
    # The service call itself was recorded, so the check below is not vacuous.
    assert '"configure_wifi"' in recorded
    assert PASSWORD not in recorded
    for state in hass.states.async_all():
        assert PASSWORD not in state.state
        assert PASSWORD not in str(state.attributes)


async def test_inline_password_still_works_and_raises_a_repair(
    recorder_mock,
    hass,
    setup_entry: MockConfigEntry,
    fake_client: FakeClient,
    issue_registry: ir.IssueRegistry,
):
    await hass.services.async_call(
        DOMAIN,
        "configure_wifi",
        {"device_id": _device_id(hass, setup_entry), "ssid": SSID, "password": PASSWORD},
        blocking=True,
    )
    assert fake_client.wifi_calls == [(SSID, PASSWORD, False)]
    # Core records the raw service data before any handler runs, which is why
    # the field is deprecated rather than redacted; docs/security.md says so.
    assert PASSWORD in await _recorded(hass)

    issue = issue_registry.async_get_issue(DOMAIN, DEPRECATION_ISSUE)
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.WARNING
    assert issue.breaks_in_ha_version == "2027.6.0"
    assert PASSWORD not in str(issue.translation_placeholders)


async def test_inline_open_network_raises_no_repair(
    hass, setup_entry: MockConfigEntry, fake_client: FakeClient, issue_registry: ir.IssueRegistry
):
    await hass.services.async_call(
        DOMAIN,
        "configure_wifi",
        {"device_id": _device_id(hass, setup_entry), "ssid": SSID, "hidden": True},
        blocking=True,
    )
    assert fake_client.wifi_calls == [(SSID, None, True)]
    assert issue_registry.async_get_issue(DOMAIN, DEPRECATION_ISSUE) is None


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"network": SSID, "ssid": SSID},
        {"network": SSID, "password": PASSWORD},
        {"network": SSID, "hidden": True},
        {"password": PASSWORD},
        {"ssid": "x", "password": "short"},
    ],
)
async def test_action_schema_rejects(hass, setup_entry: MockConfigEntry, data: dict[str, Any]):
    with pytest.raises(probatio.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "configure_wifi",
            {"device_id": _device_id(hass, setup_entry), **data},
            blocking=True,
        )


async def test_unknown_network_is_refused(
    hass, setup_entry: MockConfigEntry, fake_client: FakeClient
):
    with pytest.raises(ServiceValidationError, match="No Wi-Fi network named"):
        await hass.services.async_call(
            DOMAIN,
            "configure_wifi",
            {"device_id": _device_id(hass, setup_entry), "network": "Elsewhere"},
            blocking=True,
        )
    assert fake_client.wifi_calls == []


async def test_add_open_hidden_network(hass, setup_entry: MockConfigEntry):
    result = await _add_network(hass, setup_entry, {"ssid": SSID, "hidden": True})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    (subentry,) = setup_entry.get_subentries_of_type(SUBENTRY_TYPE)
    assert subentry.title == SSID
    assert subentry.unique_id == SSID
    assert dict(subentry.data) == {"ssid": SSID, "hidden": True}


async def test_add_network_twice_aborts(hass, setup_entry: MockConfigEntry):
    await _add_network(hass, setup_entry, {"ssid": SSID, "password": PASSWORD, "hidden": False})
    result = await _add_network(
        hass, setup_entry, {"ssid": SSID, "password": "another-passphrase", "hidden": False}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert len(setup_entry.get_subentries_of_type(SUBENTRY_TYPE)) == 1


@pytest.mark.parametrize(
    ("user_input", "errors"),
    [
        ({"ssid": "x" * 33, "hidden": False}, {"ssid": "invalid_ssid"}),
        ({"ssid": SSID, "password": "short", "hidden": False}, {"password": "invalid_password"}),
        ({"ssid": SSID, "password": "x" * 64, "hidden": False}, {"password": "invalid_password"}),
    ],
)
async def test_add_network_validates(
    hass, setup_entry: MockConfigEntry, user_input: dict[str, Any], errors: dict[str, str]
):
    result = await _add_network(hass, setup_entry, user_input)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == errors
    assert setup_entry.get_subentries_of_type(SUBENTRY_TYPE) == []


async def test_reconfigure_keeps_password_unless_replaced(hass, setup_entry: MockConfigEntry):
    await _add_network(hass, setup_entry, {"ssid": SSID, "password": PASSWORD, "hidden": False})
    (subentry,) = setup_entry.get_subentries_of_type(SUBENTRY_TYPE)

    result = await setup_entry.start_subentry_reconfigure_flow(hass, subentry.subentry_id)
    assert result["type"] is FlowResultType.FORM
    # The form, serialized the way the frontend receives it, never carries
    # the stored password back to the browser.
    fields = probatio.to_field_list(result["data_schema"], custom_serializer=cv.custom_serializer)
    assert PASSWORD not in str(fields)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"hidden": True}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert dict(setup_entry.subentries[subentry.subentry_id].data) == {
        "ssid": SSID,
        "password": PASSWORD,
        "hidden": True,
    }

    result = await setup_entry.start_subentry_reconfigure_flow(hass, subentry.subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"password": "short", "hidden": True}
    )
    assert result["errors"] == {"password": "invalid_password"}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"password": "rotated-passphrase-8", "hidden": False}
    )
    assert result["reason"] == "reconfigure_successful"
    assert setup_entry.subentries[subentry.subentry_id].data["password"] == "rotated-passphrase-8"
