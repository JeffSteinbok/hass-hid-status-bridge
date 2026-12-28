"""Exercise the real config flow, entity platforms and coordinator."""

import json
from copy import deepcopy
from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.hid_status_bridge.config_flow import normalize
from custom_components.hid_status_bridge.coordinator import DOMAIN, client_for
from custom_components.hid_status_bridge.snapshot import InvalidSnapshot, parse

URL = "http://bridge.example:8765"
OTHER = "https://alternate.example"
PREFIX = "custom_components.hid_status_bridge.coordinator."


@pytest.fixture
def server(snapshot):
    response = MagicMock(status=200, headers={})

    async def chunks(size):
        yield json.dumps(snapshot).encode()

    response.content.iter_chunked = chunks
    with patch(PREFIX + "async_get_clientsession") as session:
        response.get = session.return_value.get
        response.get.return_value.__aenter__.return_value = response
        yield response


async def connect(hass, url=URL):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"url": url}
    )
    await hass.async_block_till_done()
    return result


@pytest.fixture
async def entry(hass, server):
    result = await connect(hass)
    assert result["type"] == "create_entry", result
    entry = result["result"]
    assert entry.state == ConfigEntryState.LOADED
    return entry


def states(hass, entry):
    return {
        item.unique_id.split(":")[-1]: hass.states.get(item.entity_id)
        for item in er.async_entries_for_config_entry(
            er.async_get(hass), entry.entry_id
        )
    }


async def refresh(hass, entry):
    client_for(hass, entry.data["url"]).next_poll = 0
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def test_setup(hass, server, entry, snapshot):
    server.get.assert_called_once_with(
        URL + "/v1/snapshot",
        allow_redirects=False,
        auto_decompress=False,
        headers={"Accept-Encoding": "identity"},
    )
    assert entry.unique_id == snapshot["bridgeId"]
    assert (await connect(hass, OTHER))["reason"] == "already_configured"
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert {d.manufacturer for d in devices} == {"Elgato", "CyberPower"}
    readings = states(hass, entry)
    assert len(readings) == 18
    for device in snapshot["devices"]:
        for key, raw in device["fields"].items():
            state = readings[key]
            value = raw["value"]
            assert state.state == (
                ("on" if value else "off") if type(value) is bool else str(value)
            )
            assert state.attributes.get("device_class") == raw["entity"]["deviceClass"]
            assert state.attributes.get("state_class") == raw["entity"]["stateClass"]
            assert state.attributes.get("unit_of_measurement") == raw["entity"]["unit"]
            registered = er.async_get(hass).async_get(state.entity_id)
            assert registered.entity_category == raw["entity"]["category"]
            assert (
                registered.unique_id == f"{entry.unique_id}:{device['deviceId']}:{key}"
            )
    assert readings["batteryFull"].attributes["icon"] == "mdi:battery-outline"
    coordinator = entry.runtime_data
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not coordinator._listeners
    assert coordinator.cancel_expiry is None


async def test_native_icons(hass, server, snapshot):
    fields = snapshot["devices"][0]["fields"]
    for raw in fields.values():
        raw["entity"].update(icon="mdi:star", iconOn="mdi:star", iconOff="mdi:star")
    entry = (await connect(hass))["result"]
    for level, mains in ((90, True), (10, False)):
        fields["batteryPercent"]["value"] = level
        fields["acPowerConnected"]["value"] = mains
        await refresh(hass, entry)
        readings = states(hass, entry)
        assert readings["batteryPercent"].state == str(level)
        assert readings["acPowerConnected"].state == ("on" if mains else "off")
        for key, raw in fields.items():
            if cls := raw["entity"]["deviceClass"]:
                assert readings[key].attributes["device_class"] == cls
                assert "icon" not in readings[key].attributes


