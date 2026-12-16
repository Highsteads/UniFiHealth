#! /usr/bin/env python3
# -*- coding: utf-8 -*-
# Filename:    test_review_w1_2026_12_16.py
# Description: Deep review 16-12-2026, batch w1 (writes to the network and the
#              sign-in): one test or more for each finding fixed in
#              unifi_api.py, client_control.py, poe_ports.py and the write
#              paths of plugin.py. Nothing here reaches a network: requests is
#              replaced by a fake that answers by URL, and plugin sessions are
#              mocks.
# Author:      CliveS & Claude Opus 5.5
# Date:        16-12-2026
# Version:     1.0
#
# Fixture sources: the reply shapes ({"meta": {"rc": ...}, "data": [...]},
#   api.err.InvalidTargetPort, api.err.NotFound) are those recorded from the
#   house UDR7 in the existing suites (test_poe_power_cycle.py header). The
#   legacy controller's 400 api.err.Invalid to a wrong password and UniFi OS's
#   499 for a two-step account come from aiounifi (MIT) and the UniFi
#   community API notes, not from a controller here. X-Updated-CSRF-Token is
#   the header aiounifi reads; not yet seen on the house's console.

import os
import sys
import types
from unittest.mock import MagicMock

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import test_guide_faults as base   # noqa: E402  (stubs indigo and loads the plugin)
import test_poe_power_cycle as poe  # noqa: E402

MOD = base.MOD
API = sys.modules["unifi_api"]
import poe_ports as PP        # noqa: E402
import client_control as CC   # noqa: E402

SERVER = base.SERVER
CTRL_ID = poe.CTRL_ID
AP_MAC = poe.AP_MAC
GW_MAC = poe.GW_MAC
SW_MAC = poe.SW_MAC
PHONE = "aa:bb:cc:00:00:09"


# -- a fake requests module -------------------------------------------------

class Reply:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code = status
        self.headers = headers or {}
        self._body = {"meta": {"rc": "ok"}, "data": []} if body is None else body

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


def ok(data=None):
    return Reply(200, {"meta": {"rc": "ok"}, "data": data if data is not None else []})


class Net:
    """requests stand-in. answers: {needle: Reply, Exception, or list of
    them, taken in turn}. Every call is recorded in .calls."""

    def __init__(self, answers, head=None):
        self.answers = answers
        self.head_reply = head if head is not None else Reply(200)
        self.calls = []
        net = self

        class Http:
            def __init__(self):
                self.headers = {}
                self.verify = None

            def _go(self, method, url, **kw):
                net.calls.append((method, url, kw, dict(self.headers)))
                for needle, reply in net.answers.items():
                    verb, _, rest = needle.partition(" ")
                    if rest and verb.isupper():
                        if verb != method or rest not in url:
                            continue
                    elif needle not in url:
                        continue
                    if isinstance(reply, list):
                        reply = reply.pop(0) if len(reply) > 1 else reply[0]
                    if isinstance(reply, Exception):
                        raise reply
                    return reply
                return Reply(404, {})

            def get(self, url, **kw):
                return self._go("GET", url, **kw)

            def post(self, url, **kw):
                return self._go("POST", url, **kw)

            def put(self, url, **kw):
                return self._go("PUT", url, **kw)

            def close(self):
                pass

        self.Session = Http

    def head(self, url, **kw):
        self.calls.append(("HEAD", url, kw, {}))
        if isinstance(self.head_reply, Exception):
            raise self.head_reply
        return self.head_reply

    def sent(self, method, needle=""):
        return [c for c in self.calls if c[0] == method and needle in c[1]]


def api(monkeypatch, answers, head=None, unifi_os=True, **kw):
    net = Net(answers, head)
    monkeypatch.setattr(API, "requests", net)
    args = dict(host="192.0.2.1", username="u", password="p")
    args.update(kw)
    s = API.UniFiSession(args.pop("host"), args.pop("username"), args.pop("password"), **args)
    if unifi_os is not None:
        s.unifi_os = unifi_os
    return s, net


LOGIN = {"/api/auth/login": Reply(200)}


