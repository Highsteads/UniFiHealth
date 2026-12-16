#! /usr/bin/env python3
# -*- coding: utf-8 -*-
# Filename:    test_wave2_plugin.py
# Description: v0.12.0. The plugin's side of switch and port devices, client
#              block / unblock / reconnect and API-key credentials, with a
#              stub indigo and a fake session. Row shapes come from
#              fixtures/usw16_poe_aiounifi.json (aiounifi, MIT), not from a
#              recording on this house.
# Author:      CliveS & Claude Sonnet 5.5
# Date:        10-12-2026
# Version:     1.0

import copy
import json
import os
import types
import xml.etree.ElementTree as ET
from unittest.mock import MagicMock

import test_guide_faults as base

MOD = base.MOD
API = __import__("unifi_api")
HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "fixtures", "usw16_poe_aiounifi.json"), encoding="utf-8") as _f:
    ROW = json.load(_f)["row"]

CTRL = 7
SW = ROW["mac"]
PHONE = "aa:bb:cc:00:00:09"


class Devs:
    """indigo.devices stand-in: lookup by id, iter('self'), and a record of deletes."""

    def __init__(self, *devs):
        self.d = {x.id: x for x in devs}

    def __getitem__(self, k):
        return self.d[k]

    def iter(self, *a):
        return iter(list(self.d.values()))


def dev(dev_id, type_id, address="", props=None, states=None, name=None):
    d = base.FakeDev(dev_id, type_id, name or f"{type_id} {dev_id}", states)
    d.address = address
    d.pluginProps = dict(props or {})
    d.stateListOrDisplayStateIdChanged = MagicMock()
    d.sharedProps = {}
    return d


def plugin(monkeypatch, *devs, row=None, prefs=None):
    p = base.plugin()
    p.pluginPrefs = dict({"autoCreateSwitches": True}, **(prefs or {}))
    ctrl = dev(CTRL, "unifiController", name="UniFi Controller")
    monkeypatch.setattr(MOD.indigo, "devices", Devs(ctrl, *devs))
    clock = [1000.0]
    p._now = lambda: clock[0]
    p.clock = clock
    session = MagicMock()
    p.controllers[CTRL] = {"session": session, "poll_ok": True,
                           "devices_by_mac": {SW: row if row is not None else copy.deepcopy(ROW)},
                           "clients_by_mac": {}}
    p.session = session
    return p


def test_a_poll_creates_a_device_for_each_new_switch_once(monkeypatch):
    p = plugin(monkeypatch)
    create = MagicMock()
    monkeypatch.setattr(MOD.indigo, "device", types.SimpleNamespace(create=create))
    monkeypatch.setattr(p, "_ensure_folder", lambda: 0, raising=False)
    ctrl = MOD.indigo.devices[CTRL]
    assert p._auto_create_switches(ctrl, p.controllers[CTRL]) == 1
    kwargs = create.call_args.kwargs
    assert kwargs["deviceTypeId"] == "unifiSwitch" and kwargs["props"]["address"] == SW
    made = dev(30, "unifiSwitch", SW)
    monkeypatch.setattr(MOD.indigo, "devices", Devs(ctrl, made))
    create.reset_mock()
    assert p._auto_create_switches(ctrl, p.controllers[CTRL]) == 0 and not create.called


def test_the_setting_stops_auto_creation_but_discover_still_asks(monkeypatch):
    p = plugin(monkeypatch, prefs={"autoCreateSwitches": False})
    create = MagicMock()
    monkeypatch.setattr(MOD.indigo, "device", types.SimpleNamespace(create=create))
    monkeypatch.setattr(p, "_ensure_folder", lambda: 0, raising=False)
    ctrl = MOD.indigo.devices[CTRL]
    assert p._auto_create_switches(ctrl, p.controllers[CTRL]) == 0 and not create.called
    assert p._auto_create_switches(ctrl, p.controllers[CTRL], force=True) == 1


