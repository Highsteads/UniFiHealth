#! /usr/bin/env python3
# -*- coding: utf-8 -*-
# Filename:    test_v014_plugin.py
# Description: UniFi Health 0.14.0, the plugin side: triggers that pick their
#              device and the four new events, the UniFi Gateway device, the
#              switch and access point controls with their refusals, the fuller
#              client device and Create Devices for All Clients, the record
#              dump, the Site field and Never change the network. A stub indigo
#              and fake sessions; rows from tests/fixtures/aiounifi_v014.json
#              (aiounifi, MIT), never from this house.
# Author:      CliveS & Claude Opus 5.5
# Date:        16-12-2026
# Version:     1.0

import copy
import json
import os
import re
import types
import xml.etree.ElementTree as ET
from unittest.mock import MagicMock

import pytest

import test_guide_faults as base
from test_wave2_plugin import Devs, dev

MOD = base.MOD
API = __import__("unifi_api")
import gateway as GW   # noqa: E402
import network_events as NE   # noqa: E402
import record_dump as RD   # noqa: E402
import device_control as DC   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = base.SERVER
with open(os.path.join(HERE, "fixtures", "aiounifi_v014.json"), encoding="utf-8") as _f:
    FIX = json.load(_f)
GWROW = FIX["gateway"]
APROW = dict(FIX["access_point"], is_access_point=True)
SWROW = FIX["switch"]
WIRED = FIX["wired_client"]
WIFI = FIX["wireless_client"]
CTRL = 7


def rig(monkeypatch, *devs, rows=None, clients=None, prefs=None, host="192.168.1.1"):
    p = base.plugin()
    p.pluginPrefs = dict(prefs or {})
    ctrl = dev(CTRL, "unifiController", name="UniFi Controller")
    ctrl.pluginProps = {"address": host}
    monkeypatch.setattr(MOD.indigo, "devices", Devs(ctrl, *devs))
    clock = [10000.0]
    p._now = lambda: clock[0]
    p.clock = clock
    session = MagicMock()
    rows = rows if rows is not None else [GWROW, APROW, SWROW]
    p.controllers[CTRL] = {"session": session, "poll_ok": True,
                           "devices_by_mac": {r["mac"]: copy.deepcopy(r) for r in rows},
                           "clients_by_mac": {c["mac"]: copy.deepcopy(c) for c in (clients or [])}}
    p.session = session
    p.ctrl = ctrl
    p._my_macs = lambda: set()
    p._my_addresses = lambda c: set()
    p._controller_host = lambda c: host
    return p


# ===== A: triggers that pick their device, and the new events ===============

class Trig:
    def __init__(self, tid, type_id, **props):
        self.id = tid
        self.pluginTypeId = type_id
        self.pluginProps = props


def real_fire(p, monkeypatch, *triggers):
    ran = []
    monkeypatch.setattr(MOD.indigo, "trigger", types.SimpleNamespace(execute=lambda t: ran.append(t.id)),
                        raising=False)
    p.event_triggers = {t.id: t for t in triggers}
    p._fire_event = MOD.Plugin._fire_event.__get__(p)
    return ran


def test_a_trigger_set_to_one_device_runs_only_for_it(monkeypatch):
    p = rig(monkeypatch)
    ran = real_fire(p, monkeypatch,
                    Trig(1, "apRebooted", eventDevice="0"),
                    Trig(2, "apRebooted", eventDevice="41"),
                    Trig(3, "apRebooted", eventDevice="42"),
                    Trig(4, "apRebooted"),                           # made before 0.14.0
                    Trig(5, "clientLeft", eventDevice="41"))
    p._fire_event("apRebooted", source_id=41)
    assert sorted(ran) == [1, 2, 4]


def test_a_set_of_devices_matches_any_of_them_and_an_empty_set_only_any(monkeypatch):
    p = rig(monkeypatch)
    ran = real_fire(p, monkeypatch, Trig(1, "firmwareUpdateWaiting", eventDevice="0"),
                    Trig(2, "firmwareUpdateWaiting", eventDevice="60"),
                    Trig(3, "firmwareUpdateWaiting", eventDevice="61"))
    p._fire_event("firmwareUpdateWaiting", source_id={60, 62})
    assert sorted(ran) == [1, 2]
    ran.clear()
    p._fire_event("firmwareUpdateWaiting", source_id=set())
    assert ran == [1]


def test_port_triggers_keep_their_port_menu(monkeypatch):
    p = rig(monkeypatch)
    ran = real_fire(p, monkeypatch, Trig(1, "portLinkLost", portDevice="31"),
                    Trig(2, "portLinkLost", portDevice="32"))
    p._fire_event("portLinkLost", 31)
    assert ran == [1]


def test_every_device_event_fires_with_its_device(monkeypatch):
    """apRebooted, configIssueFound, apHighUtilisation, clientLowSatisfaction,
    clientArrived/Left, controllerUnreachable, wlanDegraded: each call passes
    the device, so a picked trigger can tell them apart."""
    src = open(os.path.join(SERVER, "plugin.py"), encoding="utf-8").read()
    calls = re.findall(r'self\._fire_event\(([^)]*)\)', src)
    for call in calls:
        if call.startswith("event_id") or "def " in call:
            continue
        assert "source_id" in call or re.search(r'"port', call), call


def test_the_events_xml_gives_every_device_event_a_device_menu():
    root = ET.parse(os.path.join(SERVER, "Events.xml")).getroot()
    ids = {e.get("id"): e for e in root.findall("Event")}
    for eid in MOD.Plugin.EVENT_DEVICE_TYPES:
        assert eid in ids, eid
        field = ids[eid].find("ConfigUI/Field[@id='eventDevice']")
        assert field is not None, eid
        assert field.find("List").get("method") == "get_event_device_choices"
    extra = set(ids) - set(MOD.Plugin.EVENT_DEVICE_TYPES) - {"portLinkLost", "portLinkRestored"}
    assert extra == set()