# -- finding 1: Restart Access Point and the router -------------------------

def ap_plugin(monkeypatch, row_extra=None, mac=AP_MAC, command=None):
    session = MagicMock()
    session.command.return_value = command or API.WriteResult("done", "ok")
    p, session, clock, made = poe.setup(monkeypatch, session=session)
    monkeypatch.setattr(MOD, "UNIFI_HOST", "192.0.2.1")
    row = p.controllers[CTRL_ID]["devices_by_mac"][mac]
    row.update({"state": 1, "ip": "192.0.2.20"})
    row.update(row_extra or {})
    ap = base.FakeDev(dev_id=42, type_id="unifiAP", name="Hall AP")
    ap.address = mac
    p.ap_devices = {42: CTRL_ID}
    return p, session, clock, ap


def test_restart_is_refused_for_a_console_that_is_also_the_router(monkeypatch):
    p, session, clock, gw = ap_plugin(monkeypatch, mac=GW_MAC)
    p.action_restart_ap(None, gw)
    assert not session.command.called
    text = " ".join(poe.lines(p.logger.error))
    assert "this is the router as well" in text and "internet" in text


def test_restart_is_refused_for_the_ap_at_the_controllers_own_address(monkeypatch):
    p, session, clock, ap = ap_plugin(monkeypatch, row_extra={"ip": "192.0.2.1"})
    p.action_restart_ap(None, ap)
    assert not session.command.called


def test_locate_is_still_allowed_on_a_console(monkeypatch):
    p, session, clock, gw = ap_plugin(monkeypatch, mac=GW_MAC)
    p.action_locate_ap(None, gw)
    session.command.assert_called_once_with(GW_MAC, "set-locate")


def test_restart_is_refused_for_an_access_point_that_is_not_connected(monkeypatch):
    p, session, clock, ap = ap_plugin(monkeypatch, row_extra={"state": 0})
    p.action_restart_ap(None, ap)
    assert not session.command.called
    assert "not show it as connected" in " ".join(poe.lines(p.logger.error))


def test_one_access_point_is_restarted_at_most_once_in_ten_minutes(monkeypatch):
    p, session, clock, ap = ap_plugin(monkeypatch)
    p.action_restart_ap(None, ap)
    clock[0] += MOD.AP_RESTART_WAIT_SECONDS - 30
    p.action_restart_ap(None, ap)
    assert session.command.call_count == 1
    assert "less than" in " ".join(poe.lines(p.logger.warning))
    clock[0] += 60
    p.action_restart_ap(None, ap)
    assert session.command.call_count == 2


# -- findings 4, 13, 17: a lost reply is "may have", never "failed" ---------

def test_command_sorts_a_lost_reply_and_a_5xx_as_unknown(monkeypatch):
    s, net = api(monkeypatch, dict(LOGIN, **{"cmd/devmgr": OSError("read timed out")}))
    result = s.command(AP_MAC, "restart")
    assert result.outcome == "unknown" and "may have" in result.message and not result[0]
    s, net = api(monkeypatch, dict(LOGIN, **{"cmd/devmgr": Reply(502, {})}))
    assert s.command(AP_MAC, "restart").outcome == "unknown"
    assert len(net.sent("POST", "cmd/devmgr")) == 1, "never resent"


def test_station_command_sorts_a_lost_reply_as_unknown(monkeypatch):
    s, net = api(monkeypatch, dict(LOGIN, **{"cmd/stamgr": OSError("reset")}))
    result = s.station_command(PHONE, "block-sta")
    assert result.outcome == "unknown"
    assert len(net.sent("POST", "cmd/stamgr")) == 1


def test_a_command_that_could_not_sign_in_is_not_sent(monkeypatch):
    s, net = api(monkeypatch, {"/api/auth/login": Reply(502, {})})
    result = s.command(AP_MAC, "restart")
    assert result.outcome == "not sent" and not net.sent("POST", "cmd/")