def test_a_switch_device_gets_the_row_states_and_a_gateway_is_not_a_switch(monkeypatch):
    sw = dev(30, "unifiSwitch", SW, {"unifi_controller": str(CTRL)})
    p = plugin(monkeypatch, sw)
    p.switch_devices = {30: CTRL}
    p._update_switch(sw)
    assert sw.states["swState"] == "Connected" and sw.states["onOffState"] is True
    assert sw.states["numPorts"] == 18
    p.controllers[CTRL]["devices_by_mac"][SW]["type"] = "ugw"
    p._update_switch(sw)
    p.clock[0] += p.ap_offline_grace_secs + 1
    p._update_switch(sw)
    assert sw.states["onOffState"] is False, "a MAC that is no longer a switch reads offline"


def test_an_offline_switch_waits_out_the_grace_period(monkeypatch):
    # review 16-12-2026: inside the grace time the stored on/off state is left
    # alone (it was written True), so this switch starts as one that was on
    sw = dev(30, "unifiSwitch", SW, {"unifi_controller": str(CTRL)},
             states={"onOffState": True})
    p = plugin(monkeypatch, sw)
    p.switch_devices = {30: CTRL}
    p.controllers[CTRL]["devices_by_mac"][SW]["state"] = 0
    p._update_switch(sw)
    assert sw.states["onOffState"] is True and sw.states["swState"] == "Offline"
    p.clock[0] += p.ap_offline_grace_secs + 1
    p._update_switch(sw)
    assert sw.states["onOffState"] is False


def test_a_port_going_down_fires_the_trigger_with_its_own_id(monkeypatch):
    port = dev(31, "unifiPort", SW, {"unifi_controller": str(CTRL), "portIdx": "1"},
               states={"linkState": "up"})
    p = plugin(monkeypatch, port)
    p.port_devices = {31: CTRL}
    p.controllers[CTRL]["devices_by_mac"][SW]["port_table"][0]["up"] = False
    p._update_port(port)
    assert port.states["linkState"] == "down" and port.states["onOffState"] is False
    p._fire_event.assert_called_once_with("portLinkLost", 31)
    p._fire_event.reset_mock()
    p.controllers[CTRL]["devices_by_mac"][SW]["port_table"][0]["up"] = True
    p._update_port(port)
    p._fire_event.assert_called_once_with("portLinkRestored", 31)


def test_a_first_reading_and_an_unchanged_link_fire_nothing(monkeypatch):
    port = dev(31, "unifiPort", SW, {"unifi_controller": str(CTRL), "portIdx": "1"})
    p = plugin(monkeypatch, port)
    p.port_devices = {31: CTRL}
    p._update_port(port)
    p._update_port(port)
    assert port.states["linkState"] == "up" and not p._fire_event.called


def test_an_offline_switch_makes_its_ports_unknown_not_down(monkeypatch):
    port = dev(31, "unifiPort", SW, {"unifi_controller": str(CTRL), "portIdx": "1"},
               states={"linkState": "up"})
    p = plugin(monkeypatch, port)
    p.port_devices = {31: CTRL}
    p.ap_offline_grace_secs = 0     # review 16-12-2026: past the grace time
    p.controllers[CTRL]["devices_by_mac"][SW]["state"] = 0
    p._update_port(port)
    assert port.states["linkState"] == "unknown" and not p._fire_event.called
    p.controllers[CTRL]["devices_by_mac"][SW]["state"] = 1
    p._update_port(port)
    assert not p._fire_event.called, "coming back from unknown is not a link event"


def test_a_port_trigger_set_to_one_port_runs_only_for_it(monkeypatch):
    p = base.plugin()
    one = MagicMock(pluginTypeId="portLinkLost", pluginProps={"portDevice": "31"})
    anyp = MagicMock(pluginTypeId="portLinkLost", pluginProps={"portDevice": "0"})
    other = MagicMock(pluginTypeId="portLinkRestored", pluginProps={})
    p.event_triggers = {1: one, 2: anyp, 3: other}
    seen = []
    monkeypatch.setattr(MOD.indigo, "trigger", types.SimpleNamespace(execute=lambda t: seen.append(t)), raising=False)
    MOD.Plugin._fire_event(p, "portLinkLost", 32)
    assert seen == [anyp]
    seen.clear()
    MOD.Plugin._fire_event(p, "portLinkLost", 31)
    assert seen == [one, anyp]


def test_existing_events_without_a_source_still_fire_every_trigger(monkeypatch):
    p = base.plugin()
    t = MagicMock(pluginTypeId="controllerUnreachable", pluginProps={"portDevice": "9"})
    p.event_triggers = {1: t}
    seen = []
    monkeypatch.setattr(MOD.indigo, "trigger", types.SimpleNamespace(execute=lambda x: seen.append(x)), raising=False)
    MOD.Plugin._fire_event(p, "controllerUnreachable")
    assert seen == [t]


