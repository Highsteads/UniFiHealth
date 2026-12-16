#! /usr/bin/env python3
# -*- coding: utf-8 -*-
# Filename:    test_review_w3_2026_12_16.py
# Description: Deep review 16-12-2026, batch w3 (the leftovers after the two
#              fix batches): a read error from the controller is a failed
#              check and never an empty list (finding 12, plugin side), a port
#              device pointed at another port forgets the old link (31), the
#              Minimum RSSI menu items (60), the action dialogs' plain-word
#              refusals (93), and every bundle source is ASCII (45). Reply
#              shapes are the ones the w1 suite uses ({"meta": {"rc": ...},
#              "data": [...]}, recorded from the house UDR7); the error reply
#              api.err.NoSiteContext comes from aiounifi (MIT), not from a
#              controller here.
# Author:      CliveS & Claude Opus 5.5
# Date:        16-12-2026
# Version:     1.0

import copy
import glob
import os
import types
import xml.etree.ElementTree as ET
from unittest.mock import MagicMock

import pytest

import test_guide_faults as base
import test_review_w1_2026_12_16 as w1
import test_review_w2_2026_12_16 as w2r
import test_wave2_plugin as w2

MOD = base.MOD
API = w1.API
SERVER = base.SERVER
BUNDLE = os.path.dirname(os.path.dirname(SERVER))
CTRL = w2.CTRL
SW = w2.SW
AP = w2r.AP
PHONE = w2.PHONE


# -- finding 12 (plugin side): an error answer is a failed check -------------

def _bad_answer_poll(monkeypatch, answers):
    apd = w2.dev(20, "unifiAP", AP, {"unifi_controller": str(CTRL)})
    p = w2r.rig(monkeypatch, apd)
    p.ap_devices = {20: CTRL}
    p.pluginPrefs["autoRemoveAPs"] = True
    p.pluginPrefs["autoCreateAPs"] = False
    delete = MagicMock()
    monkeypatch.setattr(MOD.indigo, "device", types.SimpleNamespace(delete=delete),
                        raising=False)
    reaped = []
    p._reap_removed_aps = lambda cid, macs: reaped.append(("ap", set(macs)))
    p._reap_removed_switches = lambda cid, macs: reaped.append(("switch", set(macs)))
    replies = {"stat/device": w1.ok([w2r.ap_row()]), "stat/sta": w1.ok([]),
               "stat/health": w1.ok([{"subsystem": "wlan", "status": "ok"}])}
    replies.update(answers)
    session, net = w1.api(monkeypatch, dict(w1.LOGIN, **replies))
    ctrl = MOD.indigo.devices[CTRL]
    ctrl.states["status"] = "Connected"
    w2r.polling(p, ctrl, session)
    before = copy.deepcopy(p.controllers[CTRL]["devices_by_mac"])
    for _ in range(MOD.AP_REMOVE_GRACE_POLLS + 1):
        p._poll_controller(ctrl)
        p.clock[0] += MOD.AP_REMOVE_GRACE_SECONDS
    return p, ctrl, delete, reaped, before


@pytest.mark.parametrize("answers", [
    {"stat/device": w1.Reply(200, {"meta": {"rc": "error", "msg": "api.err.NoSiteContext"},
                                   "data": []})},
    {"stat/device": w1.Reply(200, {"meta": {"rc": "ok"}})},
    {"stat/device": w1.ok([]),
     "stat/sta": w1.Reply(200, {"meta": {"rc": "error", "msg": "api.err.NoPermission"},
                                "data": []})},
])
def test_w3_an_error_answer_is_a_failed_check_and_nothing_is_reaped(monkeypatch, answers):
    p, ctrl, delete, reaped, before = _bad_answer_poll(monkeypatch, answers)
    cache = p.controllers[CTRL]
    assert cache["poll_ok"] is False
    assert cache["fails"] == MOD.AP_REMOVE_GRACE_POLLS + 1
    assert ctrl.states["status"] == "Unreachable"
    assert reaped == [] and not delete.called
    assert cache["devices_by_mac"] == before, "the last good list is kept, never emptied"


def test_w3_a_good_answer_after_the_errors_is_used(monkeypatch):
    """The control case: the same rig with a good answer does reach the reap,
    so the test above fails for the right reason."""
    p, ctrl, delete, reaped, before = _bad_answer_poll(monkeypatch, {})
    assert p.controllers[CTRL]["poll_ok"] is True
    assert ("ap", {AP}) in reaped