def test_a_lost_restart_reply_says_may_have_and_arms_the_wait(monkeypatch):
    lost = API.WriteResult("unknown", "the controller did not answer (timed out), so it may have acted")
    p, session, clock, ap = ap_plugin(monkeypatch, command=lost)
    p.action_restart_ap(None, ap)
    assert not p.logger.error.called
    warn = " ".join(poe.lines(p.logger.warning))
    assert "may have" in warn and "not sent again" in warn and "failed" not in warn
    assert p.next_update == 0.0
    p.action_restart_ap(None, ap)
    assert session.command.call_count == 1, "the wait was armed by the lost reply"


def client_plugin(monkeypatch, result, known_blocked=True):
    session = MagicMock()
    session.station_command.return_value = result
    session.get_known_clients.return_value = [{"mac": PHONE, "blocked": known_blocked}]
    p, session, clock, made = poe.setup(monkeypatch, session=session)
    p.controllers[CTRL_ID]["clients_by_mac"] = {PHONE: {"mac": PHONE, "ip": "192.0.2.50", "is_wired": False}}
    p._my_addresses = lambda controller: {"192.0.2.9"}
    p._my_macs = lambda: set()
    c = base.FakeDev(dev_id=40, type_id="unifiClient", name="Phone")
    c.address = PHONE
    p.client_devices = {40: CTRL_ID}
    return p, session, clock, c


def test_a_lost_block_reply_is_read_back_and_arms_the_wait(monkeypatch):
    p, session, clock, c = client_plugin(monkeypatch, API.WriteResult("unknown", "no answer, so it may have acted"))
    p.action_block_client(None, c)
    assert not p.logger.error.called
    assert "may have" in " ".join(poe.lines(p.logger.warning))
    session.get_known_clients.assert_called_once_with(read_timeout=MOD.ACTION_READ_SECONDS)
    assert "now blocked" in " ".join(poe.lines(p.logger.info))
    p.action_block_client(None, c)
    assert session.station_command.call_count == 1, "not sent again within the minute"


def test_a_lost_block_reply_with_no_block_on_record_says_not_done(monkeypatch):
    p, session, clock, c = client_plugin(monkeypatch, API.WriteResult("unknown", "no answer"),
                                         known_blocked=False)
    p.action_block_client(None, c)
    assert "as far as can be seen it was not done" in " ".join(poe.lines(p.logger.warning))


# -- findings 5, 47: accepted, but the read-back failed ---------------------

def tx_row(mode="auto"):
    return {"_id": "ap1", "mac": AP_MAC, "radio_table": [{"radio": "ng", "tx_power_mode": mode}]}


def test_tx_power_accepted_but_unreadable_is_unconfirmed_not_unchanged(monkeypatch):
    s, net = api(monkeypatch, dict(LOGIN, **{"stat/device": [ok([tx_row()]), Reply(503, {})],
                                            "upd/device": ok()}))
    result = s.set_radio_tx_power("ap1", "ng", "high")
    assert result.outcome == "unconfirmed" and "could not be read back" in result.message


def test_tx_power_lost_reply_that_reads_back_right_is_done(monkeypatch):
    s, net = api(monkeypatch, dict(LOGIN, **{"stat/device": [ok([tx_row()]), ok([tx_row("high")])],
                                            "upd/device": OSError("timed out")}))
    result = s.set_radio_tx_power("ap1", "ng", "high")
    assert result.outcome == "done"
    assert len(net.sent("PUT")) == 1


def test_tx_power_lost_reply_that_reads_back_old_is_may_have(monkeypatch):
    s, net = api(monkeypatch, dict(LOGIN, **{"stat/device": [ok([tx_row()]), ok([tx_row()])],
                                            "upd/device": OSError("timed out")}))
    result = s.set_radio_tx_power("ap1", "ng", "high")
    assert result.outcome == "unknown" and "may have" in result.message


def rssi_doc(value=-80, enabled=False):
    return {"_id": "ap1", "radio_table": [{"radio": "na", "min_rssi": value, "min_rssi_enabled": enabled}]}