def test_the_first_switch_or_port_starts_with_one_unproven_line(monkeypatch):
    sw = dev(30, "unifiSwitch", SW, {"unifi_controller": str(CTRL)})
    sw2 = dev(32, "unifiSwitch", "aa:bb:cc:00:00:55", {"unifi_controller": str(CTRL)})
    port = dev(31, "unifiPort", SW, {"unifi_controller": str(CTRL), "portIdx": "1"})
    p = plugin(monkeypatch, sw, sw2, port)
    for d in (sw, sw2, port):
        p.deviceStartComm(d)
    lines = [c.args[0] for c in p.logger.info.call_args_list]
    assert sum("UniFi Switch devices" in x and "not been proven" in x for x in lines) == 1
    assert sum("UniFi Port devices" in x and "not been proven" in x for x in lines) == 1
    p.logger.info.reset_mock()
    sw.states["swState"] = "Connected"
    p.deviceStartComm(sw)
    assert not p.logger.info.called, "a device that has been read is not the first"


def test_sql_logger_churn_lists_cover_the_new_types():
    assert MOD.SQL_LOGGER_CHURN_BY_TYPE["unifiSwitch"] == ("uptimeSeconds", "swSummary")
    assert MOD.SQL_LOGGER_CHURN_BY_TYPE["unifiPort"] == ("portSummary",)


# ── client commands ──────────────────────────────────────────────────────────

def client(monkeypatch, row=None, known=None, **kw):
    c = dev(40, "unifiClient", PHONE, {"unifi_controller": str(CTRL)}, name="Phone")
    p = plugin(monkeypatch, c, **kw)
    p.client_devices = {40: CTRL}
    cache = p.controllers[CTRL]
    cache["clients_by_mac"] = {PHONE: row} if row is not None else {}
    cache["known_clients"] = {PHONE: known} if known else {}
    p._my_addresses = lambda controller: {"192.0.2.9"}
    p._my_macs = lambda: set()
    p._refused_words = lambda controller, cache: ""
    p.session.station_command.return_value = (True, "ok")
    p.session.get_known_clients.return_value = [{"mac": PHONE, "blocked": True}]
    return p, c


def errors(p):
    return [c.args[0] for c in p.logger.error.call_args_list]


def test_block_sends_block_sta_then_reads_back(monkeypatch):
    p, c = client(monkeypatch, row={"mac": PHONE, "ip": "192.0.2.50", "is_wired": False})
    p.action_block_client(None, c)
    p.session.station_command.assert_called_once_with(PHONE, "block-sta")
    assert any("now blocked" in x.args[0] for x in p.logger.info.call_args_list)
    assert p.controllers[CTRL]["known_at"] == 0


def test_block_says_so_when_the_record_does_not_show_it(monkeypatch):
    p, c = client(monkeypatch, row={"mac": PHONE, "ip": "192.0.2.50"})
    p.session.get_known_clients.return_value = [{"mac": PHONE, "blocked": False}]
    p.action_block_client(None, c)
    assert any("do not yet show" in x.args[0] for x in p.logger.warning.call_args_list)


def test_the_computer_running_indigo_is_never_blocked(monkeypatch):
    p, c = client(monkeypatch, row={"mac": PHONE, "ip": "192.0.2.9"})
    p.action_block_client(None, c)
    assert not p.session.station_command.called and any("Indigo" in e for e in errors(p))


def test_a_unifi_device_is_never_blocked(monkeypatch):
    c = dev(40, "unifiClient", SW, {"unifi_controller": str(CTRL)}, name="Switch as client")
    p = plugin(monkeypatch, c)
    p.client_devices = {40: CTRL}
    p._my_addresses = lambda controller: set()
    p._my_macs = lambda: set()
    p._refused_words = lambda controller, cache: ""
    p.action_block_client(None, c)
    assert not p.session.station_command.called and any("UniFi" in e for e in errors(p))


