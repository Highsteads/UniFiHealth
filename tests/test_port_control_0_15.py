#! /usr/bin/env python3
# -*- coding: utf-8 -*-
# Filename:    test_port_control_0_15.py
# Description: UniFi Health 0.15.0: Turn Port Off, Turn Port On and Set PoE
#              Mode. The one-port change to port_overrides (every other entry
#              and key untouched, byte for byte), every refusal, the PoE modes a
#              port offers, the read-back words, a lost reply, Never change the
#              network and the ten-minute wait; plus two items left from the
#              audit of 0.14.0 (an LED action on a gateway device; a known
#              client's return with a Client Joined trigger that does not want
#              it).
#              The switch row is tests/fixtures/us8_60w_port_record_2026-12-17.json,
#              cut down from the house's own US-8-60W record (see its _source).
#              Rows marked SYNTHETIC below are made up for one test and say so;
#              the poe_caps 7 and 8 values are aiounifi's documented ones (MIT).
# Author:      CliveS & Claude Opus 5.5
# Date:        17-12-2026
# Version:     1.0

import copy
import json
import os
import xml.etree.ElementTree as ET

import pytest

import test_guide_faults as base
import test_v014_api as apitest
from test_v014_plugin import rig, Trig, CTRL, GWROW, WIFI, errors
from test_wave2_plugin import dev

MOD = base.MOD
SERVER = base.SERVER
import port_control as PC   # noqa: E402
import switch_ports as SP   # noqa: E402
from unifi_api import WriteResult   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "fixtures", "us8_60w_port_record_2026-12-17.json"), encoding="utf-8") as _f:
    US8 = json.load(_f)
US8.pop("_source")
SWMAC = US8["mac"]
UPMAC = US8["uplink"]["uplink_mac"]            # the switch it hangs from
DOWNMAC = "02:00:00:00:a0:02"                  # what the record shows on port 2
ME = "02:00:00:00:99:01"


def row(**changes):
    r = copy.deepcopy(US8)
    r.update(changes)
    return r


def port(r, idx):
    return next(p for p in r["port_table"] if p["port_idx"] == idx)


def devices(*extra):
    """The US-8-60W, and a SYNTHETIC gateway it reaches the internet through."""
    gw = {"mac": UPMAC, "type": "udm", "name": "Router", "ip": "192.168.1.1", "state": 1}
    out = {SWMAC: row(), UPMAC: gw}
    for r in extra:
        out[r["mac"]] = r
    return out


def me_on(port_idx=3, sw=SWMAC):
    """SYNTHETIC: this Mac, wired to the switch."""
    return {ME: {"mac": ME, "ip": "192.168.1.160", "is_wired": True, "sw_mac": sw, "sw_port": port_idx}}


def refuse(r, idx, op, mode=None, devs=None, clients=None, mine=(ME,), host="192.168.1.1"):
    return PC.change_refusal(r, idx, op, mode, devs if devs is not None else devices(),
                             clients if clients is not None else me_on(),
                             mine, (), host)


# ===== the PoE modes a port offers ==========================================

def test_poe_options_follow_port_poe_and_poe_caps():
    r = row()
    assert PC.poe_options(port(r, 1)) == []                    # PoE in, not out
    assert [m for m, _l in PC.poe_options(port(r, 5))] == ["off", "auto"]   # caps 1, measured
    assert [m for m, _l in PC.poe_options(dict(port(r, 5), poe_caps=7))] == ["off", "auto", "pasv24"]
    assert [m for m, _l in PC.poe_options(dict(port(r, 5), poe_caps=8))] == ["off"]
    assert [m for m, _l in PC.poe_options(dict(port(r, 5), poe_caps=35))] == ["off", "auto"]
    no_caps = dict(port(r, 5))
    no_caps.pop("poe_caps")
    assert [m for m, _l in PC.poe_options(no_caps)] == ["off", "auto"]


def test_passive_24v_is_refused_where_the_port_does_not_offer_it():
    why = refuse(row(), 5, "poe", "pasv24")
    assert "does not offer passive 24 V" in why and "off and automatic" in why
    assert refuse(row(), 1, "poe", "off") == "port 1 cannot supply power over the network cable"


# ===== the one-port change ==================================================

def other_entry():
    """SYNTHETIC: a second override with keys the plugin must never touch."""
    return {"port_idx": 3, "name": "Camera", "forward": "customize", "native_networkconf_id": "n3",
            "excluded_networkconf_ids": ["a", "b"], "tagged_vlan_mgmt": "custom", "poe_mode": "auto",
            "portconf_id": "p3", "stormctrl_bcast_enabled": True}