def test_the_event_device_menu_lists_only_its_kind(monkeypatch):
    ap = dev(41, "unifiAP", name="Hall AP")
    sw = dev(50, "unifiSwitch", name="Garage Switch")
    cl = dev(70, "unifiClient", name="Phone")
    p = rig(monkeypatch, ap, sw, cl)
    assert p.get_event_device_choices(typeId="apRebooted") == [("0", "- any access point -"), ("41", "Hall AP")]
    fw = p.get_event_device_choices(typeId="firmwareUpdateWaiting")
    assert fw == [("0", "- any device -"), ("50", "Garage Switch"), ("41", "Hall AP")]


# -- internet line ------------------------------------------------------------

def health(word):
    return [{"subsystem": "www", "status": word}, {"subsystem": "wan", "status": word}]


def extras(p, word):
    batch = []
    p._update_controller_extras(p.ctrl, p.controllers[CTRL], health(word), [], [], batch)
    return batch


def fired(p, event_id):
    return sum(1 for c in p._fire_event.call_args_list if c.args == (event_id,))


def test_the_internet_line_fires_once_per_change_never_at_start(monkeypatch):
    p = rig(monkeypatch)
    p.controllers[CTRL]["session"].get_rogue_aps.return_value = []
    extras(p, "error")                       # first reading after a start: down
    assert fired(p, "wanLost") == 0
    extras(p, "ok")
    assert fired(p, "wanRestored") == 0      # one check is not enough
    extras(p, "ok")
    assert fired(p, "wanRestored") == 1
    extras(p, "ok")
    extras(p, "warning")                     # says nothing either way
    extras(p, "unknown")
    extras(p, "ok")
    assert fired(p, "wanLost") == 0 and fired(p, "wanRestored") == 1
    extras(p, "error")
    extras(p, "error")
    extras(p, "error")
    assert fired(p, "wanLost") == 1
    call = [c for c in p._fire_event.call_args_list if c.args == ("wanLost",)][0]
    assert call.kwargs["source_id"] == CTRL


def test_one_bad_check_gives_no_lost_and_back_pair(monkeypatch):
    """Audit 16-12-2026 (F8): a change counts only once it has held for two
    checks in a row, so a single flap, or one bad poll, fires nothing.
    0.15.0 (audit of 0.14.0): a check with no information in between does not
    break the run, so error, unknown, error is the line lost (this test pinned
    the opposite until then)."""
    p = rig(monkeypatch)
    p.controllers[CTRL]["session"].get_rogue_aps.return_value = []
    for word in ("ok", "ok", "error", "ok", "ok", "error", "ok"):
        extras(p, word)
    assert fired(p, "wanLost") == 0 and fired(p, "wanRestored") == 0
    for word in ("error", "unknown", "error"):
        extras(p, word)
    assert fired(p, "wanLost") == 1 and fired(p, "wanRestored") == 0
    extras(p, "ok")
    extras(p, "error")
    extras(p, "error")
    assert fired(p, "wanLost") == 1 and fired(p, "wanRestored") == 0


def test_a_check_with_no_information_keeps_the_pending_count():
    """0.15.0: error, unknown, error fires Internet Line Lost on the second
    error, and the same for warning and a blank word; ok, unknown, ok after a
    loss is the line back."""
    for gap in ("unknown", "warning", ""):
        memory = {}
        assert NE.wan_change(memory, "wan", "ok") is None
        assert NE.wan_change(memory, "wan", "error") is None
        assert NE.wan_change(memory, "wan", gap) is None
        assert memory["wan:pending"] == ("down", 1)
        assert NE.wan_change(memory, "wan", "error") == "lost"
        assert NE.wan_change(memory, "wan", "ok") is None
        assert NE.wan_change(memory, "wan", gap) is None
        assert NE.wan_change(memory, "wan", "ok") == "restored"


def test_the_line_memory_holds_a_pending_change_between_checks():
    memory = {}
    assert NE.wan_change(memory, "wan", "ok") is None
    assert NE.wan_change(memory, "wan", "error") is None
    assert memory["wan"] == "up" and memory["wan:pending"] == ("down", 1)
    assert NE.wan_change(memory, "wan", "error") == "lost"
    assert memory["wan"] == "down" and "wan:pending" not in memory


def test_a_restarted_controller_device_starts_its_line_watch_again(monkeypatch):
    p = rig(monkeypatch)
    p.controllers[CTRL]["session"].get_rogue_aps.return_value = []
    extras(p, "ok")
    p.controllers[CTRL] = {"session": p.session, "poll_ok": True, "devices_by_mac": {},
                           "clients_by_mac": {}}                     # deviceStartComm again
    p.controllers[CTRL]["session"].get_rogue_aps.return_value = []
    extras(p, "error")
    assert fired(p, "wanLost") == 0


# -- firmware waiting ---------------------------------------------------------

def test_a_firmware_trigger_naming_either_udr7_device_runs(monkeypatch):
    """Audit 16-12-2026 (F9): a console that is the router has an access point
    device and a gateway device; a trigger naming either must run."""
    udr = dict(APROW, type="udm", upgradable=False)
    apd = dev(41, "unifiAP", address=udr["mac"])
    gwd = dev(60, "unifiGateway", address=udr["mac"])
    p = rig(monkeypatch, apd, gwd, rows=[udr])
    p.ap_devices = {41: CTRL}
    p._reg("gateway_devices")[60] = CTRL
    ran = real_fire(p, monkeypatch, Trig(1, "firmwareUpdateWaiting", eventDevice="41"),
                    Trig(2, "firmwareUpdateWaiting", eventDevice="60"),
                    Trig(3, "firmwareUpdateWaiting", eventDevice="99"),
                    Trig(4, "firmwareUpdateWaiting", eventDevice="0"))
    cache = p.controllers[CTRL]
    p._watch_network_changes(p.ctrl, cache, [])
    cache["devices_by_mac"][udr["mac"]]["upgradable"] = True
    p._watch_network_changes(p.ctrl, cache, [])
    assert sorted(ran) == [1, 2, 4]