def test_min_rssi_accepted_but_unreadable_is_unconfirmed(monkeypatch):
    s, net = api(monkeypatch, dict(LOGIN, **{"PUT rest/device/ap1": ok(),
                                            "rest/device/ap1": [ok([rssi_doc()]), Reply(503, {})]}))
    result = s.set_radio_min_rssi("ap1", "na", -70)
    assert result.outcome == "unconfirmed"


def test_the_plugin_says_probably_changed_for_an_unconfirmed_tx_power(monkeypatch):
    p, session, clock, ap = ap_plugin(monkeypatch)
    session.set_radio_tx_power.return_value = API.WriteResult(
        "unconfirmed", "the controller took the change, but it could not be read back to check (x)")
    p.action_set_tx_power(types.SimpleNamespace(props={"band": "ng", "powerMode": "high"}), ap)
    assert not p.logger.error.called
    assert "probably changed" in " ".join(poe.lines(p.logger.warning))


# -- finding 6 and 29: what a PoE port feeds, and a switch that is not there -

def with_ap_on_port_2():
    rows = poe.devices()
    rows[AP_MAC]["uplink"] = {"uplink_mac": SW_MAC, "uplink_remote_port": 2}
    return rows


def test_the_port_list_names_an_access_point_fed_by_the_port():
    rows = with_ap_on_port_2()
    menu = dict(PP.port_menu(rows[SW_MAC], [], rows))
    assert "Living Room In-Wall (access point)" in menu["2"]


def test_a_port_feeding_a_switch_is_refused():
    rows = poe.devices()
    rows[poe.FLEX_MAC]["uplink"] = {"uplink_mac": SW_MAC, "uplink_remote_port": 2}
    why = PP.power_cycle_refusal(rows[SW_MAC], 2, rows)
    assert "Living Room Flex" in why and "everything behind it" in why
    assert PP.power_cycle_refusal(rows[SW_MAC], 2, with_ap_on_port_2()) == ""


def test_a_port_carrying_this_mac_or_the_uplink_is_refused():
    rows = poe.devices()
    me = [{"mac": "aa:bb:cc:99:99:99", "ip": "192.0.2.9", "sw_mac": SW_MAC, "sw_port": 2}]
    assert "computer running Indigo" in PP.power_cycle_refusal(rows[SW_MAC], 2, rows, me, {"192.0.2.9"})
    rows[SW_MAC]["port_table"][1]["is_uplink"] = True
    assert "own link" in PP.power_cycle_refusal(rows[SW_MAC], 2, rows)


def test_a_switch_shown_as_not_connected_is_refused():
    row = poe.switch_row()
    row["state"] = 0
    assert "connected" in PP.power_cycle_refusal(row, 2)
    row["state"] = 1
    assert PP.power_cycle_refusal(row, 2) == ""


def test_the_power_cycle_line_names_the_access_point_on_the_port(monkeypatch):
    p, session, clock, made = poe.setup(monkeypatch, devices_by_mac=with_ap_on_port_2())
    poe.act(p)
    assert any("Living Room In-Wall" in x for x in poe.all_lines(p))


# -- finding 63: Power Cycle This Port, by behaviour ------------------------

def test_power_cycle_this_port_sends_for_its_own_switch_and_port(monkeypatch):
    p, session, clock, made = poe.setup(monkeypatch)
    port_dev = base.FakeDev(dev_id=31, type_id="unifiPort", name="Port 2")
    port_dev.address = SW_MAC
    port_dev.pluginProps = {"unifi_controller": str(CTRL_ID), "portIdx": "2"}
    p.port_devices = {31: CTRL_ID}
    p.action_power_cycle_port_device(None, port_dev)
    assert session.asks == [(SW_MAC, 2)]
    port_dev.pluginProps["portIdx"] = "20"     # not supplying power: refused, nothing sent
    clock[0] += 1000
    p.action_power_cycle_port_device(None, port_dev)
    assert session.asks == [(SW_MAC, 2)]


# -- finding 7: the preview with nothing read -------------------------------

