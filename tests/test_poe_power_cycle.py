#! /usr/bin/env python3
# -*- coding: utf-8 -*-
# Filename:    test_poe_power_cycle.py
# Description: v0.11.0. Power Cycle PoE Port: the device and port come from the
#              controller's own list, a port not supplying power is refused
#              before anything is sent, the controller's refusal code becomes
#              plain words, one session is reused and a refused sign-in is not
#              retried, a port cannot be cut in a loop, and the plugin watches
#              the next readings to say whether the port really lost power.
#              Nothing here reaches a network: every session is a fake, and the
#              requests module is replaced by one that fails if touched.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0
#
# Fixture sources:
#   * Port rows are shaped on stat/device read from the house UDR7 (UniFi
#     Network 11) on 07-12-2026: a US-24-250W, a US-8-60W, a USW Flex 2.5G
#     with no PoE, a UDR7 gateway and an in-wall access point with a PoE out
#     port. The MACs and names here are made up.
#   * The refusal: on 07-12-2026 the lead session's request to power-cycle a
#     US-24-250W port 20 (link down, poe_mode auto, poe_enable false) got
#     HTTP 400 {"meta":{"rc":"error","port":20,"msg":"api.err.InvalidTargetPort"}}.
#   * The switch answers "ok" whether or not the port drops: measured
#     27-08-2026 by Python Scripts/startup_z2m_check.py (first call did
#     nothing, an identical second call worked).
#   * stat/event answered HTTP 404 on the same UDR7 on 07-12-2026, so the
#     drop is judged from stat/device and stat/sta only.
#   * Four sign-ins in a few minutes made the UDR7 answer 429 to every sign-in
#     (07-12-2026), hence the tests that an action signs in at most once.
#   * The request body is aiounifi's DevicePowerCyclePortRequest and Durosity's
#     cycle_port_poe: {"cmd": "power-cycle", "mac": ..., "port_idx": n}.

import copy
import os
import sys
import types
from unittest.mock import MagicMock

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import test_guide_faults as base   # noqa: E402  (stubs indigo and loads the plugin)

MOD = base.MOD
API = sys.modules["unifi_api"]
import poe_ports as PP   # noqa: E402

CTRL_ID = 7
SW_MAC = "aa:bb:cc:00:10:01"
GW_MAC = "aa:bb:cc:00:10:02"
FLEX_MAC = "aa:bb:cc:00:10:03"
AP_MAC = "aa:bb:cc:00:10:04"
HUB_MAC = "aa:bb:cc:00:20:01"
CAM_MAC = "aa:bb:cc:00:20:02"


def port(idx, poe=True, mode="auto", enable=True, power="1.55", up=True, name=None, **extra):
    row = {"port_idx": idx, "name": name or f"Port {idx}", "up": up, "port_poe": poe,
           "poe_mode": mode if poe else None, "poe_enable": enable if poe else None,
           "poe_power": power if poe else None, "media": "GE"}
    row.update(extra)
    return row


def switch_row():
    return {"_id": "sw1", "mac": SW_MAC, "name": "Server Room US-24", "type": "usw",
            "model": "US24P250", "port_table": [
                port(1, enable=False, power="0.00", up=False),
                port(2, link_down_count=0,
                     last_connection={"connected": True, "connected_at": 1000.0}),
                port(10, enable=False, power="0.00"),                      # link up, no power drawn
                port(20, enable=False, power="0.00", up=False),            # the 07-12 refusal
                port(25, poe=False, name="SFP 1"),
            ]}


def devices():
    return {
        SW_MAC: switch_row(),
        GW_MAC: {"_id": "gw1", "mac": GW_MAC, "name": "Dream Router", "type": "udm",
                 "is_access_point": True, "port_table": [port(1, power="7.24"), port(2, poe=False)]},
        FLEX_MAC: {"_id": "fx1", "mac": FLEX_MAC, "name": "Living Room Flex", "type": "usw",
                   "port_table": [port(1, poe=False), port(2, poe=False)]},
        AP_MAC: {"_id": "ap1", "mac": AP_MAC, "name": "Living Room In-Wall", "type": "uap",
                 "port_table": [port(2, mode="off", enable=False, power=None, up=False,
                                     name="PoE Out + Data")]},
    }