def test_firmware_waiting_fires_once_when_it_starts_never_on_the_first_answer(monkeypatch):
    ap = dev(41, "unifiAP", address=APROW["mac"])
    p = rig(monkeypatch, ap)
    p.ap_devices = {41: CTRL}
    cache = p.controllers[CTRL]
    cache["devices_by_mac"][APROW["mac"]]["upgradable"] = True
    p._watch_network_changes(p.ctrl, cache, [])                  # first answer: already waiting
    assert fired(p, "firmwareUpdateWaiting") == 0
    cache["devices_by_mac"][APROW["mac"]]["upgradable"] = False
    p._watch_network_changes(p.ctrl, cache, [])
    cache["devices_by_mac"][APROW["mac"]]["upgradable"] = True
    p._watch_network_changes(p.ctrl, cache, [])
    p._watch_network_changes(p.ctrl, cache, [])
    assert fired(p, "firmwareUpdateWaiting") == 1
    call = [c for c in p._fire_event.call_args_list if c.args == ("firmwareUpdateWaiting",)][0]
    assert call.kwargs["source_id"] == {41}


def test_a_missing_upgradable_flag_is_no_information():
    memory = {}
    assert NE.flag_rose(memory, "m", False) is False
    assert NE.flag_rose(memory, "m", None) is False
    assert NE.flag_rose(memory, "m", True) is True


# -- client joined ------------------------------------------------------------

def test_a_client_joining_fires_once_and_not_on_the_first_answer(monkeypatch):
    p = rig(monkeypatch)
    cache = p.controllers[CTRL]
    p._watch_network_changes(p.ctrl, cache, [WIRED])
    assert fired(p, "clientJoined") == 0
    p._watch_network_changes(p.ctrl, cache, [WIRED, WIFI])
    p._watch_network_changes(p.ctrl, cache, [WIRED, WIFI])
    assert fired(p, "clientJoined") == 1
    assert p.ctrl.states["lastJoinedName"] == "Client 1"
    assert p.ctrl.states["lastJoinedEssid"] == "SSID"


def test_a_known_client_returning_is_quiet(monkeypatch):
    """Audit 16-12-2026 (F2): a known device coming back is a debug line, and
    leaves the Last Client to Join states alone unless a trigger wants it."""
    p = rig(monkeypatch)
    p.event_triggers = {}
    p.clock[0] = 1700000000.0            # the fixture's client is years old
    cache = p.controllers[CTRL]
    p._watch_network_changes(p.ctrl, cache, [])
    p._watch_network_changes(p.ctrl, cache, [WIFI])
    assert not any("joined" in c.args[0] for c in p.logger.info.call_args_list)
    assert any("joined" in c.args[0] for c in p.logger.debug.call_args_list)
    assert "lastJoinedName" not in p.ctrl.states
    p.event_triggers = {1: Trig(1, "clientJoined", ssid="SSID", onlyNew=False)}
    p._watch_network_changes(p.ctrl, cache, [])
    p._watch_network_changes(p.ctrl, cache, [WIFI])
    assert p.ctrl.states["lastJoinedName"] == "Client 1"


def test_a_new_client_is_an_info_line(monkeypatch):
    p = rig(monkeypatch)
    p.event_triggers = {}
    cache = p.controllers[CTRL]
    p._watch_network_changes(p.ctrl, cache, [])
    p._watch_network_changes(p.ctrl, cache, [dict(WIFI, first_seen=p.clock[0] - 5)])
    assert any("for the first time" in c.args[0] for c in p.logger.info.call_args_list)
    assert p.ctrl.states["lastJoinedNew"] is True


def test_the_join_filter_minds_the_network_and_new_ones():
    item = {"mac": "m", "name": "n", "essid": "Home", "wired": False, "new": False}
    assert NE.join_wanted({"ssid": "", "onlyNew": False}, item)
    assert NE.join_wanted({"ssid": "home", "onlyNew": False}, item)
    assert not NE.join_wanted({"ssid": "Guest", "onlyNew": False}, item)
    assert not NE.join_wanted({"ssid": "", "onlyNew": True}, item)
    assert not NE.join_wanted({}, item)                       # new only, by default
    assert NE.join_wanted({"onlyNew": "false"}, item)
    assert NE.join_wanted({"onlyNew": True}, dict(item, new=True))


def test_first_seen_marks_a_client_never_seen_before():
    rows = [dict(WIFI, first_seen=9990), dict(WIRED, first_seen=100)]
    out = NE.joined_clients(set(), rows, previous_check_at=9950)
    assert [j["new"] for j in out] == [True, False]
    assert NE.joined_clients(None, rows, 9950) == []


def test_a_reconnection_wave_keeps_only_new_clients():
    rows = [{"mac": f"02:00:00:00:01:{i:02x}", "first_seen": 100} for i in range(12)]
    rows.append({"mac": "02:00:00:00:02:01", "first_seen": 9999})
    out = NE.joined_clients(set(), rows, previous_check_at=9990)
    assert [j["mac"] for j in out] == ["02:00:00:00:02:01"]