def test_a_poe_change_touches_only_the_poe_mode_of_that_port():
    r = row(port_overrides=US8["port_overrides"] + [other_entry()])
    before = json.dumps(r["port_overrides"], sort_keys=True)
    new, why = PC.build_overrides(r, 7, "poe", "auto")
    assert why == ""
    assert json.dumps(r["port_overrides"], sort_keys=True) == before     # the row is not changed
    assert len(new) == 2
    assert json.dumps(new[1], sort_keys=True) == json.dumps(other_entry(), sort_keys=True)
    seven = dict(US8["port_overrides"][0], poe_mode="auto")
    assert json.dumps(new[0], sort_keys=True) == json.dumps(seven, sort_keys=True)
    assert new[0]["forward"] == "all" and new[0]["native_networkconf_id"] == "net-lan-000000000001"


def test_a_port_with_no_entry_gets_one_and_keeps_its_profile():
    r = row()
    port(r, 6)["portconf_id"] = "profile-6"                  # SYNTHETIC profile id
    new, why = PC.build_overrides(r, 6, "poe", "off")
    assert why == ""
    assert new[0] == US8["port_overrides"][0]
    assert new[1] == {"port_idx": 6, "portconf_id": "profile-6", "poe_mode": "off"}
    new, _ = PC.build_overrides(row(), 8, "off")
    assert new[1] == {"port_idx": 8, "port_security_enabled": True}


def test_off_and_on_change_only_port_security_and_never_forward():
    r = row(port_overrides=US8["port_overrides"] + [other_entry()])
    off, _ = PC.build_overrides(r, 7, "off")
    assert off[0] == dict(US8["port_overrides"][0], port_security_enabled=True)
    assert off[1] == other_entry()
    r2 = row(port_overrides=off)
    on, _ = PC.build_overrides(r2, 7, "on")
    assert on[0] == dict(US8["port_overrides"][0], port_security_enabled=False)
    assert on[0]["forward"] == "all"
    assert on[1] == other_entry()


def test_off_and_on_keep_a_custom_forward_and_its_vlans():
    """durosity PR #1 (Ghawken): an Enable Port that writes forward "all" loses
    the port's VLANs. Port 3 here forwards "customize"."""
    r = row(port_overrides=[other_entry()])
    off, _ = PC.build_overrides(r, 3, "off")
    on, _ = PC.build_overrides(row(port_overrides=off), 3, "on")
    for entry in (off[0], on[0]):
        assert {k: v for k, v in entry.items() if k != "port_security_enabled"} == other_entry()
    assert on[0]["forward"] == "customize" and on[0]["excluded_networkconf_ids"] == ["a", "b"]


def test_on_gives_a_blocked_port_the_default_network_back_as_aiounifi_does():
    blocked = {"port_idx": 4, "name": "Spare", "port_security_enabled": True,
               "native_networkconf_id": "", "voice_networkconf_id": "",
               "tagged_vlan_mgmt": "block_all", "forward": "disabled",
               "excluded_networkconf_ids": ["x"]}           # aiounifi's test shape
    r = row(port_overrides=[blocked, other_entry()])
    assert PC.port_enabled(r, 4) is False
    on, _ = PC.build_overrides(r, 4, "on")
    assert on[0] == {"port_idx": 4, "name": "Spare", "port_security_enabled": False,
                     "tagged_vlan_mgmt": "auto"}
    assert on[1] == other_entry()


def test_a_port_on_a_mac_address_list_is_refused():
    r = row(port_overrides=[{"port_idx": 6, "port_security_enabled": True,
                             "port_security_mac_address": ["aa:bb:cc:dd:ee:ff"]}])
    new, why = PC.build_overrides(r, 6, "off")
    assert new is None and "MAC address list" in why
    assert "MAC address list" in refuse(r, 6, "on")
    assert PC.build_overrides(r, 6, "poe", "off")[0] is not None    # PoE does not touch it


def test_a_row_without_a_port_overrides_list_is_refused():
    r = row()
    del r["port_overrides"]
    new, why = PC.build_overrides(r, 6, "poe", "off")
    assert new is None and "without risking the others" in why


def test_port_enabled_reads_every_way_a_port_can_be_off():
    r = row()
    assert PC.port_enabled(r, 6) is True
    assert PC.port_enabled(r, 99) is None
    port(r, 6)["enable"] = False
    assert PC.port_enabled(r, 6) is False
    r = row(port_overrides=[{"port_idx": 6, "forward": "disabled"}])
    assert PC.port_enabled(r, 6) is False
    r = row(port_overrides=[{"port_idx": 6, "port_security_enabled": True}])
    assert PC.port_enabled(r, 6) is False


# ===== refusals ===============================================================