def test_a_second_block_within_a_minute_is_not_sent(monkeypatch):
    p, c = client(monkeypatch, row={"mac": PHONE, "ip": "192.0.2.50"})
    p.action_block_client(None, c)
    p.clock[0] += 30
    p.action_block_client(None, c)
    assert p.session.station_command.call_count == 1
    p.clock[0] += 31
    p.action_block_client(None, c)
    assert p.session.station_command.call_count == 2


def test_unblock_works_for_a_client_that_is_not_connected(monkeypatch):
    p, c = client(monkeypatch, row=None, known={"mac": PHONE, "blocked": True})
    p.session.get_known_clients.return_value = [{"mac": PHONE, "blocked": False}]
    p.action_unblock_client(None, c)
    p.session.station_command.assert_called_once_with(PHONE, "unblock-sta")
    assert any("no longer blocked" in x.args[0] for x in p.logger.info.call_args_list)


def test_reconnect_is_for_a_connected_wifi_client_only(monkeypatch):
    p, c = client(monkeypatch, row={"mac": PHONE, "is_wired": True})
    p.action_reconnect_client(None, c)
    assert not p.session.station_command.called
    p, c = client(monkeypatch, row=None)
    p.action_reconnect_client(None, c)
    assert not p.session.station_command.called
    p, c = client(monkeypatch, row={"mac": PHONE, "is_wired": False})
    p.action_reconnect_client(None, c)
    p.session.station_command.assert_called_once_with(PHONE, "kick-sta")


def test_nothing_is_sent_while_the_controller_is_not_answering_or_refusing(monkeypatch):
    p, c = client(monkeypatch, row={"mac": PHONE, "ip": "192.0.2.50"})
    p.controllers[CTRL]["poll_ok"] = False
    p.action_block_client(None, c)
    assert not p.session.station_command.called
    p.controllers[CTRL]["poll_ok"] = True
    p._refused_words = lambda controller, cache: "the controller refused the sign-in"
    p.action_block_client(None, c)
    assert not p.session.station_command.called


def test_a_controller_refusal_is_reported_and_not_counted_as_sent(monkeypatch):
    p, c = client(monkeypatch, row={"mac": PHONE, "ip": "192.0.2.50"})
    p.session.station_command.return_value = (False, "command 'block-sta' -> HTTP 400")
    p.action_block_client(None, c)
    assert any("failed" in e for e in errors(p))
    p.clock[0] += 1
    p.action_block_client(None, c)
    assert p.session.station_command.call_count == 2, "a failed send does not start the wait"


def test_the_client_actions_say_once_that_they_are_unproven(monkeypatch):
    p, c = client(monkeypatch, row={"mac": PHONE, "ip": "192.0.2.50"})
    p.action_block_client(None, c)
    p.clock[0] += 100
    p.action_unblock_client(None, c)
    said = [x.args[0] for x in p.logger.info.call_args_list if "not been proven" in x.args[0]]
    assert len(said) == 1


def test_the_blocked_state_comes_from_the_known_record(monkeypatch):
    c = dev(40, "unifiClient", PHONE, {"unifi_controller": str(CTRL)})
    assert MOD.Plugin._client_blocked({"known_clients": {PHONE: {"blocked": True}}}, c, None) is True
    assert MOD.Plugin._client_blocked({}, c, {"blocked": False}) is False
    assert MOD.Plugin._client_blocked({}, c, {}) is None


def test_the_client_list_shows_a_blocked_client_that_is_not_connected(monkeypatch):
    p = plugin(monkeypatch)
    p.controllers[CTRL]["known_clients"] = {PHONE: {"mac": PHONE, "name": "Phone", "blocked": True},
                                            "aa:bb:cc:00:00:10": {"mac": "aa:bb:cc:00:00:10",
                                                                  "name": "Other", "blocked": False}}
    items = dict(p.get_client_list(valuesDict={"unifi_controller": str(CTRL)}))
    assert items.get(PHONE) == "Phone (blocked)" and "aa:bb:cc:00:00:10" not in items


def test_known_clients_are_read_every_five_minutes_and_only_when_wanted(monkeypatch):
    p, c = client(monkeypatch, row={"mac": PHONE})
    ctrl = MOD.indigo.devices[CTRL]
    cache = p.controllers[CTRL]
    p._refresh_known_clients(ctrl, cache, p.session)
    p._refresh_known_clients(ctrl, cache, p.session)
    assert p.session.get_known_clients.call_count == 1
    p.clock[0] += MOD.KNOWN_CLIENTS_SECONDS + 1
    p._refresh_known_clients(ctrl, cache, p.session)
    assert p.session.get_known_clients.call_count == 2
    p.client_devices = {}
    p.clock[0] += 10_000
    p._refresh_known_clients(ctrl, cache, p.session)
    assert p.session.get_known_clients.call_count == 2, "no client device, no read"