async def test_icon_fallbacks_and_overrides(hass, entry, snapshot):
    ups, deck = snapshot["devices"]
    load = ups["fields"]["loadPercent"]["entity"]
    load.pop("icon")
    deck["fields"]["keyRows"]["entity"]["icon"] = "other:grid"
    deck["fields"]["lcdWidthPixels"]["entity"]["icon"] = []
    await refresh(hass, entry)
    readings = states(hass, entry)
    assert readings["loadPercent"].attributes["icon"] == "mdi:gauge"
    assert readings["keyRows"].attributes["icon"] == "mdi:grid"
    assert readings["lcdWidthPixels"].attributes["icon"] == "mdi:monitor"
    load["icon"] = "mdi:speedometer"
    await refresh(hass, entry)
    assert states(hass, entry)["loadPercent"].attributes["icon"] == "mdi:speedometer"

    for key in ("loadPercent", "batteryPercent"):
        er.async_get(hass).async_update_entity(readings[key].entity_id, icon="mdi:star")
    await hass.async_block_till_done()
    load["icon"] = "mdi:gauge"
    await refresh(hass, entry)
    for key in ("loadPercent", "batteryPercent"):
        assert hass.states.get(readings[key].entity_id).attributes["icon"] == "mdi:star"


async def test_reconnect(hass, entry, snapshot):
    ups, deck = snapshot["devices"]
    ac = states(hass, entry)["acPowerConnected"].entity_id
    er.async_get(hass).async_update_entity(ac, name="My mains")
    fields = ups["fields"]
    flag = fields.pop("acPowerConnected")
    fields["batteryPercent"]["value"] = 0
    fields["batteryFull"]["value"] = True
    deck["fields"]["sleepTimeoutSeconds"]["value"] = 0
    await refresh(hass, entry)
    readings = states(hass, entry)
    assert readings["batteryPercent"].state == "0"
    assert readings["sleepTimeoutSeconds"].attributes["disabled"] is True
    assert readings["batteryFull"].attributes["icon"] == "mdi:battery-check"
    assert hass.states.get(ac).state == "unavailable"
    fields["acPowerConnected"] = flag
    for devices in (
        [],
        [ups, deepcopy(ups)],
        [dict(ups, ambiguous=True)],
        [dict(ups, available=False)],
    ):
        snapshot["devices"] = devices
        await refresh(hass, entry)
        assert hass.states.get(ac).state == "unavailable"
    snapshot["devices"] = [deck, ups]
    flag.update(available=False, value=None)
    await refresh(hass, entry)
    assert hass.states.get(ac).state == "unavailable"
    flag.update(available=True, value=False)
    await refresh(hass, entry)
    assert hass.states.get(ac).state == "off"
    assert er.async_get(hass).async_get(ac).name == "My mains"


async def test_discovery(hass, snapshot, server):
    devices = snapshot.pop("devices")
    snapshot["devices"] = []
    entry = (await connect(hass))["result"]
    assert not states(hass, entry)
    snapshot["devices"] = devices
    await refresh(hass, entry)
    fields = devices[0]["fields"]
    fields["pumpSpeed"] = dict(
        type="integer",
        available=True,
        value=21,
        entity=dict(
            platform="sensor", unit=[], deviceClass={}, icon="bad", category="unknown"
        ),
    )
    fields["futureFlag"] = dict(type="boolean", value=None, available=False)
    await refresh(hass, entry)
    readings = states(hass, entry)
    assert len(readings) == 20
    assert readings["pumpSpeed"].state == "21"
    assert "icon" not in readings["pumpSpeed"].attributes
    assert readings["futureFlag"].state == "unavailable"


async def test_limits_and_recovery(hass, entry, server, snapshot, caplog):
    coordinator = entry.runtime_data
    await coordinator.async_refresh()
    assert server.get.call_count == 1
    server.status = 429
    server.headers = {"Retry-After": "120"}
    await refresh(hass, entry)
    assert coordinator.last_exception.retry_after > 120
    assert states(hass, entry)["acPowerConnected"].state == "unavailable"
    await coordinator.async_refresh()
    assert server.get.call_count == 2
    server.status = 500
    await refresh(hass, entry)
    assert coordinator.last_exception.retry_after > 60
    server.status = 200
    snapshot["pollIntervalSeconds"] = 45
    await refresh(hass, entry)
    assert coordinator.update_interval.total_seconds() >= 45
    assert states(hass, entry)["acPowerConnected"].state == "on"
    snapshot["bridgeId"] = "d" * 32
    await refresh(hass, entry)
    assert not coordinator.last_update_success
    assert URL not in caplog.text and snapshot["bridgeId"] not in caplog.text


