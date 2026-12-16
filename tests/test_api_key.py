#! /usr/bin/env python3
# -*- coding: utf-8 -*-
# Filename:    test_api_key.py
# Description: v0.12.0 (unifi_api 1.7). Signing in with an API key, the
#              fall-back to the username and password, and the client
#              command and known-client reads.
#              Whether a controller takes an API key on the private
#              /proxy/network paths has not been seen: these tests prove the
#              plugin's handling of each answer, with a fake `requests`.
#              Command bodies are from aiounifi and Durosity (both MIT).
# Author:      CliveS & Claude Sonnet 5.5
# Date:        10-12-2026
# Version:     1.0

import os
import sys
from unittest.mock import MagicMock

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "UniFiHealth.indigoPlugin", "Contents", "Server Plugin"))

for _name in ("requests", "urllib3"):         # CI installs neither; Indigo bundles both
    try:
        __import__(_name)
    except ImportError:
        sys.modules[_name] = MagicMock()

import unifi_api as API   # noqa: E402


class Reply:
    def __init__(self, status, body=None, headers=None):
        self.status_code = status
        self.headers = headers or {}
        self._body = body if body is not None else {"meta": {"rc": "ok"}, "data": []}

    def json(self):
        return self._body


class FakeHttp:
    """Stands in for requests.Session: records calls and answers by URL."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []
        self.headers = {}
        self.verify = False

    def _answer(self, method, url, **kw):
        self.calls.append((method, url, kw, dict(self.headers)))
        for needle, reply in self.answers.items():
            if needle in url:
                return reply
        return Reply(404)

    def get(self, url, **kw):
        return self._answer("GET", url, **kw)

    def post(self, url, **kw):
        return self._answer("POST", url, **kw)

    def close(self):
        pass


def session(monkeypatch, answers, api_key="", user="u", pw="p"):
    http_made = []

    def make():
        h = FakeHttp(answers)
        http_made.append(h)
        return h
    monkeypatch.setattr(API, "requests", MagicMock(Session=make))
    s = API.UniFiSession("192.0.2.1", user, pw, api_key=api_key)
    s.unifi_os = True
    return s, http_made


def test_a_key_the_controller_takes_is_the_sign_in(monkeypatch):
    s, made = session(monkeypatch, {"/self/sites": Reply(200)}, api_key="KEY")
    s.login()
    assert s.key_ok is True and s.auth_used == "API key"
    assert len(made) == 1 and made[0].headers.get("X-API-KEY") == "KEY"
    assert not any(c[0] == "POST" for c in made[0].calls), "no password sent when the key works"


def test_a_refused_key_falls_back_to_the_password(monkeypatch):
    s, made = session(monkeypatch, {"/self/sites": Reply(401), "/auth/login": Reply(200)}, api_key="KEY")
    s.login()
    assert s.key_ok is False and s.auth_used == "username and password"
    assert any(c[0] == "POST" and "login" in c[1] for h in made for c in h.calls)


def test_a_refused_key_with_no_password_is_a_refusal_that_names_the_key(monkeypatch):
    s, made = session(monkeypatch, {"/self/sites": Reply(403)}, api_key="KEY", user="", pw="")
    with pytest.raises(API.UniFiLoginRefused) as err:
        s.login()
    assert err.value.api_key is True and "API key" in str(err.value)
    assert "KEY" not in str(err.value)


def test_429_on_the_key_is_always_a_refusal_never_a_fall_back(monkeypatch):
    s, made = session(monkeypatch, {"/self/sites": Reply(429), "/auth/login": Reply(200)}, api_key="KEY")
    with pytest.raises(API.UniFiLoginRefused) as err:
        s.login()
    assert err.value.status == 429
    assert not any(c[0] == "POST" for h in made for c in h.calls), "a lockout is not pushed with a password"


def test_a_key_is_not_asked_again_once_the_controller_refused_it(monkeypatch):
    s, made = session(monkeypatch, {"/self/sites": Reply(401), "/auth/login": Reply(200)}, api_key="KEY")
    s._sign_in()
    s._sign_in()
    key_checks = [c for h in made for c in h.calls if "/self/sites" in c[1]]
    assert len(key_checks) == 1


def test_a_legacy_controller_with_only_a_key_says_so(monkeypatch):
    s, made = session(monkeypatch, {}, api_key="KEY", user="", pw="")
    s.unifi_os = False
    with pytest.raises(API.UniFiError) as err:
        s.login()
    assert "UniFi OS" in str(err.value)


def test_no_key_leaves_the_old_sign_in_unchanged(monkeypatch):
    s, made = session(monkeypatch, {"/auth/login": Reply(200)})
    s.login()
    assert s.auth_used == "username and password" and s.key_ok is None
    assert not any("/self/sites" in c[1] for h in made for c in h.calls)


def test_the_key_refusal_wording():
    text = API.describe_login_refusal(401, api_key=True)
    assert "API key" in text and "401" in text and not text.endswith(".")
    assert API.describe_login_refusal(401) != text


@pytest.mark.parametrize("cmd", ["block-sta", "unblock-sta", "kick-sta"])
def test_station_command_posts_the_documented_body(monkeypatch, cmd):
    s, made = session(monkeypatch, {"/auth/login": Reply(200), "cmd/stamgr": Reply(200)})
    ok, msg = s.station_command("AA:BB:CC:00:00:09", cmd)
    assert ok and msg == "ok"
    call = [c for h in made for c in h.calls if "cmd/stamgr" in c[1]][0]
    assert call[2]["json"] == {"cmd": cmd, "mac": "aa:bb:cc:00:00:09"}


def test_station_command_refuses_an_unknown_command_without_sending(monkeypatch):
    s, made = session(monkeypatch, {"/auth/login": Reply(200)})
    ok, msg = s.station_command("aa:bb:cc:00:00:09", "reboot-sta")
    assert not ok and not made


def test_station_command_reports_a_controller_refusal(monkeypatch):
    s, made = session(monkeypatch, {"/auth/login": Reply(200),
                                    "cmd/stamgr": Reply(400, {"meta": {"rc": "error", "msg": "api.err.Invalid"}})})
    ok, msg = s.station_command("aa:bb:cc:00:00:09", "block-sta")
    assert not ok and "api.err.Invalid" in msg


def test_get_known_clients_reads_rest_user(monkeypatch):
    rows = [{"mac": "aa:bb:cc:00:00:09", "blocked": True}]
    s, made = session(monkeypatch, {"/auth/login": Reply(200),
                                    "rest/user": Reply(200, {"meta": {"rc": "ok"}, "data": rows})})
    assert s.get_known_clients() == rows


def test_no_key_set_means_no_key_header_anywhere(monkeypatch):
    for blank in ("", "   ", None):
        s, made = session(monkeypatch, {"/auth/login": Reply(200), "stat/device": Reply(200)}, api_key=blank)
        s.get_devices()
        assert s.api_key == "" and s.key_ok is None
        assert not any("X-API-KEY" in c[3] for h in made for c in h.calls)
        assert not any("/self/sites" in c[1] for h in made for c in h.calls)


class Seq(FakeHttp):
    """Answers by URL, but a stat call can be given a list of answers in turn."""

    def _answer(self, method, url, **kw):
        r = super()._answer(method, url, **kw)
        return r.pop(0) if isinstance(r, list) else r


def keyed(monkeypatch, stat_answers, user="u", pw="p"):
    made = []

    def make():
        h = Seq({"/self/sites": Reply(200), "/auth/login": Reply(200), "stat/device": stat_answers})
        made.append(h)
        return h
    monkeypatch.setattr(API, "requests", MagicMock(Session=make))
    log = MagicMock()
    s = API.UniFiSession("192.0.2.1", user, pw, api_key="KEY", logger=log)
    s.unifi_os = True
    return s, made, log


@pytest.mark.parametrize("status", [401, 403])
def test_a_key_refused_on_a_later_read_falls_back_once_and_is_not_probed_again(monkeypatch, status):
    # each session gets its own answer list: the key session is refused, the
    # password session answers
    seen = []

    def make():
        key_session = not seen
        seen.append(1)
        h = FakeHttp({"/self/sites": Reply(200), "/auth/login": Reply(200),
                      "stat/device": Reply(status if key_session else 200)})
        made.append(h)
        return h
    made = []
    monkeypatch.setattr(API, "requests", MagicMock(Session=make))
    log = MagicMock()
    s = API.UniFiSession("192.0.2.1", "u", "p", api_key="KEY", logger=log)
    s.unifi_os = True
    s.get_devices()
    assert s.key_ok is False and s.auth_used == "username and password"
    assert len(log.warning.call_args_list) == 1
    s.session = None                      # a later expiry: sign in again
    s.get_devices()
    probes = [c for h in made for c in h.calls if "/self/sites" in c[1]]
    assert len(probes) == 1, "the refused key is not asked about again"
    assert len(log.warning.call_args_list) == 1, "one warning only"


def test_a_key_refused_on_a_later_read_with_no_password_is_a_refusal(monkeypatch):
    # 401: the key itself is no longer taken, so with nothing else it is a refusal
    s, made, log = keyed(monkeypatch, Reply(401), user="", pw="")
    with pytest.raises(API.UniFiLoginRefused) as err:
        s.get_devices()
    assert err.value.api_key is True and err.value.status == 401
    assert not any(c[0] == "POST" for h in made for c in h.calls), "no blank password sent"


def test_a_403_on_one_read_with_the_key_alone_fails_that_read_and_keeps_the_key(monkeypatch):
    # review 16-12-2026, finding 50: one path the key will not open is not a
    # refused sign-in, so it must not put a key-only controller on hold
    s, made, log = keyed(monkeypatch, Reply(403), user="", pw="")
    with pytest.raises(API.UniFiError) as err:
        s.get_devices()
    assert not isinstance(err.value, API.UniFiLoginRefused)
    assert "API key" in str(err.value)
    assert s.key_ok is True and s.auth_used == "API key"
    assert not any(c[0] == "POST" for h in made for c in h.calls), "no blank password sent"


def test_a_429_on_a_read_is_never_answered_with_a_login(monkeypatch):
    s, made, log = keyed(monkeypatch, Reply(429))
    with pytest.raises(API.UniFiError):
        s.get_devices()
    assert s.key_ok is True
    assert not any(c[0] == "POST" for h in made for c in h.calls)
