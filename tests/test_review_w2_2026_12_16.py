#! /usr/bin/env python3
# -*- coding: utf-8 -*-
# Filename:    test_review_w2_2026_12_16.py
# Description: Deep review 16-12-2026, batch w2 (the poll, device states,
#              presence, events and settings). One or more tests for each
#              finding fixed in this batch, named for the finding. Row shapes
#              follow the existing fixtures: the access point rows are the
#              shapes test_guide_faults.py already uses, the switch row is
#              fixtures/usw16_poe_aiounifi.json (aiounifi, MIT). The stat/rogueap
#              rows are built from the field names other projects record
#              (radio, band, bssid, ap_mac); no reply from this house's
#              controller has been kept, so those tests check the plugin's
#              reading of the documented shape, not a measured one.
# Author:      CliveS & Claude Opus 5.5
# Date:        16-12-2026
# Version:     1.0

import copy
import json
import os
import re
import socket
import types
import xml.etree.ElementTree as ET
from unittest.mock import MagicMock

import pytest

import test_guide_faults as base
import test_wave2_plugin as w2

MOD = base.MOD
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SERVER = base.SERVER
CTRL = w2.CTRL
SW = w2.SW
AP = "aa:bb:cc:00:00:01"
PHONE = w2.PHONE


@pytest.fixture(autouse=True)
def _indigo_types(monkeypatch):
    """The stub indigo module has no Dict or kSensorAction; Indigo's own are
    a dict-like and an enum, which these stand in for."""
    monkeypatch.setattr(MOD.indigo, "Dict", dict, raising=False)
    monkeypatch.setattr(MOD.indigo, "kSensorAction",
                        types.SimpleNamespace(RequestStatus="requestStatus"), raising=False)


def _xml(name):
    return ET.parse(os.path.join(SERVER, name)).getroot()


def ap_row(**kw):
    row = {"mac": AP, "type": "uap", "is_access_point": True, "state": 1, "name": "Hall",
           "uptime": 1000, "num_sta": 2, "model": "U7LT",
           "radio_table": [{"radio": "ng", "ht": "20", "tx_power_mode": "auto",
                            "min_rssi_enabled": True},
                           {"radio": "na", "ht": "80", "tx_power_mode": "auto"}],
           "radio_table_stats": [{"radio": "ng", "channel": 6, "cu_total": 20, "num_sta": 1,
                                  "satisfaction": 90},
                                 {"radio": "na", "channel": 36, "cu_total": 10, "num_sta": 1,
                                  "satisfaction": 95}]}
    row.update(kw)
    return row


def rig(monkeypatch, *devs, devices=None, clients=None, prefs=None):
    """A plugin with one controller whose last answer is ready, as after a poll."""
    p = w2.plugin(monkeypatch, *devs, prefs=prefs)
    p.client_last_seen = {}
    p.geofence_watch = {}
    p.away_minutes = 10
    cache = p.controllers[CTRL]
    cache.update({"poll_epoch": 1000.0, "ch24": {}, "ap_uptime": {}, "ap_off_since": {}})
    cache["devices_by_mac"] = {r["mac"]: r for r in (devices if devices is not None
                                                     else [ap_row()])}
    cache["clients_by_mac"] = {c["mac"]: c for c in (clients or [])}
    return p


class Session:
    """A controller that answers, whose rows a test can change."""
    unifi_os = True

    def __init__(self, devices=None, clients=None, health=None):
        self.devices = devices if devices is not None else [ap_row()]
        self.clients = clients if clients is not None else []
        self.health = health if health is not None else [{"subsystem": "wlan", "status": "ok"}]
        self.rogue = []

    def get_devices(self):
        return self.devices

    def get_clients(self):
        return self.clients

    def get_health(self):
        return self.health

    def get_rogue_aps(self):
        return self.rogue

    def get_sysinfo(self):
        return {"version": "10.5.67"}

    def get_known_clients(self):
        return []

    def close(self):
        pass


def polling(p, ctrl, session):
    """Wire _session_for to a fake session, as a real poll would get one."""
    def _session_for(d):
        p.controllers[d.id]["session"] = session
        return session
    p._session_for = _session_for
    p.controllers[CTRL].update({"session": None, "poll_ok": False})


def warnings(p):
    return [str(c.args[0]) for c in p.logger.warning.call_args_list]


def infos(p):
    return [str(c.args[0]) for c in p.logger.info.call_args_list]


# -- 2 / 8 / 18: one bad row does not stop the rest of the check -------------

def test_f2_one_failing_access_point_does_not_stop_a_later_client(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)})
    phone = w2.dev(40, "unifiClient", PHONE, {"unifi_controller": str(CTRL)},
                   states={"presence": "away"})
    p = rig(monkeypatch, apd, phone, clients=[{"mac": PHONE, "signal": -50, "satisfaction": 90}])
    p.ap_devices = {20: CTRL}
    p.client_devices = {40: CTRL}
    p._poll_controller = lambda d: None
    p._check_poe_cycles = lambda: None

    def boom(device):
        raise TypeError("odd access point row")
    p._update_ap = boom
    for _ in range(3):
        p._poll_cycle()
    assert phone.states["presence"] == "home", "the client after the bad AP was still updated"
    said = [w for w in warnings(p) if "odd access point row" in w]
    assert len(said) == 1, "one warning for that kind of fault, then debug"


def test_f8_a_failing_controller_does_not_stop_the_devices_of_another(monkeypatch):
    phone = w2.dev(40, "unifiClient", PHONE, {"unifi_controller": str(CTRL)},
                   states={"presence": "away"})
    p = rig(monkeypatch, phone, clients=[{"mac": PHONE, "signal": -50}])
    p.client_devices = {40: CTRL}
    other = w2.dev(8, "unifiController", name="Second")
    MOD.indigo.devices.d[8] = other
    p.controllers[8] = {"session": None, "poll_ok": False}
    p._check_poe_cycles = lambda: None

    def poll(device):
        if device.id == 8:
            raise ValueError("bad controller answer")
    p._poll_controller = poll
    p._poll_cycle()
    assert phone.states["presence"] == "home"