def clients():
    return {
        HUB_MAC: {"mac": HUB_MAC, "name": "Zigbee Hub", "is_wired": True, "sw_mac": SW_MAC,
                  "sw_port": 2, "uptime": 500000},
        CAM_MAC: {"mac": CAM_MAC, "name": "Drive Camera", "is_wired": True, "sw_mac": SW_MAC,
                  "sw_port": 2, "uptime": 400000},
    }


class NoNetwork:
    """Stands in for the requests module: any use fails the test."""

    def __getattr__(self, name):
        raise AssertionError(f"a test reached the network through requests.{name}")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(API, "requests", NoNetwork())


class FakeSession:
    """The controller's live session. Counts sign-ins and power-cycle asks."""

    def __init__(self, outcome=("accepted", "ok"), raises=None):
        self.outcome = outcome
        self.raises = raises
        self.asks = []
        self.logins = 0

    def login(self):
        self.logins += 1

    def power_cycle_port(self, mac, port_idx):
        self.asks.append((mac, port_idx))
        if self.raises:
            raise self.raises
        return self.outcome


def setup(monkeypatch, session=None, **cache_extra):
    p = base.plugin()
    p.poe_checks = {}
    p.poe_requests = {}
    p.next_update = 10_000.0
    clock = [2000.0]
    p._now = lambda: clock[0]
    session = session or FakeSession()
    p.controllers[CTRL_ID] = {"session": session, "devices_by_mac": devices(),
                              "clients_by_mac": clients(), "poll_ok": True,
                              "poll_epoch": 1990.0}
    p.controllers[CTRL_ID].update(cache_extra)
    ctrl = base.FakeDev(dev_id=CTRL_ID, name="UniFi Controller", states={"status": "Connected"})
    monkeypatch.setattr(MOD.indigo, "devices", {CTRL_ID: ctrl})
    sessions_made = []

    def _session_for(dev):              # a new sign-in would come through here
        sessions_made.append(dev.id)
        raise AssertionError("the action must reuse the poll's session, not sign in")
    p._session_for = _session_for
    return p, session, clock, sessions_made


def act(p, device_mac=SW_MAC, port_idx="2", controller=str(CTRL_ID)):
    p.action_power_cycle_poe(types.SimpleNamespace(
        props={"unifi_controller": controller, "poeDevice": device_mac, "portIdx": port_idx}))


def lines(mock_method):
    return [c.args[0] for c in mock_method.call_args_list]


def all_lines(p):
    return lines(p.logger.info) + lines(p.logger.warning) + lines(p.logger.error)


# ── poe_ports: the dialog lists ─────────────────────────────────────────────

def test_only_devices_with_a_poe_port_are_offered():
    menu = PP.poe_device_menu(devices())
    assert menu == [(GW_MAC, "Dream Router (gateway)"),
                    (AP_MAC, "Living Room In-Wall (access point)"),
                    (SW_MAC, "Server Room US-24 (switch)")]


def test_each_port_shows_what_is_on_it_and_its_power():
    menu = dict(PP.port_menu(switch_row(), list(clients().values())))
    assert menu["2"] == "Port 2 - Drive Camera and Zigbee Hub - PoE on, 1.6 W"
    assert menu["1"] == "Port 1 - PoE allowed, powering nothing"
    assert menu["25"] == "Port 25 (SFP 1) - no PoE"
    assert [k for k, _ in PP.port_menu(switch_row())] == ["1", "2", "10", "20", "25"]
    ap = devices()[AP_MAC]
    assert PP.port_menu(ap) == [("2", "Port 2 (PoE Out + Data) - PoE switched off")]