async def test_expiry(hass, entry):
    future = entry.runtime_data.data.expires + timedelta(seconds=1)
    with patch.object(dt_util, "utcnow", return_value=future):
        async_fire_time_changed(hass, future, fire_all=False)
        await hass.async_block_till_done()
        assert states(hass, entry)["acPowerConnected"].state == "unavailable"


async def test_reconfigure(hass, entry, snapshot):
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    snapshot["bridgeId"] = "d" * 32
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"url": OTHER}
    )
    assert result["errors"]["base"] == "wrong_bridge"
    snapshot["bridgeId"] = entry.unique_id
    client_for(hass, OTHER).next_poll = 0
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"url": OTHER}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data["url"] == OTHER
    assert len(states(hass, entry)) == 18


async def test_setup_retry(hass, server, snapshot):
    entry = MockConfigEntry(
        domain=DOMAIN, data={"url": URL}, unique_id=snapshot["bridgeId"]
    )
    entry.add_to_hass(hass)
    server.status = 500
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state == ConfigEntryState.SETUP_RETRY
    server.status = 200
    client_for(hass, URL).next_poll = 0
    await hass.config_entries.async_reload(entry.entry_id)
    assert entry.state == ConfigEntryState.LOADED


@pytest.mark.parametrize(
    "url",
    [
        "ftp://bridge.example",
        URL + "/status",
        URL + "?query",
        URL + "#fragment",
        "http://user@bridge.example",
        "http://:@bridge.example",
        "http://bridge.example:99999",
    ],
)
def test_url(url):
    with pytest.raises(InvalidSnapshot):
        normalize(url)


@pytest.mark.parametrize(
    "change",
    [
        dict(schemaVersion=True),
        dict(stale=True),
        dict(expiresAt="2000-01-01T00:00:00Z"),
        dict(bridgeId=None),
        dict(devices={}),
    ],
)
def test_invalid(snapshot, change):
    with pytest.raises(InvalidSnapshot):
        parse(snapshot | change)


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (404, "unsupported"),
        (429, "busy"),
        (302, "cannot_connect"),
        (500, "cannot_connect"),
    ],
)
async def test_connection_errors(hass, server, status, error):
    server.status = status
    result = await connect(hass)
    assert result["errors"] == {"base": error}
    assert not hass.config_entries.async_entries(DOMAIN)


@pytest.mark.parametrize(
    "body",
    [b"{", b'{"schemaVersion":1,"schemaVersion":2}', b" " * 1048577],
    ids=["incomplete", "duplicate", "oversize"],
)
async def test_invalid_body(hass, server, body):
    async def chunks(size):
        yield body

    server.content.iter_chunked = chunks
    assert (await connect(hass))["errors"] == {"base": "invalid_snapshot"}


async def test_timeout(hass, server, caplog):
    server.get.side_effect = TimeoutError("private response details")
    assert (await connect(hass))["errors"] == {"base": "cannot_connect"}
    assert "private response details" not in caplog.text


def test_limit_discovery(snapshot):
    snapshot["devices"] *= 65
    with pytest.raises(InvalidSnapshot):
        parse(snapshot)


def test_strict_boolean(snapshot):
    ups = snapshot["devices"][0]
    ups["fields"]["acPowerConnected"]["value"] = 0
    assert (
        parse(snapshot).devices[ups["deviceId"]].fields["acPowerConnected"].value
        is None
    )


# Freshness must not depend on the bridge clock agreeing with HA's.


def skewed(snapshot, offset, age=0):
    """Rewrite timestamps as a bridge whose clock is `offset` from HA's."""
    sampled = dt_util.utcnow() + offset - timedelta(seconds=age)
    return snapshot | dict(
        sampledAt=sampled.isoformat(),
        expiresAt=(sampled + timedelta(seconds=90)).isoformat(),
    )


