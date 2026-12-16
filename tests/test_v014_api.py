#! /usr/bin/env python3
# -*- coding: utf-8 -*-
# Filename:    test_v014_api.py
# Description: UniFi Health 0.14.0, the controller side (unifi_api 1.10): the
#              Site setting reaches every site-scoped path, Never change the
#              network stops every write at the one place writes are sent, and
#              the light and disabled settings are written and read back.
#              Rows come from tests/fixtures/aiounifi_v014.json (aiounifi, MIT).
# Author:      CliveS & Claude Opus 5.5
# Date:        16-12-2026
# Version:     1.0

import ast
import copy
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import test_guide_faults as base   # noqa: E402,F401  (stubs requests and indigo)
import unifi_api as API   # noqa: E402
from unifi_api import UniFiSession, UniFiError   # noqa: E402

with open(os.path.join(HERE, "fixtures", "aiounifi_v014.json"), encoding="utf-8") as _f:
    FIX = json.load(_f)
AP = FIX["access_point"]
SW = FIX["switch"]


class FakeResponse:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body if body is not None else {"meta": {"rc": "ok"}, "data": []}
        self.text = json.dumps(self._body)
        self.headers = {}
        self.cookies = {}

    def json(self):
        return self._body


class FakeHTTP:
    """A signed-in requests session: GETs answer from rows, writes are kept
    and (unless ignore) applied to the stored row."""

    def __init__(self, rows, ignore=False, put_status=200, put_code=""):
        self.rows = {r["_id"]: copy.deepcopy(r) for r in rows}
        self.gets, self.posts, self.puts = [], [], []
        self.ignore = ignore
        self.put_status = put_status
        self.put_code = put_code
        self.headers = {}
        self.cookies = {}

    def get(self, url, timeout=None, **k):
        self.gets.append(url)
        return FakeResponse(200, {"meta": {"rc": "ok"}, "data": list(copy.deepcopy(r) for r in self.rows.values())})

    def post(self, url, json=None, timeout=None, **k):
        self.posts.append((url, json))
        return FakeResponse(200, {"meta": {"rc": "ok"}, "data": []})

    def put(self, url, json=None, timeout=None, **k):
        self.puts.append((url, copy.deepcopy(json)))
        if self.put_status != 200:
            return FakeResponse(self.put_status, {"meta": {"rc": "error", "msg": self.put_code}})
        dev_id = url.rsplit("/", 1)[1]
        if not self.ignore and dev_id in self.rows:
            self.rows[dev_id].update(json)
        return FakeResponse(200, {"meta": {"rc": "ok"}, "data": []})


def session(rows=(AP, SW), site="default", **kw):
    s = UniFiSession("192.168.1.1", "u", "p", site=site)
    s.unifi_os = True
    s.base = "https://192.168.1.1"
    s.session = FakeHTTP(rows, **kw)
    return s


# -- F: the site -------------------------------------------------------------

def test_the_site_is_cleaned_and_blank_is_default():
    assert API.clean_site("") == "default"
    assert API.clean_site("  ") == "default"
    assert API.clean_site(None) == "default"
    assert API.clean_site(" ab12cd ") == "ab12cd"
    for bad in ("a/b", "x y", "../x", "s?x=1", "café"):
        with pytest.raises(UniFiError):
            API.clean_site(bad)


def test_every_site_scoped_path_uses_the_session_site():
    s = session(site="branch2")
    s.get_devices()
    s.command(AP["mac"], "set-locate")
    s.station_command("02:00:00:00:0d:02", "kick-sta")
    s.power_cycle_port(SW["mac"], 3)
    s.set_device_led(AP["_id"], AP["mac"], "off")
    urls = s.session.gets + [u for u, _b in s.session.posts] + [u for u, _b in s.session.puts]
    assert urls
    for url in urls:
        assert "/s/branch2/" in url, url
    assert s._api("stat/health").endswith("/s/branch2/stat/health")
    assert s._api("stat/health", site="other").endswith("/s/other/stat/health")


def test_the_speedtest_path_uses_the_session_site():
    s = session(site="branch2")
    seen = []
    s._http = lambda: s.session
    s.session.get = lambda url, timeout=None, **k: (seen.append(url), FakeResponse(200, {"data": []}))[1]
    s.get_speedtests()
    assert seen and "/site/branch2/speedtest" in seen[0]


def test_no_method_still_says_site_default():
    """Every method defaults to the session's site, never a typed 'default'."""
    src = open(API.__file__, encoding="utf-8").read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            names = [a.arg for a in node.args.args]
            if "site" in names and node.name not in ("clean_site", "__init__"):
                defaults = node.args.defaults
                idx = names.index("site") - (len(names) - len(defaults))
                assert idx >= 0 and isinstance(defaults[idx], ast.Constant) and defaults[idx].value is None, node.name
    assert "/s/{site}/" not in src


# -- G: Never change the network ---------------------------------------------

WRITES = {
    "command": lambda s: s.command(AP["mac"], "restart"),
    "station_command": lambda s: s.station_command("02:00:00:00:0d:02", "block-sta"),
    "power_cycle_port": lambda s: s.power_cycle_port(SW["mac"], 3),
    "put_device_config": lambda s: s.put_device_config(AP["_id"], {"name": "x"}),
    "set_radio_tx_power": lambda s: s.set_radio_tx_power(AP["_id"], "ng", "high", mac=AP["mac"]),
    "set_radio_min_rssi": lambda s: s.set_radio_min_rssi(AP["_id"], "ng", -70),
    "set_device_led": lambda s: s.set_device_led(AP["_id"], AP["mac"], "off"),
    "set_device_disabled": lambda s: s.set_device_disabled(AP["_id"], AP["mac"], True),
}