# -- finding 31: a port device pointed at another port ---------------------

def _port_rig(monkeypatch, link_up_on_2):
    port = w2.dev(31, "unifiPort", SW, {"unifi_controller": str(CTRL), "portIdx": "1"})
    p = w2.plugin(monkeypatch, port)
    p.port_devices = {31: CTRL}
    row = p.controllers[CTRL]["devices_by_mac"][SW]
    row["port_table"][0]["up"] = True
    two = next(pt for pt in row["port_table"] if pt.get("port_idx") == 2)
    two["up"] = link_up_on_2
    return p, port


@pytest.mark.parametrize("link_up_on_2", [False, True])
def test_w3_a_port_moved_to_another_port_fires_no_link_trigger(monkeypatch, link_up_on_2):
    p, port = _port_rig(monkeypatch, link_up_on_2)
    p._update_port(port)
    assert port.states["linkState"] == "up" and not p._fire_event.called
    port.pluginProps["portIdx"] = "2"            # the user re-points it in its dialog
    p._update_port(port)
    assert port.states["linkState"] == ("up" if link_up_on_2 else "down")
    assert not p._fire_event.called, "the old port's link is not compared with the new one"
    # A real change on the new port still fires.
    row = p.controllers[CTRL]["devices_by_mac"][SW]
    two = next(pt for pt in row["port_table"] if pt.get("port_idx") == 2)
    two["up"] = not link_up_on_2
    p._update_port(port)
    assert p._fire_event.call_count == 1


def test_w3_a_restarted_port_device_on_a_new_port_starts_unknown(monkeypatch):
    p, port = _port_rig(monkeypatch, False)
    p._update_port(port)
    port.pluginProps["portIdx"] = "2"
    p._note_unproven = lambda kind: None
    p.deviceStartComm(port)
    assert port.states["linkState"] == "unknown"
    p._update_port(port)
    assert port.states["linkState"] == "down" and not p._fire_event.called


def test_w3_a_restart_on_the_same_port_keeps_its_link(monkeypatch):
    p, port = _port_rig(monkeypatch, False)
    p._update_port(port)
    p._note_unproven = lambda kind: None
    p.deviceStartComm(port)
    assert port.states["linkState"] == "up"
    p.controllers[CTRL]["devices_by_mac"][SW]["port_table"][0]["up"] = False
    p._update_port(port)
    p._fire_event.assert_called_once_with("portLinkLost", 31)


# -- finding 60: the Minimum RSSI menu items --------------------------------

def _menu(item_id):
    root = ET.parse(os.path.join(SERVER, "MenuItems.xml")).getroot()
    return next(m for m in root.iter("MenuItem") if m.get("id") == item_id)


@pytest.mark.parametrize("item_id", ["previewMinRssi", "applyMinRssi"])
def test_w3_the_min_rssi_items_choose_a_controller_and_state_the_range(item_id):
    item = _menu(item_id)
    fields = {f.get("id"): f for f in item.iter("Field")}
    ctrl = fields["unifi_controller"]
    assert ctrl.get("type") == "menu" and ctrl.get("defaultValue") == "0"
    method = ctrl.find("List").get("method")
    assert hasattr(MOD.Plugin, method)
    label = fields["minRssi"].find("Label").text
    assert f"{API.MIN_RSSI_LOWEST} to {API.MIN_RSSI_HIGHEST} dBm" in label


def test_w3_apply_min_rssi_is_a_dry_run_unless_untick():
    fields = {f.get("id"): f for f in _menu("applyMinRssi").iter("Field")}
    assert fields["dryRun"].get("defaultValue") == "true"


def test_w3_the_controller_list_offers_every_controller_first(monkeypatch):
    p = w2.plugin(monkeypatch)
    items = p.get_controller_list_or_every()
    assert items[0] == ("0", "Every controller")
    assert (str(CTRL), "UniFi Controller") in items[1:]


def test_w3_every_controller_means_every_controller(monkeypatch):
    p = w2.plugin(monkeypatch)
    one = MOD.indigo.devices[CTRL]
    two = w2.dev(8, "unifiController", name="Second")
    MOD.indigo.devices.d[8] = two
    p._each_controller = lambda: iter([(one, "s1"), (two, "s2")])
    assert [d.id for d, _s in p._min_rssi_controllers({"unifi_controller": "0"})] == [CTRL, 8]
    assert [d.id for d, _s in p._min_rssi_controllers({"unifi_controller": "8"})] == [8]