def test_the_ssid_filter_reaches_the_trigger(monkeypatch):
    p = rig(monkeypatch)
    ran = real_fire(p, monkeypatch, Trig(1, "clientJoined", ssid="SSID", onlyNew=False),
                    Trig(2, "clientJoined", ssid="Guest", onlyNew=False),
                    Trig(3, "clientJoined", ssid="", onlyNew=True))
    p.clock[0] = 1700000000.0                 # the fixture's client was first seen in 2017
    cache = p.controllers[CTRL]
    p._watch_network_changes(p.ctrl, cache, [])
    p._watch_network_changes(p.ctrl, cache, [WIFI])
    assert ran == [1]


# ===== B: the gateway device ================================================

def by_key(states):
    return {st["key"]: st["value"] for st in states}


def test_gateway_states_from_the_recorded_row():
    s = by_key(GW.gateway_states(GWROW))
    assert s["onOffState"] is True and s["gwState"] == "Connected"
    assert s["activeWan"] == "WAN 1"                    # uplink eth0 is wan1's ifname
    assert s["wanPortCount"] == 2
    assert s["wan1Up"] is True and s["wan2Up"] is True
    assert s["wan1Ip"] == "203.0.113.4" and s["wan2Ip"] == "198.51.100.2"
    assert s["wan1SpeedMbps"] == 1000 and s["linkSpeedMbps"] == 1000
    assert s["wan1Summary"] == "WAN 1 is up at 1 Gb/s"
    assert s["cpuPct"] == 0 and s["memPct"] == 25
    assert s["cpuTempC"] == 66.0 and s["boardTempC"] == 48.8 and s["hottestTempC"] == 66.0
    assert s["temperatureSummary"] == "CPU 66 degrees, Local 49 degrees, PHY 50 degrees"
    assert s["firmwareVersion"] == GWROW["version"] and s["firmwareUpgradable"] is True
    assert s["upgradeToFirmware"] == GWROW["upgrade_to_firmware"]
    assert s["uptimeSeconds"] == GWROW["uptime"]
    assert s["cellularPresent"] is False and "cellularState" not in s
    assert s["gwSummary"] == "Internet on WAN 1, hottest 66 degrees"


def test_the_port_in_use_follows_the_uplink():
    row = copy.deepcopy(GWROW)
    row["uplink"]["name"] = "eth1"
    assert GW.active_wan(row) == "WAN 2"
    row["uplink"] = {"ip": "198.51.100.2"}
    assert GW.active_wan(row) == "WAN 2"
    row["uplink"] = {}
    row["last_wan_ip"] = ""
    row["wan2"]["up"] = False
    assert GW.active_wan(row) == "WAN 1"            # the only one up
    row["wan2"]["up"] = True
    assert GW.active_wan(row) == ""                 # cannot say


def test_figures_the_row_lacks_are_left_out_not_zero():
    row = {"type": "udm", "state": 1, "mac": "02:00:00:00:0a:09"}
    s = by_key(GW.gateway_states(row))
    for key in ("cpuPct", "memPct", "uptimeSeconds", "cpuTempC", "linkSpeedMbps"):
        assert key not in s, key
    assert s["wan1Present"] is False and s["activeWan"] == "unknown"


def test_older_system_stats_temperatures_are_read():
    row = {"type": "ugw", "system-stats": {"temps": {"Board (CPU)": "51 C", "PHY": "x"}}}
    assert GW.temperatures(row) == [("Board (CPU)", 51.0)]


def test_cellular_backup_fields_when_present():
    """Field names from durosity's UniFi plugin (MIT), _apply_netdev_state;
    the values are made up to fit them."""
    umbb = {"type": "umbb", "mac": "02:00:00:00:0f:01",
            "mbb": {"state": "connected", "mode": "failover",
                    "sim": [{"spn": "Example Mobile", "has_carrier": True}],
                    "radio": {"rat_mode_active": "5G NSA", "signal_percent": "72"}}}
    s = by_key(GW.gateway_states(GWROW, {"x": umbb}))
    assert s["cellularPresent"] is True and s["cellularCarrier"] == "Example Mobile"
    assert s["cellularTech"] == "5G NSA" and s["cellularSignalPct"] == 72
    assert s["cellularState"] == "connected"


def test_every_gateway_state_is_declared_in_devices_xml():
    root = ET.parse(os.path.join(SERVER, "Devices.xml")).getroot()
    gw = root.find("Device[@id='unifiGateway']")
    declared = {s.get("id") for s in gw.findall("States/State")} | {"onOffState"}
    umbb = {"type": "umbb", "mbb": {"state": "x", "sim": [{}], "radio": {"signal_percent": 1}}}
    keys = set(by_key(GW.gateway_states(GWROW, {"x": umbb}))) | set(by_key(GW.gateway_offline_states()))
    assert keys <= declared, keys - declared


def test_the_gateway_device_is_updated_and_held_through_a_blip(monkeypatch):
    gwd = dev(60, "unifiGateway", address=GWROW["mac"])
    p = rig(monkeypatch, gwd)
    p._reg("gateway_devices")[60] = CTRL
    p._update_gateway(gwd)
    assert gwd.states["activeWan"] == "WAN 1" and gwd.states["onOffState"] is True
    p.controllers[CTRL]["devices_by_mac"][GWROW["mac"]]["state"] = 4      # upgrading
    p._update_gateway(gwd)
    assert gwd.states["gwState"] == "Upgrading" and gwd.states["onOffState"] is True
    p.clock[0] += 600
    p._update_gateway(gwd)
    assert gwd.states["onOffState"] is False and gwd.states["gwState"] == "Upgrading"


