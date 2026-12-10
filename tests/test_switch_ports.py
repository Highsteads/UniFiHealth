#! /usr/bin/env python3
# -*- coding: utf-8 -*-
# Filename:    test_switch_ports.py
# Description: v0.12.0. switch_ports.py: the states of a UniFi Switch and a
#              UniFi Port device, which ports a menu item makes, and when a
#              link change counts.
#              FIXTURE: fixtures/usw16_poe_aiounifi.json is one switch row
#              (a US-16-150W) trimmed from the aiounifi test fixtures
#              (MIT licence, Robert Svensson), so its field names are what a
#              controller really sends. It is NOT a recording from this house:
#              everything these tests prove is "built from recorded payloads,
#              not yet proven on this house's own switches".
# Author:      CliveS & Claude Sonnet 5.5
# Date:        10-12-2026
# Version:     1.0

import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "UniFiHealth.indigoPlugin", "Contents", "Server Plugin"))

import switch_ports as SP   # noqa: E402

with open(os.path.join(HERE, "fixtures", "usw16_poe_aiounifi.json"), encoding="utf-8") as _f:
    ROW = json.load(_f)["row"]


def row():
    return copy.deepcopy(ROW)


def values(states):
    return {s["key"]: s["value"] for s in states}


def test_a_switch_is_type_usw_and_has_ports():
    assert SP.is_switch(ROW) and SP.has_ports(ROW)
    assert not SP.is_switch({"type": "uap", "port_table": [{"port_idx": 1}]})
    assert SP.has_ports({"type": "uap", "port_table": [{"port_idx": 1}]})
    assert not SP.is_switch(None) and not SP.has_ports({})


def test_switch_states_cover_link_poe_and_uplink():
    v = values(SP.switch_states(ROW, {}))
    assert v["onOffState"] is True and v["swState"] == "Connected"
    assert v["numPorts"] == 18
    assert v["portsUp"] == sum(1 for p in ROW["port_table"] if p.get("up"))
    assert v["poePortsOn"] == sum(1 for p in ROW["port_table"] if p.get("poe_enable"))
    assert v["poeWatts"] == SP.poe_watts(ROW)
    assert v["poeBudgetWatts"] == int(float(ROW["total_max_power"]))
    assert isinstance(v["swSummary"], str) and v["swSummary"].endswith(".") is False


def test_every_switch_state_is_declared_in_devices_xml():
    declared = _declared("unifiSwitch")
    written = ({s["key"] for s in SP.switch_states(ROW, {})} | {"rebooted"}) - {"onOffState"}   # native
    assert written <= declared, written - declared


def test_every_port_state_is_declared_in_devices_xml():
    declared = _declared("unifiPort")
    written = {s["key"] for s in SP.port_states(ROW, 1, [])} - {"onOffState"}   # native
    assert written <= declared, written - declared


def _declared(type_id):
    import xml.etree.ElementTree as ET
    path = os.path.join(os.path.dirname(HERE), "UniFiHealth.indigoPlugin", "Contents",
                        "Server Plugin", "Devices.xml")
    for dev in ET.parse(path).getroot().iter("Device"):
        if dev.get("id") == type_id:
            return {s.get("id") for s in dev.iter("State")}
    raise AssertionError(type_id)


def test_a_linked_port_reads_up_with_its_speed():
    v = values(SP.port_states(ROW, 1, []))
    assert v["linkState"] == "up" and v["onOffState"] is True
    assert v["linkSpeedMbps"] == 1000 and v["portMaxMbps"] == 1000
    assert v["belowCapability"] is False


def test_a_gigabit_port_running_at_100_is_below_capability():
    v = values(SP.port_states(ROW, 4, []))          # fixture port 4: GE media, 100 Mb/s
    assert v["linkSpeedMbps"] == 100 and v["belowCapability"] is True


def test_a_down_port_has_no_speed_and_is_not_below_capability():
    v = values(SP.port_states(ROW, 2, []))
    assert v["linkState"] == "down" and v["onOffState"] is False
    assert v["linkSpeedMbps"] == 0 and v["belowCapability"] is False


def test_an_unknown_media_code_is_never_guessed():
    p = {"up": True, "speed": 100, "media": "XYZ"}
    assert SP.media_max_mbps(p) == 0 and SP.below_capability(p) is False


def test_a_port_the_row_does_not_list_gives_none():
    assert SP.port_states(ROW, 99, []) is None


def test_traffic_is_in_kilobytes_a_second():
    r = row()
    r["port_table"][0]["rx_bytes-r"] = 10240
    assert values(SP.port_states(r, 1, []))["rxKBs"] == 10


def test_errors_are_receive_plus_transmit():
    r = row()
    r["port_table"][0].update({"rx_errors": 3, "tx_errors": 4})
    assert values(SP.port_states(r, 1, []))["errorsTotal"] == 7


def test_a_junk_number_counts_as_zero_not_a_crash():
    r = row()
    r["port_table"][0].update({"speed": "fast", "rx_bytes-r": float("nan")})
    v = values(SP.port_states(r, 1, []))
    assert v["linkSpeedMbps"] == 0 and v["rxKBs"] == 0


def test_ports_to_make():
    poe = SP.ports_to_make(ROW, "poe")
    linked = SP.ports_to_make(ROW, "linked")
    every = SP.ports_to_make(ROW, "all")
    assert every == sorted(p["port_idx"] for p in ROW["port_table"])
    assert set(poe) <= set(every) and set(linked) <= set(every)
    assert linked == sorted(p["port_idx"] for p in ROW["port_table"] if p.get("up"))
    assert SP.ports_to_make(ROW, "nonsense") == []
    assert SP.ports_to_make({}, "all") == []


def test_only_a_change_between_up_and_down_counts():
    assert SP.link_change("up", "down") == "lost"
    assert SP.link_change("down", "up") == "restored"
    for before, now in (("", "up"), ("", "down"), ("up", "up"), ("down", "down"),
                        ("unknown", "up"), ("up", "unknown"), ("down", "unknown")):
        assert SP.link_change(before, now) == ""


def test_the_offline_and_missing_states_say_why():
    off = values(SP.switch_offline_states("Offline"))
    assert off["onOffState"] is False and off["swState"] == "Offline"
    miss = values(SP.port_missing_states("Port 9 not listed"))
    assert miss["linkState"] == "unknown" and miss["portSummary"] == "Port 9 not listed"