def _outcome(result):
    if isinstance(result, tuple) and len(result) == 2 and isinstance(result[0], str):
        return result[0], result[1]
    return API.write_outcome(result)


@pytest.mark.parametrize("name", sorted(WRITES))
def test_every_write_is_refused_while_the_setting_is_on(name):
    rows = [dict(AP, radio_table=[{"radio": "ng", "tx_power_mode": "auto",
                                   "min_rssi_enabled": False, "min_rssi": -94}]), SW]
    s = session(rows)
    s.writes_allowed = lambda: False
    outcome, message = _outcome(WRITES[name](s))
    assert s.session.posts == [] and s.session.puts == [], name
    assert outcome in ("not sent", "refused", "unchanged") or not message, (name, outcome)
    if outcome == "not sent":
        assert "Never change the network" in message, (name, message)


@pytest.mark.parametrize("name", sorted(WRITES))
def test_the_same_writes_are_sent_while_it_is_off(name):
    """The other half: the gate is what stopped them, not the fixture."""
    rows = [dict(AP, radio_table=[{"radio": "ng", "tx_power_mode": "auto",
                                   "min_rssi_enabled": False, "min_rssi": -94}]), SW]
    s = session(rows)
    s.writes_allowed = lambda: True
    WRITES[name](s)
    if name == "set_radio_min_rssi":
        return              # refused up front on a controller whose version is unknown
    assert s.session.posts or s.session.puts, name


def test_the_read_only_refusal_is_a_real_not_sent_exception():
    err = API.UniFiReadOnly()
    assert isinstance(err, API.UniFiNotSent) and isinstance(err, Exception)
    assert err.code == "read-only"


def test_every_network_write_in_the_module_goes_through_write():
    """Only _write sends a write; the sign-in's own POST is the one exception."""
    src = open(API.__file__, encoding="utf-8").read()
    tree = ast.parse(src)
    offenders = []
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef):
            continue
        for node in ast.walk(fn):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr in ("post", "put", "delete", "patch"):
                if fn.name not in ("_write", "_sign_in", "_sign_in_with_key"):
                    offenders.append((fn.name, f.attr))
            if (isinstance(f, ast.Call) and isinstance(f.func, ast.Name) and f.func.id == "getattr"
                    and ast.unparse(f.args[0]) in ("http", "self.session")):
                if fn.name != "_write":
                    offenders.append((fn.name, "getattr"))
    assert offenders == []
    write_fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_write")
    first = write_fn.body[1] if isinstance(write_fn.body[0], ast.Expr) else write_fn.body[0]
    assert "writes_allowed" in ast.unparse(first)


# -- C: the light and the disabled setting -----------------------------------

def test_the_light_is_written_and_read_back():
    s = session()
    result = s.set_device_led(AP["_id"], AP["mac"], "off")
    assert result.outcome == "done", result.message
    assert result.message == "changed from on to off"
    url, body = s.session.puts[0]
    assert url.endswith(f"/upd/device/{AP['_id']}") and body == {"led_override": "off"}


def test_a_light_already_set_sends_nothing():
    s = session()
    result = s.set_device_led(AP["_id"], AP["mac"], "on")       # the fixture's own value
    assert result.outcome == "unchanged" and s.session.puts == []


def test_a_light_the_controller_ignores_is_not_stored():
    s = session(ignore=True)
    result = s.set_device_led(AP["_id"], AP["mac"], "off")
    assert result.outcome == "not stored"


def test_a_nonsense_light_word_is_not_sent():
    s = session()
    result = s.set_device_led(AP["_id"], AP["mac"], "blink")
    assert result.outcome == "not sent" and s.session.puts == []


def test_no_upd_route_falls_back_to_rest_device_once():
    s = session(put_status=404, put_code="api.err.NotFound")
    result = s.set_device_disabled(AP["_id"], AP["mac"], True)
    assert [u.rsplit("/", 2)[1] for u, _b in s.session.puts] == ["device", "device"]
    assert "/upd/device/" in s.session.puts[0][0] and "/rest/device/" in s.session.puts[1][0]
    assert result.outcome == "refused"


def test_disable_then_enable_reads_back():
    s = session()
    assert s.set_device_disabled(AP["_id"], AP["mac"], True).outcome == "done"
    assert s.session.rows[AP["_id"]]["disabled"] is True
    assert s.set_device_disabled(AP["_id"], AP["mac"], False).outcome == "done"
    assert s.session.puts[-1][1] == {"disabled": False}


def test_a_failed_read_before_the_change_is_not_sent():
    """Audit 16-12-2026 (F5): nothing was sent, so no wait and no 'may have'."""
    s = session()

    def broken(url, timeout=None, **k):
        raise ConnectionError("connection reset")
    s.session.get = broken
    result = s.set_device_led(AP["_id"], AP["mac"], "off")
    assert result.outcome == "not sent" and "could not be read before" in result.message
    assert s.session.puts == []


def test_a_lost_reply_is_may_have_and_is_not_resent():
    s = session()

    def lost(url, json=None, timeout=None, **k):
        s.session.puts.append((url, json))
        raise TimeoutError("read timed out")
    s.session.put = lost
    result = s.set_device_led(AP["_id"], AP["mac"], "off")
    assert result.outcome == "unknown" and len(s.session.puts) == 1