def test_gateways_are_made_like_switches_and_follow_their_setting(monkeypatch):
    p = rig(monkeypatch, prefs={"autoCreateGateways": True})
    made = []
    monkeypatch.setattr(MOD.indigo, "device",
                        types.SimpleNamespace(create=lambda **k: made.append(k)), raising=False)
    p._ensure_folder = lambda: 0
    assert p._auto_create_gateways(p.ctrl, p.controllers[CTRL]) == 1
    assert made[0]["deviceTypeId"] == "unifiGateway"
    assert made[0]["props"]["address"] == GWROW["mac"]
    made.clear()
    p.pluginPrefs["autoCreateGateways"] = False
    assert p._auto_create_gateways(p.ctrl, p.controllers[CTRL]) == 0 and made == []
    assert p._auto_create_gateways(p.ctrl, p.controllers[CTRL], force=True) == 1


def test_a_console_that_is_the_router_counts_as_a_gateway():
    assert GW.is_gateway({"type": "udm"}) and GW.is_gateway({"type": "uxg"})
    assert not GW.is_gateway({"type": "uap"}) and not GW.is_gateway(None)


# ===== C: switch and access point controls ==================================

def ok():
    return API.WriteResult("done", "ok")


def control_rig(monkeypatch, rows=None, clients=None, **kw):
    sw = dev(50, "unifiSwitch", address=SWROW["mac"], name="Office Switch")
    ap = dev(41, "unifiAP", address=APROW["mac"], name="Hall AP")
    p = rig(monkeypatch, sw, ap, rows=rows, clients=clients, **kw)
    p._reg("switch_devices")[50] = CTRL
    p.ap_devices = {41: CTRL}
    p._refused_words = lambda c, cache: ""
    me = {"mac": "02:00:00:00:99:02", "ip": "192.168.1.161", "is_wired": True,
          "sw_mac": "02:00:00:00:0c:77", "sw_port": 1}
    p.controllers[CTRL]["clients_by_mac"].setdefault(me["mac"], me)
    p._my_macs = lambda: {me["mac"]}
    p.session.command.return_value = ok()
    p.session.set_device_led.return_value = ok()
    p.session.set_device_disabled.return_value = ok()
    return p, sw, ap


def errors(p):
    return [c.args[0] for c in p.logger.error.call_args_list]


def test_locate_a_switch_goes_through_devmgr(monkeypatch):
    p, sw, ap = control_rig(monkeypatch)
    assert p._device_command(sw, "locate") == "done"
    p.session.command.assert_called_once_with(SWROW["mac"], "set-locate")
    assert p._device_command(sw, "unlocate") == "done"
    assert p.session.command.call_args.args == (SWROW["mac"], "unset-locate")


def test_the_light_is_sent_with_the_devices_id_and_waits_a_minute(monkeypatch):
    p, sw, ap = control_rig(monkeypatch)
    assert p._device_command(ap, "led_off") == "done"
    p.session.set_device_led.assert_called_once_with(APROW["_id"], APROW["mac"], "off")
    assert p._device_command(ap, "led_on") == "waiting"
    p.clock[0] += 61
    assert p._device_command(ap, "led_on") == "done"


def test_restart_switch_is_refused_for_the_router_and_the_controller(monkeypatch):
    row = dict(SWROW, type="udm")
    p, sw, ap = control_rig(monkeypatch, rows=[row, APROW])
    assert p._device_command(sw, "restart") == "refused here"
    assert "router" in errors(p)[-1]
    row = dict(SWROW, ip="192.168.1.1")
    p, sw, ap = control_rig(monkeypatch, rows=[row, APROW])
    assert p._device_command(sw, "restart") == "refused here"
    p.session.command.assert_not_called()


def test_restart_switch_is_refused_when_not_connected(monkeypatch):
    p, sw, ap = control_rig(monkeypatch, rows=[dict(SWROW, state=0), APROW])
    assert p._device_command(sw, "restart") == "refused here"
    assert "connected" in errors(p)[-1]


def test_restart_switch_is_refused_on_this_macs_path(monkeypatch):
    me = {"mac": "02:00:00:00:99:01", "ip": "192.168.1.160", "is_wired": True,
          "sw_mac": SWROW["mac"], "sw_port": 4}
    p, sw, ap = control_rig(monkeypatch, clients=[me])
    p._my_macs = lambda: {"02:00:00:00:99:01"}
    assert p._device_command(sw, "restart") == "refused here"
    assert "computer running Indigo" in errors(p)[-1]
    p.session.command.assert_not_called()


def test_restart_switch_is_refused_when_this_macs_path_is_unknown(monkeypatch):
    """Audit 16-12-2026 (F3): as Block Client does, an unknown path is a refusal."""
    p, sw, ap = control_rig(monkeypatch)
    p._my_macs = lambda: set()
    assert p._device_command(sw, "restart") == "refused here"
    assert "cannot rule out" in errors(p)[-1]
    p.session.command.assert_not_called()


def test_a_control_for_the_wrong_kind_of_device_is_refused_in_words(monkeypatch):
    """Audit 16-12-2026 (F4): the light and record actions list every device of
    this plugin, because Indigo ANDs filter parts, so the type is checked."""
    p, sw, ap = control_rig(monkeypatch)
    gwd = dev(60, "unifiGateway", address=GWROW["mac"], name="Router")
    p._reg("gateway_devices")[60] = CTRL
    assert p._device_command(gwd, "led_off") == "not sent"
    assert "not a UniFi Access Point device or a UniFi Switch device" in errors(p)[-1]
    assert p._device_command(ap, "restart") == "not sent"
    assert p._device_command(sw, "disable") == "not sent"
    p.session.set_device_led.assert_not_called()
    p.session.command.assert_not_called()
    ctrl_record = p.show_record(p.ctrl)
    assert ctrl_record is False and "no controller record" in errors(p)[-1]


def test_multi_type_actions_use_a_filter_indigo_can_list():
    root = ET.parse(os.path.join(SERVER, "Actions.xml")).getroot()
    for act in root.findall("Action"):
        value = act.get("deviceFilter") or ""
        assert "," not in value, act.get("id")
    for aid in ("ledOn", "ledOff", "ledDefault", "showRecord"):
        assert root.find(f"Action[@id='{aid}']").get("deviceFilter") == "self"