def test_preview_with_no_controller_read_does_not_say_safe(monkeypatch):
    p = base.plugin()
    p._each_controller = lambda: iter([])
    p.menu_preview_min_rssi({"minRssi": "-70", "band": "ng"})
    info = " ".join(poe.lines(p.logger.info))
    assert "No client sits" not in info and "safe" not in info
    assert "No controller could be read" in " ".join(poe.lines(p.logger.warning))


def test_preview_lists_a_client_with_no_signal_instead_of_reading_zero(monkeypatch):
    p = base.plugin()
    s = MagicMock()
    s.get_devices.return_value = []
    s.get_clients.return_value = [{"name": "Kettle", "radio": "ng", "ap_mac": "x"}]
    dev = base.FakeDev(dev_id=7)
    p._each_controller = lambda: iter([(dev, s)])
    p._min_rssi_refusal = lambda d, sess: ""
    p.menu_preview_min_rssi({"minRssi": "-70", "band": "ng"})
    assert "Kettle" in " ".join(poe.lines(p.logger.warning))
    assert "disconnected: its signal is 0" not in " ".join(poe.lines(p.logger.warning))


# -- findings 10, 15: a UniFi OS console on another port --------------------

def test_a_unifi_os_console_on_another_port_keeps_its_port(monkeypatch):
    s, net = api(monkeypatch, dict(LOGIN, **{"stat/device": ok([])}), unifi_os=None, port="11443")
    s.get_devices()
    assert s.unifi_os is True
    assert all(c[1].startswith("https://192.0.2.1:11443/") for c in net.calls if c[0] != "HEAD")
    s, net = api(monkeypatch, dict(LOGIN, **{"stat/device": ok([])}), port=443)
    s.get_devices()
    assert net.sent("GET")[0][1].startswith("https://192.0.2.1/proxy/network/api/")


# -- findings 11, 67, 91: legacy and two-step sign-ins ----------------------

def test_a_legacy_wrong_password_is_a_refusal(monkeypatch):
    s, net = api(monkeypatch, {"/api/login": Reply(400, {"meta": {"rc": "error", "msg": "api.err.Invalid"}})},
                 unifi_os=False, port=8443)
    with pytest.raises(API.UniFiLoginRefused) as err:
        s.login()
    assert err.value.status == 400
    assert net.sent("POST")[0][1] == "https://192.0.2.1:8443/api/login"


def test_a_two_step_account_is_a_refusal_with_its_own_words(monkeypatch):
    s, net = api(monkeypatch, {"/api/auth/login": Reply(499, {})})
    with pytest.raises(API.UniFiLoginRefused) as err:
        s.login()
    assert "two-step" in str(err.value)


def test_a_legacy_read_uses_the_legacy_path(monkeypatch):
    s, net = api(monkeypatch, {"/api/login": Reply(200), "stat/sta": ok([{"mac": PHONE}])},
                 unifi_os=False, port=8443)
    assert s.get_clients() == [{"mac": PHONE}]
    assert net.sent("GET")[0][1] == "https://192.0.2.1:8443/api/s/default/stat/sta"


# -- finding 49: what the first check says ----------------------------------

def test_detect_reads_a_redirect_as_legacy_and_an_error_as_unknown(monkeypatch):
    s, net = api(monkeypatch, {}, head=Reply(302), unifi_os=None)
    assert s.detect() is False
    s, net = api(monkeypatch, {}, head=Reply(503), unifi_os=None)
    with pytest.raises(API.UniFiError):
        s.detect()
    assert s.unifi_os is None, "asked again at the next check"
    s, net = api(monkeypatch, {}, head=Reply(429), unifi_os=None)
    with pytest.raises(API.UniFiLoginRefused):
        s.detect()


# -- finding 12: a 200 that is an error -------------------------------------

@pytest.mark.parametrize("body", [
    {"meta": {"rc": "error", "msg": "api.err.NoSiteContext"}, "data": []},
    {"meta": {"rc": "ok"}, "data": None},
    {"meta": {"rc": "ok"}},
    ["not", "an", "object"],
])
def test_a_200_that_is_not_a_good_answer_raises(monkeypatch, body):
    s, net = api(monkeypatch, dict(LOGIN, **{"stat/device": Reply(200, body)}))
    with pytest.raises(API.UniFiHTTPError):
        s.get_devices()