def test_restoring_changes_are_never_refused_for_path_reasons():
    for idx in (1, 2, 6, 7):            # uplink, a switch behind, this Mac's port, a camera
        assert refuse(row(), idx, "on", devs=devices(), clients=me_on(idx)) == ""
    assert refuse(row(), 6, "poe", "auto", clients={}) == ""        # already automatic
    assert refuse(row(), 6, "poe", "off") == ""                      # a camera port, allowed


def test_every_change_on_the_router_is_refused_turning_on_included():
    for op, mode in (("on", None), ("poe", "auto"), ("off", None), ("poe", "off")):
        why = refuse(row(type="udm"), 6, op, mode, clients=me_on(3))
        assert why == ("it is the router (or the controller) itself, and the plugin does not "
                       "change any of its ports")


def behind_6(r):
    """SYNTHETIC: a UniFi access point on port 6, in the downlink table."""
    r["downlink_table"] = [{"mac": DOWNMAC, "port_idx": 6, "speed": 1000}]
    r["lldp_table"] = []
    port(r, 2)["last_connection"]["mac"] = "02:00:00:00:c0:99"
    return r


AP = {"mac": DOWNMAC, "name": "Hall AP", "type": "uap", "state": 1}   # SYNTHETIC


def test_automatic_from_passive_or_passthrough_is_a_cut_and_is_refused():
    r = behind_6(row())
    port(r, 6).update(poe_mode="pasv24", poe_caps=7)               # SYNTHETIC, aiounifi caps
    assert not PC.is_restoring("poe", "auto", r, 6)
    assert "Hall AP (access point) behind it" in refuse(r, 6, "poe", "auto", devs=devices(AP))
    port(r, 6)["poe_mode"] = "passthrough"
    assert "Hall AP" in refuse(r, 6, "poe", "auto", devs=devices(AP))
    # the stored override counts too, even before the switch has applied it
    r = behind_6(row(port_overrides=[{"port_idx": 6, "poe_mode": "pasv24"}]))
    port(r, 6)["poe_caps"] = 7
    assert port(r, 6)["poe_mode"] == "auto"
    assert "Hall AP" in refuse(r, 6, "poe", "auto", devs=devices(AP))
    # no record of the port: the checks run
    assert not PC.is_restoring("poe", "auto", None, 6)
    assert not PC.is_restoring("poe", "auto", row(), 12)


def test_automatic_from_off_is_never_refused_for_path_reasons():
    r = behind_6(row())
    for p in r["port_table"]:
        if p["port_idx"] == 6:
            p["poe_mode"] = "off"
    assert PC.is_restoring("poe", "auto", r, 6)
    assert refuse(r, 6, "poe", "auto", devs=devices(AP), clients=me_on(6)) == ""
    assert refuse(r, 6, "poe", "auto", devs=devices(AP), clients={}) == ""
    # port 7 as the house record shows it: off in the override and on the port
    assert PC.current_poe_modes(row(), 7) == ["off", "off"]
    assert refuse(row(), 7, "poe", "auto", clients=me_on(7)) == ""


def test_a_switch_not_listed_or_not_connected_or_no_port_is_refused():
    assert "does not list" in refuse(None, 6, "off")
    assert "not show it as connected" in refuse(row(state=0), 6, "on")
    assert refuse(row(), None, "off") == "no port was chosen"
    assert refuse(row(), 12, "on") == "it has no port 12"


def test_the_uplink_port_is_refused():
    assert refuse(row(), 1, "off") == "port 1 is this device's own link to the rest of the network"
    assert refuse(row(), 1, "poe", "off") != ""


def test_any_port_on_the_router_is_refused():
    assert "router" in refuse(row(type="udm"), 6, "off")
    assert "router" in refuse(row(ip="192.168.1.1"), 6, "poe", "off")