def test_restart_switch_is_refused_when_other_switches_hang_from_it(monkeypatch):
    child = {"_id": "c1", "mac": "02:00:00:00:0c:09", "type": "usw", "name": "Loft Switch",
             "state": 1, "uplink": {"uplink_mac": SWROW["mac"]}}
    p, sw, ap = control_rig(monkeypatch, rows=[SWROW, APROW, child])
    assert p._device_command(sw, "restart") == "refused here"
    assert "Loft Switch" in errors(p)[-1]


def test_restart_switch_waits_ten_minutes_and_a_lost_reply_is_not_resent(monkeypatch):
    p, sw, ap = control_rig(monkeypatch)
    p.session.command.return_value = API.WriteResult("unknown", "the controller did not answer")
    assert p._device_command(sw, "restart") == "unknown"
    assert p.session.command.call_count == 1
    warn = p.logger.warning.call_args_list[-1].args[0]
    assert "was not sent again" in warn
    assert p._device_command(sw, "restart") == "waiting"
    p.clock[0] += 601
    p.session.command.return_value = ok()
    assert p._device_command(sw, "restart") == "done"
    assert p.session.command.call_count == 2


def test_a_write_that_was_not_sent_does_not_start_the_wait(monkeypatch):
    p, sw, ap = control_rig(monkeypatch)
    p.session.command.return_value = API.WriteResult("not sent", "nothing was sent")
    p._device_command(sw, "restart")
    p.session.command.return_value = ok()
    assert p._device_command(sw, "restart") == "done"


def test_an_unconfirmed_change_says_why_in_the_controllers_words(monkeypatch):
    """Audit 16-12-2026 (F6): 'unconfirmed' covers a failed read-back too."""
    p, sw, ap = control_rig(monkeypatch)
    p.session.set_device_led.return_value = API.WriteResult(
        "unconfirmed", "the controller took the change, but it could not be read back to "
                       "check (timed out)")
    assert p._device_command(ap, "led_off") == "unconfirmed"
    line = p.logger.info.call_args_list[-1].args[0]
    assert "could not be read back to check (timed out)" in line
    assert "no longer lists" not in line


def test_disabling_the_last_connected_access_point_is_refused(monkeypatch):
    p, sw, ap = control_rig(monkeypatch)
    assert p._device_command(ap, "disable") == "refused here"
    assert "only access point" in errors(p)[-1]
    p.session.set_device_disabled.assert_not_called()


def test_disabling_one_of_two_access_points_says_what_it_cuts_off(monkeypatch):
    other = {"_id": "a2", "mac": "02:00:00:00:0b:09", "type": "uap", "is_access_point": True,
             "state": 1, "name": "Loft AP"}
    p, sw, ap = control_rig(monkeypatch, rows=[SWROW, APROW, other], clients=[WIFI])
    assert p._device_command(ap, "disable") == "done"
    p.session.set_device_disabled.assert_called_once_with(APROW["_id"], APROW["mac"], True)
    line = p.logger.info.call_args_list[-1].args[0]
    assert "cuts off 1 client" in line
    assert p._device_command(ap, "disable") == "waiting"
    assert p._device_command(ap, "enable") == "done"            # enable is never held


def test_disabling_the_access_point_this_mac_hangs_from_is_refused(monkeypatch):
    other = {"_id": "a2", "mac": "02:00:00:00:0b:09", "type": "uap", "is_access_point": True,
             "state": 1, "name": "Loft AP"}
    me = dict(WIFI, ip="192.168.1.160")
    p, sw, ap = control_rig(monkeypatch, rows=[SWROW, APROW, other], clients=[me])
    p._my_addresses = lambda c: {"192.168.1.160"}
    assert p._device_command(ap, "disable") == "refused here"
    assert "computer running Indigo" in errors(p)[-1]


def test_disabling_a_console_that_is_the_router_is_refused(monkeypatch):
    other = {"_id": "a2", "mac": "02:00:00:00:0b:09", "type": "uap", "state": 1}
    p, sw, ap = control_rig(monkeypatch, rows=[SWROW, dict(APROW, type="udm"), other])
    assert p._device_command(ap, "disable") == "refused here"
    assert "router" in errors(p)[-1]


def test_nothing_is_sent_when_the_controller_is_not_answering(monkeypatch):
    p, sw, ap = control_rig(monkeypatch)
    p.controllers[CTRL]["poll_ok"] = False
    assert p._device_command(sw, "locate") == "not sent"
    p.session.command.assert_not_called()


def test_the_new_actions_are_wired_to_their_callbacks():
    root = ET.parse(os.path.join(SERVER, "Actions.xml")).getroot()
    for aid, cb in (("locateSwitch", "action_locate_switch"), ("unlocateSwitch", "action_unlocate_switch"),
                    ("restartSwitch", "action_restart_switch"), ("ledOn", "action_led_on"),
                    ("ledOff", "action_led_off"), ("ledDefault", "action_led_default"),
                    ("disableAP", "action_disable_ap"), ("enableAP", "action_enable_ap"),
                    ("showRecord", "action_show_record")):
        act = root.find(f"Action[@id='{aid}']")
        assert act is not None and act.findtext("CallbackMethod") == cb, aid
        assert hasattr(MOD.Plugin, cb), cb
        assert aid in MOD.Plugin.DEVICE_ACTION_TYPES, aid