def test_a_failed_known_clients_read_never_fails_the_poll(monkeypatch):
    p, c = client(monkeypatch, row={"mac": PHONE})
    p.session.get_known_clients.side_effect = TimeoutError("slow")
    p._refresh_known_clients(MOD.indigo.devices[CTRL], p.controllers[CTRL], p.session)
    # review 16-12-2026: one warning per run, as Blocked cannot be known then
    assert p.logger.warning.call_count == 1 and not p.logger.error.called
    p.clock[0] += MOD.KNOWN_CLIENTS_SECONDS + 1
    p._refresh_known_clients(MOD.indigo.devices[CTRL], p.controllers[CTRL], p.session)
    assert p.logger.warning.call_count == 1 and p.controllers[CTRL].get("poll_ok")


# ── port devices from the menu ───────────────────────────────────────────────

def test_the_menu_makes_port_devices_and_skips_existing_ones(monkeypatch):
    have = dev(31, "unifiPort", SW, {"portIdx": "3"})
    p = plugin(monkeypatch, have)
    create = MagicMock()
    monkeypatch.setattr(MOD.indigo, "device", types.SimpleNamespace(create=create))
    monkeypatch.setattr(p, "_ensure_folder", lambda: 0, raising=False)
    p.menu_add_port_devices({"unifi_controller": str(CTRL), "address": SW, "which": "poe"})
    from_menu = sorted(int(c.kwargs["props"]["portIdx"]) for c in create.call_args_list)
    import switch_ports
    wanted = [i for i in switch_ports.ports_to_make(ROW, "poe") if i != 3]
    assert from_menu == wanted and 3 not in from_menu
    assert all(c.kwargs["deviceTypeId"] == "unifiPort" for c in create.call_args_list)


def test_the_menu_refuses_a_switch_the_controller_does_not_list(monkeypatch):
    p = plugin(monkeypatch)
    create = MagicMock()
    monkeypatch.setattr(MOD.indigo, "device", types.SimpleNamespace(create=create))
    p.menu_add_port_devices({"unifi_controller": str(CTRL), "address": "aa:aa:aa:aa:aa:aa", "which": "all"})
    assert not create.called and p.logger.error.called


# ── dialogs and credentials ──────────────────────────────────────────────────

def test_a_port_dialog_needs_a_switch_and_a_port_and_refuses_a_duplicate(monkeypatch):
    monkeypatch.setattr(MOD.indigo, "Dict", dict, raising=False)
    other = dev(31, "unifiPort", SW, {"portIdx": "3"})
    p = plugin(monkeypatch, other)
    ok = {"unifi_controller": str(CTRL), "address": SW, "portIdx": "4"}
    assert p.validateDeviceConfigUi(dict(ok), "unifiPort", 99)[0] is True
    dup = dict(ok, portIdx="3")
    assert p.validateDeviceConfigUi(dup, "unifiPort", 99)[0] is False
    assert p.validateDeviceConfigUi(dup, "unifiPort", 31)[0] is True, "editing itself is fine"
    assert p.validateDeviceConfigUi(dict(ok, portIdx=""), "unifiPort", 99)[0] is False
    assert p.validateDeviceConfigUi(dict(ok, address=""), "unifiPort", 99)[0] is False


def test_a_controller_dialog_takes_an_api_key_in_place_of_a_password(monkeypatch):
    p = base.plugin()
    monkeypatch.setattr(MOD.indigo, "Dict", dict, raising=False)
    monkeypatch.setattr(MOD, "UNIFI_HOST", "")
    monkeypatch.setattr(MOD, "UNIFI_USERNAME", "")
    monkeypatch.setattr(MOD, "UNIFI_PASSWORD", "")
    monkeypatch.setattr(MOD, "UNIFI_API_KEY", "")
    vals = {"address": "192.0.2.1", "username": "", "password": "", "api_key": "K"}
    assert p.validateDeviceConfigUi(dict(vals), "unifiController", 7)[0] is True
    assert p.validateDeviceConfigUi(dict(vals, api_key=""), "unifiController", 7)[0] is False