def test_a_port_with_a_unifi_device_behind_it_is_refused_by_each_source():
    ap = {"mac": DOWNMAC, "name": "Hall AP", "type": "uap", "state": 1}   # SYNTHETIC, no uplink
    # downlink_table and lldp_table, both as the record shows them for port 2
    why = refuse(row(), 2, "off", devs=devices(ap))
    assert "Hall AP (access point) behind it" in why
    r = row(downlink_table=[])
    port(r, 2)["last_connection"]["mac"] = "02:00:00:00:c0:99"
    assert "Hall AP" in refuse(r, 2, "off", devs=devices(ap))          # LLDP alone
    r = row(lldp_table=[])
    port(r, 2)["last_connection"]["mac"] = "02:00:00:00:c0:99"
    assert "Hall AP" in refuse(r, 2, "off", devs=devices(ap))          # downlink table alone
    # the port's last connection (the record's own port 2 shows it there too)
    r = row(downlink_table=[], lldp_table=[])
    assert port(r, 2)["last_connection"]["mac"] == DOWNMAC
    assert "Hall AP" in refuse(r, 2, "off", devs=devices(ap))
    port(r, 2)["last_connection"]["mac"] = "02:00:00:00:c0:99"
    assert refuse(r, 2, "off", devs=devices(ap)) == ""
    # the port's MAC table (aiounifi's field)
    r = row(downlink_table=[], lldp_table=[])
    port(r, 2)["last_connection"]["mac"] = "02:00:00:00:c0:99"
    port(r, 2)["mac_table"] = [{"mac": "02:00:00:00:c0:98"}, {"mac": DOWNMAC}]
    assert "Hall AP" in refuse(r, 2, "off", devs=devices(ap))
    # the device's own uplink
    r = row(downlink_table=[], lldp_table=[])
    port(r, 2)["last_connection"]["mac"] = "02:00:00:00:c0:99"
    ap_up = dict(ap, uplink={"uplink_mac": SWMAC, "uplink_remote_port": 2})
    assert "Hall AP" in refuse(r, 2, "off", devs=devices(ap_up))


def test_lldp_from_a_device_the_controller_does_not_list_is_not_a_refusal():
    """A camera that speaks LLDP is not a switch: only listed devices count."""
    r = row(downlink_table=[])
    assert refuse(r, 2, "off") == ""


def test_this_macs_own_port_and_path_are_refused():
    assert "computer running Indigo reaches the network through port 6" in refuse(
        row(), 6, "off", clients=me_on(6))
    # this Mac on a SYNTHETIC switch that hangs from port 8 of this one: the
    # path check catches it even where nothing marks the switch as behind it
    sw2 = {"mac": "02:00:00:00:5e:02", "type": "usw", "name": "Desk Switch", "state": 1,
           "uplink": {"uplink_mac": SWMAC, "uplink_remote_port": 8}}
    ports, known = PC.ports_on_path(devices(sw2), me_on(1, sw=sw2["mac"]), (ME,), ())
    assert known and (sw2["mac"], 1) in ports and (SWMAC, 8) in ports
    assert "Desk Switch (switch) behind it" in refuse(row(), 8, "off", devs=devices(sw2),
                                                      clients=me_on(1, sw=sw2["mac"]))


def test_this_mac_on_wifi_behind_the_port_is_refused():
    ap = {"mac": "02:00:00:00:a9:01", "type": "uap", "name": "Garage AP", "state": 1,
          "uplink": {"uplink_mac": SWMAC, "uplink_remote_port": 6}}          # SYNTHETIC
    ports, known = PC.ports_on_path({SWMAC: row(), ap["mac"]: ap}, {ME: {"mac": ME, "is_wired": False,
                                    "ap_mac": ap["mac"]}}, (ME,), ())
    assert known and (SWMAC, 6) in ports


def test_an_unknown_switch_port_for_this_mac_refuses_every_port_on_that_switch():
    clients = {ME: {"mac": ME, "is_wired": True, "sw_mac": SWMAC}}
    assert "computer running Indigo" in refuse(row(), 5, "off", clients=clients)


def test_an_unknown_path_for_this_mac_is_refused():
    assert "cannot rule out cutting itself off" in refuse(row(), 6, "off", clients={})
    assert "cannot rule out cutting itself off" in refuse(row(), 6, "off", mine=())


def test_the_controllers_own_port_is_refused():
    ctrl = {"mac": "02:00:00:00:cc:01", "ip": "192.168.1.5", "is_wired": True,
            "sw_mac": SWMAC, "sw_port": 6}                       # SYNTHETIC self-hosted controller
    clients = dict(me_on(3), **{ctrl["mac"]: ctrl})
    assert "controller reaches the network through port 6" in refuse(
        row(), 6, "off", clients=clients, host="192.168.1.5")


def test_a_controller_that_cannot_be_placed_with_no_gateway_listed_is_refused():
    devs = {SWMAC: row()}
    assert "cannot rule out cutting the controller off" in refuse(row(), 6, "off", devs=devs,
                                                                   host="192.168.1.9")
    assert refuse(row(), 6, "off", host="192.168.1.9") == ""     # a gateway is listed


def test_a_camera_port_may_be_cut():
    assert refuse(row(), 6, "off") == ""
    assert refuse(row(), 6, "poe", "off") == ""


# ===== read-back words ======================================================

