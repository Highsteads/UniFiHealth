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
# Version:     1.1
#
# v1.1 (07-12-2026, after the independent review): drop evidence is (words,
#   sure); a link down needs a link up before; a time the switch reports must
#   fall after the request; a change from an old reading is only 'may have';
#   no sign-in anywhere during the wait (AP power, menus, Test Connection, a
#   poll caught mid-way); a refused request counts toward the five-minute
#   wait; the dialog placeholders carry values the checks refuse.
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

    def close(self):
        pass

    fresh = AttributeError("no fresh read")      # by default the fresh read fails
    fresh_reads = 0
    on_fresh = None

    def get_device_now(self, mac, timeout=5.0):
        self.fresh_reads += 1
        if self.on_fresh:
            self.on_fresh()
        if isinstance(self.fresh, Exception):
            raise self.fresh
        return self.fresh

    def power_cycle_port(self, mac, port_idx):
        self.asks.append((mac, port_idx))
        if self.raises:
            raise self.raises
        return self.outcome


def setup(monkeypatch, session=None, **cache_extra):
    p = base.plugin()
    p.poe_checks = {}
    p.poe_requests = {}
    p.poe_refused_at = {}
    p.next_update = 10_000.0
    clock = [2000.0]
    p._now = lambda: clock[0]
    session = session or FakeSession()
    p.controllers[CTRL_ID] = {"session": session, "devices_by_mac": devices(),
                              "clients_by_mac": clients(), "poll_ok": True,
                              "poll_epoch": 1990.0, "poll_started": 1990.0}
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


NO_CON = {"last_connection": {}}         # a switch that does not report a connect time


def test_a_new_connect_time_and_a_change_are_only_may_have():
    before = PP.port_snapshot(switch_row(), 2, list(clients().values()), 1990)   # 10 s old
    cl = aged(70)
    assert PP.drop_evidence(before, PP.port_snapshot(snap(**NO_CON), 2, cl, 2060), 2000) == ("", False)
    # 0.11.1: a connect time is when the controller noticed the device again
    # (measured 100 s late on 08-12-2026), so even one well after the request
    # is only "may have".
    moved = snap(last_connection={"connected": True, "connected_at": 2065.0})
    assert PP.drop_evidence(before, PP.port_snapshot(moved, 2, aged(100), 2090), 2000) \
        == ("the link came up again around the time of the request", False)
    # Third review: a change from the reading before is never proof by itself,
    # however recent that reading, because its figures can be 30 s old.
    for over, words in [({"link_down_count": 1}, "the switch counted the link going down"),
                        ({"up": False}, "the port's link was down"),
                        ({"poe_enable": False}, "the port was not supplying power")]:
        assert PP.drop_evidence(before, PP.port_snapshot(snap(**over, **NO_CON), 2, cl, 2060), 2000) \
            == (words, False)


def test_an_old_connect_time_does_not_hide_a_change():
    before = PP.port_snapshot(switch_row(), 2, list(clients().values()), 1990)
    cl = aged(70)
    # 0.11.1: the port's connect time (1000) can stay that old across a real
    # cycle until the controller next notices the device, so it rules nothing out.
    assert PP.drop_evidence(before, PP.port_snapshot(snap(link_down_count=1), 2, cl, 2060), 2000) \
        == ("the switch counted the link going down", False)
    assert PP.drop_evidence(before, PP.port_snapshot(snap(poe_enable=False), 2, cl, 2060), 2000) \
        == ("the port was not supplying power", False)
    assert PP.drop_evidence(before, PP.port_snapshot(snap(up=False), 2, cl, 2060), 2000) \
        == ("the port's link was down", False)


def test_a_counter_rise_whose_link_came_back_before_the_request_is_not_proof():
    # The third review's case: before ldc 5, uptime 500 at 1000; the request at
    # 1003; after ldc 6, uptime 40, polled at 1023. The link came up at 983,
    # before the request, so the drop the counter shows came before it too.
    before = PP.port_snapshot(snap(link_down_count=5, uptime=500, **NO_CON), 2, [], 1000)
    after = PP.port_snapshot(snap(link_down_count=6, uptime=40, **NO_CON), 2, [], 1023)
    assert PP.drop_evidence(before, after, 1003) == ("", False)
    assert not PP.drop_evidence(before, after, 1003)[1]



def test_a_port_that_reads_down_is_not_ruled_out_by_an_old_uptime():
    # A switch may leave the last uptime on a port whose link is down. That
    # figure says nothing about now, so the drop must still show.
    before = PP.port_snapshot(snap(link_down_count=5, uptime=500, **NO_CON), 2, [], 1000)
    after = PP.port_snapshot(snap(up=False, link_down_count=5, uptime=500, **NO_CON), 2, [], 1023)
    assert PP.drop_evidence(before, after, 1003) == ("the port's link was down", False)

def test_a_genuine_cycle_is_still_proof_from_the_ports_uptime():
    before = PP.port_snapshot(snap(link_down_count=5, uptime=500, **NO_CON), 2, [], 1000)
    # Reads sent at 1090, answered at 1092: up for 10 s on figures up to 30 s
    # old, so it came up after 1090 - 30 - 10 = 1050, more than 30 s after
    # the request at 1003 (back about 77 s after it).
    after = PP.port_snapshot(snap(link_down_count=6, uptime=10, **NO_CON), 2, [], 1090, 1092)
    assert PP.drop_evidence(before, after, 1003) == ("the port's link started again after the request", True)
    assert PP.is_back(after)


def test_the_came_back_before_check_uses_the_answer_time():
    before = PP.port_snapshot(snap(link_down_count=5, uptime=500, **NO_CON), 2, [], 1000)
    # Up 25 s. Answered at 1030 the link came up at 1005 at the latest, after
    # the request at 1003: "may have". Answered at 1027 it was up by 1002 at
    # the latest, before the request: nothing.
    later = PP.port_snapshot(snap(link_down_count=6, uptime=25, **NO_CON), 2, [], 1023, 1030)
    assert PP.drop_evidence(before, later, 1003) == ("the switch counted the link going down", False)
    sooner = PP.port_snapshot(snap(link_down_count=6, uptime=25, **NO_CON), 2, [], 1023, 1027)
    assert PP.drop_evidence(before, sooner, 1003) == ("", False)
    # A connect time before the request rules nothing out (0.11.1).
    gone = snap(link_down_count=6, last_connection={"connected": True, "connected_at": 900.0})
    assert PP.drop_evidence(before, PP.port_snapshot(gone, 2, [], 1023), 1003) \
        == ("the switch counted the link going down", False)


def test_a_connect_time_that_has_not_moved_is_nothing():
    # A switch clock running fast: the reading before already says 2070, after
    # the request at 2000. The same time again afterwards shows nothing new.
    con = {"last_connection": {"connected": True, "connected_at": 2070.0}}
    before = PP.port_snapshot(snap(**con), 2, [], 1990)
    assert PP.drop_evidence(before, PP.port_snapshot(snap(**con), 2, [], 2100), 2000) == ("", False)
    newer = {"last_connection": {"connected": True, "connected_at": 2071.0}}
    assert PP.drop_evidence(before, PP.port_snapshot(snap(**newer), 2, [], 2100), 2000) \
        == ("the link came up again around the time of the request", False)


def test_an_answer_time_defaults_to_when_the_reads_went_out():
    assert PP.port_snapshot(switch_row(), 2, [], 1990)["answered_at"] == 1990.0
    assert PP.port_snapshot(switch_row(), 2, [], 1990, 1995)["answered_at"] == 1995.0


def test_a_link_already_down_is_not_a_drop():
    # up is the link, not power: a port whose link was down before cannot show
    # the request cut it by being down after.
    before = PP.port_snapshot(snap(up=False), 2, [], 1990)
    assert PP.drop_evidence(before, PP.port_snapshot(snap(up=False), 2, [], 2060), 2000) == ("", False)


def test_a_time_from_before_the_request_is_not_proof():
    before = PP.port_snapshot(switch_row(), 2, list(clients().values()), 1900)
    # Connected again at 1960, after the old reading but before the request.
    early = snap(last_connection={"connected": True, "connected_at": 1960.0})
    assert PP.drop_evidence(before, PP.port_snapshot(early, 2, aged(160), 2060), 2000) == ("", False)
    # A connect time is never proof (0.11.1), however late; the port's uptime
    # is, beyond the margin (figures 30 s old and a clock 30 s out).
    assert PP.PROOF_MARGIN_SECONDS == 60
    edge = snap(last_connection={"connected": True, "connected_at": 2000.0 + PP.PROOF_MARGIN_SECONDS})
    assert PP.drop_evidence(before, PP.port_snapshot(edge, 2, aged(190), 2090), 2000) \
        == ("the link came up again around the time of the request", False)
    past = snap(last_connection={"connected": True, "connected_at": 2001.0 + PP.PROOF_MARGIN_SECONDS})
    assert PP.drop_evidence(before, PP.port_snapshot(past, 2, aged(190), 2090), 2000) \
        == ("the link came up again around the time of the request", False)
    # Reads sent at 2090: an uptime must be under 90 - 60 = 30 s to have
    # provably begun more than 30 s after the request.
    assert PP.drop_evidence(before, PP.port_snapshot(snap(uptime=95, **NO_CON), 2, aged(190), 2090),
                            2000) == ("", False)              # up since 1995: before the request
    assert PP.drop_evidence(before, PP.port_snapshot(snap(uptime=30, **NO_CON), 2, aged(190), 2090),
                            2000) == ("the port's link started again around the time of the request", False)
    assert PP.drop_evidence(before, PP.port_snapshot(snap(uptime=29, **NO_CON), 2, aged(190), 2090), 2000) \
        == ("the port's link started again after the request", True)