def test_the_api_key_comes_from_secrets_first_then_the_device(monkeypatch):
    d = dev(7, "unifiController", props={"api_key": "FROM_DEVICE"})
    p = base.plugin()
    monkeypatch.setattr(MOD, "UNIFI_API_KEY", "")
    assert p._resolve_api_key(d) == "FROM_DEVICE"
    monkeypatch.setattr(MOD, "UNIFI_API_KEY", "FROM_SECRETS")
    assert p._resolve_api_key(d) == "FROM_SECRETS"
    monkeypatch.setattr(MOD, "UNIFI_API_KEY", "")
    assert p._resolve_api_key(dev(7, "unifiController")) == ""


def test_a_key_refusal_names_the_key_in_the_log(monkeypatch):
    p = base.plugin()
    p.controllers = {7: {}}
    d = dev(7, "unifiController", name="UniFi Controller")
    p._login_refused(d, p.controllers[7], API.UniFiLoginRefused(401, api_key=True))
    text = p.logger.warning.call_args.args[0]
    assert "UNIFI_API_KEY" in text and "UNIFI_PASSWORD" not in text
    p._login_refused(d, {}, API.UniFiLoginRefused(401))
    assert "UNIFI_PASSWORD" in p.logger.warning.call_args.args[0]


# ── XML guards for the new dialogs ───────────────────────────────────────────

SERVER = base.SERVER


def _xml(name):
    return ET.parse(os.path.join(SERVER, name)).getroot()


def test_every_new_action_event_menu_and_pref_exists():
    actions = {a.get("id"): a for a in _xml("Actions.xml").iter("Action")}
    for aid, flt in (("powerCycleThisPort", "self.unifiPort"), ("blockClient", "self.unifiClient"),
                     ("unblockClient", "self.unifiClient"), ("reconnectClient", "self.unifiClient")):
        assert actions[aid].get("deviceFilter") == flt
        assert hasattr(MOD.Plugin, actions[aid].find("CallbackMethod").text)
    events = {e.get("id") for e in _xml("Events.xml").iter("Event")}
    assert {"portLinkLost", "portLinkRestored"} <= events
    menus = {m.get("id"): m for m in _xml("MenuItems.xml").iter("MenuItem")}
    assert hasattr(MOD.Plugin, menus["addPortDevices"].find("CallbackMethod").text)
    prefs = {f.get("id") for f in _xml("PluginConfig.xml").iter("Field")}
    assert "autoCreateSwitches" in prefs
    devices = {d.get("id"): d for d in _xml("Devices.xml").iter("Device")}
    assert {"unifiSwitch", "unifiPort"} <= set(devices)
    client_states = {s.get("id") for s in devices["unifiClient"].iter("State")}
    assert "blocked" in client_states
    ctrl_fields = {f.get("id"): f for f in devices["unifiController"].iter("Field")}
    assert ctrl_fields["api_key"].get("secure") == "true"


def test_every_list_method_a_new_dialog_names_exists():
    for name in ("Devices.xml", "Events.xml", "MenuItems.xml"):
        for lst in _xml(name).iter("List"):
            method = lst.get("method")
            if method:
                assert hasattr(MOD.Plugin, method), (name, method)


def test_new_dialogs_have_unique_field_ids():
    for name in ("Devices.xml", "Events.xml", "MenuItems.xml", "Actions.xml"):
        for owner in list(_xml(name)):
            ids = [f.get("id") for f in owner.iter("Field")]
            assert len(ids) == len(set(ids)), (name, owner.get("id"), ids)


# ── reaping a forgotten switch ───────────────────────────────────────────────