def test_f8_null_lists_and_null_radio_tables_do_not_break_the_poll(monkeypatch):
    p = rig(monkeypatch)
    ctrl = MOD.indigo.devices[CTRL]
    session = Session(devices=None, clients=None, health=None)
    session.devices, session.clients, session.health = None, None, None
    polling(p, ctrl, session)
    p._poll_controller(ctrl)
    assert p.controllers[CTRL]["poll_ok"] is True
    assert ctrl.states["status"] == "Connected"
    bad = ap_row(radio_table=None, radio_table_stats=None)
    session.devices = [bad]
    p._poll_controller(ctrl)
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)})
    p.ap_devices = {20: CTRL}
    p._update_ap(apd)
    assert apd.states["onOffState"] is True


def test_f2_a_fault_after_the_reads_counts_as_a_failed_check(monkeypatch):
    p = rig(monkeypatch)
    ctrl = MOD.indigo.devices[CTRL]
    ctrl.states["status"] = "Connected"
    polling(p, ctrl, Session())

    def broken(*a):
        raise KeyError("version")
    p._controller_version = broken
    p._poll_controller(ctrl)
    cache = p.controllers[CTRL]
    assert cache["poll_ok"] is False and cache["fails"] == 1
    for _ in range(MOD.CONTROLLER_FAILS_BEFORE_UNREACHABLE - 1):
        p._poll_controller(ctrl)
    assert ctrl.states["status"] == "Unreachable"


def test_f2_a_missing_uptime_is_not_a_reboot(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)})
    p = rig(monkeypatch, apd)
    p.ap_devices = {20: CTRL}
    p._update_ap(apd)
    row = p.controllers[CTRL]["devices_by_mac"][AP]
    del row["uptime"]
    p._update_ap(apd)
    row["uptime"] = None
    p._update_ap(apd)
    assert apd.states["rebooted"] is False
    assert base.fired(p, "apRebooted") == 0 and not p._pushover.called
    row["uptime"] = 10                               # a real drop is still a reboot
    p._update_ap(apd)
    assert apd.states["rebooted"] is True and base.fired(p, "apRebooted") == 1


def test_f18_a_switch_row_with_no_state_is_not_read_for_its_ports(monkeypatch):
    port = w2.dev(31, "unifiPort", SW, {"unifi_controller": str(CTRL), "portIdx": "1"},
                  states={"linkState": "up"})
    row = copy.deepcopy(w2.ROW)
    del row["state"]
    row["port_table"][0]["up"] = False
    p = rig(monkeypatch, port, devices=[row])
    p.port_devices = {31: CTRL}
    p.ap_offline_grace_secs = 0
    p._update_port(port)
    assert port.states["linkState"] == "unknown"
    assert not p._fire_event.called, "a switch shown offline gives no port trigger"


# -- 3 / 9 / 82: a device already Offline stays off through a restart --------

def test_f3_an_offline_access_point_stays_off_after_a_restart(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)},
                 states={"onOffState": False, "apState": "Offline"})
    p = rig(monkeypatch, apd, devices=[ap_row(state=0)])
    p.ap_devices = {20: CTRL}
    writes = []
    apd.updateStateOnServer = lambda k, v, **kw: writes.append((k, v))
    p._update_ap(apd)                                # fresh cache: inside the grace time
    assert apd.states["onOffState"] is False
    assert all(st["key"] != "onOffState" for batch in apd.batches for st in batch)
    assert ("onOffState", True) not in writes


def test_f9_an_offline_switch_stays_off_after_a_restart(monkeypatch):
    row = copy.deepcopy(w2.ROW)
    row["state"] = 0
    sw = w2.dev(30, "unifiSwitch", SW, {"unifi_controller": str(CTRL)},
                states={"onOffState": False, "swState": "Offline"})
    p = rig(monkeypatch, sw, devices=[row])
    p.switch_devices = {30: CTRL}
    p._update_switch(sw)
    assert sw.states["onOffState"] is False
    assert all(st["key"] != "onOffState" for batch in sw.batches for st in batch)
    p.clock[0] += p.ap_offline_grace_secs + 1
    p._update_switch(sw)
    assert sw.states["onOffState"] is False


# -- 41: an offline access point serves no one ---------------------------------

def test_f41_an_offline_access_point_clears_its_clients(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)})
    p = rig(monkeypatch, apd, clients=[{"mac": PHONE, "ap_mac": AP, "signal": -50}])
    p.ap_devices = {20: CTRL}
    p._update_ap(apd)
    assert apd.states["numClients"] == 2 and apd.states["clientsJson"] != "[]"
    p.controllers[CTRL]["devices_by_mac"][AP]["state"] = 0
    p._update_ap(apd)
    p.clock[0] += p.ap_offline_grace_secs + 1
    p._update_ap(apd)
    assert apd.states["onOffState"] is False
    assert apd.states["numClients"] == 0 and apd.states["clientsJson"] == "[]"
    assert apd.states["band24Clients"] == 0 and apd.states["throughputKbps"] == 0


# -- 14 / 23: 'Save without configuring' leaves the controller idle ------------

def test_f14_a_controller_with_no_settings_stays_idle_and_quiet(monkeypatch):
    p = rig(monkeypatch)
    ctrl = MOD.indigo.devices[CTRL]
    ctrl.pluginProps = {"configure_later": True}
    p.controllers[CTRL].update({"session": None, "poll_ok": False})
    p._session_for = MOD.Plugin._session_for.__get__(p)
    p._session_lock_for = lambda cid: MOD.threading.RLock()
    for _ in range(4):
        p._poll_controller(ctrl)
    assert ctrl.states["status"] == "Not configured"
    assert base.fired(p, "controllerUnreachable") == 0
    assert not p.logger.warning.called and not p._pushover.called
    said = [i for i in infos(p) if "not set up yet" in i]
    assert len(said) == 1 and "UNIFI_HOST" in said[0]


# -- 16 / 20: auto-remove never trusts an empty or hurried answer --------------