def test_power_words():
    assert PP.port_power_words(port(3, power="10.88")) == "PoE on, 10.9 W"
    assert PP.port_power_words(port(3, power=None)) == "PoE on"
    assert PP.port_power_words(port(3, poe=False)) == "no PoE"


# ── poe_ports: what is refused ──────────────────────────────────────────────

@pytest.mark.parametrize("idx,words", [
    ("2", ""),
    ("7", "it has no port 7"),
    ("25", "port 25 cannot supply power over the network cable"),
    ("20", "port 20 is not supplying power to anything at the moment"),   # the 07-12 refusal
    ("10", "port 10 is not supplying power to anything at the moment"),
    ("", "no port was chosen"),
])
def test_refusals(idx, words):
    assert PP.power_cycle_refusal(switch_row(), idx) == words


def test_poe_switched_off_and_a_vanished_device_are_refused():
    assert "switched off" in PP.power_cycle_refusal(devices()[AP_MAC], 2)
    assert PP.power_cycle_refusal(None, 2) == "the controller does not list that device any more"


def test_refusal_codes_become_words():
    assert "not supplying power" in PP.refusal_words("api.err.InvalidTargetPort")
    assert PP.refusal_words("api.err.SomethingNew") == 'the controller refused it with "api.err.SomethingNew"'
    assert PP.refusal_words("") == "the controller refused it without saying why"


# ── poe_ports: did the port really lose power? ──────────────────────────────

def snap(**over):
    base_row = switch_row()
    p2 = PP.find_port(base_row, 2)
    for k, v in over.items():
        p2[k] = v
    return base_row


def aged(seconds):
    """The two clients, as a reading `seconds` later shows them when nothing dropped."""
    rows = copy.deepcopy(clients())
    for row in rows.values():
        row["uptime"] += seconds
    return list(rows.values())


def test_a_counter_or_a_new_connect_time_shows_the_drop():
    before = PP.port_snapshot(switch_row(), 2, list(clients().values()), 1990)
    cl = aged(70)
    assert PP.drop_evidence(before, PP.port_snapshot(snap(), 2, cl, 2060), 2000) == ""
    assert PP.drop_evidence(before, PP.port_snapshot(snap(link_down_count=1), 2, cl, 2060), 2000) \
        == "the switch counted the link going down"
    moved = snap(last_connection={"connected": True, "connected_at": 2030.0})
    assert PP.drop_evidence(before, PP.port_snapshot(moved, 2, cl, 2060), 2000) \
        == "the link came up again after the request"
    assert PP.drop_evidence(before, PP.port_snapshot(snap(up=False), 2, cl, 2060), 2000) \
        == "the port was seen without power"


def test_a_reconnected_client_shows_the_drop_and_a_reading_from_before_shows_nothing():
    cl = list(clients().values())
    before = PP.port_snapshot(switch_row(), 2, cl, 1990)
    later = copy.deepcopy(clients())
    later[HUB_MAC]["uptime"] = 40                       # started again
    later[CAM_MAC]["uptime"] = 400000 + 70              # kept counting
    after = PP.port_snapshot(switch_row(), 2, list(later.values()), 2060)
    assert PP.drop_evidence(before, after, 2000) == "the device on the port reconnected"
    stale = PP.port_snapshot(snap(link_down_count=9), 2, cl, 1995)
    assert PP.drop_evidence(before, stale, 2000) == ""


def test_a_port_with_nothing_to_watch_is_said_to_be_uncheckable():
    gw = devices()[GW_MAC]
    assert not PP.can_watch(PP.port_snapshot(gw, 1, [], 1990))
    assert PP.can_watch(PP.port_snapshot(switch_row(), 2, [], 1990))


# ── unifi_api: the request and its answers ──────────────────────────────────

class Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body
        self.text = str(body)

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