def test_read_back_says_what_the_controller_shows():
    r = row(port_overrides=[{"port_idx": 6, "port_security_enabled": True}])
    stored, words = PC.read_back(r, 6, "off")
    assert stored and "has stored port 6 turned off, but the port still read on" in words
    port(r, 6)["enable"] = False
    assert PC.read_back(r, 6, "off") == (True, "the controller now shows port 6 turned off")
    assert PC.read_back(row(), 6, "off") == (False, "the controller answered OK, but still holds port 6 on")
    assert PC.read_back(row(), 6, "on") == (True, "the controller now shows port 6 turned on")
    stored, words = PC.read_back(row(), 7, "poe", "off")
    assert stored and words == "the controller now shows PoE on port 7 set to off"
    r = row(port_overrides=[{"port_idx": 6, "poe_mode": "off"}])
    stored, words = PC.read_back(r, 6, "poe", "off")
    assert stored and "still read automatic" in words
    assert PC.read_back(row(), 6, "poe", "off")[0] is False
    assert PC.read_back(None, 6, "on")[0] is False


def test_port_states_carry_port_enabled_and_poe_mode_in_words():
    states = {s["key"]: s["value"] for s in SP.port_states(row(), 7, [])}
    assert states["portEnabled"] is True
    assert states["poeMode"] == "off" and states["poeModeText"] == "off"
    states = {s["key"]: s["value"] for s in SP.port_states(row(), 6, [])}
    assert states["poeModeText"] == "automatic"
    states = {s["key"]: s["value"] for s in SP.port_states(row(), 1, [])}
    assert states["poeModeText"] == "no PoE"
    r = row(port_overrides=[{"port_idx": 6, "port_security_enabled": True}])
    states = {s["key"]: s["value"] for s in SP.port_states(r, 6, [])}
    assert states["portEnabled"] is False


# ===== the controller side (unifi_api.set_port_override) ====================

class PortHTTP(apitest.FakeHTTP):
    """FakeHTTP with the switch's port_table following a stored override, as a
    switch that has applied it would (apply=True)."""

    def __init__(self, rows, apply=False, not_found_upd=False, lost=False, **kw):
        super().__init__(rows, **kw)
        self.apply = apply
        self.not_found_upd = not_found_upd
        self.lost = lost

    def put(self, url, json=None, timeout=None, **k):
        if self.lost:
            self.puts.append((url, copy.deepcopy(json)))
            raise OSError("read timed out")
        if self.not_found_upd and "/upd/device/" in url:
            self.puts.append((url, copy.deepcopy(json)))
            return apitest.FakeResponse(400, {"meta": {"rc": "error", "msg": "api.err.NotFound"}})
        r = super().put(url, json, timeout)
        if self.apply:
            sw = self.rows[url.rsplit("/", 1)[1]]
            for entry in json["port_overrides"]:
                p = next(x for x in sw["port_table"] if x["port_idx"] == entry["port_idx"])
                if "poe_mode" in entry:
                    p["poe_mode"] = entry["poe_mode"]
                if "port_security_enabled" in entry:
                    p["enable"] = not entry["port_security_enabled"]
        return r


def sess(apply=True, **kw):
    s = apitest.session(rows=(row(port_overrides=US8["port_overrides"] + [other_entry()]),))
    s.session = PortHTTP([row(port_overrides=US8["port_overrides"] + [other_entry()])],
                         apply=apply, **kw)
    return s


def test_the_write_sends_port_overrides_only_and_reads_back():
    s = sess()
    res = s.set_port_override(US8["_id"], SWMAC, 6, "poe", "off")
    assert res.outcome == "done" and res.message == "the controller now shows PoE on port 6 set to off"
    assert len(s.session.puts) == 1
    url, body = s.session.puts[0]
    assert url.endswith(f"/upd/device/{US8['_id']}") and "portconf" not in url
    assert list(body) == ["port_overrides"]
    assert json.dumps(body["port_overrides"][:2]) == json.dumps(US8["port_overrides"] + [other_entry()])
    assert body["port_overrides"][2] == {"port_idx": 6, "poe_mode": "off"}


def test_the_write_falls_back_to_rest_device_when_upd_is_not_found():
    s = sess(not_found_upd=True)
    res = s.set_port_override(US8["_id"], SWMAC, 6, "off")
    assert res.outcome == "done" and "port 6 turned off" in res.message
    assert len(s.session.puts) == 2
    assert "/upd/device/" in s.session.puts[0][0] and "/rest/device/" in s.session.puts[1][0]
    assert s.session.puts[0][1] == s.session.puts[1][1]


def test_a_lost_reply_is_may_have_and_never_resent():
    s = sess(lost=True)
    res = s.set_port_override(US8["_id"], SWMAC, 6, "off")
    assert res.outcome == "unknown" and "may have" in res.message
    assert len(s.session.puts) == 1