def test_f16_an_empty_device_list_deletes_nothing(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)})
    p = rig(monkeypatch, apd, prefs={"autoRemoveAPs": True, "autoCreateAPs": False})
    p.ap_devices = {20: CTRL}
    p._reap_removed_aps = MOD.Plugin._reap_removed_aps.__get__(p)
    delete = MagicMock()
    monkeypatch.setattr(MOD.indigo, "device", types.SimpleNamespace(delete=delete))
    p._device_dependents = lambda d: ""
    ctrl = MOD.indigo.devices[CTRL]
    polling(p, ctrl, Session(devices=[]))
    for _ in range(6):
        p._poll_controller(ctrl)
        p.clock[0] += MOD.AP_REMOVE_GRACE_SECONDS
    assert not delete.called


def test_f20_three_quick_checks_are_not_enough_to_delete(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)})
    p = rig(monkeypatch, apd, prefs={"autoRemoveAPs": True})
    p.ap_devices = {20: CTRL}
    p._reap_removed_aps = MOD.Plugin._reap_removed_aps.__get__(p)
    p._device_dependents = lambda d: ""
    delete = MagicMock()
    monkeypatch.setattr(MOD.indigo, "device", types.SimpleNamespace(delete=delete))
    for _ in range(5):
        p._reap_removed_aps(CTRL, {"ff:ff:ff:ff:ff:ff"})
        p.clock[0] += 5
    assert not delete.called
    p.clock[0] += MOD.AP_REMOVE_GRACE_SECONDS
    p._reap_removed_aps(CTRL, {"ff:ff:ff:ff:ff:ff"})
    delete.assert_called_once_with(apd)
    assert any("being deleted" in w for w in warnings(p)), "a warning comes before the delete"


def test_f16_a_device_still_used_is_kept_and_warned_about_once(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)})
    p = rig(monkeypatch, apd, prefs={"autoRemoveAPs": True})
    p.ap_devices = {20: CTRL}
    p._reap_removed_aps = MOD.Plugin._reap_removed_aps.__get__(p)
    delete = MagicMock()
    deps = MagicMock(return_value={"triggers": [1, 2]})
    monkeypatch.setattr(MOD.indigo, "device",
                        types.SimpleNamespace(delete=delete, getDependencies=deps))
    for _ in range(6):
        p._reap_removed_aps(CTRL, set())
        p.clock[0] += MOD.AP_REMOVE_GRACE_SECONDS
    assert not delete.called
    assert len([w for w in warnings(p) if "still used by 2 triggers" in w]) == 1


def test_f16_a_dependency_check_that_fails_keeps_the_device(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)})
    p = rig(monkeypatch, apd, prefs={"autoRemoveAPs": True})
    p.ap_devices = {20: CTRL}
    p._reap_removed_aps = MOD.Plugin._reap_removed_aps.__get__(p)
    delete = MagicMock()

    def deps(dev_id):
        raise RuntimeError("no answer")
    monkeypatch.setattr(MOD.indigo, "device",
                        types.SimpleNamespace(delete=delete, getDependencies=deps))
    for _ in range(5):
        p._reap_removed_aps(CTRL, set())
        p.clock[0] += MOD.AP_REMOVE_GRACE_SECONDS
    assert not delete.called


def test_f16_a_device_seen_again_starts_the_count_afresh(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)})
    p = rig(monkeypatch, apd, prefs={"autoRemoveAPs": True})
    p.ap_devices = {20: CTRL}
    p._reap_removed_aps = MOD.Plugin._reap_removed_aps.__get__(p)
    p._device_dependents = lambda d: ""
    delete = MagicMock()
    monkeypatch.setattr(MOD.indigo, "device", types.SimpleNamespace(delete=delete))
    p._reap_removed_aps(CTRL, set())
    p._reap_removed_aps(CTRL, set())
    p.clock[0] += MOD.AP_REMOVE_GRACE_SECONDS
    p._reap_removed_aps(CTRL, {AP})
    p._reap_removed_aps(CTRL, set())
    assert not delete.called


# -- 79: the registries are copied before they are walked ---------------------

def test_f79_a_registry_changing_under_the_reaper_does_not_raise(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)})
    p = rig(monkeypatch, apd, prefs={"autoRemoveAPs": True})
    p.ap_devices = {20: CTRL}
    p._reap_removed_aps = MOD.Plugin._reap_removed_aps.__get__(p)
    devs = MOD.indigo.devices
    real = devs.__getitem__

    class Growing(type(devs)):
        def __getitem__(self, k):
            p.ap_devices[999] = CTRL                 # deviceStartComm on another thread
            return real(k)
    grown = Growing(*devs.d.values())
    monkeypatch.setattr(MOD.indigo, "devices", grown)
    p._reap_removed_aps(CTRL, {AP})


# -- 19: one missed answer after a gap is not yet away ------------------------

def test_f19_a_phone_back_by_the_second_answer_never_leaves(monkeypatch):
    phone = w2.dev(40, "unifiClient", PHONE, {"unifi_controller": str(CTRL)},
                   states={"presence": "home"})
    p = rig(monkeypatch, phone)
    p.client_devices = {40: CTRL}
    p.client_last_seen = {40: 1000.0 - 3600}          # last seen before the restart
    p._update_client(phone)                           # first answer: phone napping
    assert phone.states["presence"] == "home"
    p.controllers[CTRL]["poll_epoch"] = 1060.0
    p.controllers[CTRL]["clients_by_mac"] = {PHONE: {"mac": PHONE, "signal": -55}}
    p._update_client(phone)
    assert phone.states["presence"] == "home"
    assert base.fired(p, "clientLeft") == 0


def test_f19_the_geofence_path_does_not_count_the_same_answer_twice(monkeypatch):
    phone = w2.dev(40, "unifiClient", PHONE, {"unifi_controller": str(CTRL)},
                   states={"presence": "home"})
    p = rig(monkeypatch, phone)
    p.client_devices = {40: CTRL}
    p.client_last_seen = {40: 1.0}
    p._update_client(phone)
    p._update_client(phone)                           # same answer, re-read
    assert phone.states["presence"] == "home"
    p.controllers[CTRL]["poll_epoch"] = 1060.0
    p._update_client(phone)                           # a second answer without it
    assert phone.states["presence"] == "away"