def test_a_reconnected_client_is_may_have_and_a_reading_from_before_shows_nothing():
    cl = list(clients().values())
    before = PP.port_snapshot(switch_row(), 2, cl, 1990)
    later = copy.deepcopy(clients())
    later[HUB_MAC]["uptime"] = 20                       # started again, after the request
    later[CAM_MAC]["uptime"] = 400000 + 100             # kept counting
    after = PP.port_snapshot(snap(**NO_CON), 2, list(later.values()), 2090)
    # 0.11.1: a device's uptime is the controller's "connected for", which
    # starts when it notices the device again, so it is only "may have".
    words = ("the device on the port reconnected around the time of the request", False)
    assert PP.drop_evidence(before, after, 2000) == words
    beside = PP.port_snapshot(switch_row(), 2, list(later.values()), 2090)
    assert PP.drop_evidence(before, beside, 2000) == words
    stale = PP.port_snapshot(snap(link_down_count=9), 2, cl, 1995)
    assert PP.drop_evidence(before, stale, 2000) == ("", False)


def test_a_client_that_reconnected_before_the_request_is_not_proof():
    before = PP.port_snapshot(switch_row(), 2, list(clients().values()), 1900)
    later = copy.deepcopy(clients())
    later[HUB_MAC]["uptime"] = 150                      # began at 1910, before the request
    later[CAM_MAC]["uptime"] = 400000 + 160
    after = PP.port_snapshot(switch_row(), 2, list(later.values()), 2060)
    assert PP.drop_evidence(before, after, 2000) == ("", False)


def test_back_means_the_link_and_the_power():
    assert PP.is_back({"up": True, "poe_enable": True})
    assert not PP.is_back({"up": True, "poe_enable": False})
    assert not PP.is_back({"up": False, "poe_enable": True})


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

    def _login(replacing=None):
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
    result = s.command(SW_MAC, "restart")
    ok, msg = result
    assert not ok and result.outcome == "refused" and result.code == "api.err.InvalidTargetPort"
    assert msg == 'the controller refused it with "api.err.InvalidTargetPort" (it answered 400)'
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

    def refused(replacing=None):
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
    cache["poll_started"] = clock[0]
    cache["poll_ok"] = True
    PP.find_port(cache["devices_by_mac"][SW_MAC], 2).update(port2)
    for row in cache["clients_by_mac"].values():     # nothing reconnected: uptimes keep counting
        row["uptime"] += seconds
    p._check_poe_cycles()