def test_a_read_error_is_said_in_words(monkeypatch):
    s, net = api(monkeypatch, dict(LOGIN, **{"stat/device": Reply(503, {})}))
    with pytest.raises(API.UniFiError) as err:
        s.get_devices()
    assert "device list" in str(err.value) and "->" not in str(err.value)


# -- findings 27, 52, 58, 92: host, port and Verify SSL ---------------------

@pytest.mark.parametrize("bad", ["abc", "0", "70000", "4.5", True])
def test_a_bad_port_is_a_plain_error(bad):
    with pytest.raises(API.UniFiError) as err:
        API.clean_port(bad)
    assert "whole number from 1 to 65535" in str(err.value)


def test_port_and_host_are_cleaned():
    assert API.clean_port("") == 443 and API.clean_port(" 8443 ") == 8443 and API.clean_port(None) == 443
    assert API.clean_host(" https://192.0.2.1/network ") == "192.0.2.1"
    s = API.UniFiSession(" https://192.0.2.1/ ", "u", "p", port="8443", verify="false")
    assert s.host == "192.0.2.1" and s.port == 8443 and s.verify is False
    assert API.UniFiSession("192.0.2.1", "u", "p", verify="true").verify is True
    with pytest.raises(API.UniFiError):
        API.UniFiSession("192.0.2.1", "u", "p", port="eighty")


def test_the_controller_dialog_refuses_a_bad_port(monkeypatch):
    monkeypatch.setattr(MOD.indigo, "Dict", dict, raising=False)
    p = base.plugin()
    values = {"address": "https://192.0.2.1/", "username": "u", "password": "p", "port": "443x"}
    result = p.validateDeviceConfigUi(dict(values), "unifiController", 7)
    assert result[0] is False and "port" in result[2]
    values["port"] = ""
    result = p.validateDeviceConfigUi(dict(values), "unifiController", 7)
    assert result[0] is True and result[1]["address"] == "192.0.2.1"


# -- findings 30, 101: the block guard does not fail open -------------------

def test_a_block_is_refused_when_this_macs_addresses_cannot_be_read():
    why = CC.block_refusal(PHONE, {"ip": "192.0.2.50"}, set(), set(), set())
    assert "could not be read" in why


def test_a_block_of_the_controllers_own_address_is_refused():
    why = CC.block_refusal(PHONE, {"ip": "192.0.2.1"}, set(), {"192.0.2.9"}, set(), "192.0.2.1")
    assert "controller" in why


def test_an_empty_mac_read_is_tried_again(monkeypatch):
    p = base.plugin()
    answers = [set(), {"aa:bb:cc:99:99:99"}]
    monkeypatch.setattr(MOD.client_control, "local_macs", lambda: answers.pop(0))
    assert p._my_macs() == set()
    assert p._my_macs() == {"aa:bb:cc:99:99:99"}


def test_local_addresses_finds_something_on_this_machine():
    # the old test passed for an empty answer; this one does not
    assert CC.local_addresses("192.0.2.1") or CC.local_addresses("")


# -- findings 33, 66, 60: the minimum RSSI menu items -----------------------

def rssi_plugin(results):
    p = base.plugin()
    s = MagicMock()
    s.get_devices.return_value = [{"_id": "ap1", "name": "Hall AP", "type": "uap",
                                   "radio_table": [{"radio": "na"}]}]
    s.set_radio_min_rssi.side_effect = results
    dev = base.FakeDev(dev_id=7)
    p._each_controller = lambda: iter([(dev, s)])
    p._min_rssi_refusal = lambda d, sess: ""
    return p, s


def test_apply_reads_a_dry_run_string_false_as_not_a_dry_run():
    p, s = rssi_plugin([API.WriteResult("done", "changed")])
    p.menu_apply_min_rssi({"minRssi": "-70", "band": "na", "enable": "true", "dryRun": "false"})
    assert s.set_radio_min_rssi.call_args.kwargs["dry_run"] is False