def test_never_change_the_network_stops_the_write_before_it_is_sent():
    s = sess()
    s.writes_allowed = lambda: False
    res = s.set_port_override(US8["_id"], SWMAC, 6, "off")
    assert res.outcome == "not sent" and "Never change the network" in res.message
    assert s.session.puts == []


def test_the_callers_check_runs_on_the_fresh_row_and_stops_the_write():
    s = sess()
    seen = []
    res = s.set_port_override(US8["_id"], SWMAC, 6, "off",
                              check=lambda r: seen.append(r["_id"]) or "port 6 now feeds a switch")
    assert seen == [US8["_id"]]
    assert res.outcome == "not sent" and res.code == "refused-here"
    assert s.session.puts == []


def test_already_so_sends_nothing_and_a_dropped_change_is_not_stored():
    s = sess()
    res = s.set_port_override(US8["_id"], SWMAC, 7, "poe", "off")
    assert res.outcome == "unchanged" and s.session.puts == []
    s = sess(apply=False, ignore=True)
    res = s.set_port_override(US8["_id"], SWMAC, 6, "off")
    assert res.outcome == "not stored" and "still holds port 6 on" in res.message


def test_a_failed_read_before_the_change_sends_nothing():
    s = sess()
    s._ap_row = lambda *a, **k: (_ for _ in ()).throw(OSError("timed out"))
    res = s.set_port_override(US8["_id"], SWMAC, 6, "off")
    assert res.outcome == "not sent" and "could not be read" in res.message
    assert s.session.puts == []


# ===== the plugin side ======================================================

def port_rig(monkeypatch, clients=None, never=False, switch=None):
    portdev = dev(31, "unifiPort", address=SWMAC, props={"portIdx": "6"}, name="Camera Port")
    p = rig(monkeypatch, portdev, rows=[switch or row(), dict(GWROW, mac=UPMAC, type="udm"),
                                        *([AP] if switch is not None else [])],
            clients=list((clients if clients is not None else me_on(3)).values()))
    p._reg("port_devices")[31] = CTRL
    p._my_macs = lambda: {ME}
    p._refused_words = lambda c, cache: ""
    p.never_change = never
    p.session.set_port_override.return_value = WriteResult("done", "the controller now shows "
                                                                   "port 6 turned off")
    return p, portdev


class Act:
    def __init__(self, **props):
        self.props = props


def infos(p):
    return [c.args[0] for c in p.logger.info.call_args_list]


def test_turn_this_port_off_sends_once_with_the_check_and_says_what_shows(monkeypatch):
    p, portdev = port_rig(monkeypatch)
    p.action_port_off_device(Act(), portdev)
    call = p.session.set_port_override.call_args
    assert call.args == (US8["_id"], SWMAC, 6, "off", None)
    assert callable(call.kwargs["check"])
    assert call.kwargs["check"](row()) == ""
    assert call.kwargs["check"](row(type="udm")) != ""
    assert any("now shows port 6 turned off" in line for line in infos(p))


def test_off_waits_ten_minutes_but_on_and_poe_auto_do_not(monkeypatch):
    p, portdev = port_rig(monkeypatch)
    assert p._port_change(CTRL, SWMAC, 6, "off") == "done"
    assert p._port_change(CTRL, SWMAC, 6, "off") == "waiting"
    assert p._port_change(CTRL, SWMAC, 6, "poe", "off") == "waiting"
    assert p._port_change(CTRL, SWMAC, 6, "on") == "done"
    assert p._port_change(CTRL, SWMAC, 6, "poe", "auto") == "done"
    p.clock[0] += 601
    assert p._port_change(CTRL, SWMAC, 6, "off") == "done"


def test_automatic_from_passive_is_refused_with_an_ap_behind_and_starts_the_wait(monkeypatch):
    sw = behind_6(row())
    port(sw, 6).update(poe_mode="pasv24", poe_caps=7)               # SYNTHETIC
    p, portdev = port_rig(monkeypatch, switch=sw)
    assert p._port_change(CTRL, SWMAC, 6, "poe", "auto") == "refused here"
    assert "Hall AP (access point) behind it" in errors(p)[-1]
    p.session.set_port_override.assert_not_called()
    # with nothing behind it the change goes, and as a cut it starts the wait
    sw = row()
    port(sw, 6).update(poe_mode="pasv24", poe_caps=7)
    p, portdev = port_rig(monkeypatch, switch=sw)
    assert p._port_change(CTRL, SWMAC, 6, "poe", "auto") == "done"
    assert p._port_change(CTRL, SWMAC, 6, "poe", "auto") == "waiting"
    assert p._port_change(CTRL, SWMAC, 6, "off") == "waiting"