# -- 21 / 87: a device whose controller is gone -------------------------------

def test_f21_a_device_with_a_missing_controller_is_said_once(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": "555"}, name="UniFi AP Hall")
    p = rig(monkeypatch, apd)
    p.ap_devices = {20: 555}
    p._poll_controller = lambda d: None
    p._check_poe_cycles = lambda: None
    for _ in range(5):
        p._poll_cycle()
    said = [w for w in warnings(p) if "UniFi AP Hall" in w and "not being updated" in w]
    assert len(said) == 1


def test_f87_a_device_is_pointed_at_the_only_controller(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": "555"})
    replaced = []
    apd.replacePluginPropsOnServer = lambda props: replaced.append(dict(props))
    p = rig(monkeypatch, apd)
    p._keep_churn_out_of_sql_logger = lambda d: None
    p.deviceStartComm(apd)
    assert p.ap_devices[20] == CTRL
    assert any(r.get("unifi_controller") == str(CTRL) for r in replaced)


# -- 24: the recovery line after Unreachable ----------------------------------

def test_f24_a_controller_back_from_unreachable_says_so(monkeypatch):
    p = base.plugin()
    dev = base.FakeDev(states={"status": "Connected"})
    box = [base.DeadSession()]
    base._controller(p, dev, box)
    clock = [1000.0]
    p._now = lambda: clock[0]
    for _ in range(MOD.CONTROLLER_FAILS_BEFORE_UNREACHABLE + 2):
        p._poll_controller(dev)
        clock[0] += 60
    assert dev.states["status"] == "Unreachable"
    box[0] = base.LiveSession()
    p._poll_controller(dev)
    back = [i for i in infos(p) if "answered again" in i]
    assert len(back) == 1 and "5 minutes" in back[0]


# -- 25 / 39 / 62 / 45: summaries in words, no None, ASCII --------------------

def test_f25_a_wired_client_summary_has_no_none(monkeypatch):
    phone = w2.dev(40, "unifiClient", PHONE, {"unifi_controller": str(CTRL)},
                   states={"satisfaction": 77, "signal": -60})
    p = rig(monkeypatch, phone, clients=[{"mac": PHONE, "is_wired": True}])
    p.client_devices = {40: CTRL}
    p._update_client(phone)
    assert phone.states["clientSummary"] == "Home, on a cable"
    assert phone.states["satisfaction"] == 77, "no score is not written as 0"
    assert base.fired(p, "clientLowSatisfaction") == 0


def test_f62_a_wireless_client_summary_reads_as_words():
    assert (MOD.client_home_summary(False, -48, 98, "Lounge")
            == "Home, -48 dBm, satisfaction 98, on Lounge")
    assert MOD.client_home_summary(False, None, None, "") == "Home"
    assert MOD.client_away_summary("away", 12, None) == "Away, off the network for 12 minutes"
    assert "not seen since" in MOD.client_away_summary("away", 9999, None)


def test_f39_an_idle_radio_does_not_write_a_satisfaction_of_nought(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)},
                 states={"band24Satisfaction": 88})
    row = ap_row()
    row["radio_table_stats"][0]["satisfaction"] = -1
    p = rig(monkeypatch, apd, devices=[row])
    p.ap_devices = {20: CTRL}
    p._update_ap(apd)
    assert apd.states["band24Satisfaction"] == 88


def test_f39_no_gateway_figures_are_not_written_as_nought(monkeypatch):
    p = rig(monkeypatch)
    ctrl = MOD.indigo.devices[CTRL]
    ctrl.states.update({"internetLatencyMs": 12, "gatewayCpu": 30})
    polling(p, ctrl, Session(health=[{"subsystem": "wlan", "status": "ok"},
                                     {"subsystem": "www", "status": "ok"}]))
    p._poll_controller(ctrl)
    assert ctrl.states["internetLatencyMs"] == 12 and ctrl.states["gatewayCpu"] == 30


def test_f45_built_states_are_ascii(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)})
    row = ap_row()
    row["radio_table"][0]["ht"] = "40"
    p = rig(monkeypatch, apd, devices=[row, ap_row(mac="aa:bb:cc:00:00:02", state=4)])
    p.ap_devices = {20: CTRL}
    p._update_ap(apd)
    assert "1 setting to check" in apd.states["apSummary"] or "settings to check" in \
        apd.states["apSummary"]
    other = w2.dev(21, "unifiAP", "aa:bb:cc:00:00:02", {"unifi_controller": str(CTRL)})
    p.ap_devices[21] = CTRL
    p._update_ap(other)
    for d in (apd, other):
        for value in d.states.values():
            assert str(value).isascii(), value
    assert MOD.ap_summary({}, {}, 0) == "No 2.4 GHz radio"
    assert "?" not in MOD.ap_summary({"channel": 6}, {}, 0)


@pytest.mark.parametrize("name", ["presence_fusion.py", "switch_ports.py", "Devices.xml",
                                  "Events.xml", "PluginConfig.xml", "MenuItems.xml",
                                  "Actions.xml"])
def test_f45_files_of_this_batch_are_ascii(name):
    with open(os.path.join(SERVER, name), encoding="utf-8") as f:
        assert f.read().isascii()


# -- 26 / 86: a name already taken -------------------------------------------

def test_f26_a_taken_name_is_tried_with_the_mac_then_left_alone(monkeypatch):
    p = rig(monkeypatch, devices=[ap_row(name=None)], prefs={"autoCreateAPs": True})
    names = []

    def create(name, **kw):
        names.append(name)
        raise ValueError("NameNotUniqueError")
    monkeypatch.setattr(MOD.indigo, "device", types.SimpleNamespace(create=create))
    p._ensure_folder = lambda: 0
    ctrl = MOD.indigo.devices[CTRL]
    for _ in range(3):
        p._auto_create_aps(ctrl, p.controllers[CTRL])
    assert names == [f"UniFi AP {AP}", f"UniFi AP {AP} (000001)"], "null name -> MAC, one retry"
    assert len([c for c in p.logger.error.call_args_list]) == 1