@pytest.mark.parametrize("offset", [-125, -3600, 0, 30, 3600])
def test_any_skew_is_fresh(snapshot, offset):
    now = dt_util.utcnow()
    raw = skewed(snapshot, timedelta(seconds=offset))
    result = parse(raw, now)
    assert result.expires == now + timedelta(seconds=90)


def test_behind_bridge_clock_with_date_header(snapshot):
    now = dt_util.utcnow()
    raw = skewed(snapshot, timedelta(seconds=-125), age=10)
    served = dt_util.parse_datetime(raw["sampledAt"]) + timedelta(seconds=10)
    assert parse(raw, now, served).expires == now + timedelta(seconds=80)


def test_ahead_bridge_clock_with_date_header(snapshot):
    now = dt_util.utcnow()
    raw = skewed(snapshot, timedelta(seconds=300), age=5)
    served = dt_util.parse_datetime(raw["sampledAt"]) + timedelta(seconds=5)
    assert parse(raw, now, served).expires == now + timedelta(seconds=85)


def test_expired_on_bridge_side(snapshot):
    raw = skewed(snapshot, timedelta(seconds=-125))
    served = dt_util.parse_datetime(raw["expiresAt"]) + timedelta(seconds=1)
    with pytest.raises(InvalidSnapshot):
        parse(raw, dt_util.utcnow(), served)
    with pytest.raises(InvalidSnapshot):
        parse(raw | dict(stale=True))


def test_repeated_sample_is_not_extended(snapshot):
    now = dt_util.utcnow()
    first = parse(snapshot, now)
    again = parse(snapshot, now + timedelta(seconds=60), previous=first)
    assert again.expires == first.expires
    with pytest.raises(InvalidSnapshot):
        parse(snapshot, now + timedelta(seconds=91), previous=first)


def test_advancing_sample_is_extended(snapshot):
    now = dt_util.utcnow()
    first = parse(snapshot, now)
    later = snapshot | dict(
        sampledAt=(
            dt_util.parse_datetime(snapshot["sampledAt"]) + timedelta(seconds=30)
        ).isoformat(),
        expiresAt=(
            dt_util.parse_datetime(snapshot["expiresAt"]) + timedelta(seconds=30)
        ).isoformat(),
    )
    got = parse(later, now + timedelta(seconds=30), previous=first)
    assert got.expires == now + timedelta(seconds=120)


async def test_entities_available_with_clock_125s_behind(hass, server, snapshot):
    snapshot.update(skewed(snapshot, timedelta(seconds=-125)))
    result = await connect(hass)
    assert result["type"] == "create_entry"
    values = states(hass, result["result"])
    assert values["acPowerConnected"].state == "on"


async def test_entities_available_with_clock_ahead(hass, server, snapshot):
    snapshot.update(skewed(snapshot, timedelta(seconds=600)))
    result = await connect(hass)
    assert result["type"] == "create_entry"
    assert states(hass, result["result"])["acPowerConnected"].state == "on"


async def test_frozen_bridge_goes_unavailable(hass, entry, server, snapshot):
    """Same sampledAt on every poll: HA's own receive time expires it."""
    assert states(hass, entry)["acPowerConnected"].state == "on"
    future = entry.runtime_data.data.expires + timedelta(seconds=1)
    with patch.object(dt_util, "utcnow", return_value=future):
        async_fire_time_changed(hass, future, fire_all=False)
        await hass.async_block_till_done()
        assert states(hass, entry)["acPowerConnected"].state == "unavailable"


async def test_unchanged_sample_not_extended_by_polls(hass, entry, server):
    """A bridge replaying the same sampledAt is judged on HA's receive time."""
    future = entry.runtime_data.data.expires + timedelta(seconds=1)
    with patch.object(dt_util, "utcnow", return_value=future):
        await refresh(hass, entry)
        assert not entry.runtime_data.last_update_success
        assert states(hass, entry)["acPowerConnected"].state == "unavailable"