def test_automatic_from_off_is_never_held_and_starts_no_wait(monkeypatch):
    sw = behind_6(row())
    port(sw, 6)["poe_mode"] = "off"
    p, portdev = port_rig(monkeypatch, switch=sw, clients=me_on(6))
    assert p._port_change(CTRL, SWMAC, 6, "poe", "auto") == "done"
    assert p._port_change(CTRL, SWMAC, 6, "poe", "auto") == "done"
    assert p.session.set_port_override.call_count == 2


def test_turning_a_router_port_on_is_refused_in_words(monkeypatch):
    p, portdev = port_rig(monkeypatch, switch=row(ip="192.168.1.1"))   # the controller's address
    assert p._port_change(CTRL, SWMAC, 6, "on") == "refused here"
    assert "it is the router (or the controller) itself" in errors(p)[-1]
    p, portdev = port_rig(monkeypatch, switch=row(type="udm"))
    assert p._port_change(CTRL, SWMAC, 6, "on") == "refused here"
    assert errors(p)[-1] == ("Turn Port On: port 6 on Garage Switch was not turned on, because "
                             "it is the router (or the controller) itself, and the plugin does "
                             "not change any of its ports.")
    p.session.set_port_override.assert_not_called()


def test_a_lost_reply_is_a_may_have_warning_and_not_sent_again(monkeypatch):
    p, portdev = port_rig(monkeypatch)
    p.session.set_port_override.return_value = WriteResult(
        "unknown", "the controller did not answer (timed out), so it may have taken the change")
    assert p._port_change(CTRL, SWMAC, 6, "off") == "unknown"
    assert p.session.set_port_override.call_count == 1
    line = p.logger.warning.call_args.args[0]
    assert "may have" in line and "was not sent again" in line
    assert p._port_change(CTRL, SWMAC, 6, "off") == "waiting"      # the wait is armed


def test_never_change_the_network_and_a_silent_controller_send_nothing(monkeypatch):
    p, portdev = port_rig(monkeypatch, never=True)
    assert p._port_change(CTRL, SWMAC, 6, "on") == "not sent"
    assert "Never change the network" in errors(p)[-1]
    p, portdev = port_rig(monkeypatch)
    p.controllers[CTRL]["poll_ok"] = False
    assert p._port_change(CTRL, SWMAC, 6, "on") == "not sent"
    p.session.set_port_override.assert_not_called()


def test_a_refused_port_is_said_in_words_and_nothing_is_sent(monkeypatch):
    p, portdev = port_rig(monkeypatch, clients=me_on(6))
    assert p._port_change(CTRL, SWMAC, 6, "off") == "refused here"
    assert errors(p)[-1] == ("Turn Port Off: port 6 on Garage Switch was not turned off, because "
                             "the computer running Indigo reaches the network through port 6, so "
                             "the plugin would cut itself off.")
    assert p._port_change(CTRL, SWMAC, 1, "poe", "off") == "refused here"
    p.session.set_port_override.assert_not_called()
    assert p._port_change(CTRL, SWMAC, 6, "on") == "done"            # restoring is allowed


def test_a_refusal_found_on_the_fresh_row_is_said_as_a_refusal(monkeypatch):
    p, portdev = port_rig(monkeypatch)
    p.session.set_port_override.return_value = WriteResult("not sent", "port 6 is this device's "
                                                           "own link to the rest of the network",
                                                           "refused-here")
    assert p._port_change(CTRL, SWMAC, 6, "off") == "refused here"
    assert "because port 6 is this device's own link" in errors(p)[-1]
    assert p._port_change(CTRL, SWMAC, 6, "off") == "refused here"   # no wait for nothing sent


def test_set_poe_mode_needs_a_mode_and_uses_the_dialogs_mode(monkeypatch):
    p, portdev = port_rig(monkeypatch)
    p.action_set_poe_mode_device(Act(), portdev)
    p.session.set_port_override.assert_not_called()
    assert "does not say which PoE mode" in errors(p)[-1]
    p.action_set_poe_mode_device(Act(poeMode="auto"), portdev)
    assert p.session.set_port_override.call_args.args[3:] == ("poe", "auto")
    p.action_set_poe_mode(Act(unifi_controller=str(CTRL), portDevice=SWMAC, portIdx="6",
                              poeMode="off"), None)
    assert p.session.set_port_override.call_args.args[2:] == (6, "poe", "off")