def test_a_forgotten_switch_is_removed_after_the_grace_polls_and_a_port_never(monkeypatch):
    sw = dev(30, "unifiSwitch", SW, {"unifi_controller": str(CTRL)})
    port = dev(31, "unifiPort", SW, {"unifi_controller": str(CTRL), "portIdx": "1"})
    p = plugin(monkeypatch, sw, port)
    p.pluginPrefs["autoRemoveAPs"] = True
    p.switch_devices = {30: CTRL}
    p.port_devices = {31: CTRL}
    p._device_dependents = lambda d: ""
    delete = MagicMock()
    monkeypatch.setattr(MOD.indigo, "device", types.SimpleNamespace(delete=delete))
    p._reap_removed_switches = MOD.Plugin._reap_removed_switches.__get__(p)
    # review 16-12-2026: the grace is three checks AND half an hour
    for _ in range(MOD.AP_REMOVE_GRACE_POLLS - 1):
        p._reap_removed_switches(CTRL, set())
        p.clock[0] += MOD.AP_REMOVE_GRACE_SECONDS / 2
    assert not delete.called
    p._reap_removed_switches(CTRL, set())
    delete.assert_called_once_with(sw)
    assert 30 not in p.switch_devices and 31 in p.port_devices


def test_a_switch_still_listed_is_never_reaped(monkeypatch):
    sw = dev(30, "unifiSwitch", SW, {"unifi_controller": str(CTRL)})
    p = plugin(monkeypatch, sw)
    p.pluginPrefs["autoRemoveAPs"] = True
    p.switch_devices = {30: CTRL}
    delete = MagicMock()
    monkeypatch.setattr(MOD.indigo, "device", types.SimpleNamespace(delete=delete))
    p._reap_removed_switches = MOD.Plugin._reap_removed_switches.__get__(p)
    for _ in range(10):
        p._reap_removed_switches(CTRL, {SW})
    assert not delete.called


def test_a_poll_runs_the_switch_steps(monkeypatch):
    """One real _poll_controller: switches are looked for, reaped and the
    known clients read (the last only because a client device exists)."""
    import test_sql_logger_churn as churn
    p = churn.plugin()
    p.client_devices = {40: 0}
    p.switch_devices = {}
    p.port_devices = {}
    p._now = lambda: 5000.0
    seen = []
    p._auto_create_switches = lambda c, cache, force=False: seen.append("create") or 0
    p._reap_removed_switches = lambda cid, macs: seen.append("reap")
    p._refresh_known_clients = lambda c, cache, s: seen.append("known")
    c = churn.FakeDev()
    p.deviceStartComm(c)

    class Listing(churn.FakeSession):      # review 16-12-2026: an empty list is never reaped
        def get_devices(self):
            return [{"mac": "aa:bb:cc:00:00:99", "type": "usw", "state": 1}]

    p._session_for = lambda d: (p.controllers[d.id].__setitem__("session", Listing())
                                or p.controllers[d.id]["session"])
    p._poll_controller(c)
    assert seen == ["create", "reap", "known"]


def test_a_client_with_a_bad_mac_is_not_sent_anything(monkeypatch):
    c = dev(41, "unifiClient", "not-a-mac", {"unifi_controller": str(CTRL)}, name="Bad")
    p = plugin(monkeypatch, c)
    p.client_devices = {41: CTRL}
    p._my_addresses = lambda controller: set()
    p._my_macs = lambda: set()
    p._refused_words = lambda controller, cache: ""
    for kind in ("block", "unblock", "reconnect"):
        p._client_command(c, kind)
    assert not p.session.station_command.called
    assert len([e for e in errors(p) if "no valid MAC" in e]) == 3


def test_a_client_with_one_of_this_macs_own_macs_is_never_blocked(monkeypatch):
    p, c = client(monkeypatch, row={"mac": PHONE, "ip": "192.0.2.50"})
    p._my_macs = lambda: {PHONE}
    p.action_block_client(None, c)
    assert not p.session.station_command.called and any("Indigo" in e for e in errors(p))


def test_a_switch_update_error_is_a_warning_once_then_debug(monkeypatch):
    sw = dev(50, "unifiSwitch", SW, {"unifi_controller": str(CTRL)}, name="Sw")
    p = plugin(monkeypatch, sw)
    p.ap_devices, p.client_devices = {}, {}
    p._reg("switch_devices")[50] = CTRL
    p._check_poe_cycles = lambda: None
    def _update_switch(device):
        raise ValueError("odd row")
    p._update_switch = _update_switch
    for _ in range(3):
        p._poll_cycle()
    said = [c.args[0] for c in p.logger.warning.call_args_list if "odd row" in c.args[0]]
    assert len(said) == 1
    assert sum("odd row" in c.args[0] for c in p.logger.debug.call_args_list) == 2