def test_the_device_check_refuses_the_wrong_kind(monkeypatch):
    sw = dev(50, "unifiSwitch", address=SWROW["mac"])
    cl = dev(70, "unifiClient", address="02:00:00:00:0d:02")
    p = rig(monkeypatch, sw, cl)
    assert p._device_action_refusal("restartSwitch", 50) == ""
    assert "Switch" in p._device_action_refusal("restartSwitch", 70)
    assert p._device_action_refusal("ledOn", 50) == ""
    assert p._device_action_refusal("ledOn", 70)
    assert p._device_action_refusal("showRecord", 70) == ""


def test_switch_and_ap_show_their_light_and_disabled_settings():
    assert by_key(MOD.control_states({"led_override": "off", "disabled": True})) == \
        {"ledOverride": "off", "deviceDisabled": True}
    assert by_key(MOD.control_states({"led_override": "weird"})) == {"ledOverride": "default"}
    assert MOD.control_states({}) == []


def test_path_to_the_gateway_walks_uplinks():
    devices = {"a": {"mac": "a", "uplink": {"uplink_mac": "b"}},
               "b": {"mac": "b", "uplink": {"uplink_mac": "g"}}, "g": {"mac": "g"}}
    assert DC.path_up(devices, "a") == ["a", "b", "g"]
    loop = {"a": {"uplink": {"uplink_mac": "b"}}, "b": {"uplink": {"uplink_mac": "a"}}}
    assert DC.path_up(loop, "a") == ["a", "b"]
    path, known = DC.my_path(devices, {"x": {"mac": "x", "is_wired": True, "sw_mac": "a"}}, {"x"})
    assert known and path == ["a", "b", "g"]
    assert DC.my_path(devices, {}, {"x"}) == ([], False)


# ===== D: the fuller client device ==========================================

def test_wireless_client_details():
    s = by_key(MOD.client_detail_states(WIFI, {}))
    assert s["ipAddress"] == WIFI["ip"] and s["hostname"] == "client"
    assert s["connectedSinceEpoch"] == WIFI["latest_assoc_time"]
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", s["connectedSince"])
    assert s["connectedSeconds"] == WIFI["uptime"]
    assert s["rxRateKbps"] == 400000 and s["txRateKbps"] == 216000
    assert s["switchName"] == "" and s["switchPort"] == 0
    assert "linkRateMbps" not in s


def test_wired_client_details_name_its_switch_and_port():
    s = by_key(MOD.client_detail_states(WIRED, {SWROW["mac"]: SWROW}))
    assert s["switchName"] == SWROW["name"] and s["switchPort"] == 3
    assert s["linkRateMbps"] == 1000
    assert "rxRateKbps" not in s


def test_every_client_detail_state_is_declared():
    root = ET.parse(os.path.join(SERVER, "Devices.xml")).getroot()
    declared = {s.get("id") for s in root.find("Device[@id='unifiClient']").findall("States/State")}
    keys = set(by_key(MOD.client_detail_states(WIFI))) | set(by_key(MOD.client_detail_states(WIRED)))
    keys |= {"linkRateMbps"}
    assert keys <= declared, keys - declared


def test_the_client_update_writes_the_details(monkeypatch):
    phone = dev(70, "unifiClient", address=WIFI["mac"], states={"presence": "home"})
    p = rig(monkeypatch, phone, clients=[WIFI])
    p.client_devices = {70: CTRL}
    p.client_last_seen = {}
    p.geofence_watch = {}
    p.away_minutes = 10
    p._update_client(phone)
    assert phone.states["ipAddress"] == WIFI["ip"] and phone.states["txRateKbps"] == 216000


def test_create_all_clients_lists_first_and_makes_nothing(monkeypatch):
    have = dev(70, "unifiClient", address=WIFI["mac"])
    p = rig(monkeypatch, have, clients=[WIFI, WIRED])
    made = []
    monkeypatch.setattr(MOD.indigo, "device",
                        types.SimpleNamespace(create=lambda **k: made.append(k)), raising=False)
    p._ensure_folder = lambda: 0
    p.menu_create_all_clients({"dryRun": True})
    assert made == []
    line = p.logger.info.call_args_list[-1].args[0]
    assert "1 client with no device" in line and "camera-acccde123456" in line
    p.menu_create_all_clients({"dryRun": False})
    assert [k["props"]["address"] for k in made] == [WIRED["mac"]]
    assert made[0]["deviceTypeId"] == "unifiClient"


def test_create_all_clients_defaults_to_list_only(monkeypatch):
    p = rig(monkeypatch, clients=[WIRED])
    made = []
    monkeypatch.setattr(MOD.indigo, "device",
                        types.SimpleNamespace(create=lambda **k: made.append(k)), raising=False)
    p.menu_create_all_clients({})
    assert made == []
    menu = ET.parse(os.path.join(SERVER, "MenuItems.xml")).getroot()
    field = menu.find("MenuItem[@id='createAllClients']/ConfigUI/Field[@id='dryRun']")
    assert field.get("defaultValue") == "true"


# ===== E: one record in the log =============================================

MAC_FULL = re.compile(r"\b(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b", re.I)
IP_FULL = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


def test_the_record_dump_removes_secrets_and_masks_addresses():
    for row in (GWROW, APROW, SWROW, WIRED, WIFI):
        text = RD.record_text(row)
        assert not MAC_FULL.search(text), text[:200]
        assert not IP_FULL.search(text)
        for secret in ("345678976545678", "34567657878987654323456", "3456789098098769876543",
                       "788A20334455", "3456787654567898765"):
            assert secret not in text
    gw = RD.mask(GWROW)
    assert gw["x_authkey"] == RD.REMOVED and gw["serial"] == RD.REMOVED
    assert gw["mac"] == "02:00:00:xx:xx:xx"
    assert gw["wan1"]["ip"] == "203.0.x.x"
    assert gw["name"] == GWROW["name"]                 # names are kept
    assert gw["uptime"] == GWROW["uptime"]             # numbers are kept