def test_f86_the_second_name_is_used_when_the_first_is_taken(monkeypatch):
    p = rig(monkeypatch, devices=[ap_row()])
    made = []

    def create(name, **kw):
        if name == "UniFi AP Hall":
            raise ValueError("NameNotUniqueError")
        made.append(name)
    monkeypatch.setattr(MOD.indigo, "device", types.SimpleNamespace(create=create))
    p._ensure_folder = lambda: 0
    p._auto_create_aps(MOD.indigo.devices[CTRL], p.controllers[CTRL])
    assert made == ["UniFi AP Hall (000001)"]


def test_f86_a_refused_rename_is_not_tried_at_every_check(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)}, name="Old")
    tries = []

    def refuse():
        tries.append(1)
        raise ValueError("NameNotUniqueError")
    apd.replaceOnServer = refuse
    p = rig(monkeypatch, apd)
    p.ap_devices = {20: CTRL}
    for _ in range(3):
        p._update_ap(apd)
        apd.name = "Old"
    assert len(tries) == 1


# -- 28 / 56: no wlan verdict is no fault -------------------------------------

@pytest.mark.parametrize("health,aps,fires", [
    ([], True, False),
    ([{"subsystem": "wlan", "status": "unknown"}], True, False),
    ([{"subsystem": "wlan", "status": "warning"}], False, False),
    ([{"subsystem": "wlan", "status": "warning"}], True, True),
    ([{"subsystem": "wlan", "status": "ok"}], True, False),
])
def test_f28_wlan_not_ok_needs_a_real_verdict(monkeypatch, health, aps, fires):
    p = rig(monkeypatch)
    ctrl = MOD.indigo.devices[CTRL]
    polling(p, ctrl, Session(devices=[ap_row()] if aps else [], health=health))
    p._poll_controller(ctrl)
    assert (base.fired(p, "wlanDegraded") == 1) is fires


# -- 38: neighbours counted by band, once each, per access point ---------------

def test_f38_rogue_rows_by_band_and_bssid():
    rows = [{"bssid": "n1", "channel": 6, "radio": "ng", "ap_mac": AP},
            {"bssid": "n1", "channel": 6, "radio": "ng", "ap_mac": "aa:bb:cc:00:00:02"},
            {"bssid": "n2", "channel": 5, "radio": "6e", "ap_mac": AP},
            {"bssid": "n3", "channel": 36, "band": "5g"},
            {"bssid": "n4", "channel": 11}]
    rf = MOD.rogue_counts(rows)
    assert rf["total"] == 4
    assert rf["ch24"] == {"6": 1, "11": 1}, "a 6 GHz network on channel 5 is not 2.4 GHz"
    assert rf["n5"] == 1 and rf["n6"] == 1
    assert rf["by_ap"][AP] == {"6": 1}


def test_f38_an_access_point_counts_what_it_hears(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)})
    p = rig(monkeypatch, apd)
    p.ap_devices = {20: CTRL}
    p.controllers[CTRL]["rf24"] = {"6": 9}
    p.controllers[CTRL]["rf24_by_ap"] = {AP: {"6": 2}}
    p._update_ap(apd)
    assert apd.states["neighbourCount"] == 2


# -- 40: configOK does not flip on one busy reading ----------------------------

def test_f40_one_busy_reading_does_not_flip_config_ok(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)})
    p = rig(monkeypatch, apd)
    p.ap_devices = {20: CTRL}
    row = p.controllers[CTRL]["devices_by_mac"][AP]
    seen = []
    for util in (20, 95, 20, 95, 20):
        row["radio_table_stats"][0]["cu_total"] = util
        p._update_ap(apd)
        p.clock[0] += 60
        seen.append(apd.states["configOK"])
    assert seen == [True] * 5


def test_f40_a_band_busy_for_fifteen_minutes_is_flagged(monkeypatch):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)})
    p = rig(monkeypatch, apd)
    p.ap_devices = {20: CTRL}
    p.controllers[CTRL]["devices_by_mac"][AP]["radio_table_stats"][0]["cu_total"] = 95
    for _ in range(16):
        p._update_ap(apd)
        p.clock[0] += 60
    assert apd.states["configOK"] is False and "util 95%" in apd.states["auditFlags"]


# -- 42: a switch upgrading does not turn every port off ----------------------

def test_f42_ports_keep_their_states_while_the_switch_restarts(monkeypatch):
    port = w2.dev(31, "unifiPort", SW, {"unifi_controller": str(CTRL), "portIdx": "1"},
                  states={"linkState": "up", "onOffState": True})
    row = copy.deepcopy(w2.ROW)
    p = rig(monkeypatch, port, devices=[row])
    p.port_devices = {31: CTRL}
    row["state"] = 4                                 # upgrading
    p._update_port(port)
    assert port.states["onOffState"] is True and port.states["linkState"] == "up"
    assert "last reading kept" in port.states["portSummary"]
    p.clock[0] += p.ap_offline_grace_secs + 1
    p._update_port(port)
    assert port.states["onOffState"] is False and port.states["linkState"] == "unknown"
    assert not p._fire_event.called


# -- 44: notifications in sentences, wording from what was refused -------------

def test_f44_the_sign_in_alert_names_what_was_refused():
    key = MOD.UniFiLoginRefused(401, api_key=True)
    pw = MOD.UniFiLoginRefused(401)
    locked = MOD.UniFiLoginRefused(429)
    t1, b1 = MOD.login_refused_words("Home", key, "5 minutes")
    t2, b2 = MOD.login_refused_words("Home", pw, "5 minutes")
    t3, b3 = MOD.login_refused_words("Home", locked, "5 minutes")
    assert "API key" in t1 and "password" not in b1
    assert "password" in b2
    assert "locking out" in t3 and "password" not in b3
    for text in (t1, b1, t2, b2, t3, b3):
        assert text.isascii() and "|" not in text and "=" not in text
    for body in (b1, b2, b3):
        assert body.endswith(".")