def test_apply_with_no_dry_run_field_is_a_dry_run_and_says_would_change():
    p, s = rssi_plugin([API.WriteResult("would change", "would change it")])
    p.menu_apply_min_rssi({"minRssi": "-70", "band": "na"})
    assert s.set_radio_min_rssi.call_args.kwargs["dry_run"] is True
    closing = poe.lines(p.logger.info)[-1]
    assert "1 would change" in closing and "changed" not in closing.replace("would change", "")


def test_apply_refuses_a_level_out_of_range_before_any_read():
    p, s = rssi_plugin([])
    assert p.menu_apply_min_rssi({"minRssi": "-30", "band": "na", "dryRun": False}) is False
    assert not s.get_devices.called
    assert p.menu_preview_min_rssi({"minRssi": "-99", "band": "na"}) is False


def test_apply_can_be_kept_to_one_controller():
    p, s = rssi_plugin([API.WriteResult("done", "changed")])
    p.menu_apply_min_rssi({"minRssi": "-70", "band": "na", "dryRun": False, "unifi_controller": "99"})
    assert not s.get_devices.called


# -- findings 33, 85, 34/48: Set Transmit Power -----------------------------

def test_tx_power_needs_a_band_and_a_mode(monkeypatch):
    p, session, clock, ap = ap_plugin(monkeypatch)
    p.action_set_tx_power(types.SimpleNamespace(props={}), ap)
    assert not session.set_radio_tx_power.called
    assert "does not say which band" in " ".join(poe.lines(p.logger.error))


def test_tx_power_waits_for_a_controller_not_answering_and_never_signs_in(monkeypatch):
    p, session, clock, ap = ap_plugin(monkeypatch)
    p.controllers[CTRL_ID]["poll_ok"] = False
    p.action_set_tx_power(types.SimpleNamespace(props={"band": "ng", "powerMode": "high"}), ap)
    assert not session.set_radio_tx_power.called


def test_tx_power_on_one_band_is_changed_once_in_five_minutes(monkeypatch):
    p, session, clock, ap = ap_plugin(monkeypatch)
    session.set_radio_tx_power.return_value = API.WriteResult("done", "changed from Auto to High")
    props = types.SimpleNamespace(props={"band": "ng", "powerMode": "high"})
    p.action_set_tx_power(props, ap)
    p.action_set_tx_power(props, ap)
    assert session.set_radio_tx_power.call_count == 1
    assert session.set_radio_tx_power.call_args.kwargs["mac"] == AP_MAC


def test_tx_power_reads_one_device_with_a_short_wait(monkeypatch):
    s, net = api(monkeypatch, dict(LOGIN, **{"stat/device/" + AP_MAC: ok([tx_row("high")]),
                                            "stat/device": ok([tx_row()])}))
    s.session = net.Session()
    s.base = "https://192.0.2.1"
    result = s.set_radio_tx_power("ap1", "ng", "high", mac=AP_MAC)
    assert result.outcome == "unchanged"
    get = net.sent("GET")[0]
    assert get[1].endswith("stat/device/" + AP_MAC) and get[2]["timeout"][1] == API.ACTION_READ_SECONDS


# -- finding 36: the CSRF token, and a 403 on a write -----------------------

def test_a_new_csrf_token_from_a_reply_is_kept(monkeypatch):
    s, net = api(monkeypatch, {"/api/auth/login": Reply(200, headers={"x-csrf-token": "one"}),
                               "stat/device": Reply(200, {"meta": {"rc": "ok"}, "data": []},
                                                    headers={"x-updated-csrf-token": "two"}),
                               "cmd/devmgr": ok()})
    s.get_devices()
    s.command(AP_MAC, "set-locate")
    assert net.sent("POST", "cmd/devmgr")[0][3]["X-CSRF-Token"] == "two"


def test_a_403_on_a_write_signs_in_again_once_and_never_loops(monkeypatch):
    s, net = api(monkeypatch, dict(LOGIN, **{"cmd/devmgr": Reply(403, {})}))
    result = s.command(AP_MAC, "set-locate")
    assert len(net.sent("POST", "cmd/devmgr")) == 2
    assert len(net.sent("POST", "/api/auth/login")) == 2
    assert result.outcome == "refused"