def test_the_record_dump_catches_the_shapes_the_audit_found():
    """Audit 16-12-2026 (F7)."""
    out = RD.mask({"key": "abc", "wifi_key": "abc", "pass": "abc", "keys": ["a"],
                   "monkey_name": "kept", "mac": "AABBCCDDEEFF"})
    assert out["key"] == out["wifi_key"] == out["pass"] == out["keys"] == RD.REMOVED
    assert out["monkey_name"] == "kept"
    assert out["mac"] == "AABBCCxxxxxx"
    assert RD.mask_text("wan:2001:db8::1") == "wan:2001:x:x:x"
    assert RD.mask_text("via2001:db8:0:0:1:2:3:4") == "via2001:x:x:x"
    assert RD.mask_text("seen ::1 here") == "seen ::x here"
    assert RD.mask_text("id 5f1a2b3c4d5e6f7a8b9c0d1e") == "id 5f1a2b3c4d5e6f7a8b9c0d1e"


def test_the_record_dump_masks_ipv6_but_not_clock_times():
    assert RD.mask_text("fe80::1:2") == "fe80:x:x:x"
    assert RD.mask_text("2001:db8:0:0:1:2:3:4") == "2001:x:x:x"
    assert RD.mask_text("at 12:34:56") == "at 12:34:56"
    assert RD.mask({"geo_info": {"lat": 1}})["geo_info"] == RD.REMOVED


def test_the_record_is_written_for_the_chosen_device(monkeypatch):
    gwd = dev(60, "unifiGateway", address=GWROW["mac"], name="USG")
    p = rig(monkeypatch, gwd)
    p._reg("gateway_devices")[60] = CTRL
    assert p.show_record(gwd) is True
    line = p.logger.info.call_args_list[-1].args[0]
    assert "gateway USG" in line and "UGW3" in line and "first half" in line
    assert not MAC_FULL.search(line)
    away = dev(70, "unifiClient", address="02:00:00:00:55:55")
    p.client_devices = {70: CTRL}
    assert p.show_record(away) is False


# ===== F: the site ==========================================================

def test_the_site_reaches_the_session_and_is_unproven_off_default(monkeypatch):
    p = rig(monkeypatch)
    ctrl = p.ctrl
    ctrl.pluginProps = {"address": "192.168.1.1", "username": "u", "password": "pw", "site": "branch2"}
    p.controllers[CTRL] = {"session": None}
    made = {}

    class FakeSession:
        def __init__(self, *a, **k):
            made.update(k)

        def login(self):
            pass
    monkeypatch.setattr(MOD, "UniFiSession", FakeSession)
    monkeypatch.setattr(MOD, "UNIFI_API_KEY", "")
    p._hold_left = lambda cache: 0
    p._session_for(ctrl)
    assert made["site"] == "branch2"
    assert any("Site other than default" in c.args[0] for c in p.logger.info.call_args_list)


def test_a_site_change_restarts_the_controller_device():
    a = types.SimpleNamespace(pluginProps={"site": "default"})
    b = types.SimpleNamespace(pluginProps={"site": "branch2"})
    assert MOD.Plugin.didDeviceCommPropertyChange(a, b) is True


def test_the_controller_dialog_cleans_and_checks_the_site(monkeypatch):
    p = rig(monkeypatch)
    monkeypatch.setattr(MOD, "UNIFI_HOST", "")
    vals = {"address": "192.168.1.1", "username": "u", "password": "p", "port": "443", "site": " "}
    result = p.validateDeviceConfigUi(dict(vals), "unifiController", CTRL)
    assert result[0] is True and result[1]["site"] == "default"
    vals["site"] = "a/b"
    result = p.validateDeviceConfigUi(dict(vals), "unifiController", CTRL)
    assert result[0] is False and "site" in result[2]


# ===== G: Never change the network ==========================================

def test_the_setting_is_read_and_reaches_every_session_at_once(monkeypatch):
    p = rig(monkeypatch)
    p._read_settings({"neverChangeNetwork": True})
    assert p._never_change() is True
    p._read_settings({})
    assert p._never_change() is False
    root = ET.parse(os.path.join(SERVER, "PluginConfig.xml")).getroot()
    assert root.find("Field[@id='neverChangeNetwork']").get("defaultValue") == "false"


def test_a_control_is_refused_in_plain_words_while_it_is_on(monkeypatch):
    p, sw, ap = control_rig(monkeypatch)
    p.never_change = True
    assert p._device_command(sw, "restart") == "not sent"
    p.session.command.assert_not_called()
    assert "Never change the network" in errors(p)[-1]


def test_the_session_asks_the_plugin_before_each_write(monkeypatch):
    p = rig(monkeypatch)
    p.ctrl.pluginProps = {"address": "192.168.1.1", "username": "u", "password": "pw"}
    p.controllers[CTRL] = {"session": None}
    monkeypatch.setattr(MOD, "UNIFI_API_KEY", "")
    p._hold_left = lambda cache: 0
    monkeypatch.setattr(API.UniFiSession, "login", lambda self, replacing=None: None)
    session = p._session_for(p.ctrl)
    p.never_change = False
    assert session.writes_allowed() is True
    p.never_change = True
    assert session.writes_allowed() is False
    result = session.command("02:00:00:00:0b:01", "restart")
    assert result.outcome == "not sent" and "Never change the network" in result.message


def test_the_readme_names_durositys_plugin_kindly():
    readme = open(os.path.join(os.path.dirname(HERE), "README.md"), encoding="utf-8").read()
    assert "durosity" in readme and "alongside" in readme


@pytest.mark.parametrize("name", ["gateway", "cellular", "devicecontrol", "site"])
def test_each_unproven_part_has_its_report_line(name):
    assert "not been proven" in MOD.UNPROVEN_WORDS[name]