def test_f44_the_audit_menu_says_shared_channels_in_words(monkeypatch):
    p = rig(monkeypatch)
    p.controllers[CTRL]["ch24"] = {"6": 3, "11": 4, "1": 1}
    p.menu_run_audit()
    line = [i for i in infos(p) if "shared by more than two" in i][0]
    assert "{" not in line and "channel 6 by 3 access points and channel 11 by 4" in line


# -- 46: decimals are read, not replaced by the default ------------------------

def test_f46_as_int_reads_decimals_and_refuses_junk():
    assert MOD._as_int("70.5", 0) == 70 or MOD._as_int("70.5", 0) == 71
    assert MOD._as_int(12.0, 0) == 12
    assert MOD._as_int("nan", 5) == 5 and MOD._as_int("inf", 5) == 5
    assert MOD._as_int(None, 5) == 5 and MOD._as_int("", 5) == 5
    assert MOD._as_float("inf", 1.0) == 1.0


# -- 55: the access point and client dialogs are checked ----------------------

def test_f55_the_client_dialog_needs_a_controller_and_refuses_a_duplicate(monkeypatch):
    existing = w2.dev(40, "unifiClient", PHONE, {"unifi_controller": str(CTRL)}, name="Phone")
    p = rig(monkeypatch, existing)
    ok, _v, errs = p.validateDeviceConfigUi({"unifi_controller": "", "address": ""},
                                            "unifiClient", 0)
    assert not ok and "unifi_controller" in errs and "address" in errs
    ok, _v, errs = p.validateDeviceConfigUi({"unifi_controller": str(CTRL), "address": PHONE},
                                            "unifiClient", 0)
    assert not ok and "Phone" in errs["showAlertText"]
    assert p.validateDeviceConfigUi({"unifi_controller": str(CTRL), "address": PHONE},
                                    "unifiClient", 40) == (True, {"unifi_controller": str(CTRL),
                                                                  "address": PHONE})
    assert p.validateDeviceConfigUi({"unifi_controller": str(CTRL), "address": AP},
                                    "unifiAP", 0)[0] is True


def test_f55_the_lists_use_the_only_controller_and_keep_the_saved_mac(monkeypatch):
    saved = w2.dev(40, "unifiClient", "aa:bb:cc:00:00:77",
                   {"unifi_controller": str(CTRL), "address": "aa:bb:cc:00:00:77"})
    p = rig(monkeypatch, saved, clients=[{"mac": PHONE, "name": "Phone"}])
    assert p.get_client_list(valuesDict=None) == [(PHONE, "Phone")]
    items = p.get_client_list(valuesDict={}, targetId=40)
    assert ("aa:bb:cc:00:00:77", "aa:bb:cc:00:00:77 (not listed now)") in items
    assert [m for m, _l in p.get_ap_list(valuesDict=None)] == [AP]


# -- 57: the trigger names say they run at every check ------------------------

def test_f57_the_repeating_events_say_so():
    names = {e.get("id"): e.findtext("Name") for e in _xml("Events.xml").iter("Event")}
    for event_id in ("clientLowSatisfaction", "controllerUnreachable", "wlanDegraded"):
        assert "every check" in names[event_id]
    assert "Became" not in names["controllerUnreachable"]
    assert "Dropped" not in names["clientLowSatisfaction"]


# -- 59: Send Status Request is offered and does something ---------------------

def test_f59_status_request_is_switched_on_for_the_sensor_types(monkeypatch):
    for device in _xml("Devices.xml").iter("Device"):
        if device.get("type") != "sensor":
            continue
        field = [f for f in device.iter("Field") if f.get("id") == "SupportsStatusRequest"][0]
        assert field.get("defaultValue") == "true", device.get("id")
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL),
                                     "SupportsStatusRequest": False})
    replaced = []
    apd.replacePluginPropsOnServer = lambda props: replaced.append(dict(props))
    p = rig(monkeypatch, apd)
    p._keep_churn_out_of_sql_logger = lambda d: None
    p.deviceStartComm(apd)
    assert replaced and replaced[-1]["SupportsStatusRequest"] is True
    p.next_update = 999.0
    action = types.SimpleNamespace(sensorAction=MOD.indigo.kSensorAction.RequestStatus)
    p.actionControlSensor(action, apd)
    assert p.next_update == 0.0


# -- 61: the Configure dialog refuses numbers it cannot use -------------------

def test_f61_the_settings_dialog_refuses_bad_numbers():
    p = base.plugin()
    ok, _v, errs = p.validatePrefsConfigUi({"updateFrequency": "inf", "utilWarnPct": "50%",
                                            "satisfactionWarn": "80", "awayMinutes": "1",
                                            "apOfflineGraceMinutes": "3"})
    assert not ok
    assert {"updateFrequency", "utilWarnPct", "awayMinutes"} <= set(errs)
    values = {"updateFrequency": "60", "utilWarnPct": "65.0", "satisfactionWarn": "80",
              "awayMinutes": "10", "apOfflineGraceMinutes": "0"}
    ok, cleaned = p.validatePrefsConfigUi(values)
    assert ok and cleaned["utilWarnPct"] == "65"


def test_f61_a_bad_saved_number_is_replaced_with_a_warning():
    p = base.plugin()
    p._read_settings({"updateFrequency": "inf", "utilWarnPct": "50%"})
    assert p.update_frequency == 60.0 and p.util_warn == 70
    said = warnings(p)
    assert any("Update frequency" in w for w in said) and any("Utilisation" in w for w in said)


# -- 65: the Pushover helper itself --------------------------------------------

def _pushover_rig(monkeypatch, enabled=True, raises=False):
    p = base.plugin()
    p._pushover = MOD.Plugin._pushover.__get__(p)
    p.pushover_alerts = True
    clock = [1000.0]
    p._now = lambda: clock[0]
    po = MagicMock()
    po.isEnabled.return_value = enabled
    if raises:
        po.executeAction.side_effect = RuntimeError("down")
    server = types.SimpleNamespace(getPlugin=lambda pid: po)
    monkeypatch.setattr(MOD.indigo, "server", server)
    return p, po, clock