def test_a_power_cycle_403_is_not_resent(monkeypatch):
    s, net = api(monkeypatch, dict(LOGIN, **{"cmd/devmgr": Reply(403, {})}))
    s.login()
    s.power_cycle_port(SW_MAC, 2)
    assert len(net.sent("POST", "cmd/devmgr")) == 1


# -- finding 51: min RSSI does not blame Network 10 for a sign-in -----------

def test_min_rssi_passes_a_refused_sign_in_up(monkeypatch):
    s, net = api(monkeypatch, {"/api/auth/login": Reply(429, {})})
    with pytest.raises(API.UniFiLoginRefused):
        s.set_radio_min_rssi("ap1", "na", -70)


def test_min_rssi_names_network_10_only_for_a_missing_route(monkeypatch):
    s, net = api(monkeypatch, dict(LOGIN, **{"rest/device": Reply(404, {})}))
    assert "Network 10" in s.set_radio_min_rssi("ap1", "na", -70).message
    s, net = api(monkeypatch, dict(LOGIN, **{"rest/device": Reply(503, {})}))
    message = s.set_radio_min_rssi("ap1", "na", -70).message
    assert "Network 10" not in message and "could not be read" in message


# -- finding 53: words ------------------------------------------------------

def test_a_429_on_the_api_key_is_not_called_a_wrong_key():
    text = API.describe_login_refusal(429, api_key=True)
    assert "limiting" in text and "wrong" not in text


# -- finding 54: ASCII in the three files this batch owns -------------------

@pytest.mark.parametrize("name", ["unifi_api.py", "client_control.py", "poe_ports.py"])
def test_the_sources_are_ascii(name):
    with open(os.path.join(SERVER, name), encoding="utf-8") as f:
        assert f.read().isascii()


# -- findings 68: the plugin side of the API key ----------------------------

def test_the_key_outcome_is_said_once_a_run(monkeypatch):
    p = base.plugin()
    dev = base.FakeDev(dev_id=7)
    s = types.SimpleNamespace(auth_used="API key")
    p._say_key_outcome(dev, s)
    p._say_key_outcome(dev, s)
    assert sum("signed in with the API key" in x for x in poe.lines(p.logger.info)) == 1


def test_a_key_alone_in_indigosecrets_makes_the_controller(monkeypatch):
    monkeypatch.setattr(MOD, "UNIFI_HOST", "192.0.2.1")
    monkeypatch.setattr(MOD, "UNIFI_USERNAME", "")
    monkeypatch.setattr(MOD, "UNIFI_PASSWORD", "")
    monkeypatch.setattr(MOD, "UNIFI_API_KEY", "KEY")
    assert base.plugin()._have_creds() is True


# -- findings 83, 90: the unused writers are gone ---------------------------

def test_the_unused_wlan_writer_and_readers_are_gone():
    for name in ("set_wlan_fields", "get_wlans", "get_sites"):
        assert not hasattr(API.UniFiSession, name)


# -- finding 89: a command's address is built after the sign-in -------------

def test_a_command_on_a_session_never_signed_in_goes_to_the_controller(monkeypatch):
    s, net = api(monkeypatch, dict(LOGIN, **{"cmd/devmgr": ok()}))
    assert s.base is None
    s.command(AP_MAC, "set-locate")
    assert net.sent("POST", "cmd/devmgr")[0][1].startswith("https://192.0.2.1/proxy/network/api/")


# -- finding 50: one 403 with the key alone --------------------------------

def test_a_key_only_403_on_one_read_does_not_put_the_controller_on_hold(monkeypatch):
    s, net = api(monkeypatch, {"/self/sites": ok(), "stat/rogueap": Reply(403, {}), "stat/device": ok([])},
                 username="", password="", api_key="KEY")
    with pytest.raises(API.UniFiError) as err:
        s.get_rogue_aps()
    assert not isinstance(err.value, API.UniFiLoginRefused)
    assert s.get_devices() == [] and s.auth_used == "API key"