def test_the_dialogs_offer_only_what_the_port_allows(monkeypatch):
    p, portdev = port_rig(monkeypatch)
    vals = {"unifi_controller": str(CTRL), "portDevice": SWMAC, "portIdx": "6"}
    assert [m for m, _ in p.get_poe_mode_choices(valuesDict=vals, typeId="setSwitchPortPoeMode")] == ["off", "auto"]
    vals["portIdx"] = "1"
    assert p.get_poe_mode_choices(valuesDict=vals, typeId="setSwitchPortPoeMode")[0][0] == MOD.POE_NO_PORT
    assert [m for m, _ in p.get_poe_mode_choices(valuesDict={}, typeId="setPoeModeThisPort",
                                                 targetId=31)] == ["off", "auto"]
    devs = [m for m, _ in p.get_port_control_device_list(valuesDict=vals)]
    assert SWMAC in devs
    ports = p.get_port_control_port_list(valuesDict={"unifi_controller": str(CTRL), "portDevice": SWMAC})
    assert [k for k, _ in ports] == [str(i) for i in range(1, 9)]


def test_the_dialogs_are_checked_in_words(monkeypatch):
    p, portdev = port_rig(monkeypatch)
    ok, _v, errs = p.validateActionConfigUi({"unifi_controller": str(CTRL), "portDevice": SWMAC,
                                             "portIdx": "6"}, "setSwitchPortPoeMode", 0)
    assert ok is False and errs["poeMode"] == "Choose the PoE mode." and errs["showAlertText"]
    ok, _v, errs = p.validateActionConfigUi({"unifi_controller": str(CTRL)}, "turnSwitchPortOff", 0)
    assert ok is False and errs["portDevice"] == "Choose the switch."
    assert p.validateActionConfigUi({"poeMode": "auto"}, "setPoeModeThisPort", 31) == (True, {"poeMode": "auto"})
    assert p._device_action_refusal("turnThisPortOff", 31) == ""
    assert p._device_action_refusal("turnThisPortOn", CTRL) == "Choose a UniFi Port device for this action."


def test_every_new_action_has_its_callback_and_list_methods():
    root = ET.parse(os.path.join(SERVER, "Actions.xml")).getroot()
    for aid, cb in (("turnThisPortOff", "action_port_off_device"),
                    ("turnThisPortOn", "action_port_on_device"),
                    ("setPoeModeThisPort", "action_set_poe_mode_device"),
                    ("turnSwitchPortOff", "action_port_off"),
                    ("turnSwitchPortOn", "action_port_on"),
                    ("setSwitchPortPoeMode", "action_set_poe_mode")):
        act = root.find(f"Action[@id='{aid}']")
        assert act is not None and act.find("CallbackMethod").text == cb
        assert callable(getattr(MOD.Plugin, cb))
        for lst in act.findall("ConfigUI/Field/List"):
            assert callable(getattr(MOD.Plugin, lst.get("method"))), lst.get("method")
    states = {s.get("id") for s in ET.parse(os.path.join(SERVER, "Devices.xml")).getroot()
              .find("Device[@id='unifiPort']/States")}
    assert {"portEnabled", "poeModeText", "poeMode"} <= states


def test_no_port_profile_is_ever_written():
    src = open(os.path.join(SERVER, "unifi_api.py"), encoding="utf-8").read()
    assert "portconf" not in src.replace("portconf_id", "")


# ===== left from the audit of 0.14.0 ========================================

@pytest.mark.parametrize("op,aid", [("led_on", "ledOn"), ("led_off", "ledOff"),
                                    ("led_default", "ledDefault")])
def test_an_led_action_on_a_gateway_device_is_refused(monkeypatch, op, aid):
    gwd = dev(60, "unifiGateway", address=GWROW["mac"], name="Router")
    p = rig(monkeypatch, gwd)
    p._reg("gateway_devices")[60] = CTRL
    assert p._device_command(gwd, op) == "not sent"
    assert "not a UniFi Access Point device or a UniFi Switch device" in errors(p)[-1]
    p.session.set_device_led.assert_not_called()
    assert p._device_action_refusal(aid, 60) == "Choose a UniFi Access Point or Switch device for this action."
    ok, _v, errs = p.validateActionConfigUi({}, aid, 60)
    assert ok is False and "Access Point or Switch" in errs["showAlertText"]


def test_a_known_clients_return_with_a_trigger_that_does_not_want_it_is_left_alone(monkeypatch):
    p = rig(monkeypatch)
    p.clock[0] = 1700000000.0            # the fixture's client is years old: a known one
    p.event_triggers = {1: Trig(1, "clientJoined", ssid="Guest", onlyNew=False),
                        2: Trig(2, "clientJoined", ssid="", onlyNew=True)}
    cache = p.controllers[CTRL]
    p._watch_network_changes(p.ctrl, cache, [])
    p._watch_network_changes(p.ctrl, cache, [WIFI])
    assert "lastJoinedName" not in p.ctrl.states
    assert "lastJoinedMac" not in p.ctrl.states