def test_f65_pushover_off_sends_nothing(monkeypatch):
    p, po, clock = _pushover_rig(monkeypatch)
    p.pushover_alerts = False
    assert p._pushover("k", "Title", "Body.") is False and not po.executeAction.called


def test_f65_pushover_waits_half_an_hour_per_key(monkeypatch):
    p, po, clock = _pushover_rig(monkeypatch)
    monkeypatch.setattr(MOD, "PUSHOVER_USER_TOKEN", "")
    assert p._pushover("k", "Title", "Body.")
    clock[0] += 600
    assert not p._pushover("k", "Title", "Body.")
    assert p._pushover("other", "Title", "Body."), "another key is not held"
    clock[0] += 1260
    assert p._pushover("k", "Title", "Body.")
    props = po.executeAction.call_args.kwargs["props"]
    assert all(isinstance(v, str) for v in props.values()) and "msgUser" not in props
    assert props["msgSound"] == "vibrate"


def test_f65_a_failed_send_does_not_start_the_wait(monkeypatch):
    p, po, clock = _pushover_rig(monkeypatch, enabled=False)
    assert not p._pushover("k", "Title", "Body.")
    po.isEnabled.return_value = True
    clock[0] += 60
    assert p._pushover("k", "Title", "Body."), "the alert that could not go did not hold this one"
    p2, po2, clock2 = _pushover_rig(monkeypatch, raises=True)
    assert not p2._pushover("k", "Title", "Body.")
    po2.executeAction.side_effect = None
    assert p2._pushover("k", "Title", "Body.")


def test_f65_the_user_key_goes_in_when_set(monkeypatch):
    p, po, clock = _pushover_rig(monkeypatch)
    monkeypatch.setattr(MOD, "PUSHOVER_USER_TOKEN", "u-test")
    p._pushover("k", "Title", "Body.")
    assert po.executeAction.call_args.kwargs["props"]["msgUser"] == "u-test"


# -- 69: tests never see the real settings file or the network ----------------

def test_f69_the_settings_file_is_blank_under_test():
    import IndigoSecrets
    assert IndigoSecrets.UNIFI_HOST == "" and IndigoSecrets.UNIFI_PASSWORD == ""
    assert MOD.UNIFI_HOST == "" and MOD.UNIFI_PASSWORD == "" and MOD.UNIFI_API_KEY == ""


def test_f69_a_test_cannot_open_a_network_connection():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(AssertionError):
            s.connect(("192.0.2.1", 443))
    finally:
        s.close()


# -- 80: the command limits survive a restart ---------------------------------

def test_f80_the_limits_are_saved_and_read_back(monkeypatch, tmp_path):
    server = types.SimpleNamespace(getInstallFolderPath=lambda: str(tmp_path))
    monkeypatch.setattr(MOD.indigo, "server", server)
    p = base.plugin()
    p.pluginId = "com.clives.indigoplugin.unifihealth"
    p._now = lambda: 100000.0
    p.poe_requests = {("aa:bb", 3): [99000.0, 1.0]}
    p.poe_refused_at = {("aa:bb", 3): 99500.0}
    p._reg("client_cmd_at")[(PHONE, "block")] = 99900.0
    p._save_limits()
    q = base.plugin()
    q.pluginId = p.pluginId
    q._now = lambda: 100100.0
    q.poe_requests, q.poe_refused_at = {}, {}
    q._load_limits()
    assert q.poe_requests == {("aa:bb", 3): [99000.0]}, "a day-old request is dropped"
    assert q.poe_refused_at == {("aa:bb", 3): 99500.0}
    assert q._reg("client_cmd_at") == {(PHONE, "block"): 99900.0}


# -- 88: offline access points and radios that are off are not counted -------

def test_f88_offline_aps_and_radios_off_are_left_out_of_the_roll_ups(monkeypatch):
    busy_off = ap_row(mac="aa:bb:cc:00:00:02", state=0)
    busy_off["radio_table_stats"][0]["cu_total"] = 99
    radio_off = ap_row(mac="aa:bb:cc:00:00:03")
    radio_off["radio_table"][1]["tx_power_mode"] = "disabled"
    radio_off["radio_table_stats"][1]["cu_total"] = 98
    quiet = ap_row()
    p = rig(monkeypatch)
    ctrl = MOD.indigo.devices[CTRL]
    polling(p, ctrl, Session(devices=[quiet, busy_off, radio_off]))
    p._poll_controller(ctrl)
    assert ctrl.states["worstApUtilisation"] == 20
    assert MOD.count_24ghz_channels([quiet, busy_off]) == {"6": 1}


# -- 93: a duplicate switch is refused with its own words ---------------------

def test_f93_a_duplicate_switch_is_told_so(monkeypatch):
    existing = w2.dev(30, "unifiSwitch", SW, {"unifi_controller": str(CTRL)}, name="Rack")
    p = rig(monkeypatch, existing)
    ok, _v, errs = p.validateDeviceConfigUi({"unifi_controller": str(CTRL), "address": SW},
                                            "unifiSwitch", 0)
    assert not ok and "Rack" in errs["showAlertText"]
    assert "missing" not in errs["showAlertText"]


# -- 95: blocked can say 'not known' ------------------------------------------

def test_f95_blocked_known_tells_never_read_from_not_blocked(monkeypatch):
    phone = w2.dev(40, "unifiClient", PHONE, {"unifi_controller": str(CTRL)},
                   states={"blocked": False, "blockedKnown": False})
    p = rig(monkeypatch, phone, clients=[{"mac": PHONE, "signal": -50}])
    p.client_devices = {40: CTRL}
    p._update_client(phone)
    assert phone.states["blockedKnown"] is False
    p.controllers[CTRL]["known_clients"] = {PHONE: {"mac": PHONE, "blocked": False}}
    p._update_client(phone)
    assert phone.states["blockedKnown"] is True and phone.states["blocked"] is False
    states = {s.get("id") for d in _xml("Devices.xml").iter("Device")
              if d.get("id") == "unifiClient" for s in d.iter("State")}
    assert "blockedKnown" in states


# -- 96: a host and an API key count as settings ------------------------------