# -- finding 93: plain-word refusals in the action dialogs -------------------

def test_w3_a_poe_dialog_refusal_carries_an_alert(monkeypatch):
    p = w2.plugin(monkeypatch)
    ok, _vals, errors = p.validateActionConfigUi({"unifi_controller": str(CTRL),
                                                  "poeDevice": "", "portIdx": ""},
                                                 "powerCyclePoePort", 0)
    assert not ok
    assert errors["poeDevice"] == "Choose the switch or gateway."
    assert errors["showAlertText"] == "Choose the switch or gateway."


@pytest.mark.parametrize("type_id", ["blockClient", "unblockClient", "reconnectClient"])
def test_w3_client_actions_need_a_client_device_with_a_mac(monkeypatch, type_id):
    good = w2.dev(40, "unifiClient", PHONE, {"unifi_controller": str(CTRL)}, name="Phone")
    bad = w2.dev(41, "unifiClient", "not a mac", {"unifi_controller": str(CTRL)},
                 name="Broken")
    port = w2.dev(31, "unifiPort", SW, {"unifi_controller": str(CTRL), "portIdx": "1"})
    p = w2.plugin(monkeypatch, good, bad, port)
    assert p.validateActionConfigUi({}, type_id, 40) == (True, {})
    for dev_id, words in ((41, "Broken has no valid MAC address"),
                          (31, "Choose a UniFi WiFi Client device"),
                          (0, "Choose a UniFi WiFi Client device")):
        ok, _vals, errors = p.validateActionConfigUi({}, type_id, dev_id)
        assert not ok and words in errors["showAlertText"]


def test_w3_power_cycle_this_port_needs_a_port_device_with_a_port(monkeypatch):
    good = w2.dev(31, "unifiPort", SW, {"unifi_controller": str(CTRL), "portIdx": "1"})
    no_port = w2.dev(32, "unifiPort", SW, {"unifi_controller": str(CTRL)}, name="No Port")
    no_switch = w2.dev(33, "unifiPort", "", {"unifi_controller": str(CTRL), "portIdx": "1"},
                       name="No Switch")
    p = w2.plugin(monkeypatch, good, no_port, no_switch)
    assert p.validateActionConfigUi({}, "powerCycleThisPort", 31)[0] is True
    for dev_id, words in ((32, "No Port has no port chosen"),
                          (33, "No Switch has no switch chosen"),
                          (0, "Choose a UniFi Port device")):
        ok, _vals, errors = p.validateActionConfigUi({}, "powerCycleThisPort", dev_id)
        assert not ok and words in errors["showAlertText"]


def test_w3_a_bad_custom_power_carries_an_alert(monkeypatch):
    p = w2.plugin(monkeypatch)
    ok, _vals, errors = p.validateActionConfigUi({"powerMode": "custom", "customDbm": "40"},
                                                 "setApTxPower", 0)
    assert not ok and errors["showAlertText"] == errors["customDbm"]


# -- finding 45: every bundle source is ASCII --------------------------------

def _bundle_sources():
    files = []
    for ext in ("py", "xml", "plist"):
        files += glob.glob(os.path.join(BUNDLE, "**", f"*.{ext}"), recursive=True)
    # plugin_utils.py is the estate's shared file, kept byte-identical in every
    # bundle; its dashes are put right for the whole estate at once, not here.
    return sorted(f for f in files
                  if "/Packages/" not in f and os.path.basename(f) != "plugin_utils.py")


def test_w3_the_bundle_has_python_and_xml_files_to_check():
    names = {os.path.basename(f) for f in _bundle_sources()}
    assert {"plugin.py", "unifi_api.py", "Devices.xml", "MenuItems.xml"} <= names


@pytest.mark.parametrize("path", _bundle_sources(), ids=os.path.basename)
def test_w3_every_bundle_source_is_ascii(path):
    with open(path, "rb") as f:
        data = f.read()
    bad = [(n + 1, line) for n, line in enumerate(data.split(b"\n")) if any(b > 127 for b in line)]
    assert not bad, f"{os.path.basename(path)} has non-ASCII on line {bad[0][0]}"