def api_session(*answers):
    s = API.UniFiSession("host", "u", "p")
    s.unifi_os = True
    s.base = "https://host"
    s.session = MagicMock()
    s.session.post = MagicMock(side_effect=list(answers))
    s.logins = 0

    def _login():
        s.logins += 1
    s.login = _login
    return s


def test_the_request_body_is_the_one_the_rivals_and_the_house_script_send():
    s = api_session(Resp(200, {"meta": {"rc": "ok"}, "data": []}))
    assert s.power_cycle_port(SW_MAC, "2") == ("accepted", "ok")
    url = s.session.post.call_args.args[0]
    assert url == "https://host/proxy/network/api/s/default/cmd/devmgr"
    assert s.session.post.call_args.kwargs["json"] == {"cmd": "power-cycle", "mac": SW_MAC, "port_idx": 2}


def test_the_controllers_refusal_code_is_kept():
    # Recorded 07-12-2026 on a US-24-250W, port 20.
    body = {"meta": {"rc": "error", "port": 20, "msg": "api.err.InvalidTargetPort"}, "data": []}
    s = api_session(Resp(400, body))
    assert s.power_cycle_port(SW_MAC, 20) == ("refused", "api.err.InvalidTargetPort")
    s = api_session(Resp(400, body))
    ok, msg = s.command(SW_MAC, "restart")
    assert not ok and msg.endswith("HTTP 400 api.err.InvalidTargetPort")
    s = api_session(Resp(200, {"meta": {"rc": "error", "msg": "api.err.NoPermission"}}))
    assert s.power_cycle_port(SW_MAC, 2) == ("refused", "api.err.NoPermission")
    s = api_session(Resp(403, ValueError("not json")))
    assert s.power_cycle_port(SW_MAC, 2) == ("refused", "HTTP 403")


def test_no_answer_or_a_5xx_may_have_acted():
    s = api_session(Resp(502, {}))
    assert s.power_cycle_port(SW_MAC, 2) == ("unknown", "the controller answered HTTP 502")
    s = api_session(TimeoutError("read timed out"))
    outcome, detail = s.power_cycle_port(SW_MAC, 2)
    assert outcome == "unknown" and "did not answer" in detail
    s = api_session(Resp(200, ValueError("html")))
    assert s.power_cycle_port(SW_MAC, 2)[0] == "unknown"


def test_a_401_signs_in_once_and_sends_once_more():
    s = api_session(Resp(401, {}), Resp(200, {"meta": {"rc": "ok"}}))
    assert s.power_cycle_port(SW_MAC, 2) == ("accepted", "ok")
    assert s.logins == 1 and s.session.post.call_count == 2


def test_a_refused_sign_in_is_raised_not_swallowed():
    s = api_session(Resp(401, {}))

    def refused():
        raise API.UniFiLoginRefused(429)
    s.login = refused
    with pytest.raises(API.UniFiLoginRefused):
        s.power_cycle_port(SW_MAC, 2)


# ── the action ──────────────────────────────────────────────────────────────