def test_f96_a_host_and_a_key_are_enough_to_make_the_controller(monkeypatch):
    p = base.plugin()
    monkeypatch.setattr(MOD, "UNIFI_HOST", "192.0.2.1")
    monkeypatch.setattr(MOD, "UNIFI_USERNAME", "")
    monkeypatch.setattr(MOD, "UNIFI_PASSWORD", "")
    monkeypatch.setattr(MOD, "UNIFI_API_KEY", "k")
    assert p._have_creds()
    monkeypatch.setattr(MOD, "UNIFI_API_KEY", "")
    assert not p._have_creds()


def test_f96_the_grace_setting_names_switches_too():
    label = [f for f in _xml("PluginConfig.xml").iter("Field")
             if f.get("id") == "apOfflineGraceMinutes"][0].findtext("Label")
    assert "switch" in label


# -- 100: the version history matches the plugin version ----------------------

def test_f100_the_newest_changelog_entry_is_this_version():
    import plistlib
    with open(os.path.join(ROOT, "UniFiHealth.indigoPlugin", "Contents", "Info.plist"), "rb") as f:
        version = plistlib.load(f)["PluginVersion"]
    with open(os.path.join(ROOT, "docs", "changelog.md"), encoding="utf-8") as f:
        headings = re.findall(r"^## (\d+\.\d+\.\d+)\b", f.read(), re.M)
    assert headings, "docs/changelog.md has no '## x.y.z' entry"
    assert headings[0] == version


# -- an access point's client count is what its own radios hold ---------------

def _one_ap(monkeypatch, row, states=None):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)}, states=states or {})
    p = rig(monkeypatch, apd, devices=[row])
    p.ap_devices = {20: CTRL}
    p._update_ap(apd)
    return apd


def test_ap_client_count_leaves_out_what_a_router_has_on_cables(monkeypatch):
    stats = [{"radio": "ng", "channel": 6, "num_sta": 11},
             {"radio": "na", "channel": 36, "num_sta": 2},
             {"radio": "6e", "channel": 5, "num_sta": None},
             {"radio": "scan", "num_sta": 9}]
    apd = _one_ap(monkeypatch, ap_row(num_sta=74, radio_table_stats=stats))
    assert apd.states["numClients"] == 13


def test_ap_client_count_is_not_written_when_no_radio_reports_one(monkeypatch):
    apd = _one_ap(monkeypatch, ap_row(num_sta=5, radio_table_stats=None),
                  states={"numClients": 3})
    assert apd.states["numClients"] == 3
    assert apd.states["onOffState"] is True


def test_ap_with_idle_radios_reads_nought_clients(monkeypatch):
    stats = [{"radio": "ng", "num_sta": 0}, {"radio": "na", "num_sta": 0}]
    apd = _one_ap(monkeypatch, ap_row(num_sta=4, radio_table_stats=stats),
                  states={"numClients": 3})
    assert apd.states["numClients"] == 0


def test_ap_client_count_counts_two_radios_on_one_band(monkeypatch):
    stats = [{"radio": "ng", "num_sta": 3},
             {"radio": "na", "num_sta": 5},
             {"radio": "na", "num_sta": 7}]
    apd = _one_ap(monkeypatch, ap_row(num_sta=15, radio_table_stats=stats))
    assert apd.states["numClients"] == 15


def test_ap_client_count_includes_the_6_ghz_radio(monkeypatch):
    stats = [{"radio": "ng", "num_sta": 7}, {"radio": "na", "num_sta": 8},
             {"radio": "6e", "num_sta": 3}]
    apd = _one_ap(monkeypatch, ap_row(num_sta=20, radio_table_stats=stats))
    assert apd.states["numClients"] == 18


# -- the weakest connection is a Wi-Fi device's, never an invented 100 --------

def _polled(monkeypatch, clients):
    p = rig(monkeypatch)
    ctrl = MOD.indigo.devices[CTRL]
    polling(p, ctrl, Session(clients=clients))
    p._poll_controller(ctrl)
    return ctrl


def _client(n, sat, wired=False):
    return {"mac": "aa:bb:cc:00:01:%02d" % n, "name": "Thing %d" % n,
            "satisfaction": sat, "is_wired": wired}


def test_weakest_satisfaction_ignores_devices_on_cables(monkeypatch):
    ctrl = _polled(monkeypatch, [_client(1, 75, wired=True), _client(2, -1),
                                 _client(3, 99), _client(4, 88)])
    assert ctrl.states["worstClientSatisfaction"] == 88
    listed = json.loads(ctrl.states["worstClientsJson"])
    assert [w["sat"] for w in listed] == [88, 99], "a score of -1 is no score"


def test_weakest_satisfaction_of_nought_is_a_score(monkeypatch):
    ctrl = _polled(monkeypatch, [_client(1, 90), _client(2, 0)])
    assert ctrl.states["worstClientSatisfaction"] == 0


def test_weakest_satisfaction_is_not_written_when_no_wifi_device_has_a_score(monkeypatch):
    ctrl = _polled(monkeypatch, [_client(1, 75, wired=True), _client(2, None), _client(3, -1)])
    assert ctrl.states["status"] == "Connected"
    assert "worstClientSatisfaction" not in ctrl.states


def test_weakest_list_keeps_nought_and_sorts_as_numbers(monkeypatch):
    ctrl = _polled(monkeypatch, [_client(1, 100), _client(2, 9), _client(3, 88), _client(4, 0)])
    listed = json.loads(ctrl.states["worstClientsJson"])
    assert [w["sat"] for w in listed] == [0, 9, 88, 100]


def test_weakest_satisfaction_counts_a_client_with_no_wired_flag(monkeypatch):
    client = _client(1, 80)
    del client["is_wired"]
    ctrl = _polled(monkeypatch, [client, _client(2, 90)])
    assert ctrl.states["worstClientSatisfaction"] == 80


def test_ap_client_count_is_not_written_when_radio_rows_have_no_count(monkeypatch):
    apd = _one_ap(monkeypatch, ap_row(num_sta=5, radio_table_stats=[{"radio": "ng"}, {"radio": "na"}]),
                  states={"numClients": 3})
    assert apd.states["numClients"] == 3