def test_seen_off_then_back_is_one_info_line(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    act(p)
    poll(p, clock, 20, up=False, poe_enable=False)
    assert p.poe_checks[(SW_MAC, 2)]["maybe"] == "the port's link was down"
    assert not p.poe_checks[(SW_MAC, 2)]["dropped"]
    # Back, with a port uptime of 10 s at reads sent 80 s after the request.
    poll(p, clock, 60, up=True, poe_enable=True, uptime=10)
    assert lines(p.logger.info)[-1] == ("Power Cycle PoE Port: Port 2 on Server Room US-24 lost "
                                        "power and came back (the port's link started again after "
                                        "the request).")
    assert not p.poe_checks


def test_a_counter_alone_is_only_may_have(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    act(p)
    poll(p, clock, 70, link_down_count=1, last_connection={})
    assert len(lines(p.logger.info)) == 1                # only the "asked" line
    for _ in range(4):
        poll(p, clock, 60)
    assert lines(p.logger.warning)[-1] == (
        "Power Cycle PoE Port: Port 2 on Server Room US-24 may have lost power (the switch "
        "counted the link going down), but nothing the switch reports shows that it happened "
        "after the request rather than just before it. On a switch that does not report how "
        "long a port's link has been up, a power cycle always reads this way. If the device "
        "is still stuck, run the action again.")


def test_a_counter_rise_on_a_link_up_since_before_the_request_is_no_sign(monkeypatch):
    # The third review's case at the plugin: the port's uptime says its link
    # came up before the request, so the counter's drop came before it too.
    p, session, clock, made = setup(monkeypatch)
    PP.find_port(p.controllers[CTRL_ID]["devices_by_mac"][SW_MAC], 2).update(
        link_down_count=5, uptime=500, last_connection={})
    act(p)
    poll(p, clock, 20, link_down_count=6, uptime=40)     # up since 1980, the request was at 2000
    assert not p.poe_checks[(SW_MAC, 2)]["dropped"] and not p.poe_checks[(SW_MAC, 2)]["maybe"]
    for _ in range(5):
        poll(p, clock, 60, uptime=40 + 60 * (_ + 1))
    assert lines(p.logger.warning)[-1].startswith("Power Cycle PoE Port: no sign that port 2")
    assert not any("lost power and came back" in x for x in lines(p.logger.info))


def test_a_genuine_cycle_is_proved_by_the_ports_uptime(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    PP.find_port(p.controllers[CTRL_ID]["devices_by_mac"][SW_MAC], 2).update(
        link_down_count=5, uptime=500, last_connection={})
    act(p)
    poll(p, clock, 90, link_down_count=6, uptime=10)     # up at 2080, at 2050 at the earliest
    assert lines(p.logger.info)[-1] == ("Power Cycle PoE Port: Port 2 on Server Room US-24 lost "
                                        "power and came back (the port's link started again after "
                                        "the request).")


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
    # Seen down and unpowered after the request, and still so at the end: only
    # "may have", since the reading before can be 30 s old, but it says the
    # port had not come back.
    p, session, clock, made = setup(monkeypatch)
    act(p)
    poll(p, clock, 30, up=False, poe_enable=False)
    for _ in range(5):
        poll(p, clock, 60)
    assert lines(p.logger.warning)[-1] == (
        "Power Cycle PoE Port: Port 2 on Server Room US-24 may have lost power (the port's "
        "link was down), but nothing the switch reports shows that it happened after the "
        "request rather than just before it. On a switch that does not report how long a "
        "port's link has been up, a power cycle always reads this way. The port had not come "
        "back by the last check. If the device "
        "is still stuck, run the action again.")


def test_proved_off_and_not_back_is_a_warning(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    act(p)
    # The link came up after the request (port uptime 10 s at 2090) without its power.
    poll(p, clock, 90, poe_enable=False, uptime=10)
    for _ in range(4):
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
    assert p.get_poe_port_list(valuesDict={}) == [(MOD.POE_NO_PORT, "- choose a device first -")]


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


# ── after the review: the follow-up check's closing lines ───────────────────

def test_no_answer_since_the_request_says_it_could_not_check(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    act(p)
    cache = p.controllers[CTRL_ID]
    for _ in range(6):
        clock[0] += 60
        cache["poll_ok"] = False                        # every poll failed
        PP.find_port(cache["devices_by_mac"][SW_MAC], 2)["link_down_count"] = 3
        p._check_poe_cycles()
    warn = lines(p.logger.warning)
    assert warn == ["Power Cycle PoE Port: the plugin could not check whether port 2 on Server "
                    "Room US-24 lost power, because the controller has not answered in the "
                    "5 minutes since the request."]
    assert not p.poe_checks


def test_a_reading_older_than_the_request_is_never_used(monkeypatch):
    # poll_epoch stays at the reading before the request, as when the poll
    # thread has not come round again; its rows must not be judged as after.
    p, session, clock, made = setup(monkeypatch)
    act(p)
    PP.find_port(p.controllers[CTRL_ID]["devices_by_mac"][SW_MAC], 2).update(
        up=False, poe_enable=False, link_down_count=5)
    clock[0] += MOD.POE_VERIFY_SECONDS + 1
    p._check_poe_cycles()
    assert "could not check" in lines(p.logger.warning)[-1]


def test_a_drop_seen_against_an_old_reading_is_reported_as_may_have(monkeypatch):
    p, session, clock, made = setup(monkeypatch, poll_epoch=1900.0, poll_started=1900.0)  # 100 s old
    act(p)
    poll(p, clock, 60, link_down_count=1, last_connection={})
    assert len(lines(p.logger.info)) == 1                # only the "asked" line
    for _ in range(5):
        poll(p, clock, 60)
    warn = lines(p.logger.warning)[-1]
    assert warn.startswith("Power Cycle PoE Port: Port 2 on Server Room US-24 may have lost power "
                           "(the switch counted the link going down), but nothing the switch "
                           "reports shows that it happened after the request")
    assert not p.poe_checks


# ── after the review: the session is read once ──────────────────────────────

class ClosingCache(dict):
    """A cache whose session the poll thread closes straight after it is read."""

    def get(self, key, default=None):
        value = dict.get(self, key, default)
        if key == "session":
            dict.__setitem__(self, "session", None)
        return value


def test_a_session_closed_mid_action_is_not_sent_as_an_unknown(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    p.controllers[CTRL_ID] = ClosingCache(p.controllers[CTRL_ID])
    act(p)
    assert session.asks == [(SW_MAC, 2)]
    assert lines(p.logger.warning) == []
    assert lines(p.logger.info)[0].startswith("Power Cycle PoE Port: asked Server Room US-24")


# ── after the review: a refused request still waits five minutes ────────────

def test_a_refused_request_counts_toward_the_wait_but_not_the_day(monkeypatch):
    p, session, clock, made = setup(monkeypatch, FakeSession(("refused", "api.err.InvalidTargetPort")))
    act(p)
    clock[0] += 60
    act(p)
    assert len(session.asks) == 1
    assert "Try again in 4 minutes." in lines(p.logger.warning)[0]
    assert p.poe_requests.get((SW_MAC, 2)) == []
    clock[0] += MOD.POE_COOLDOWN_SECONDS
    act(p)
    assert len(session.asks) == 2


# ── after the review: the dialog placeholders ───────────────────────────────

def test_the_placeholders_have_values_and_are_refused(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    p.controllers[CTRL_ID]["devices_by_mac"] = {}
    assert p.get_poe_device_list(valuesDict={}) == [(MOD.POE_NO_DEVICE, "- no PoE switch reported yet -")]
    assert MOD.POE_NO_DEVICE and MOD.POE_NO_PORT
    ok, _, errors = p.validateActionConfigUi({"poeDevice": MOD.POE_NO_DEVICE, "portIdx": "2"},
                                             "powerCyclePoePort", 0)
    assert not ok and errors == {"poeDevice": "Choose the switch or gateway.", "showAlertText": "Choose the switch or gateway."}
    # The controller has not answered, so the device row is unknown: the port
    # placeholder must still be refused.
    ok, _, errors = p.validateActionConfigUi({"poeDevice": SW_MAC, "portIdx": MOD.POE_NO_PORT},
                                             "powerCyclePoePort", 0)
    assert not ok and errors == {"portIdx": "Choose the port.", "showAlertText": "Choose the port."}
    act(p, device_mac=MOD.POE_NO_DEVICE)
    assert session.asks == []
    assert lines(p.logger.error)[-1] == ("Power Cycle PoE Port: no switch or gateway is chosen, so "
                                         "nothing was sent.")


# ── after the review: no sign-in anywhere while the wait is armed ───────────

def held(monkeypatch):
    p, session, clock, made = setup(monkeypatch, login_hold_until=2300.0)
    p.controllers[CTRL_ID]["session"] = None          # _login_refused closed it
    return p, made


def test_ap_transmit_power_does_not_sign_in_during_the_wait(monkeypatch):
    p, made = held(monkeypatch)
    p.ap_devices = {42: CTRL_ID}
    ap = base.FakeDev(dev_id=42, type_id="unifiAP", name="Hall AP")
    ap.address = AP_MAC
    p.action_set_tx_power(types.SimpleNamespace(props={"band": "ng", "powerMode": "high"}), ap)
    assert made == []
    assert lines(p.logger.error) == ["Hall AP: the 2.4 GHz power was not changed, because UniFi "
                                     "Controller is refusing sign-ins for now. The plugin tries "
                                     "again in 5 minutes."]


def test_ap_transmit_power_arms_the_wait_on_a_refused_sign_in(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    p.ap_devices = {42: CTRL_ID}
    ap = base.FakeDev(dev_id=42, type_id="unifiAP", name="Hall AP")
    ap.address = AP_MAC
    # review 16-12-2026: the action uses the open session and never signs in
    # itself; a refusal met by its own reads (a 401, then a refused sign-in)
    # still arms the wait
    live = MagicMock()
    live.set_radio_tx_power.side_effect = API.UniFiLoginRefused(429)
    p.controllers[CTRL_ID]["session"] = live
    p._session_for = MagicMock(side_effect=AssertionError("must not sign in"))
    p._login_refused = MagicMock()
    p.action_set_tx_power(types.SimpleNamespace(props={"band": "ng", "powerMode": "high"}), ap)
    assert p._login_refused.call_count == 1
    assert "refused the sign-in" in lines(p.logger.error)[0]


def test_menu_items_skip_a_controller_during_the_wait(monkeypatch):
    p, made = held(monkeypatch)
    assert p.menu_preview_min_rssi({"minRssi": "-70", "band": "ng"}) is True
    assert p.menu_apply_min_rssi({"minRssi": "-70", "band": "ng", "dryRun": True}) is True
    assert made == []
    skipped = [w for w in lines(p.logger.warning) if "skipped" in w]
    assert skipped == ["UniFi Controller: skipped, because UniFi Controller is refusing sign-ins "
                       "for now. The plugin tries again in 5 minutes."] * 2


def test_menu_items_arm_the_wait_on_a_refused_sign_in(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    p._session_for = MagicMock(side_effect=API.UniFiLoginRefused(429))
    p._login_refused = MagicMock()
    p.menu_preview_min_rssi({"minRssi": "-70", "band": "ng"})
    assert p._login_refused.call_count == 1
    live = MagicMock()
    live.get_devices.side_effect = API.UniFiLoginRefused(429)
    p._session_for = MagicMock(return_value=live)
    p.menu_apply_min_rssi({"minRssi": "-70", "band": "ng", "dryRun": True})
    assert p._login_refused.call_count == 2
    p.menu_preview_min_rssi({"minRssi": "-70", "band": "ng"})
    assert p._login_refused.call_count == 3


def test_test_connection_does_not_sign_in_during_the_wait(monkeypatch):
    p, made = held(monkeypatch)
    monkeypatch.setattr(MOD, "log_startup_banner", None)
    p.testConnection()
    assert made == []
    assert lines(p.logger.warning) == ["UniFi Controller: not tested, because sign-ins are on hold "
                                       "for 5 minutes after the controller refused one."]


def test_test_connection_arms_the_wait_on_a_refused_sign_in(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    monkeypatch.setattr(MOD, "log_startup_banner", None)
    p._session_for = MagicMock(side_effect=API.UniFiLoginRefused(429))
    p._login_refused = MagicMock()
    p.testConnection()
    assert p._login_refused.call_count == 1


def test_an_access_point_command_says_it_was_not_sent_after_a_refused_sign_in(monkeypatch):
    live = MagicMock()
    live.command.side_effect = API.UniFiLoginRefused(429)
    p, session, clock, made = setup(monkeypatch, session=live)
    p._login_refused = MagicMock()
    p.ap_devices = {42: CTRL_ID}
    ap = base.FakeDev(dev_id=42, type_id="unifiAP", name="Hall AP")
    ap.address = AP_MAC
    p.controllers[CTRL_ID]["devices_by_mac"][AP_MAC]["state"] = 1
    p.action_restart_ap(None, ap)
    assert p._login_refused.call_count == 1
    assert lines(p.logger.error) == ["Restart Access Point: nothing was sent to Hall AP, because "
                                     "the controller refused the sign-in."]


def test_an_access_point_command_waits_for_a_controller_that_is_not_answering(monkeypatch):
    p, session, clock, made = setup(monkeypatch, poll_ok=False)
    p.ap_devices = {42: CTRL_ID}
    ap = base.FakeDev(dev_id=42, type_id="unifiAP", name="Hall AP")
    p.action_locate_ap(None, ap)
    assert made == []
    assert lines(p.logger.error) == ["Locate Access Point: nothing was sent to Hall AP, because "
                                     "UniFi Controller is not answering at the moment."]


# ── after the review: the session itself refuses to sign in ─────────────────

class CountingSession(API.UniFiSession):
    """A real UniFiSession whose sign-in is counted instead of sent."""
    sign_ins = 0

    def _sign_in(self):
        CountingSession.sign_ins += 1
        self.session = MagicMock()
        return True


def test_the_session_will_not_sign_in_while_told_to_wait():
    s = API.UniFiSession("host", "u", "p")
    s.sign_in_allowed = lambda: False
    with pytest.raises(API.UniFiSignInHeld):
        s.login()
    with pytest.raises(API.UniFiSignInHeld):
        s.get_clients()                                  # no session yet: would sign in


def test_a_poll_caught_mid_way_by_a_refusal_does_not_sign_in(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    cache = p.controllers[CTRL_ID]
    cache["session"] = None
    p._session_for = MOD.Plugin._session_for.__get__(p)
    p._resolve_creds = lambda dev: ("host", "u", "p", "443", False)
    monkeypatch.setattr(MOD, "UniFiSession", CountingSession)
    CountingSession.sign_ins = 0
    ctrl = MOD.indigo.devices[CTRL_ID]
    live = p._session_for(ctrl)                          # the poll signs in
    assert CountingSession.sign_ins == 1
    p._login_refused(ctrl, cache, API.UniFiLoginRefused(429))   # an action's sign-in refused
    with pytest.raises((API.UniFiSignInHeld, API.UniFiNotSent)):
        live.get_clients()                               # the poll's next read: closed, held
    with pytest.raises(API.UniFiSignInHeld):
        p._session_for(ctrl)
    assert CountingSession.sign_ins == 1
    clock[0] = cache["login_hold_until"] + 1
    p._session_for(ctrl)                                 # the wait is over
    assert CountingSession.sign_ins == 2


def test_a_poll_caught_mid_way_is_not_counted_as_a_failure(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    cache = p.controllers[CTRL_ID]
    live = MagicMock()

    def refused_elsewhere():
        cache["login_hold_until"] = clock[0] + 300
        raise API.UniFiSignInHeld()
    live.get_devices.side_effect = refused_elsewhere
    p._session_for = MagicMock(return_value=live)
    p._poll_failed = MagicMock()
    p._poll_controller(MOD.indigo.devices[CTRL_ID])
    assert p._poll_failed.call_count == 0


def test_command_treats_a_200_that_says_error_as_a_refusal():
    s = api_session(Resp(200, {"meta": {"rc": "error", "msg": "api.err.NoPermission"}}))
    result = s.command(AP_MAC, "restart")
    assert result.outcome == "refused" and result.code == "api.err.NoPermission" and not result[0]
    s = api_session(Resp(200, {"meta": {"rc": "ok"}}))
    assert s.command(AP_MAC, "restart") == (True, "ok")


def test_power_already_off_before_is_not_a_drop():
    before = PP.port_snapshot(snap(poe_enable=False), 2, [], 1990)
    assert PP.drop_evidence(before, PP.port_snapshot(snap(poe_enable=False), 2, [], 2060), 2000) \
        == ("", False)


def test_apply_minimum_rssi_stops_at_a_refused_sign_in(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    live = MagicMock()
    live.get_sysinfo.return_value = {"version": "9.0.114"}
    live.get_devices.return_value = [
        {"_id": f"ap{n}", "mac": f"aa:bb:cc:00:30:0{n}", "name": f"AP {n}", "type": "uap",
         "radio_table": [{"radio": "ng"}]} for n in range(3)]
    live.set_radio_min_rssi.side_effect = API.UniFiLoginRefused(429)
    p._session_for = MagicMock(return_value=live)
    p._login_refused = MagicMock()
    p.menu_apply_min_rssi({"minRssi": "-70", "band": "ng", "dryRun": True})
    assert p._login_refused.call_count == 1
    assert live.set_radio_min_rssi.call_count == 1      # no further AP asked, so no more sign-ins


# ── the version and stored speed test reads do not swallow a refusal ───────

def refusing_session(method):
    live = MagicMock()
    getattr(live, method).side_effect = API.UniFiLoginRefused(429)
    return live


def test_the_version_read_arms_the_wait_on_a_refused_sign_in(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    cache = p.controllers[CTRL_ID]
    ctrl = MOD.indigo.devices[CTRL_ID]
    p._controller_version(ctrl, cache, refusing_session("get_sysinfo"))
    assert cache["login_hold_until"] > clock[0]
    assert ctrl.states["status"] == MOD.LOGIN_REFUSED_STATUS


def test_the_stored_speed_test_read_arms_the_wait_on_a_refused_sign_in(monkeypatch):
    p, session, clock, made = setup(monkeypatch, session=refusing_session("get_speedtests"))
    cache = p.controllers[CTRL_ID]
    ctrl = MOD.indigo.devices[CTRL_ID]
    assert p._working_speedtest(ctrl, cache, 1_700_000_000_000) is None
    assert cache["login_hold_until"] > clock[0]
    assert ctrl.states["status"] == MOD.LOGIN_REFUSED_STATUS


def test_a_held_sign_in_in_either_read_is_not_a_new_refusal(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    p._login_refused = MagicMock()
    held_session = MagicMock()
    held_session.get_sysinfo.side_effect = API.UniFiSignInHeld()
    held_session.get_speedtests.side_effect = API.UniFiSignInHeld()
    cache = p.controllers[CTRL_ID]
    ctrl = MOD.indigo.devices[CTRL_ID]
    p._controller_version(ctrl, cache, held_session)
    cache["session"] = held_session
    assert p._working_speedtest(ctrl, cache, 1_700_000_000_000) is None
    assert p._login_refused.call_count == 0


def test_a_poll_refused_part_way_does_not_show_connected(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    cache = p.controllers[CTRL_ID]
    ctrl = MOD.indigo.devices[CTRL_ID]
    live = MagicMock()
    live.get_devices.return_value = list(devices().values())
    live.get_clients.return_value = []
    live.get_health.return_value = []
    live.get_sysinfo.side_effect = API.UniFiLoginRefused(429)
    p._session_for = MagicMock(return_value=live)
    p._poll_controller(ctrl)
    assert cache["login_hold_until"] > clock[0]
    assert ctrl.states["status"] == MOD.LOGIN_REFUSED_STATUS
    assert ctrl.batches == []


# ── second review: a reading is dated by when its reads were sent ──────────
# The UDR7 answered stat/device in 11 to 26 s (measured 19-11-2026), and the
# plugin polls once a minute, so a poll can be sent before a request and
# answered after it. Its rows describe the port before the request.

def live_controller(rows_from=None, **extra):
    live = MagicMock()
    live.get_devices.return_value = list(devices().values())
    live.get_clients.return_value = list(clients().values())
    live.get_health.return_value = []
    live.get_sysinfo.return_value = {"version": "11.0.104"}
    live.get_rogue_aps.return_value = []
    for name, value in extra.items():
        setattr(getattr(live, name), "side_effect", value)
    return live


def test_a_poll_sent_before_the_request_and_answered_after_is_not_evidence(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    cache = p.controllers[CTRL_ID]
    ctrl = MOD.indigo.devices[CTRL_ID]
    clock[0] = 1999.0                                   # the poll's reads go out

    def slow_answer():
        clock[0] = 2000.0
        act(p)                                          # meanwhile, the request
        clock[0] = 2026.0                               # the answer arrives
        rows = devices()
        PP.find_port(rows[SW_MAC], 2).update(uptime=40, link_down_count=3,
                                             last_connection={"connected": True,
                                                              "connected_at": 1995.0})
        return list(rows.values())
    p._session_for = MagicMock(return_value=live_controller(get_devices=slow_answer))
    p._poll_controller(ctrl)
    assert p.poe_checks[(SW_MAC, 2)]["sent_at"] == 2000.0   # the request ran inside the reads
    assert cache["poll_started"] == 1999.0
    p._check_poe_cycles()
    rec = p.poe_checks[(SW_MAC, 2)]
    assert rec["seen_poll"] is False and not rec["dropped"] and not rec["maybe"]
    assert len(lines(p.logger.info)) == 1               # only "asked"
    assert lines(p.logger.warning) == []


def test_a_poll_that_finds_a_hold_armed_during_its_reads_leaves_it(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    cache = p.controllers[CTRL_ID]
    ctrl = MOD.indigo.devices[CTRL_ID]
    clock[0] = 2100.0

    def refused_meanwhile():
        clock[0] = 2110.0
        p._login_refused(ctrl, cache, API.UniFiLoginRefused(429))   # an action, meanwhile
        return list(devices().values())
    p._session_for = MagicMock(return_value=live_controller(get_devices=refused_meanwhile))
    p._poll_controller(ctrl)
    assert cache["login_hold_until"] == 2110.0 + 300
    assert cache["refusals"] == 1 and cache["poll_ok"] is False
    assert ctrl.states["status"] == MOD.LOGIN_REFUSED_STATUS and ctrl.batches == []


def test_the_neighbouring_ap_read_arms_the_wait_on_a_refused_sign_in(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    cache = p.controllers[CTRL_ID]
    ctrl = MOD.indigo.devices[CTRL_ID]
    live = live_controller(get_rogue_aps=API.UniFiLoginRefused(429))
    cache["session"] = live
    p._session_for = MagicMock(return_value=live)
    p._poll_controller(ctrl)
    assert cache["login_hold_until"] > clock[0]
    assert ctrl.states["status"] == MOD.LOGIN_REFUSED_STATUS and ctrl.batches == []


def refusing_api(status=401):
    s = API.UniFiSession("host", "u", "p")
    s.unifi_os = True
    s.base = "https://host"
    s.session = MagicMock()
    s.session.put = MagicMock(return_value=Resp(status, {}))
    s._ap_row = lambda *a, **k: {"_id": "x", "radio_table": [{"radio": "ng", "tx_power_mode": "auto"}]}

    def refuse():
        raise API.UniFiLoginRefused(429)
    s._sign_in = refuse
    return s


def test_the_device_puts_pass_a_refused_sign_in_up():
    with pytest.raises(API.UniFiLoginRefused):
        refusing_api().set_radio_tx_power("x", "ng", "high")
    with pytest.raises(API.UniFiLoginRefused):
        refusing_api().put_device_config("x", {"name": "n"})
    held = refusing_api()
    held.sign_in_allowed = lambda: False
    with pytest.raises(API.UniFiSignInHeld):
        held.put_device_config("x", {"name": "n"})
    with pytest.raises(API.UniFiSignInHeld):
        held.set_radio_tx_power("x", "ng", "high")


def test_a_closed_session_is_not_signed_in_again_and_nothing_is_sent():
    s = API.UniFiSession("host", "u", "p")
    s.unifi_os = True
    s.base = "https://host"
    s.session = None                                    # closed by the poll thread
    s.logins = 0

    def counted():
        s.logins += 1
    s._sign_in = counted
    assert s.power_cycle_port(SW_MAC, 2) == ("not sent", "the connection to the controller had been closed")
    s.sign_in_allowed = lambda: False
    assert s.power_cycle_port(SW_MAC, 2)[0] == "not sent"
    assert s.logins == 0


def test_a_401_while_sign_ins_are_held_is_not_sent():
    s = api_session(Resp(401, {}))
    s.login = API.UniFiSession.login.__get__(s)
    s.sign_in_allowed = lambda: False
    assert s.power_cycle_port(SW_MAC, 2) == ("not sent", "sign-ins are on hold after the controller refused one")
    assert s.session.post.call_count == 1


def test_a_request_that_was_not_sent_is_not_counted_or_watched(monkeypatch):
    p, session, clock, made = setup(monkeypatch, FakeSession(
        ("not sent", "the connection to the controller had been closed")))
    act(p)
    assert lines(p.logger.error) == [
        "Power Cycle PoE Port: port 2 on Server Room US-24 was not power-cycled, because nothing "
        "the switch could act on was sent (the connection to the controller had been closed)."]
    assert lines(p.logger.warning) == [] and lines(p.logger.info) == []
    assert not p.poe_checks and not p.poe_refused_at
    assert p.poe_requests.get((SW_MAC, 2)) == []


def test_a_newer_watch_for_the_same_port_is_not_dropped(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    act(p)
    key = (SW_MAC, 2)
    newer = dict(p.poe_checks[key], sent_at=clock[0] + 400)

    def a_new_request_meanwhile(*args, **kwargs):
        p.poe_checks[key] = newer                       # the action thread, mid-loop
    p.logger.warning.side_effect = a_new_request_meanwhile
    clock[0] += MOD.POE_VERIFY_SECONDS + 1
    p._check_poe_cycles()
    assert p.poe_checks.get(key) is newer


def test_the_reading_before_the_request_is_dated_by_when_its_reads_went_out(monkeypatch):
    # Reads sent at 1960 and answered at 1990: the rows are 40 s old at the
    # request, so a counter rise since may have come before it.
    p, session, clock, made = setup(monkeypatch, poll_started=1960.0, poll_epoch=1990.0)
    act(p)
    assert p.poe_checks[(SW_MAC, 2)]["before"]["polled_at"] == 1960.0
    assert p.poe_checks[(SW_MAC, 2)]["before"]["answered_at"] == 1990.0
    poll(p, clock, 60, link_down_count=1, last_connection={})
    rec = p.poe_checks[(SW_MAC, 2)]
    assert rec["maybe"] == "the switch counted the link going down" and not rec["dropped"]


# ── a fresh read of the device just before the request ─────────────────────
# The action reads the device once more just before sending, to refuse a
# port that has stopped supplying power. Third review: a change from that
# reading is still only "may have", because its figures can be 30 s old.

def test_the_fresh_read_is_the_reading_before_and_is_dated_by_its_start(monkeypatch):
    sess = FakeSession()
    fresh = switch_row()
    PP.find_port(fresh, 2)["link_down_count"] = 7
    sess.fresh = fresh
    p, session, clock, made = setup(monkeypatch, sess, poll_started=1900.0, poll_epoch=1900.0)

    def takes_two_seconds():
        clock[0] += 2
    sess.on_fresh = takes_two_seconds
    act(p)
    rec = p.poe_checks[(SW_MAC, 2)]
    assert sess.fresh_reads == 1
    assert rec["before"]["polled_at"] == 2000.0 and rec["before"]["link_down_count"] == 7
    assert rec["before"]["answered_at"] == 2002.0
    assert rec["sent_at"] == 2002.0


def test_a_counter_rise_after_a_fresh_read_is_only_may_have(monkeypatch):
    sess = FakeSession()
    sess.fresh = switch_row()                            # link_down_count 0
    p, session, clock, made = setup(monkeypatch, sess, poll_started=1900.0, poll_epoch=1900.0)
    act(p)
    poll(p, clock, 60, link_down_count=1, last_connection={})
    rec = p.poe_checks[(SW_MAC, 2)]
    assert rec["maybe"] == "the switch counted the link going down" and not rec["dropped"]
    assert len(lines(p.logger.info)) == 1                # only the "asked" line


@pytest.mark.parametrize("failure", [
    API.UniFiNotSent("the connection to the controller had been closed"),
    API.UniFiError("GET stat/device/<mac> -> HTTP 401"),
    TimeoutError("read timed out"),
    None,                                                # an answer without the device
    {"mac": SW_MAC, "port_table": []},                   # the device without the port
])
def test_a_failed_fresh_read_falls_back_once_without_signing_in(monkeypatch, failure):
    sess = FakeSession()
    sess.fresh = failure
    p, session, clock, made = setup(monkeypatch, sess, poll_started=1900.0, poll_epoch=1900.0)
    act(p)
    rec = p.poe_checks[(SW_MAC, 2)]
    assert rec["before"]["polled_at"] == 1900.0          # the poll's reading
    assert sess.fresh_reads == 1 and sess.asks == [(SW_MAC, 2)]
    assert sess.logins == 0 and made == []
    poll(p, clock, 60, link_down_count=1, last_connection={})
    assert p.poe_checks[(SW_MAC, 2)]["maybe"] == "the switch counted the link going down"


def test_a_fresh_read_showing_the_port_unpowered_stops_the_request(monkeypatch):
    sess = FakeSession()
    fresh = switch_row()
    PP.find_port(fresh, 2).update(poe_enable=False, poe_power="0.00")
    sess.fresh = fresh
    p, session, clock, made = setup(monkeypatch, sess)
    act(p)
    assert sess.asks == [] and not p.poe_checks
    assert lines(p.logger.error) == ["Power Cycle PoE Port: port 2 on Server Room US-24 was not "
                                     "power-cycled, because port 2 is not supplying power to "
                                     "anything at the moment."]


class GetOnly:
    """A requests.Session stand-in that answers GETs from a list."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def get(self, url, timeout=None):
        self.calls.append((url, timeout))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def counted_session(http):
    s = API.UniFiSession("host", "u", "p")
    s.unifi_os = True
    s.base = "https://host"
    s.session = http
    s.sign_ins = 0

    def counted():
        s.sign_ins += 1
    s._sign_in = counted
    return s


def test_the_fresh_read_never_signs_in():
    row = {"mac": SW_MAC, "port_table": [port(2)]}
    s = counted_session(GetOnly(Resp(200, {"data": [row]})))
    assert s.get_device_now(SW_MAC.upper(), timeout=5) == row
    url, timeout = s.session.calls[0]
    assert url == f"https://host/proxy/network/api/s/default/stat/device/{SW_MAC}"
    assert timeout == (5.0, 5.0)
    s = counted_session(GetOnly(Resp(401, {})))
    with pytest.raises(API.UniFiError):
        s.get_device_now(SW_MAC)
    s2 = counted_session(None)
    with pytest.raises(API.UniFiNotSent):
        s2.get_device_now(SW_MAC)
    s3 = counted_session(GetOnly(TimeoutError("slow")))
    with pytest.raises(TimeoutError):
        s3.get_device_now(SW_MAC)
    s4 = counted_session(GetOnly(Resp(200, {"data": [{"mac": GW_MAC}]})))
    assert s4.get_device_now(SW_MAC) is None
    s5 = counted_session(GetOnly(Resp(200, ValueError("html"))))
    assert s5.get_device_now(SW_MAC) is None
    assert s.sign_ins == s2.sign_ins == s3.sign_ins == s4.sign_ins == s5.sign_ins == 0


# ── third review ────────────────────────────────────────────────────────────

def signing_api(*answers, sign_in):
    """A real session whose command POSTs answer as given and whose sign-in
    runs `sign_in` (counted) in place of the network."""
    s = API.UniFiSession("host", "u", "p")
    s.unifi_os = True
    s.base = "https://host"
    first = MagicMock()
    first.post = MagicMock(side_effect=list(answers))
    s.session = first
    s.sign_ins = 0

    def _sign_in():
        s.sign_ins += 1
        return sign_in(s)
    s._sign_in = _sign_in
    return s


@pytest.mark.parametrize("failure", [
    API.UniFiError("login failed: HTTP 502"),
    API.UniFiError("login connection error: read timed out"),
    TimeoutError("read timed out"),
])
def test_a_sign_in_that_fails_after_a_401_is_not_sent(failure):
    def fails(_s):
        raise failure
    s = signing_api(Resp(401, {}), sign_in=fails)
    outcome, detail = s.power_cycle_port(SW_MAC, 2)
    assert outcome == "not sent"
    assert detail.startswith("the sign-in after a 401 failed (") and str(failure) in detail
    assert s.sign_ins == 1 and s.session.post.call_count == 1      # sent once, the 401


def test_a_sign_in_that_fails_after_a_401_is_not_counted_or_watched(monkeypatch):
    def fails(_s):
        raise API.UniFiError("login failed: HTTP 502")
    api = signing_api(Resp(401, {}), sign_in=fails)
    p, session, clock, made = setup(monkeypatch, api)
    act(p)
    assert lines(p.logger.error) == [
        "Power Cycle PoE Port: port 2 on Server Room US-24 was not power-cycled, because nothing "
        "the switch could act on was sent (the sign-in after a 401 failed (login failed: HTTP 502))."]
    assert not p.poe_checks and not p.poe_refused_at
    assert p.poe_requests.get((SW_MAC, 2)) == []
    assert not p.controllers[CTRL_ID].get("refusals")


def test_two_threads_that_meet_a_401_together_sign_in_once():
    import threading as _t
    import time as _time
    gate = _t.Barrier(2)

    def slow_sign_in(s):
        _time.sleep(0.2)                                 # the other thread arrives meanwhile
        fresh = MagicMock()
        fresh.post = MagicMock(return_value=Resp(200, {"meta": {"rc": "ok"}}))
        fresh.get = MagicMock(return_value=Resp(200, {"data": []}))
        s.session = fresh
        return True
    s = signing_api(sign_in=slow_sign_in)
    s.session.post = MagicMock(return_value=Resp(401, {}))
    s.session.get = MagicMock(return_value=Resp(401, {}))
    results = []

    def run(call):
        gate.wait()
        results.append(call())
    threads = [_t.Thread(target=run, args=(lambda: s.power_cycle_port(SW_MAC, 2),)),
               _t.Thread(target=run, args=(lambda: s.get_clients(),))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert s.sign_ins == 1
    assert ("accepted", "ok") in results and [] in results


def test_a_thread_that_waited_for_a_refused_sign_in_does_not_try_again():
    import threading as _t
    import time as _time
    held = {"armed": False}

    def refused(s):
        _time.sleep(0.2)
        raise API.UniFiLoginRefused(429)
    s = signing_api(sign_in=refused)
    s.session = None
    s.sign_in_allowed = lambda: not held["armed"]
    s.on_refused = lambda err: held.update(armed=True)
    errors = []

    def run():
        try:
            s.login()
        except API.UniFiError as err:
            errors.append(type(err).__name__)
    threads = [_t.Thread(target=run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert s.sign_ins == 1
    assert sorted(errors) == ["UniFiLoginRefused", "UniFiSignInHeld"]


def test_two_threads_asking_for_a_session_make_one(monkeypatch):
    import threading as _t
    import time as _time
    p, session, clock, made = setup(monkeypatch)
    cache = p.controllers[CTRL_ID]
    cache["session"] = None
    built = []

    class Slow(API.UniFiSession):
        def _sign_in(self):
            built.append(self)
            _time.sleep(0.2)
            self.session = MagicMock()
            return True
    del p._session_for                                   # the plugin's own, not setup's stand-in

    def slow_creds(dev):                                 # both threads pass the "no session" check
        _time.sleep(0.1)
        return ("host", "u", "p", 443, False)
    p._resolve_creds = slow_creds
    monkeypatch.setattr(MOD, "UniFiSession", Slow)
    dev = types.SimpleNamespace(id=CTRL_ID)
    gate = _t.Barrier(2)
    got = []

    def run():
        gate.wait()
        got.append(p._session_for(dev))
    threads = [_t.Thread(target=run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert len(built) == 1 and len(got) == 2 and got[0] is got[1]


def test_the_plugin_dates_a_poll_by_its_answer_for_the_came_back_check(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    port2 = PP.find_port(p.controllers[CTRL_ID]["devices_by_mac"][SW_MAC], 2)
    port2.update(link_down_count=5, uptime=500, last_connection={})
    act(p)                                               # sent at 2000
    cache = p.controllers[CTRL_ID]
    port2.update(link_down_count=6, uptime=25)
    cache.update(poll_ok=True, poll_started=2020.0, poll_epoch=2030.0)   # up by 2005 at the latest
    p._check_poe_cycles()
    assert p.poe_checks[(SW_MAC, 2)]["maybe"] == "the switch counted the link going down"
    p.poe_checks[(SW_MAC, 2)]["maybe"] = ""
    cache.update(poll_epoch=2024.0)                      # up by 1999 at the latest: before
    p._check_poe_cycles()
    assert p.poe_checks[(SW_MAC, 2)]["maybe"] == ""


class LockWatchedCache(dict):
    """A controller cache that records whether the hold lock was held each
    time the wait's figures were written."""
    WATCHED = ("refusals", "login_hold_until", "hold_armed_at")

    def __init__(self, lock, *a, **k):
        super().__init__(*a, **k)
        self.lock = lock
        self.writes = []

    def __setitem__(self, key, value):
        if key in self.WATCHED:
            self.writes.append((key, self.lock._is_owned()))
        super().__setitem__(key, value)


def test_the_poll_clears_the_wait_under_the_hold_lock(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    ctrl = MOD.indigo.devices[CTRL_ID]
    cache = LockWatchedCache(MOD.Plugin._hold_lock, p.controllers[CTRL_ID])
    cache.update(refusals=2, login_hold_until=1500.0, hold_armed_at=1200.0)   # an old wait, over
    p.controllers[CTRL_ID] = cache
    clock[0] = 2100.0
    p._session_for = MagicMock(return_value=live_controller())
    p._poll_controller(ctrl)
    assert cache["refusals"] == 0 and cache["login_hold_until"] == 0
    assert cache.writes and all(held for _, held in cache.writes)
    # And a refusal armed by another thread goes through the same lock.
    cache.writes.clear()
    p._arm_hold(cache)
    assert cache.writes and all(held for _, held in cache.writes)


# ── re-review of the third: a margin for both the figures' age and the clock ──

def _self_dropped(after_port, clients_after=None, polled=2060.0):
    """Before: ldc 5, link up 500 s, read at 1990. The request at 2000."""
    before = PP.port_snapshot(snap(link_down_count=5, uptime=500, **NO_CON), 2,
                              list(clients().values()), 1990)
    after = PP.port_snapshot(snap(link_down_count=6, **after_port), 2,
                             clients_after if clients_after is not None else aged(70), polled, polled + 1)
    return PP.drop_evidence(before, after, 2000)


@pytest.mark.parametrize("age", [25, 29])
def test_a_link_that_dropped_by_itself_just_before_is_only_may_have(age):
    # The camera dropped on its own at 1990 and relinked at 2008. Reads sent
    # at 2060 return figures `age` seconds old, so its uptime is 2060 - age - 2008.
    uptime = 2060 - age - 2008
    assert _self_dropped({"uptime": uptime, **NO_CON}) == ("the switch counted the link going down", False)
    # The same for the device on the port, which reconnected at 2008 too.
    later = copy.deepcopy(clients())
    later[HUB_MAC]["uptime"] = uptime
    later[CAM_MAC]["uptime"] = 400000 + 70
    assert _self_dropped(dict(NO_CON), list(later.values())) == \
        ("the switch counted the link going down", False)


def test_a_switch_clock_28_s_fast_is_only_may_have():
    # Relinked at 2008 by itself, reported as 2036 by a clock 28 s fast.
    con = {"last_connection": {"connected": True, "connected_at": 2036.0}}
    assert _self_dropped(con) == ("the switch counted the link going down", False)


@pytest.mark.parametrize("polled,age", [(2090, 0), (2120, 25)])
def test_a_link_back_70_s_after_the_request_is_proof(polled, age):
    uptime = polled - age - 2070                         # back at 2070
    assert _self_dropped({"uptime": uptime, **NO_CON}, polled=polled) == \
        ("the port's link started again after the request", True)
    con = {"last_connection": {"connected": True, "connected_at": 2070.0}}
    assert _self_dropped(con, polled=polled) == ("the switch counted the link going down", False)


def test_a_connect_time_in_milliseconds_is_read_as_seconds():
    T = 1_765_000_000.0                                  # a real epoch: December 2025
    ms = {"last_connection": {"connected": True, "connected_at": int((T + 70) * 1000)}}
    assert PP.port_snapshot(snap(**ms), 2, [], T + 90)["connected_at"] == T + 70
    secs = {"last_connection": {"connected": True, "connected_at": T + 70}}
    assert PP.port_snapshot(snap(**secs), 2, [], T + 90)["connected_at"] == T + 70
    assert PP.port_snapshot(snap(**NO_CON), 2, [], T + 90)["connected_at"] is None
    before = PP.port_snapshot(snap(last_connection={"connected": True,
                                                    "connected_at": int((T - 900) * 1000)}),
                              2, [], T - 10)
    assert before["connected_at"] == T - 900
    assert PP.drop_evidence(before, PP.port_snapshot(snap(**ms), 2, [], T + 90), T) == \
        ("the link came up again around the time of the request", False)
    early = {"last_connection": {"connected": True, "connected_at": int((T - 40) * 1000)}}
    assert PP.drop_evidence(before, PP.port_snapshot(snap(**early), 2, [], T + 90), T) == ("", False)


# ── re-review: one session lock per controller ──────────────────────────────

def test_a_slow_controller_does_not_hold_up_another(monkeypatch):
    import threading as _t
    p, session, clock, made = setup(monkeypatch)
    OTHER = CTRL_ID + 1
    for cid in (CTRL_ID, OTHER):
        p.controllers[cid] = {"session": None}
    release = _t.Event()

    class PerHost(API.UniFiSession):
        def _sign_in(self):
            if self.host == "slow":
                release.wait(5)
            self.session = MagicMock()
            return True
    del p._session_for
    p._resolve_creds = lambda dev: ("slow" if dev.id == CTRL_ID else "fast", "u", "p", 443, False)
    monkeypatch.setattr(MOD, "UniFiSession", PerHost)
    a = _t.Thread(target=p._session_for, args=(types.SimpleNamespace(id=CTRL_ID),))
    a.start()
    _t.Event().wait(0.1)                                 # A is now signing in, slowly
    got = []
    b = _t.Thread(target=lambda: got.append(p._session_for(types.SimpleNamespace(id=OTHER))))
    b.start()
    b.join(1.0)
    finished = not b.is_alive()
    release.set()
    a.join(5)
    b.join(5)
    assert finished, "controller B waited for controller A's sign-in"
    assert got and got[0].host == "fast"
    assert p._session_lock_for(CTRL_ID) is p._session_lock_for(CTRL_ID)
    assert p._session_lock_for(CTRL_ID) is not p._session_lock_for(OTHER)


# ── re-review: test gaps ────────────────────────────────────────────────────

class LoginResp:
    def __init__(self, status):
        self.status_code = status
        self.headers = {"x-csrf-token": "t"}


def fake_requests(monkeypatch, status=200, wait=None):
    """requests.Session as the real _sign_in sees it: its POST answers
    `status`, after `wait` (an Event) is set if one is given."""
    made = []

    class FakeHTTP:
        def __init__(self):
            self.headers = {}
            self.verify = None
            self.closed = False
            made.append(self)

        def post(self, *a, **k):
            if wait is not None:
                wait.wait(5)
            return LoginResp(status)

        def close(self):
            self.closed = True
    # Only Session: anything else the module reaches for still fails.
    monkeypatch.setattr(API, "requests", types.SimpleNamespace(Session=FakeHTTP))
    return made


def bare_session():
    s = API.UniFiSession("host", "u", "p")
    s.unifi_os = True
    return s


@pytest.mark.parametrize("status,error", [(502, API.UniFiError), (429, API.UniFiLoginRefused)])
def test_a_failed_sign_in_leaves_no_session_in_place(monkeypatch, status, error):
    made = fake_requests(monkeypatch, status)
    s = bare_session()
    with pytest.raises(error):
        s.login()
    assert s.session is None and len(made) == 1
    old = MagicMock()
    s.session = old                                      # an expired one, replaced after a 401
    s._failed_at = None
    with pytest.raises(error):
        s.login(replacing=old)
    assert s.session is old


def test_a_good_sign_in_puts_the_session_in_place(monkeypatch):
    made = fake_requests(monkeypatch, 200)
    s = bare_session()
    assert s.login() is True
    assert s.session is made[0] and made[0].headers["X-CSRF-Token"] == "t"


def test_a_refusal_the_session_armed_is_not_armed_again_by_the_poll(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    cache = p.controllers[CTRL_ID]
    cache["session"] = None
    ctrl = MOD.indigo.devices[CTRL_ID]

    class Refused(API.UniFiSession):
        def _sign_in(self):
            raise API.UniFiLoginRefused(429)
    del p._session_for
    p._resolve_creds = lambda dev: ("host", "u", "p", 443, False)
    monkeypatch.setattr(MOD, "UniFiSession", Refused)
    p._poll_controller(ctrl)
    assert cache["refusals"] == 1
    assert cache["login_hold_until"] - cache["hold_armed_at"] == MOD.login_hold_seconds(1)


def test_the_session_arms_the_wait_itself_before_anyone_else_can_try(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    cache = p.controllers[CTRL_ID]
    cache["session"] = None

    class Refused(API.UniFiSession):
        def _sign_in(self):
            raise API.UniFiLoginRefused(429)
    del p._session_for
    p._resolve_creds = lambda dev: ("host", "u", "p", 443, False)
    monkeypatch.setattr(MOD, "UniFiSession", Refused)
    with pytest.raises(API.UniFiLoginRefused) as caught:
        p._session_for(types.SimpleNamespace(id=CTRL_ID))
    assert caught.value.hold_armed is True
    assert cache["refusals"] == 1 and p._hold_left(cache)   # armed with nobody calling _login_refused
    with pytest.raises(API.UniFiSignInHeld):
        cache["session"].login()


def test_a_failed_first_sign_in_before_a_command_is_not_sent():
    s = bare_session()
    s.base = "https://host"

    def fails():
        raise API.UniFiError("login failed: HTTP 502")
    s._sign_in = fails
    with pytest.raises(API.UniFiNotSent) as caught:
        s._post_command({"cmd": "restart", "mac": AP_MAC})
    assert str(caught.value) == "the sign-in before sending failed (login failed: HTTP 502)"
    ok, msg = s.command(AP_MAC, "restart")
    assert not ok and "the sign-in before sending failed" in msg


# ── re-review: a failed sign-in is shared, and a closed session stays closed ─

def test_a_thread_that_waited_for_a_failed_sign_in_gets_the_failure():
    import threading as _t
    import time as _time
    s = bare_session()
    old = MagicMock()
    s.session = old
    tries = []

    def slow_fail():
        tries.append(1)
        _time.sleep(0.2)
        raise API.UniFiError("login failed: HTTP 502")
    s._sign_in = slow_fail
    gate = _t.Barrier(2)
    errors = []

    def run():
        gate.wait()
        try:
            s.login(replacing=old)
        except API.UniFiError as err:
            errors.append(str(err))
    threads = [_t.Thread(target=run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert len(tries) == 1
    assert sorted(errors) == ["login failed: HTTP 502",
                              "the sign-in had just failed (login failed: HTTP 502)"]
    with pytest.raises(API.UniFiError):                  # a later try is a real one
        s.login(replacing=old)
    assert len(tries) == 2


def test_a_session_closed_during_its_sign_in_stays_closed(monkeypatch):
    import threading as _t
    release = _t.Event()
    made = fake_requests(monkeypatch, 200, wait=release)
    s = bare_session()
    errors = []

    def run():
        try:
            s.login()
        except API.UniFiError as err:
            errors.append(err)
    t = _t.Thread(target=run)
    t.start()
    _t.Event().wait(0.1)                                 # the sign-in is under way
    s.close()                                            # the poll thread gives up on it
    release.set()
    t.join(5)
    assert s.session is None and made[0].closed
    assert len(errors) == 1 and isinstance(errors[0], API.UniFiNotSent)
    with pytest.raises(API.UniFiNotSent):
        s.login()                                        # and it is never signed in again
    assert len(made) == 1


# ── third review of 3732fd5: a time inside the margin is "may have" ─────────

NO_LDC = {"link_down_count": None}


def _no_counter(after_port, back_after, answer_delay=0.0, read_delay=50.0, clients_after=None):
    """A port with no link-down counter. Before: read at 990, link up since
    500. The request at 1000; the device back `back_after` s later; reads sent
    `read_delay` s after that, answered `answer_delay` s later with figures
    current at the answer."""
    before = PP.port_snapshot(snap(uptime=490, last_connection={"connected": True, "connected_at": 500.0},
                                   **NO_LDC), 2, list(clients().values()), 990)
    back = 1000.0 + back_after
    sent_reads = back + read_delay
    answered = sent_reads + answer_delay
    port = dict(NO_LDC)
    if "uptime" in after_port:
        port.update(uptime=answered - back, last_connection={})
    if "connected_at" in after_port:
        port.update(last_connection={"connected": True, "connected_at": back})
        port.setdefault("uptime", None)
    after = PP.port_snapshot(snap(**port), 2, clients_after or [], sent_reads, answered)
    return PP.drop_evidence(before, after, 1000.0)


@pytest.mark.parametrize("back_after,read_delay,answer_delay", [
    (10, 50, 0), (40, 20, 0), (55, 5, 0), (70, 20, 26)])
def test_a_quick_return_on_a_port_with_no_counter_is_may_have(back_after, read_delay, answer_delay):
    words, sure = _no_counter({"uptime": 1}, back_after, answer_delay, read_delay)
    assert (words, sure) == ("the port's link started again around the time of the request", False)
    words, sure = _no_counter({"connected_at": 1}, back_after, answer_delay, read_delay)
    assert (words, sure) == ("the link came up again around the time of the request", False)


def test_a_device_back_in_the_margin_reads_may_have_not_no_sign(monkeypatch):
    p, session, clock, made = setup(monkeypatch)
    PP.find_port(p.controllers[CTRL_ID]["devices_by_mac"][SW_MAC], 2).update(
        link_down_count=None, uptime=990, last_connection={})
    act(p)                                               # sent at 2000
    poll(p, clock, 60, uptime=20)                        # back at 2040
    for _ in range(4):
        poll(p, clock, 60, uptime=20 + 60 * (_ + 1))
    warn = lines(p.logger.warning)[-1]
    assert warn.startswith("Power Cycle PoE Port: Port 2 on Server Room US-24 may have lost power "
                           "(the port's link started again around the time of the request)")


def test_a_link_up_since_well_before_still_reads_nothing():
    before = PP.port_snapshot(snap(uptime=490, **NO_LDC, **NO_CON), 2, list(clients().values()), 990)
    after = PP.port_snapshot(snap(uptime=600, **NO_LDC, **NO_CON), 2, aged(110), 1100, 1100)
    assert PP.drop_evidence(before, after, 1000) == ("", False)
    con = {"last_connection": {"connected": True, "connected_at": 500.0}}
    after = PP.port_snapshot(snap(**NO_LDC, **con), 2, aged(110), 1100, 1100)
    assert PP.drop_evidence(PP.port_snapshot(snap(**NO_LDC, **con), 2, [], 990), after, 1000) == ("", False)


def test_a_connect_time_that_has_not_moved_inside_the_margin_is_nothing():
    con = {"last_connection": {"connected": True, "connected_at": 1020.0}}
    before = PP.port_snapshot(snap(**NO_LDC, **con), 2, [], 990)      # a fast clock
    assert PP.drop_evidence(before, PP.port_snapshot(snap(**NO_LDC, **con), 2, [], 1100), 1000) == ("", False)


def test_a_client_back_in_the_margin_is_may_have():
    later = copy.deepcopy(clients())
    later[HUB_MAC]["uptime"] = 30                        # back at 1050, read at 1080
    later[CAM_MAC]["uptime"] = 400000 + 90
    before = PP.port_snapshot(snap(**NO_LDC, **NO_CON), 2, list(clients().values()), 990)
    after = PP.port_snapshot(snap(**NO_LDC, **NO_CON), 2, list(later.values()), 1080)
    assert PP.drop_evidence(before, after, 1000) == \
        ("the device on the port reconnected around the time of the request", False)


# ── time guards ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("raw", [
    float("inf"), float("nan"), "inf",
    1_765_000_070 * 1_000_000,                           # microseconds
    1_765_000_000 + 3601,                                # over an hour ahead
])
def test_a_connect_time_that_cannot_be_right_is_missing(raw):
    T = 1_765_000_000.0
    row = snap(last_connection={"connected": True, "connected_at": raw})
    assert PP.port_snapshot(row, 2, [], T - 10, T)["connected_at"] is None


def test_a_connect_time_just_inside_the_hour_is_kept():
    T = 1_765_000_000.0
    row = snap(last_connection={"connected": True, "connected_at": T + 3600})
    assert PP.port_snapshot(row, 2, [], T - 10, T)["connected_at"] == T + 3600


@pytest.mark.parametrize("raw", [float("inf"), float("nan"), "nan"])
def test_an_uptime_that_is_not_a_number_is_missing(raw):
    row = snap(uptime=raw)
    cl = copy.deepcopy(clients())
    cl[HUB_MAC]["uptime"] = raw
    got = PP.port_snapshot(row, 2, list(cl.values()), 1990)
    assert got["port_uptime"] is None and HUB_MAC not in got["clients"]
    assert got["clients"][CAM_MAC] == 400000.0


# ── a session read once before it is closed ─────────────────────────────────

@pytest.mark.parametrize("closer", ["_poll_failed", "_login_refused"])
def test_a_session_cleared_by_another_thread_is_closed_once_without_error(monkeypatch, closer):
    p, session, clock, made = setup(monkeypatch)
    ctrl = MOD.indigo.devices[CTRL_ID]
    live = MagicMock()
    cache = ClosingCache(p.controllers[CTRL_ID])
    cache["session"] = live                              # cleared the moment it is read
    p.controllers[CTRL_ID] = cache
    err = API.UniFiLoginRefused(429) if closer == "_login_refused" else API.UniFiError("timed out")
    getattr(p, closer)(ctrl, cache, err)
    assert live.close.call_count == 1
    assert dict.get(cache, "session") is None


@pytest.mark.parametrize("closer", ["_poll_failed", "_login_refused"])
def test_no_session_to_close_is_fine(monkeypatch, closer):
    p, session, clock, made = setup(monkeypatch)
    ctrl = MOD.indigo.devices[CTRL_ID]
    cache = p.controllers[CTRL_ID]
    cache["session"] = None
    err = API.UniFiLoginRefused(429) if closer == "_login_refused" else API.UniFiError("timed out")
    getattr(p, closer)(ctrl, cache, err)
    assert cache["session"] is None and cache["poll_ok"] is False


# ── the order of the checks in login() ──────────────────────────────────────

def test_a_session_another_thread_got_wins_over_an_earlier_failure():
    # Thread A's sign-in failed after this thread asked; thread C's then
    # worked. This thread must use C's session, not hand back A's failure.
    import time as _time
    s = bare_session()
    old, new = MagicMock(), MagicMock()
    s.session = new
    s._failed_at = _time.monotonic() + 100
    s._failed_why = "login failed: HTTP 502"

    def must_not():
        raise AssertionError("signed in again")
    s._sign_in = must_not
    assert s.login(replacing=old) is True
    assert s.session is new
    s.session = old                                      # no newer session: the failure stands
    with pytest.raises(API.UniFiError, match="had just failed"):
        s.login(replacing=old)



def test_the_margin_band_dates_an_uptime_by_the_answer():
    # Reads sent at 1020, answered at 1030, up 25 s: the link came up at 1005
    # at the latest, after the request at 1000, so "may have". Dated by when
    # the reads went out it would be 995, before the request, and nothing.
    before = PP.port_snapshot(snap(uptime=490, **NO_LDC, **NO_CON), 2, [], 990)
    after = PP.port_snapshot(snap(uptime=25, **NO_LDC, **NO_CON), 2, [], 1020, 1030)
    assert PP.drop_evidence(before, after, 1000) == \
        ("the port's link started again around the time of the request", False)


def test_the_margin_band_needs_the_link_up():
    # A link down before and after: its uptime and connect time are left over
    # from before, so they show nothing.
    before = PP.port_snapshot(snap(up=False, uptime=490, **NO_LDC, **NO_CON), 2, [], 990)
    left = snap(up=False, uptime=20, **NO_LDC, last_connection={"connected": False, "connected_at": 1010.0})
    assert PP.drop_evidence(before, PP.port_snapshot(left, 2, [], 1080), 1000) == ("", False)


# ── 0.11.1: the live run of 08-12-2026 ──────────────────────────────────────
# tests/fixtures/poe_cycle_us8_60w_2026-12-08.json says where each figure came
# from. 0.11.0 read this real cycle as sure on a connect time that was the
# controller noticing the camera again, about 100 s after its link came back.

def live_run():
    import json
    with open(os.path.join(HERE, "fixtures", "poe_cycle_us8_60w_2026-12-08.json"), encoding="utf-8") as f:
        return json.load(f)


def test_the_live_cycle_reads_may_have_on_its_counter():
    run = live_run()
    before = PP.port_snapshot(run["before"], run["port_idx"], [], run["sent_at"] - 5)
    after = PP.port_snapshot(run["after"], run["port_idx"], [], run["poll_started"], run["poll_answered"])
    assert after["port_uptime"] is None                  # the US-8-60W gives no port uptime
    assert after["connected_at"] - run["ping"]["answering_from"] > 60   # noticed late
    assert PP.drop_evidence(before, after, run["sent_at"]) == ("the switch counted the link going down", False)


def test_a_late_connect_time_after_a_drop_by_itself_is_not_proof():
    # The danger the live run showed: a camera that rebooted by itself 10 s
    # before the request and relinked 20 s after it, noticed by the controller
    # about 100 s later, has a connect time more than 60 s after the request.
    run = live_run()
    sent = run["sent_at"]
    after_row = copy.deepcopy(run["before"])
    after_row["port_table"][0]["last_connection"].update(connected_at=sent + 120, last_seen=sent + 120)
    before = PP.port_snapshot(run["before"], 7, [], sent - 5)
    after = PP.port_snapshot(after_row, 7, [], sent + 135, sent + 141)
    assert PP.drop_evidence(before, after, sent) == ("the link came up again around the time of the request", False)


def test_the_live_cycle_closes_with_may_have_through_the_plugin(monkeypatch):
    run = live_run()
    mac = run["before"]["mac"]
    p, session, clock, made = setup(monkeypatch, poll_started=run["sent_at"] - 40.0,
                                    poll_epoch=run["sent_at"] - 35.0)
    cache = p.controllers[CTRL_ID]
    cache["devices_by_mac"] = {mac: copy.deepcopy(run["before"])}
    cache["clients_by_mac"] = {}
    clock[0] = float(run["sent_at"])
    act(p, device_mac=mac, port_idx="7")
    assert (mac, 7) in p.poe_checks
    # Every poll after the request reads what was read afterwards.
    for started in range(run["sent_at"] + 20, run["sent_at"] + 380, 60):
        clock[0] = float(started + 6)
        cache.update(poll_ok=True, poll_started=float(started), poll_epoch=float(started + 6),
                     devices_by_mac={mac: copy.deepcopy(run["after"])})
        p._check_poe_cycles()
    assert not p.poe_checks
    assert not any("lost power and came back" in x for x in lines(p.logger.info))
    assert lines(p.logger.warning)[-1].startswith(
        "Power Cycle PoE Port: Port 7 on Garage Switch may have lost power (the switch counted "
        "the link going down)")