def test_an_accepted_request_is_reported_as_asked_and_watched(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    act(p)
    assert session.asks == [(SW_MAC, 2)]
    info = lines(p.logger.info)
    assert len(info) == 1
    assert info[0].startswith("Power Cycle PoE Port: asked Server Room US-24 to power-cycle "
                              "port 2, which feeds Drive Camera and Zigbee Hub.")
    assert "power-cycled" not in info[0]
    assert (SW_MAC, 2) in p.poe_checks
    assert p.next_update == clock[0] + MOD.POE_FIRST_LOOK_SECONDS
    assert made == [] and session.logins == 0


def test_a_port_not_supplying_power_is_refused_before_anything_is_sent(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    act(p, port_idx="20")
    act(p, port_idx="25")
    act(p, port_idx="7")
    act(p, device_mac=FLEX_MAC, port_idx="1")
    assert session.asks == []
    errs = lines(p.logger.error)
    assert errs[0] == ("Power Cycle PoE Port: port 20 on Server Room US-24 was not power-cycled, "
                       "because port 20 is not supplying power to anything at the moment.")
    assert len(errs) == 4 and not p.poe_checks


def test_the_controllers_refusal_is_said_in_plain_words(monkeypatch):
    p, session, clock, made = setup(monkeypatch, FakeSession(("refused", "api.err.InvalidTargetPort")))
    act(p)
    assert lines(p.logger.error) == [
        "Power Cycle PoE Port: port 2 on Server Room US-24 was not power-cycled, because the "
        "switch says that port cannot be power-cycled, which it answers when the port is not "
        "supplying power to anything."]
    assert not p.poe_checks


def test_nothing_is_sent_or_signed_in_while_the_controller_refuses_sign_ins(monkeypatch):
    p, session, clock, made = setup(monkeypatch, login_hold_until=2300.0)
    act(p)
    assert session.asks == [] and made == [] and session.logins == 0
    assert "refusing sign-ins for now" in lines(p.logger.error)[0]


def test_nothing_is_sent_while_the_controller_is_not_answering(monkeypatch):
    p, session, clock, made = setup(monkeypatch, poll_ok=False)
    act(p)
    assert session.asks == [] and made == []
    assert "not answering" in lines(p.logger.error)[0]


def test_a_refused_sign_in_during_the_request_arms_the_wait(monkeypatch):
    p, session, clock, made = setup(monkeypatch, FakeSession(raises=API.UniFiLoginRefused(429)))
    p._login_refused = MagicMock()
    act(p)
    assert p._login_refused.call_count == 1
    assert "refused the sign-in" in lines(p.logger.error)[0]


def test_a_port_is_asked_once_in_five_minutes_and_four_times_a_day(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    act(p)
    clock[0] += 60
    act(p)                                           # inside the cooldown
    assert len(session.asks) == 1
    assert "Try again in 4 minutes." in lines(p.logger.warning)[0]
    for _ in range(3):
        clock[0] += MOD.POE_COOLDOWN_SECONDS + 1
        act(p)
    assert len(session.asks) == 4
    clock[0] += MOD.POE_COOLDOWN_SECONDS + 1
    act(p)                                           # fifth in 24 hours
    assert len(session.asks) == 4
    assert "4 times in 24 hours" in lines(p.logger.warning)[-1]
    act(p, port_idx="1", device_mac=GW_MAC)          # another device's port has its own count
    assert session.asks[-1] == (GW_MAC, 1)


def test_an_answer_that_may_have_acted_is_still_watched(monkeypatch):
    p, session, clock, made = setup(monkeypatch, FakeSession(("unknown", "the controller answered HTTP 502")))
    act(p)
    assert "but the controller answered HTTP 502, so the switch may or may not have acted" \
        in lines(p.logger.warning)[0]
    assert (SW_MAC, 2) in p.poe_checks


def test_a_port_with_nothing_to_watch_says_it_cannot_confirm(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    act(p, device_mac=GW_MAC, port_idx="1")
    assert session.asks == [(GW_MAC, 1)]
    assert "cannot confirm it happened" in lines(p.logger.info)[-1]
    assert not p.poe_checks


# ── watching for the drop ───────────────────────────────────────────────────

def poll(p, clock, seconds, **port2):
    """A poll `seconds` after now, with port 2 of the switch changed as given."""
    clock[0] += seconds
    cache = p.controllers[CTRL_ID]
    cache["poll_epoch"] = clock[0]
    cache["poll_ok"] = True
    PP.find_port(cache["devices_by_mac"][SW_MAC], 2).update(port2)
    for row in cache["clients_by_mac"].values():     # nothing reconnected: uptimes keep counting
        row["uptime"] += seconds
    p._check_poe_cycles()


def test_seen_off_then_back_is_one_info_line(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    act(p)
    poll(p, clock, 20, up=False, poe_enable=False)
    assert (SW_MAC, 2) in p.poe_checks
    poll(p, clock, 60, up=True, poe_enable=True)
    assert lines(p.logger.info)[-1] == ("Power Cycle PoE Port: Port 2 on Server Room US-24 lost "
                                        "power and came back (the port was seen without power).")
    assert not p.poe_checks


def test_a_counter_seen_after_the_drop_is_enough(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    act(p)
    poll(p, clock, 70, link_down_count=1)
    assert "lost power and came back (the switch counted the link going down)" in lines(p.logger.info)[-1]


def test_no_sign_in_five_minutes_is_a_warning_that_says_why(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    act(p)
    for _ in range(6):
        poll(p, clock, 60)
    warn = lines(p.logger.warning)
    assert len(warn) == 1
    assert warn[0].startswith("Power Cycle PoE Port: no sign that port 2 on Server Room US-24 "
                              "lost power in the 5 minutes since the request.")
    assert not p.poe_checks


def test_off_and_not_back_is_a_warning(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    act(p)
    poll(p, clock, 30, up=False, poe_enable=False)
    for _ in range(5):
        poll(p, clock, 60)
    assert lines(p.logger.warning)[-1] == ("Power Cycle PoE Port: Port 2 on Server Room US-24 lost "
                                           "power, and has not come back in the 5 minutes since.")


def test_a_poll_from_before_the_request_is_not_evidence(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    act(p)
    PP.find_port(p.controllers[CTRL_ID]["devices_by_mac"][SW_MAC], 2)["link_down_count"] = 5
    p._check_poe_cycles()               # poll_epoch is still the one before the request
    assert (SW_MAC, 2) in p.poe_checks and not p.poe_checks[(SW_MAC, 2)]["dropped"]


# ── the dialog ──────────────────────────────────────────────────────────────

def test_the_dialog_lists_come_from_the_controller(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    assert p.get_poe_device_list(valuesDict={})[-1] == (SW_MAC, "Server Room US-24 (switch)")
    ports = p.get_poe_port_list(valuesDict={"poeDevice": SW_MAC})
    assert ("2", "Port 2 - Drive Camera and Zigbee Hub - PoE on, 1.6 W") in ports
    assert p.get_poe_port_list(valuesDict={}) == [("", "- choose a device first -")]


def test_the_dialog_refuses_a_port_that_cannot_be_cycled(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    ok, _, errors = p.validateActionConfigUi(
        {"poeDevice": SW_MAC, "portIdx": "20"}, "powerCyclePoePort", 0)
    assert not ok and errors["portIdx"].startswith("This port cannot be power-cycled: port 20 is not")
    assert p.validateActionConfigUi({"poeDevice": SW_MAC, "portIdx": "2"}, "powerCyclePoePort", 0) \
        == (True, {"poeDevice": SW_MAC, "portIdx": "2"})
    ok, _, errors = p.validateActionConfigUi({"portIdx": "2"}, "powerCyclePoePort", 0)
    assert "poeDevice" in errors


# ── the restart and locate actions keep to the sign-in wait too ─────────────

def test_an_access_point_command_does_not_sign_in_during_the_wait(monkeypatch):
    p, session, clock, made = setup(monkeypatch, login_hold_until=2300.0)
    p.ap_devices = {42: CTRL_ID}
    ap = base.FakeDev(dev_id=42, type_id="unifiAP", name="Hall AP")
    p.action_restart_ap(None, ap)
    assert made == []
    assert "refusing sign-ins for now" in lines(p.logger.error)[0]


# ── every sentence a person reads ───────────────────────────────────────────

def test_every_log_line_is_a_plain_ascii_sentence(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    act(p)
    act(p, port_idx="20")
    clock[0] += 30
    act(p)
    poll(p, clock, 300)
    act(p, device_mac=GW_MAC, port_idx="1")
    said = all_lines(p)
    assert len(said) >= 5
    for line in said:
        assert line.isascii(), line
        assert "|" not in line and "=" not in line, line
        assert line.endswith("."), line
