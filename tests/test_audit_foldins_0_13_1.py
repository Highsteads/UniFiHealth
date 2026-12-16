#! /usr/bin/env python3
# -*- coding: utf-8 -*-
# Filename:    test_audit_foldins_0_13_1.py
# Description: UniFi Health 0.13.1, the audit fold-ins after the 16-12-2026
#              deep review: a 403 on a write signs in again at most once in
#              five minutes, no answer to the API key check falls back to the
#              password, a port device clears its switch's offline clock, and
#              three test gaps the audit's mutations showed (the preview's
#              "read" count, Blocked never written as False when nothing is
#              known, a key-only write 403 never signs in). Nothing reaches a
#              network: requests is the w1 suite's fake, and reply shapes are
#              the ones recorded from the house UDR7 in the existing suites.
# Author:      CliveS & Claude Opus 5.5
# Date:        16-12-2026
# Version:     1.0

from unittest.mock import MagicMock

import requests as real_requests

import test_guide_faults as base
import test_poe_power_cycle as poe
import test_review_w1_2026_12_16 as w1
import test_wave2_plugin as w2

MOD = base.MOD
API = w1.API
Reply = w1.Reply
ok = w1.ok
LOGIN = w1.LOGIN
AP_MAC = w1.AP_MAC
CTRL = w2.CTRL
SW = w2.SW


# -- point 1: a 403 on a write signs in again at most once in five minutes --

def test_a_repeated_write_403_does_not_sign_in_on_every_run(monkeypatch):
    s, net = w1.api(monkeypatch, dict(LOGIN, **{"cmd/devmgr": Reply(403, {})}))
    for _ in range(5):                          # a trigger looping Locate
        assert s.command(AP_MAC, "set-locate").outcome == "refused"
    # the first sign-in, and one more after the first 403; never one a run
    assert len(net.sent("POST", "/api/auth/login")) == 2
    assert len(net.sent("POST", "cmd/devmgr")) == 6


def test_a_write_403_signs_in_again_once_the_five_minutes_are_up(monkeypatch):
    s, net = w1.api(monkeypatch, dict(LOGIN, **{"cmd/devmgr": Reply(403, {})}))
    s.command(AP_MAC, "set-locate")
    assert len(net.sent("POST", "/api/auth/login")) == 2
    s._write_403_sign_in_at -= API.WRITE_403_SIGN_IN_SECONDS + 1
    s.command(AP_MAC, "unset-locate")
    assert len(net.sent("POST", "/api/auth/login")) == 3


# -- point 2: no answer to the API key check --------------------------------

def test_no_answer_to_the_key_check_falls_back_to_the_password(monkeypatch):
    s, net = w1.api(monkeypatch,
                    dict(LOGIN, **{"/self/sites": real_requests.exceptions.ReadTimeout("slow"),
                                   "stat/device": ok([])}),
                    api_key="KEY")
    s.logger = MagicMock()
    assert s.get_devices() == []
    assert s.auth_used == "username and password"
    assert s.key_ok is None, "the key was not refused, so it is asked again next time"
    said = [c.args[0] for c in s.logger.warning.call_args_list]
    assert len(said) == 1 and "did not answer" in said[0]
    # a second sign-in with no answer again is not said again
    s.session = None
    s.get_devices()
    assert len(s.logger.warning.call_args_list) == 1
    assert len(net.sent("GET", "/self/sites")) == 2


def test_no_answer_to_the_key_check_with_the_key_alone_still_fails(monkeypatch):
    s, net = w1.api(monkeypatch, {"/self/sites": real_requests.exceptions.ReadTimeout("slow")},
                    username="", password="", api_key="KEY")
    try:
        s.login()
    except API.UniFiError as err:
        assert not isinstance(err, API.UniFiLoginRefused)
        assert "did not answer" in str(err)
    else:
        raise AssertionError("a key-only sign-in with no answer must fail")
    assert not net.sent("POST", "/api/auth/login")


# -- point 3: a port device clears its switch's offline clock ---------------

def test_a_port_device_clears_the_offline_clock_when_its_switch_is_back(monkeypatch):
    port = w2.dev(31, "unifiPort", SW, {"unifi_controller": str(CTRL), "portIdx": "1"})
    p = w2.plugin(monkeypatch, port)
    p.port_devices = {31: CTRL}
    p._update_port(port)
    assert port.states["linkState"] in ("up", "down")
    link = port.states["linkState"]
    row = p.controllers[CTRL]["devices_by_mac"][SW]
    row["state"] = 0                            # a first blip, inside the grace time
    p._update_port(port)
    assert "last reading kept" in port.states["portSummary"]
    p.clock[0] += 60
    row["state"] = 1                            # back
    p._update_port(port)
    p.clock[0] += p.ap_offline_grace_secs * 10  # long after, a second blip
    row["state"] = 0
    p._update_port(port)
    assert "last reading kept" in port.states["portSummary"], \
        "the second blip gets its full grace time"
    assert port.states["linkState"] == link


# -- point 5: test gaps -----------------------------------------------------

def test_preview_with_a_read_controller_and_no_weak_client_says_none_disconnected():
    p = base.plugin()
    s = MagicMock()
    s.get_devices.return_value = []
    s.get_clients.return_value = [{"name": "Laptop", "radio": "ng", "ap_mac": "x", "rssi_dbm": -50}]
    dev = base.FakeDev(dev_id=7)
    p._each_controller = lambda: iter([(dev, s)])
    p._min_rssi_refusal = lambda d, sess: ""
    p.menu_preview_min_rssi({"minRssi": "-70", "band": "ng"})
    assert "No client sits at or below -70 dBm" in " ".join(poe.lines(p.logger.info))
    assert "No controller could be read" not in " ".join(poe.lines(p.logger.warning))


def test_blocked_is_not_written_when_nothing_is_known():
    device = base.FakeDev(dev_id=9, type_id="unifiClient", states={"blockedKnown": True})
    out = MOD.Plugin._blocked_states(device, None)
    assert {"key": "blockedKnown", "value": False} in out
    assert not [st for st in out if st["key"] == "blocked"], "a False here would mean not blocked"
    out = MOD.Plugin._blocked_states(device, False)
    assert {"key": "blocked", "value": False} in out and {"key": "blockedKnown", "value": True} in out


def test_a_key_only_write_403_never_signs_in(monkeypatch):
    s, net = w1.api(monkeypatch, {"/self/sites": ok(), "cmd/devmgr": Reply(403, {})},
                    username="", password="", api_key="KEY")
    result = s.command(AP_MAC, "set-locate")
    assert result.outcome == "refused"
    assert len(net.sent("POST", "cmd/devmgr")) == 1
    assert len(net.sent("GET", "/self/sites")) == 1
    assert not net.sent("POST", "/api/auth/login")
    assert s.auth_used == "API key"

