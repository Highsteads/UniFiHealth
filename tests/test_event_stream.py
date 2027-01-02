#! /usr/bin/env python3
# -*- coding: utf-8 -*-
# Filename:    test_event_stream.py
# Description: UniFi Health 0.15.0, the controller's live event stream: the
#              WebSocket frames and upgrade request, the listener thread (it
#              reconnects with growing waits, stops promptly, and passes on
#              nothing but trimmed events), the few lines it may log, events
#              handled once however often they are sent, every trigger with
#              its device filter, and presence brought forward through the
#              check's own path. Messages come from
#              tests/fixtures/event_stream_messages.json, which says where each
#              one is from: eight are aiounifi's recordings (MIT), the rest are
#              built from named documents. Nothing here opens a connection
#              beyond this Mac's loopback address.
# Author:      CliveS & Claude Fable 5.2
# Date:        17-12-2026
# Version:     1.0

import copy
import json
import os
import socket
import struct
import threading
import time
import types
import xml.etree.ElementTree as ET
from unittest.mock import MagicMock

import pytest

import test_guide_faults as base
from test_wave2_plugin import Devs, dev

MOD = base.MOD
SERVER = base.SERVER
import event_stream as ES   # noqa: E402
import event_hooks as EH   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
with open(os.path.join(HERE, "fixtures", "event_stream_messages.json"), encoding="utf-8") as _f:
    FIX = json.load(_f)
REC = {k: v["message"] for k, v in FIX["recorded"].items()}
DOC = {k: v["message"] for k, v in FIX["documented"].items()}
MSG = dict(REC, **DOC)
CLIENT, AP, AP2 = FIX["macs"]["client"], FIX["macs"]["ap"], FIX["macs"]["ap2"]
SW, GW = FIX["macs"]["switch"], FIX["macs"]["gateway"]
KEY = "dGhlIHNhbXBsZSBub25jZQ=="          # RFC 6455's own example key
COOKIE = "TOKEN=FIXTURE-COOKIE-VALUE"
CTRL = 7


def frame(opcode, payload=b"", fin=True, mask=None):
    """A frame as a server sends it (unmasked) unless mask is given."""
    head = bytes([(0x80 if fin else 0) | opcode])
    n = len(payload)
    bit = 0x80 if mask else 0
    if n < 126:
        head += bytes([bit | n])
    elif n < 65536:
        head += bytes([bit | 126]) + struct.pack("!H", n)
    else:
        head += bytes([bit | 127]) + struct.pack("!Q", n)
    if mask:
        return head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return head + payload


def text(message):
    return frame(ES.OP_TEXT, json.dumps(message).encode("utf-8"))


def reply(status=101, key=KEY):
    if status == 101:
        return (f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                f"Connection: Upgrade\r\nSec-WebSocket-Accept: {ES.accept_for(key)}\r\n\r\n"
                ).encode("ascii")
    return f"HTTP/1.1 {status} Nope\r\nContent-Length: 0\r\n\r\n".encode("ascii")


def params(auth="cookie", mark="m1"):
    headers = {"X-API-KEY": "FIXTURE-KEY-VALUE"} if auth == "API key" else \
        {"Cookie": COOKIE, "X-CSRF-Token": "FIXTURE-CSRF"}
    return {"host": "192.168.1.1", "port": 443, "tls": True, "verify": False,
            "paths": ES.event_paths(True, "default"), "headers": headers,
            "auth": auth, "mark": mark}


class FakeTransport:
    """Scripted bytes in, sent bytes kept. When the script runs out a read
    times out (after a short real pause), as a quiet socket does."""

    def __init__(self, *chunks, then_close=False):
        self.chunks = list(chunks)
        self.then_close = then_close
        self.sent = []
        self.closed = False

    def recv(self, n):
        if self.chunks:
            chunk = self.chunks.pop(0)
            if chunk is None:
                raise socket.timeout("timed out")
            return chunk
        if self.then_close:
            return b""
        time.sleep(0.005)
        raise socket.timeout("timed out")

    def sendall(self, data):
        self.sent.append(bytes(data))

    def close(self):
        self.closed = True

    def frames_sent(self):
        """The frames sent after the upgrade request, parsed."""
        parser = ES.FrameParser()
        out = []
        for data in self.sent[1:]:
            assert data[1] & 0x80, "a frame from the client was not masked"
            out += parser.feed(data)
        return out


def stream(*transports, **kw):
    """An EventStream whose connections are the given fakes, in order; after
    the last one every attempt fails to connect."""
    queue = list(transports)
    opened = []

    def opener(p):
        opened.append(p)
        if not queue:
            raise OSError("no route")
        nxt = queue.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt
    s = ES.EventStream(name="t", opener=opener, key_maker=lambda: KEY,
                       tick=kw.pop("tick", 0.01), **kw)
    s.backoff = ES.Backoff(first=0.02, cap=0.05)
    s.opened = opened
    return s


def wait_for(test, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.005)
    return False


@pytest.fixture
def running():
    made = []

    def keep(s):
        made.append(s)
        return s
    yield keep
    for s in made:
        assert s.stop(), "a listener thread did not stop"


# ===== A: frames =============================================================

def test_a_text_frame_masked_or_not_is_read():
    p = ES.FrameParser()
    assert p.feed(frame(ES.OP_TEXT, b"hello")) == [(ES.OP_TEXT, b"hello")]
    assert p.feed(frame(ES.OP_TEXT, b"hello", mask=b"\x01\x02\x03\x04")) == [(ES.OP_TEXT, b"hello")]


def test_ping_pong_and_close_frames_are_read():
    p = ES.FrameParser()
    got = p.feed(frame(ES.OP_PING, b"abc") + frame(ES.OP_PONG, b"")
                 + frame(ES.OP_CLOSE, struct.pack("!H", 1000) + b"bye"))
    assert got == [(ES.OP_PING, b"abc"), (ES.OP_PONG, b""),
                   (ES.OP_CLOSE, struct.pack("!H", 1000) + b"bye")]


def test_a_message_in_pieces_is_joined_and_a_ping_between_them_comes_first():
    p = ES.FrameParser()
    got = p.feed(frame(ES.OP_TEXT, b"one ", fin=False))
    assert got == []
    got = p.feed(frame(ES.OP_CONT, b"two ", fin=False) + frame(ES.OP_PING, b"x")
                 + frame(ES.OP_CONT, b"three"))
    assert got == [(ES.OP_PING, b"x"), (ES.OP_TEXT, b"one two three")]


@pytest.mark.parametrize("size", [0, 125, 126, 300, 65535, 65536, 70000])
def test_every_length_form_survives_being_fed_a_few_bytes_at_a_time(size):
    payload = bytes((i * 7) % 251 for i in range(size))
    data = frame(ES.OP_TEXT, payload) + frame(ES.OP_TEXT, b"next")
    p = ES.FrameParser()
    got = []
    step = 1 if size <= 300 else 997
    for i in range(0, len(data), step):
        got += p.feed(data[i:i + step])
    assert got == [(ES.OP_TEXT, payload), (ES.OP_TEXT, b"next")]


@pytest.mark.parametrize("bad", [
    bytes([0x80 | 0x40 | ES.OP_TEXT, 0]),                    # a reserved bit
    frame(ES.OP_CONT, b"x"),                                 # nothing to continue
    frame(ES.OP_TEXT, b"a", fin=False) + frame(ES.OP_TEXT, b"b"),
    frame(ES.OP_PING, b"x", fin=False),                      # a control frame in pieces
    bytes([0x80 | ES.OP_PING, 126]) + struct.pack("!H", 200) + b"x" * 200,
    bytes([0x80 | 0x3, 0]),                                  # an opcode that does not exist
    bytes([0x80 | 0xB, 0]),
])
def test_what_is_not_a_frame_is_refused(bad):
    with pytest.raises(ES.ProtocolError):
        ES.FrameParser().feed(bad)


def test_a_message_larger_than_the_limit_is_refused_before_it_is_stored():
    p = ES.FrameParser(max_message=1000)
    with pytest.raises(ES.ProtocolError):
        p.feed(bytes([0x80 | ES.OP_TEXT, 126]) + struct.pack("!H", 1001))
    p = ES.FrameParser(max_message=1000)
    p.feed(frame(ES.OP_TEXT, b"x" * 600, fin=False))
    with pytest.raises(ES.ProtocolError):
        p.feed(frame(ES.OP_CONT, b"x" * 600))


@pytest.mark.parametrize("size", [0, 5, 125, 126, 65536])
def test_a_frame_the_client_sends_is_always_masked_and_reads_back(size):
    payload = bytes(i % 256 for i in range(size))
    data = ES.encode_frame(ES.OP_TEXT, payload)
    assert data[0] == 0x80 | ES.OP_TEXT
    assert data[1] & 0x80
    assert ES.FrameParser().feed(data) == [(ES.OP_TEXT, payload)]


def test_a_control_frame_is_cut_to_125_bytes_and_masks_differ():
    data = ES.encode_frame(ES.OP_PING, b"z" * 300)
    assert ES.FrameParser().feed(data) == [(ES.OP_PING, b"z" * 125)]
    keys = {ES.encode_frame(ES.OP_PING, b"same")[2:6] for _ in range(8)}
    assert len(keys) > 1
    assert ES.encode_frame(ES.OP_PING, b"abcd", mask_key=b"\0\0\0\0")[6:] == b"abcd"


# ===== B: the upgrade request and where to connect ===========================

def test_the_request_carries_the_sign_in_and_offers_no_extension():
    raw = ES.handshake_request(params(), "/proxy/network/wss/s/default/events", KEY).decode()
    lines = raw.split("\r\n")
    assert lines[0] == "GET /proxy/network/wss/s/default/events HTTP/1.1"
    for want in ("Host: 192.168.1.1", "Upgrade: websocket", "Connection: Upgrade",
                 f"Sec-WebSocket-Key: {KEY}", "Sec-WebSocket-Version: 13",
                 "Origin: https://192.168.1.1", f"Cookie: {COOKIE}",
                 "X-CSRF-Token: FIXTURE-CSRF"):
        assert want in lines, want
    assert "extension" not in raw.lower()
    assert raw.endswith("\r\n\r\n")
    keyed = ES.handshake_request(params("API key"), "/x", KEY).decode()
    assert "X-API-KEY: FIXTURE-KEY-VALUE" in keyed and "Cookie" not in keyed
    odd = dict(params(), port=8443)
    assert "Host: 192.168.1.1:8443" in ES.handshake_request(odd, "/x", KEY).decode()


def test_a_header_value_with_a_line_break_is_left_out():
    p = dict(params(), headers={"Cookie": "a=b\r\nX-Evil: 1"})
    assert "X-Evil" not in ES.handshake_request(p, "/x", KEY).decode()


def test_the_reply_must_be_101_with_the_matching_accept():
    assert ES.accept_for(KEY) == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="      # RFC 6455 section 1.3
    ES.check_handshake_reply(reply().split(b"\r\n\r\n")[0], KEY)
    with pytest.raises(ES.ProtocolError):
        ES.check_handshake_reply(reply(key="b3RoZXIga2V5IGFsdG9nZXRoZXI=").split(b"\r\n\r\n")[0], KEY)
    for status, kind in ((401, "auth"), (403, "auth"), (404, "missing"), (400, "missing"),
                         (502, "later"), (503, "later"), (200, "later")):
        with pytest.raises(ES.Refused) as err:
            ES.check_handshake_reply(reply(status).split(b"\r\n\r\n")[0], KEY)
        assert err.value.status == status
        assert ES.refusal_kind(status) == kind
    with pytest.raises(ES.Refused):
        ES.check_handshake_reply(b"not http at all", KEY)


def _session(unifi_os=True, cookie="FIXTURE-COOKIE-VALUE", key="", auth_used="username and password"):
    jar = [types.SimpleNamespace(name="TOKEN", value=cookie)] if cookie else []
    http = types.SimpleNamespace(cookies=jar, headers={"X-CSRF-Token": "FIXTURE-CSRF"})
    return types.SimpleNamespace(host="192.168.1.1", port=443, verify=False, unifi_os=unifi_os,
                                 session=http, api_key=key, auth_used=auth_used)


def test_where_to_connect_comes_from_the_session_the_checks_signed_in_with():
    p = ES.stream_params(_session(), "default")
    assert p["paths"] == ["/proxy/network/wss/s/default/events?" + ES.EVENTS_QUERY,
                          "/proxy/network/wss/s/default/events"]
    assert p["headers"] == {"Cookie": COOKIE, "X-CSRF-Token": "FIXTURE-CSRF"}
    assert (p["host"], p["port"], p["tls"], p["verify"], p["auth"]) == \
        ("192.168.1.1", 443, True, False, "cookie")
    legacy = ES.stream_params(_session(unifi_os=False), "site2")
    assert legacy["paths"][1] == "/wss/s/site2/events"


def test_an_api_key_session_sends_the_key_and_no_cookie():
    p = ES.stream_params(_session(cookie="", key="FIXTURE-KEY-VALUE", auth_used="API key"))
    assert p["headers"] == {"X-API-KEY": "FIXTURE-KEY-VALUE"} and p["auth"] == "API key"


def test_nothing_to_connect_with_gives_none():
    assert ES.stream_params(None) is None
    assert ES.stream_params(MagicMock()) is None                    # a test's stand-in session
    assert ES.stream_params(_session(unifi_os=None)) is None        # not signed in yet
    assert ES.stream_params(_session(cookie="")) is None            # no cookie and no key
    assert ES.stream_params(_session(), "bad site/../x") is None
    for host in (None, "", 123, MagicMock()):
        odd = _session()
        odd.host = host
        assert ES.stream_params(odd) is None


def test_the_mark_follows_the_sign_in_and_holds_none_of_it():
    one = ES.stream_params(_session(cookie="FIXTURE-COOKIE-VALUE"))
    again = ES.stream_params(_session(cookie="FIXTURE-COOKIE-VALUE"))
    two = ES.stream_params(_session(cookie="ANOTHER-COOKIE"))
    assert one["mark"] == again["mark"] != two["mark"]
    assert "FIXTURE" not in one["mark"] and len(one["mark"]) == 16


def test_a_new_csrf_token_alone_leaves_the_mark_alone():
    """The checks renew the CSRF token on their own; the hourly retry after
    three refusals must wait for a new cookie or key, not a new token."""
    one = _session()
    two = _session()
    two.session.headers["X-CSRF-Token"] = "A-RENEWED-TOKEN"
    a, b = ES.stream_params(one), ES.stream_params(two)
    assert a["headers"] != b["headers"]                  # the token is still sent
    assert a["mark"] == b["mark"]
    key_one = ES.stream_params(_session(key="KEY-ONE", auth_used="API key"))
    key_two = ES.stream_params(_session(key="KEY-TWO", auth_used="API key"))
    assert key_one["mark"] != key_two["mark"]


def test_the_handshake_stops_when_asked_while_waiting_for_the_reply():
    """The stop flag is looked at between the reads of the upgrade reply."""
    clock = [0.0]
    s = ES.EventStream(name="t", opener=None, clock=lambda: clock[0])
    reads = []

    class Silent(FakeTransport):
        def recv(self, n):
            reads.append(1)
            clock[0] += 1.0
            s._stop.set()                    # asked to stop while waiting
            raise socket.timeout("timed out")
    assert s._handshake(Silent(), params(), "/wss/s/default/events") is None
    assert len(reads) == 1


# ===== C: the listener =======================================================

def test_it_connects_reads_recorded_events_and_answers_a_ping(running):
    t = FakeTransport(reply() + text(REC["switch_restarted"]),
                      frame(ES.OP_PING, b"are you there"),
                      text(REC["wireless_connected"]))
    s = running(stream(t))
    s.set_params(params())
    assert wait_for(lambda: s.status()["types"].get("events") == 2)
    events, hints = s.drain()
    assert [e["key"] for e in events] == ["EVT_SW_RestartedUnknown", "EVT_WU_Connected"]
    assert events[0]["sw"] == SW and events[0]["_id"] == "5ea9e37030c49e010363ee0b"
    assert hints == {}
    assert s.status()["state"] == "connected" and s.status()["ever_connected"]
    assert wait_for(lambda: (ES.OP_PONG, b"are you there") in t.frames_sent())
    assert t.sent[0].startswith(b"GET /proxy/network/wss/s/default/events?" +
                                ES.EVENTS_QUERY.encode() + b" HTTP/1.1\r\n")
    assert s.drain() == ([], {})


def test_a_frame_split_by_a_read_that_times_out_is_not_lost(running):
    whole = text(REC["switch_upgraded"])
    t = FakeTransport(reply(), whole[:40], None, None, whole[40:])
    s = running(stream(t))
    s.set_params(params())
    assert wait_for(lambda: s.status()["types"].get("events") == 1)
    assert s.drain()[0][0]["version_to"] == "4.3.13.11253"


def test_no_thread_until_there_is_something_to_connect_to_and_stop_is_safe_before():
    s = stream()
    s.set_params(None)
    s.set_watch([CLIENT])
    assert s._thread is None and not s.running()
    assert s.stop() is True
    s.set_params(params())                 # told to stop already: it must not start
    assert s._thread is None


def test_a_real_socket_that_says_nothing_is_left_within_two_ticks():
    """The stop is prompt on a real blocking read: the server accepts,
    upgrades and then stays silent, and the thread is gone in well under the
    3 seconds two ticks and a join allow."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    got_close = []

    def serve():
        conn, _ = server.accept()
        conn.settimeout(5)
        raw = b""
        while b"\r\n\r\n" not in raw:
            raw += conn.recv(4096)
        key = [ln.split(b": ")[1] for ln in raw.split(b"\r\n")
               if ln.startswith(b"Sec-WebSocket-Key")][0].decode()
        conn.sendall(reply(key=key))
        try:
            got_close.append(conn.recv(100))
        except OSError:
            got_close.append(b"")
        conn.close()
    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    s = ES.EventStream(name="real")
    s.set_params(dict(params(), host="127.0.0.1", port=port, tls=False))
    assert wait_for(lambda: s.status()["state"] == "connected", 5)
    time.sleep(0.2)                         # let it settle into a blocking read
    started = time.monotonic()
    assert s.stop() is True
    assert time.monotonic() - started < 2.5
    assert s.status()["state"] == "off"
    thread.join(3)
    server.close()
    assert got_close and got_close[0][:1] == bytes([0x80 | ES.OP_CLOSE])


def test_over_tls_reads_that_time_out_lose_nothing_and_the_stop_is_prompt(tmp_path):
    """The path a real controller uses: TLS with a certificate nobody signed,
    reads that give up every second, an event sent after two and a half
    seconds of silence, then a prompt stop. The certificate is made with the
    openssl command, so the test is skipped where there is none."""
    import shutil
    import ssl
    import subprocess
    openssl = shutil.which("openssl")
    if not openssl:
        pytest.skip("no openssl command to make a test certificate with")
    cert, key = str(tmp_path / "cert.pem"), str(tmp_path / "key.pem")
    made = subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
                           "-subj", "/CN=localhost", "-keyout", key, "-out", cert],
                          capture_output=True, timeout=60)
    if made.returncode != 0:
        pytest.skip("the openssl command could not make a test certificate")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    seen = {}

    def serve():
        raw_conn, _ = server.accept()
        conn = context.wrap_socket(raw_conn, server_side=True)
        conn.settimeout(8)
        raw = b""
        while b"\r\n\r\n" not in raw:
            raw += conn.recv(4096)
        seen["request"] = raw
        ws_key = [ln.split(b": ")[1] for ln in raw.split(b"\r\n")
                  if ln.startswith(b"Sec-WebSocket-Key")][0].decode()
        conn.sendall(reply(key=ws_key))
        time.sleep(2.5)
        whole = text(REC["switch_restarted"])
        conn.sendall(whole[:30])
        time.sleep(1.3)                     # a read times out half way through the frame
        conn.sendall(whole[30:])
        try:
            seen["close"] = conn.recv(100)
        except OSError:
            seen["close"] = b""
        conn.close()
    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    s = ES.EventStream(name="tls")
    s.set_params(dict(params(), host="127.0.0.1", port=port, tls=True, verify=False))
    try:
        assert wait_for(lambda: s.status()["state"] == "connected", 5)
        assert wait_for(lambda: s.status()["types"].get("events") == 1, 8)
        assert s.drain()[0][0]["key"] == "EVT_SW_RestartedUnknown"
        assert s.status()["connects"] == 1 and s.status()["failures"] == 0
        started = time.monotonic()
        assert s.stop() is True
        assert time.monotonic() - started < 2.5
    finally:
        s.stop()
        thread.join(5)
        server.close()
    assert b"Cookie: " + COOKIE.encode() in seen["request"]
    assert seen["close"][:1] == bytes([0x80 | ES.OP_CLOSE]) and seen["close"][1] & 0x80


def test_a_certificate_nobody_signed_is_refused_when_the_session_checks_certificates(tmp_path):
    """verify comes from the plugin's own session, so the stream is no more
    trusting than the checks are."""
    import shutil
    import ssl
    import subprocess
    openssl = shutil.which("openssl")
    if not openssl:
        pytest.skip("no openssl command to make a test certificate with")
    cert, key = str(tmp_path / "cert.pem"), str(tmp_path / "key.pem")
    made = subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
                           "-subj", "/CN=localhost", "-keyout", key, "-out", cert],
                          capture_output=True, timeout=60)
    if made.returncode != 0:
        pytest.skip("the openssl command could not make a test certificate")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    server.settimeout(5)
    port = server.getsockname()[1]

    def serve():
        try:
            raw_conn, _ = server.accept()
            context.wrap_socket(raw_conn, server_side=True).close()
        except Exception:
            pass
    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    with pytest.raises(ssl.SSLError):
        ES.open_transport(dict(params(), host="127.0.0.1", port=port, tls=True, verify=True))
    thread.join(6)
    server.close()


def test_stop_is_prompt_while_waiting_to_try_again():
    s = stream()                            # every attempt fails to connect
    s.backoff = ES.Backoff(first=300, cap=300)
    s.set_params(params())
    assert wait_for(lambda: s.status()["failures"] >= 1)
    started = time.monotonic()
    assert s.stop() is True
    assert time.monotonic() - started < 1.0


def test_it_reconnects_after_the_controller_closes(running):
    first = FakeTransport(reply() + text(REC["switch_lost_contact"]), then_close=True)
    second = FakeTransport(reply() + text(REC["switch_connected"]))
    s = running(stream(first, second))
    seen = []
    real = s._set_state
    s._set_state = lambda state, reason="": (seen.append(state), real(state, reason))[1]
    s.set_params(params())
    assert wait_for(lambda: s.status()["connects"] == 2)
    assert seen[:3] == ["connected", "reconnecting", "connected"]
    assert first.closed
    assert wait_for(lambda: s.status()["types"].get("events") == 2)
    assert [e["key"] for e in s.drain()[0]] == ["EVT_SW_Lost_Contact", "EVT_SW_Connected"]


def test_a_close_frame_is_answered_and_then_it_reconnects(running):
    first = FakeTransport(reply() + frame(ES.OP_CLOSE, struct.pack("!H", 1001)))
    s = running(stream(first, FakeTransport(reply())))
    s.set_params(params())
    assert wait_for(lambda: s.status()["connects"] == 2)
    assert (ES.OP_CLOSE, struct.pack("!H", 1001)) in first.frames_sent()


def test_a_key_the_controller_refuses_means_not_supported_at_once(running):
    s = running(stream(FakeTransport(reply(401))))
    s.set_params(params("API key"))
    assert wait_for(lambda: s.status()["state"] == "not supported")
    assert s.status()["reason"] == "api key"
    time.sleep(0.15)
    assert len(s.opened) == 1               # it is not asked again for an hour


def test_a_cookie_refused_three_times_running_means_not_supported(running):
    s = running(stream(*[FakeTransport(reply(403)) for _ in range(5)]))
    s.set_params(params())
    assert wait_for(lambda: s.status()["state"] == "not supported")
    assert s.status()["reason"] == "refused"
    time.sleep(0.15)
    assert len(s.opened) == ES.AUTH_REFUSALS_MAX


def test_a_new_sign_in_ends_the_long_wait_after_a_refusal(running, monkeypatch):
    monkeypatch.setattr(ES, "BACKOFF_FIRST", 0.02)
    s = running(stream(FakeTransport(reply(401)), FakeTransport(reply())))
    s.set_params(params("API key", mark="m1"))
    assert wait_for(lambda: s.status()["state"] == "not supported")
    s.set_params(params("cookie", mark="m2"))
    assert wait_for(lambda: s.status()["state"] == "connected")


def test_a_missing_address_is_tried_without_the_query_then_called_not_supported(running):
    one, two = FakeTransport(reply(404)), FakeTransport(reply(404))
    s = running(stream(one, two))
    s.set_params(params())
    assert wait_for(lambda: s.status()["state"] == "not supported")
    assert s.status()["reason"] == "missing"
    assert b"?" in one.sent[0].split(b"\r\n")[0]
    assert two.sent[0].startswith(b"GET /proxy/network/wss/s/default/events HTTP/1.1")


def test_the_plain_address_is_kept_once_it_works(running):
    third = FakeTransport(reply())
    s = running(stream(FakeTransport(reply(404)), FakeTransport(reply(), then_close=True), third))
    s.set_params(params())
    assert wait_for(lambda: s.status()["connects"] == 2)
    assert s._path_index == 1
    assert third.sent[0].startswith(b"GET /proxy/network/wss/s/default/events HTTP/1.1")


def test_a_busy_controller_is_only_tried_again(running):
    s = running(stream(FakeTransport(reply(503)), OSError("refused"), FakeTransport(reply())))
    s.set_params(params())
    assert wait_for(lambda: s.status()["state"] == "connected")
    assert s.status()["failures"] == 2 and len(s.opened) == 3


def test_a_wrong_reply_to_the_upgrade_is_a_fault_not_a_connection(running):
    s = running(stream(FakeTransport(reply(key="b3RoZXIga2V5IGFsdG9nZXRoZXI=")),
                       FakeTransport(reply())))
    s.set_params(params())
    assert wait_for(lambda: s.status()["connects"] == 1 and len(s.opened) == 2)


def test_a_settings_message_with_a_password_never_leaves_the_listener(running):
    t = FakeTransport(reply() + text(DOC["setting_sync_with_password"])
                      + text(DOC["event_with_extra_secret"]))
    s = running(stream(t))
    s.set_params(params())
    assert wait_for(lambda: s.status()["types"].get("events") == 1)
    events, _ = s.drain()
    assert [e["key"] for e in events] == ["EVT_AP_Restarted"]
    everything = json.dumps([events, s.status()])
    assert "FIXTURE-SECRET" not in everything and "x_passphrase" not in everything
    assert s.status()["types"]["setting:sync"] == 1


def test_a_device_sync_is_counted_and_not_parsed(running):
    broken = b'{"meta":{"rc":"ok","message":"device:sync"},"data":[{"this is not json'
    t = FakeTransport(reply() + frame(ES.OP_TEXT, broken) + frame(ES.OP_TEXT, b"{not json"))
    s = running(stream(t))
    s.set_params(params())
    assert wait_for(lambda: s.status()["types"].get("unreadable") == 1)
    assert s.status()["types"]["device:sync"] == 1


def test_a_client_row_for_a_watched_client_is_a_hint(running):
    t = FakeTransport(reply() + text(DOC["sta_sync"]))
    s = running(stream(t))
    s.set_watch([CLIENT.upper()])
    s.set_params(params())
    assert wait_for(lambda: s.status()["types"].get("sta:sync") == 1)
    assert s.drain() == ([], {CLIENT: ("seen", AP)})


def test_the_queue_is_bounded_and_says_what_it_lost(running):
    many = b"".join(text(REC["switch_restarted"]) for _ in range(ES.EVENT_QUEUE + 7))
    s = running(stream(FakeTransport(reply() + many)))
    s.set_params(params())
    assert wait_for(lambda: s.status()["dropped"] == 7)
    assert len(s.drain()[0]) == ES.EVENT_QUEUE


def test_a_text_ping_is_answered_with_a_text_pong(running):
    t = FakeTransport(reply() + frame(ES.OP_TEXT, b"ping") + frame(ES.OP_TEXT, b"pong"))
    s = running(stream(t))
    s.set_params(params())
    assert wait_for(lambda: (ES.OP_TEXT, b"pong") in t.frames_sent())
    assert s.status()["types"] == {}


def test_a_silent_connection_is_pinged_and_then_given_up():
    """On a fake clock that moves 5 seconds a read: a ping every 20 seconds,
    and the connection dropped after 60 seconds of nothing at all."""
    clock = [0.0]

    class Quiet(FakeTransport):
        def recv(self, n):
            clock[0] += 5.0
            if clock[0] > 600.0:            # a broken give-up fails here, not hangs
                raise AssertionError("the silent connection was never given up")
            raise socket.timeout("timed out")
    t = Quiet()
    s = ES.EventStream(name="t", opener=None, clock=lambda: clock[0])
    assert s._read_loop(t, b"") == "dropped"
    assert clock[0] == 60.0
    parser = ES.FrameParser()
    pings = [f for data in t.sent for f in parser.feed(data)]
    assert [op for op, _ in pings] == [ES.OP_PING, ES.OP_PING]      # at 20 and 40 seconds


def test_anything_heard_keeps_the_connection():
    clock = [0.0]
    script = [frame(ES.OP_PONG, b"uh")] * 30

    class Pongs(FakeTransport):
        def recv(self, n):
            clock[0] += 5.0
            if script:
                return script.pop(0)
            return b""
    s = ES.EventStream(name="t", opener=None, clock=lambda: clock[0])
    assert s._read_loop(Pongs(), b"") == "dropped"
    assert clock[0] == 155.0                # 30 pongs, then the close


# ===== D: the waits and the few lines ========================================

def test_the_wait_doubles_from_5_seconds_to_5_minutes():
    b = ES.Backoff()
    assert [b.next_delay() for _ in range(9)] == [5, 10, 20, 40, 80, 160, 300, 300, 300]


def test_a_connection_that_lasted_a_minute_starts_the_wait_again():
    b = ES.Backoff()
    for _ in range(5):
        b.next_delay()
    assert b.next_delay(lasted=59.9) == 160      # dropped too soon: still growing
    assert b.next_delay(lasted=60.0) == 5
    assert b.next_delay(lasted=2.0) == 10


def test_one_line_at_first_connect_and_none_for_reconnects():
    q = ES.QuietLog()
    assert q.step("connecting", 0) == []
    assert q.step("connected", 5) == ["first"]
    said = []
    now = 5
    for _ in range(40):                          # forty drops, each back in 30 seconds
        now += 30
        said += q.step("reconnecting", now)
        now += 30
        said += q.step("connected", now)
    assert said == []


def test_a_warning_only_after_ten_minutes_down_and_one_line_when_back():
    q = ES.QuietLog()
    q.step("connected", 0)
    assert q.step("reconnecting", 100) == []
    assert q.step("reconnecting", 699.9) == []
    assert q.step("reconnecting", 700) == ["down"]
    assert q.step("reconnecting", 5000) == []    # once
    assert q.step("connected", 5001) == ["back"]
    assert q.step("connected", 5002) == []
    assert q.step("reconnecting", 5100) == []
    assert q.step("connected", 5200) == []       # under ten minutes: silence


def test_no_warning_while_the_controller_itself_is_not_answering():
    q = ES.QuietLog()
    q.step("connected", 0)
    for now in range(100, 5000, 100):
        assert q.step("reconnecting", now, controller_ok=False) == []
    assert q.step("reconnecting", 5000, controller_ok=True) == []    # the ten minutes start now
    assert q.step("reconnecting", 5599) == []
    assert q.step("reconnecting", 5600) == ["down"]


def test_a_stream_that_never_opens_is_warned_of_once_and_not_supported_is_said_once():
    q = ES.QuietLog()
    assert q.step("connecting", 0) == []
    assert q.step("connecting", 600) == ["down"]
    assert q.step("connecting", 9000) == []
    assert q.step("connected", 9001) == ["first"]
    q = ES.QuietLog()
    assert q.step("not supported", 0) == ["unsupported"]
    assert q.step("not supported", 7200) == []
    assert q.step("connected", 7300) == ["first"]
    assert q.step("off", 7400) == []


# ===== E: once only ==========================================================

def _event(name):
    return ES.slim_event(MSG[name]["data"][0], MSG[name]["meta"]["message"])


def test_an_event_sent_again_is_not_new():
    seen = ES.SeenEvents()
    assert seen.is_new(_event("switch_restarted")) is True
    assert seen.is_new(_event("switch_restarted")) is False
    assert seen.is_new(_event("switch_connected")) is True


def test_an_event_with_no_id_is_known_by_its_name_time_and_subject():
    seen = ES.SeenEvents()
    one = dict(_event("switch_restarted"))
    one.pop("_id")
    assert seen.is_new(one) and not seen.is_new(dict(one))
    later = dict(one, time=one["time"] + 1000)
    assert seen.is_new(later)
    no_time = dict(_event("wan_alarm_sentence"))
    assert seen.is_new(no_time) and not seen.is_new(dict(no_time))


def test_nothing_older_than_the_last_event_before_a_restart_is_handled_again():
    last = _event("switch_connected")["time"]
    seen = ES.SeenEvents(floor_ms=last)
    assert seen.is_new(_event("switch_restarted")) is False        # five days older
    assert seen.is_new(_event("switch_connected")) is False        # the last one itself
    assert seen.is_new(_event("switch_upgraded")) is True          # six days newer
    assert seen.newest_ms == _event("switch_upgraded")["time"]


def test_a_full_memory_raises_the_floor_so_a_forgotten_event_stays_old():
    seen = ES.SeenEvents(keep=3)
    rows = [dict(_event("switch_restarted"), _id=f"id{i}", time=1600000000000 + i)
            for i in range(5)]
    assert all(seen.is_new(r) for r in rows)
    assert seen.floor_ms == 1600000000001
    assert seen.is_new(rows[0]) is False and seen.is_new(rows[1]) is False


def test_one_wild_time_far_ahead_is_handled_and_cannot_silence_what_follows():
    now_ms = 1600000100000
    wild = dict(_event("switch_restarted"), _id="wild", time=now_ms + 400 * 86400 * 1000)
    seen = ES.SeenEvents(keep=1)
    assert seen.is_new(wild, now_ms) is True
    assert seen.is_new(dict(_event("switch_restarted"), _id="a", time=now_ms - 5000), now_ms)
    assert seen.is_new(dict(_event("switch_restarted"), _id="b", time=now_ms - 4000), now_ms)
    assert seen.floor_ms == now_ms - 5000             # the wild one, forgotten, raised nothing
    assert seen.is_new(wild, now_ms) is False or seen.floor_ms < wild["time"]


@pytest.mark.parametrize("row, want", [
    ({"time": 1587753456179}, 1587753456179),
    ({"time": 1587753456}, 1587753456000),
    ({"timestamp": 1600000023000}, 1600000023000),
    ({"datetime": "2020-04-24T18:37:36Z"}, 1587753456000),
    ({"datetime": "2024-01-15T10:30:00"}, 1705314600000),
    ({"datetime": "soon"}, 0), ({"time": True}, 0), ({}, 0),
    ({"time": 1587753456179000}, 1587753456179),             # microseconds
    ({"time": 1587753456179000000}, 1587753456179),          # nanoseconds
    ({"time": float("inf")}, 0), ({"time": float("nan")}, 0), ({"time": -5}, 0),
    ({"time": 10 ** 400}, 0), ({"time": "1587753456"}, 0),
    ({"time": float("inf"), "timestamp": 1600000023000}, 1600000023000),
])
def test_the_events_own_time_in_milliseconds(row, want):
    assert ES.event_time_ms(row) == want


def test_only_the_listed_fields_of_an_event_are_kept():
    row = dict(MSG["event_with_extra_secret"]["data"][0], nested={"a": 1}, msg="m" * 900)
    slim = ES.slim_event(row, "events")
    assert "x_passphrase" not in slim and "nested" not in slim
    assert len(slim["msg"]) == 300 and slim["_type"] == "events"
    newer = _event("newer_client_connected")
    assert newer["client_id"] == CLIENT and newer["client_name"] == "Client 1"
    assert ES.event_client_mac(newer) == CLIENT and ES.event_kind(newer) == ES.K_CLIENT_ON


def test_a_name_from_the_controller_is_cut_to_the_characters_names_are_made_of():
    """Event names and message types are counted and printed by the status
    menu item, so nothing else may ride in on one."""
    assert ES.safe_name("EVT_SW_RestartedUnknown") == "EVT_SW_RestartedUnknown"
    assert ES.safe_name("sta:sync") == "sta:sync" and ES.safe_name("device-alert") == "device-alert"
    assert ES.safe_name("EVT_X password=hunter2\nError") == "EVT_Xpasswordhunter2Error"
    assert len(ES.safe_name("k" * 500)) == 60 and ES.safe_name(None) == ""
    slim = ES.slim_event({"key": "EVT_AP Restarted\n<b>", "time": 1}, "events\r\nx")
    assert slim["key"] == "EVT_APRestartedb" and slim["_type"] == "eventsx"
    s = ES.EventStream(name="t", opener=None)
    s._count("odd type\n" + "x" * 200)
    s._count("")
    assert sorted(s.status()["types"]) == ["oddtype" + "x" * 53, "untyped"]


def test_event_names_are_matched_whatever_their_case():
    assert ES.event_kind({"key": "EVT_AD_LOGIN"}) == ES.EV_ADMIN
    assert ES.event_kind({"key": "EVT_AD_Login"}) == ES.EV_ADMIN
    assert ES.event_kind({"key": "EVT_ZZ_SomethingNew"}) is None
    assert ES.event_kind({"key": "EVT_AP_ChannelChanged"}) == ES.K_KNOWN


def test_which_message_kinds_carry_events():
    for kind in ("events", "alert", "device-alert", "threat-alert", "admin-activity"):
        assert ES.carries_events(kind)
    for kind in ("setting:sync", "sta:sync", "device:sync", "wlanconf:sync", "", None):
        assert not ES.carries_events(kind)


@pytest.mark.parametrize("name, way", [("wan_down", "down"), ("wan_up", "up"),
                                       ("wan_alarm_sentence", "down")])
def test_which_way_a_wan_port_went(name, way):
    assert ES.wan_direction(_event(name)) == way


def test_a_wan_event_that_does_not_say_which_way_says_nothing():
    assert ES.wan_direction({"key": "EVT_GW_WANTransition", "msg": "WAN changed"}) == ""
    assert ES.wan_direction({"msg": "WAN port (eth9) transitioned from disconnected to connected"}) == "up"


TEXTS = {
    "switch_restarted": "Garage Switch restarted.",
    "switch_lost_contact": "Garage Switch lost contact with the controller.",
    "switch_connected": "Garage Switch is connected to the controller again.",
    "switch_upgraded": "Garage Switch was updated from firmware 4.0.66.10832 to 4.3.13.11253.",
    "ap_upgrade_failed": "A firmware update of Hall AP failed.",
    "switch_adopted": "Garage Switch was adopted by the controller.",
    "switch_overheat": "Garage Switch reports that it is overheating.",
    "poe_overload": "Garage Switch reports a PoE overload on port 4.",
    "poe_disconnect": "Garage Switch cut PoE power on port 4.",
    "rogue_ap": "Hall AP detected a rogue access point.",
    "rogue_ap_named": 'Hall AP detected a rogue access point named "element-0123456789abcdef".',
    "rogue_dhcp": "Garage Switch detected a rogue DHCP server on port 7.",
    "radar": "Hall AP detected radar on channel 100 and will change channel.",
    "interference": "Hall AP reports possible interference.",
    "stp_blocking": "Garage Switch blocked a port to stop a network loop on port 2.",
    "wan_down": "An internet port (eth8) on Router stopped working.",
    "wan_up": "An internet port (eth8) on Router is working again.",
    "roam": "Clive's iPhone roamed from Hall AP to Kitchen AP.",
    "roam_radio": "Clive's iPhone moved from 2.4 GHz to 5 GHz on Hall AP.",
    "wireless_connected": "Clive's iPhone joined the Wi-Fi network SSID.",
    "wired_connected": "Clive's iPhone joined the network.",
    "wireless_disconnected": "Clive's iPhone left the network.",
    "threat": "The gateway raised a threat alert: ET SCAN Potential SSH Scan (from 203.0.113.9).",
    "admin_login": "An administrator signed in to the controller from 192.168.1.50.",
    "update_available": "A controller update is available: version 10.1.85.",
}
NAMES = {AP: "Hall AP", AP2: "Kitchen AP", SW: "Garage Switch", GW: "Router",
         CLIENT: "Clive's iPhone"}


@pytest.mark.parametrize("name", sorted(TEXTS))
def test_each_event_in_plain_words(name):
    assert ES.event_text(_event(name), NAMES) == TEXTS[name]


def test_every_event_reads_as_a_sentence_even_with_no_names():
    for name in MSG:
        if MSG[name]["meta"]["message"] not in ("events", "alert"):
            continue
        said = ES.event_text(_event(name))
        assert said.endswith(".") and said.isascii() and "None" not in said, (name, said)
        assert "|" not in said and "=" not in said
    assert ES.event_text(_event("switch_restarted")) == "Switch 16 restarted."
    assert ES.event_text(_event("ap_lost_contact")) == f"{AP} lost contact with the controller."


@pytest.mark.parametrize("essid, said", [
    ("Next Door", ' named "Next Door".'),
    ("  Caf\u00e9   5G ", ' named "Caf\u00e9 5G".'),
    ('a"b', " named \"a'b\"."),
    ("one\ntwo\x1b[31m\u202ered", ' named "one two [31m red".'),
    ("x" * 90, f' named "{"x" * 32}".'),
    ("", "."), ("   ", "."), ("\x00\x00", "."), (None, "."), (7, "."), (["a"], "."),
])
def test_the_name_a_stranger_gave_its_network_is_made_safe_to_print(essid, said):
    row = dict(MSG["rogue_ap_named"]["data"][0], essid=essid)
    assert ES.event_text(ES.slim_event(row), NAMES) == "Hall AP detected a rogue access point" + said


# ===== F: the plugin side ====================================================

class FakeListener:
    def __init__(self, state="connected", since=1000.0, reason=""):
        self.events, self.hints = [], {}
        self.state, self.since, self.reason = state, since, reason
        self.ever = state == "connected"
        self.params, self.watch, self.stopped = "unset", None, 0
        self._stop = threading.Event()

    def set_params(self, p):
        self.params = p

    def set_watch(self, macs):
        self.watch = set(macs)

    def drain(self):
        events, self.events = self.events, []
        hints, self.hints = self.hints, {}
        return events, hints

    def status(self):
        return {"state": self.state, "since": self.since, "reason": self.reason,
                "ever_connected": self.ever, "connects": 1, "failures": 0,
                "last_failure": "", "types": {"events": 3, "device:sync": 40}, "dropped": 0}

    def stop(self, timeout=None):
        self.stopped += 1
        self._stop.set()
        return True


class Trig:
    def __init__(self, tid, type_id, **props):
        self.id = tid
        self.pluginTypeId = type_id
        self.pluginProps = props


IDS = {"ap": 41, "ap_other": 42, "switch": 50, "gateway": 60, "client": 70, "client_other": 71}


def rig(monkeypatch, *triggers, clients=None, prefs=None, session=None, first_line=False):
    p = base.plugin()
    p.pluginPrefs = dict(prefs or {})
    ctrl = dev(CTRL, "unifiController", name="UniFi Controller")
    ctrl.pluginProps = {"address": "192.168.1.1"}
    devs = [ctrl,
            dev(IDS["ap"], "unifiAP", address=AP, name="Hall AP"),
            dev(IDS["ap_other"], "unifiAP", address=AP2, name="Kitchen AP"),
            dev(IDS["switch"], "unifiSwitch", address=SW, name="Garage Switch"),
            dev(IDS["gateway"], "unifiGateway", address=GW, name="Router"),
            dev(IDS["client"], "unifiClient", address=CLIENT, name="Clive's iPhone"),
            dev(IDS["client_other"], "unifiClient", address="00:00:00:00:00:02", name="Tablet")]
    monkeypatch.setattr(MOD.indigo, "devices", Devs(*devs))
    p.ap_devices = {IDS["ap"]: CTRL, IDS["ap_other"]: CTRL}
    p.switch_devices = {IDS["switch"]: CTRL}
    p.gateway_devices = {IDS["gateway"]: CTRL}
    p.client_devices = {IDS["client"]: CTRL, IDS["client_other"]: CTRL}
    clock = [1_600_100_000.0]
    p._now = lambda: clock[0]
    p.clock = clock
    p.next_update = 5e9
    p.controllers[CTRL] = {"session": session, "poll_ok": True, "poll_epoch": clock[0] - 30,
                           "devices_by_mac": {}, "clients_by_mac": dict(clients or {})}
    p._my_addresses = lambda c: {"192.168.1.50"}
    p.ctrl = ctrl
    p.client = devs[5]
    ran = []
    monkeypatch.setattr(MOD.indigo, "trigger",
                        types.SimpleNamespace(execute=lambda t: ran.append(t.id)), raising=False)
    p.event_triggers = {t.id: t for t in triggers}
    p._fire_event = MOD.Plugin._fire_event.__get__(p)
    p.ran = ran
    record = EH.StreamRecord(today=p._events_today_word())
    record.listener = FakeListener()
    # Most tests are not about the line logged at the first connection.
    record.quiet.said_first = not first_line
    p._reg("event_streams")[CTRL] = record
    p.record = record
    return p


def hear(p, *names):
    p.record.listener.events += [_event(n) for n in names]
    p._events_tick_one(CTRL)


# What each trigger is fired by, and the Indigo device it is about.
TRIGGER_CASES = {
    ES.EV_RESTARTED: ("switch_restarted", "switch"),
    ES.EV_DISCONNECTED: ("switch_lost_contact", "switch"),
    ES.EV_RECONNECTED: ("switch_connected", "switch"),
    ES.EV_UPGRADED: ("switch_upgraded", "switch"),
    ES.EV_UPGRADE_FAILED: ("ap_upgrade_failed", "ap"),
    ES.EV_ADOPTED: ("switch_adopted", "switch"),
    ES.EV_OVERHEAT: ("switch_overheat", "switch"),
    ES.EV_POE: ("poe_overload", "switch"),
    ES.EV_ROGUE_AP: ("rogue_ap", "ap"),
    ES.EV_ROGUE_DHCP: ("rogue_dhcp", "switch"),
    ES.EV_RADAR: ("radar", "ap"),
    ES.EV_INTERFERENCE: ("interference", "ap"),
    ES.EV_STP: ("stp_blocking", "switch"),
    ES.EV_WAN: ("wan_down", "gateway"),
    ES.EV_ROAMED: ("roam", "client"),
    ES.EV_THREAT: ("threat", None),
    ES.EV_ADMIN: ("admin_login", None),
    ES.EV_UPDATE: ("update_available", None),
}


def test_every_stream_trigger_has_a_case_here():
    assert set(TRIGGER_CASES) == set(ES.ALL_TRIGGER_EVENTS) == set(EH.STREAM_EVENT_DEVICE_TYPES)
    assert set(ES.ALL_TRIGGER_EVENTS) <= set(ES.EVENT_KINDS.values())


@pytest.mark.parametrize("trigger_id", sorted(TRIGGER_CASES))
def test_each_trigger_runs_once_for_its_device_and_never_again_on_a_replay(monkeypatch, trigger_id):
    name, which = TRIGGER_CASES[trigger_id]
    right = IDS[which] if which else CTRL
    extra = {"ignoreThisMac": False} if trigger_id == ES.EV_ADMIN else {}
    others = [t for t in ES.ALL_TRIGGER_EVENTS if t != trigger_id]
    p = rig(monkeypatch,
            Trig(1, trigger_id, eventDevice="0", **extra),
            Trig(2, trigger_id, eventDevice=str(right), **extra),
            Trig(3, trigger_id, eventDevice="999", **extra),
            *[Trig(100 + i, other, eventDevice="0") for i, other in enumerate(others)])
    hear(p, name)
    assert sorted(p.ran) == [1, 2]
    hear(p, name)                               # the controller sends it again
    hear(p, name, name)
    assert sorted(p.ran) == [1, 2]
    assert p.record.repeats == 3 and p.record.count == 1


def test_an_event_for_a_unifi_device_with_no_indigo_device_runs_only_the_any_triggers(monkeypatch):
    p = rig(monkeypatch, Trig(1, ES.EV_RESTARTED, eventDevice="0"),
            Trig(2, ES.EV_RESTARTED, eventDevice=str(IDS["switch"])))
    p.switch_devices = {}
    hear(p, "switch_restarted")
    assert p.ran == [1]


def test_the_router_that_is_an_access_point_and_a_gateway_matches_either_device(monkeypatch):
    p = rig(monkeypatch, Trig(1, ES.EV_RESTARTED, eventDevice=str(IDS["gateway"])),
            Trig(2, ES.EV_RESTARTED, eventDevice="4242"))
    MOD.indigo.devices.d[4242] = dev(4242, "unifiAP", address=GW, name="Router AP")
    p.ap_devices[4242] = CTRL
    hear(p, "gateway_restarted")
    assert sorted(p.ran) == [1, 2]


def test_the_wan_trigger_can_ask_for_one_direction(monkeypatch):
    p = rig(monkeypatch, Trig(1, ES.EV_WAN, eventDevice="0", direction="any"),
            Trig(2, ES.EV_WAN, eventDevice="0", direction="down"),
            Trig(3, ES.EV_WAN, eventDevice="0", direction="up"),
            Trig(4, ES.EV_WAN, eventDevice="0"))
    hear(p, "wan_down")
    assert sorted(p.ran) == [1, 2, 4]
    p.ran.clear()
    hear(p, "wan_up")
    assert sorted(p.ran) == [1, 3, 4]
    p.ran.clear()
    p.record.listener.events.append({"key": "EVT_GW_WANTransition", "_id": "x1", "gw": GW,
                                     "msg": "WAN changed", "_type": "events"})
    p._events_tick_one(CTRL)
    assert sorted(p.ran) == [1, 4]              # it did not say which way


def test_a_band_change_on_one_access_point_runs_only_the_roam_triggers_that_ask(monkeypatch):
    p = rig(monkeypatch, Trig(1, ES.EV_ROAMED, eventDevice="0"),
            Trig(2, ES.EV_ROAMED, eventDevice="0", includeRadio=True),
            Trig(3, ES.EV_ROAMED, eventDevice=str(IDS["client_other"]), includeRadio=True))
    hear(p, "roam_radio")
    assert p.ran == [2]
    p.ran.clear()
    hear(p, "roam")
    assert sorted(p.ran) == [1, 2]


def test_the_plugins_own_sign_in_is_ignored_unless_asked_for(monkeypatch):
    p = rig(monkeypatch, Trig(1, ES.EV_ADMIN, eventDevice="0"),
            Trig(2, ES.EV_ADMIN, eventDevice="0", ignoreThisMac=True),
            Trig(3, ES.EV_ADMIN, eventDevice="0", ignoreThisMac=False))
    hear(p, "admin_login")                      # from 192.168.1.50, which is this Mac
    assert p.ran == [3]
    p.ran.clear()
    p._my_addresses = lambda c: {"192.168.1.99"}
    p.record.listener.events.append(dict(_event("admin_login"), _id="another"))
    p._events_tick_one(CTRL)
    assert sorted(p.ran) == [1, 2, 3]


def test_an_unknown_event_is_counted_and_only_whispered(monkeypatch):
    p = rig(monkeypatch, *[Trig(i, t, eventDevice="0") for i, t in enumerate(ES.ALL_TRIGGER_EVENTS)])
    hear(p, "unknown_key", "unknown_key")
    p.record.listener.events.append(dict(_event("unknown_key"), _id="again"))
    p._events_tick_one(CTRL)
    assert p.ran == []
    assert p.record.unknown == {"EVT_ZZ_SomethingNew": 2}
    assert p.logger.info.call_count == 0 and p.logger.warning.call_count == 0
    assert any("EVT_ZZ_SomethingNew" in str(c) for c in p.logger.debug.call_args_list)
    assert p.record.last_text == ""


def test_a_known_event_with_no_trigger_does_nothing(monkeypatch):
    p = rig(monkeypatch, *[Trig(i, t, eventDevice="0") for i, t in enumerate(ES.ALL_TRIGGER_EVENTS)])
    p.record.listener.events.append({"key": "EVT_AP_ChannelChanged", "_id": "c1", "ap": AP,
                                     "_type": "events"})
    p._events_tick_one(CTRL)
    assert p.ran == [] and p.record.unknown == {} and p.record.count == 1


def _hear_rogue(p, *names):
    base_row = _event("rogue_ap_named")
    for name in names:
        p.rogues = getattr(p, "rogues", 0) + 1
        p.record.listener.events.append(
            dict(base_row, essid=name, time=1600000200000 + p.rogues, msg=f"{name} {p.rogues}"))
    p._events_tick_one(CTRL)


def _rogue_lines(p):
    return [c.args[0].split('"')[1] for c in p.logger.info.call_args_list if "rogue" in c.args[0]]


def test_a_stranger_is_logged_even_just_after_the_houses_own_network(monkeypatch):
    p = rig(monkeypatch)
    _hear_rogue(p, "element-1", "element-1", "Stranger", "element-1", "Stranger")
    assert _rogue_lines(p) == ["element-1", "Stranger"]
    p.clock[0] += 599
    _hear_rogue(p, "Stranger")
    assert _rogue_lines(p) == ["element-1", "Stranger"]
    p.clock[0] += 2
    _hear_rogue(p, "Stranger")
    assert _rogue_lines(p) == ["element-1", "Stranger", "Stranger"]


def test_many_rogue_names_at_once_do_not_fill_the_log(monkeypatch):
    p = rig(monkeypatch)
    _hear_rogue(p, *[f"n{i}" for i in range(40)])
    assert _rogue_lines(p) == ["n0", "n1", "n2", "n3", "n4"]
    p.clock[0] += 601
    _hear_rogue(p, "n30")
    assert _rogue_lines(p)[5:] == ["n30"]


def test_five_names_from_one_access_point_do_not_silence_another(monkeypatch):
    p = rig(monkeypatch)
    _hear_rogue(p, *[f"n{i}" for i in range(9)])
    p.record.listener.events.append(
        dict(_event("rogue_ap_named"), ap=AP2, essid="Stranger", time=1600000300000, msg="other"))
    p._events_tick_one(CTRL)
    assert _rogue_lines(p)[5:] == ["Stranger"]


def test_a_full_memory_of_lines_forgets_only_the_old_ones(monkeypatch):
    p = rig(monkeypatch)
    old, fresh = p._now() - 601, p._now() - 5
    p.record.info_said = {("x", str(i)): old for i in range(600)}
    p.record.info_said[(ES.EV_POE, SW)] = fresh
    _hear_rogue(p, "n0")
    assert set(p.record.info_said) == {(ES.EV_POE, SW), (ES.EV_ROGUE_AP, AP, "n0")}


def test_a_device_event_is_logged_once_in_plain_words_and_not_again_for_ten_minutes(monkeypatch):
    p = rig(monkeypatch)
    hear(p, "poe_overload")
    assert [c.args[0] for c in p.logger.info.call_args_list] == \
        ["UniFi Controller: Garage Switch reports a PoE overload on port 4."]
    for i in range(20):
        p.record.listener.events.append(dict(_event("poe_overload"), _id=f"more{i}"))
    p._events_tick_one(CTRL)
    assert p.logger.info.call_count == 1
    p.clock[0] += 601
    p.record.listener.events.append(dict(_event("poe_overload"), _id="later"))
    p._events_tick_one(CTRL)
    assert p.logger.info.call_count == 2


# ----- presence ---------------------------------------------------------------

def test_a_tracked_client_joining_brings_the_check_forward_and_the_check_updates_it(monkeypatch):
    """The event writes nothing to the client device itself. It asks for the
    check now, and the check's own _update_client does the update."""
    p = rig(monkeypatch)
    hear(p, "wireless_connected")
    assert p.next_update == 0.0
    assert p.client.batches == [] and p.client.states == {}
    row = {"mac": CLIENT, "ap_mac": AP, "essid": "SSID"}

    def poll(device):
        p.controllers[CTRL]["clients_by_mac"] = {CLIENT: row}
        p.controllers[CTRL]["poll_epoch"] = p._now()
    p._poll_controller = poll
    updated = []
    p._update_client = lambda device: updated.append(device.id)
    p._update_ap = p._update_switch = p._update_gateway = p._update_port = lambda device: None
    p._check_poe_cycles = p._save_limits = lambda: None
    p._poll_cycle = MOD.Plugin._poll_cycle.__get__(p)
    p._poll_cycle()
    assert IDS["client"] in updated
    p.next_update = 5e9
    p._events_tick_one(CTRL)                   # now the check agrees
    assert p.record.pending == {} and p.next_update == 5e9


def test_news_the_check_already_has_asks_for_nothing(monkeypatch):
    p = rig(monkeypatch, clients={CLIENT: {"mac": CLIENT, "ap_mac": AP}})
    hear(p, "wireless_connected")
    p.record.listener.hints = {CLIENT: ("seen", AP)}
    p._events_tick_one(CTRL)
    assert p.next_update == 5e9 and p.record.pending == {}


def test_leaving_and_moving_bring_the_check_forward_too(monkeypatch):
    p = rig(monkeypatch, clients={CLIENT: {"mac": CLIENT, "ap_mac": AP}})
    hear(p, "wireless_disconnected")
    assert p.next_update == 0.0
    p = rig(monkeypatch, clients={CLIENT: {"mac": CLIENT, "ap_mac": AP}})
    hear(p, "roam")                             # to the other access point
    assert p.next_update == 0.0
    p = rig(monkeypatch, clients={CLIENT: {"mac": CLIENT, "ap_mac": AP}})
    p.record.listener.hints = {CLIENT: ("seen", AP2)}       # a client row, no event
    p._events_tick_one(CTRL)
    assert p.next_update == 0.0


def test_the_newer_notices_count_as_joining_and_leaving(monkeypatch):
    p = rig(monkeypatch)
    hear(p, "newer_client_connected")
    assert p.next_update == 0.0
    p = rig(monkeypatch, clients={CLIENT: {"mac": CLIENT}})
    hear(p, "newer_client_disconnected")
    assert p.next_update == 0.0


def test_a_client_with_no_indigo_device_asks_for_nothing(monkeypatch):
    p = rig(monkeypatch)
    p.client_devices = {IDS["client_other"]: CTRL}
    hear(p, "wireless_connected")
    assert p.next_update == 5e9 and p.record.pending == {}
    assert p.record.listener.watch == {"00:00:00:00:00:02"}


def test_early_checks_are_fifteen_seconds_apart_and_two_at_most_for_one_piece_of_news(monkeypatch):
    p = rig(monkeypatch)
    cache = p.controllers[CTRL]
    hear(p, "wireless_connected")
    assert p.next_update == 0.0                 # the first early check
    p.next_update = 5e9
    cache["poll_epoch"] = p._now()              # it ran, and still does not list the client
    p.clock[0] += 5
    p.record.listener.hints = {CLIENT: ("seen", AP)}       # the same news again
    p._events_tick_one(CTRL)
    assert p.next_update == 5e9                 # too soon
    p.clock[0] += 11
    p._events_tick_one(CTRL)
    assert p.next_update == 0.0                 # the second, 16 seconds after the first
    p.next_update = 5e9
    cache["poll_epoch"] = p._now()
    for _ in range(20):                         # the news keeps coming for five minutes
        p.clock[0] += 15
        p.record.listener.hints = {CLIENT: ("seen", AP)}
        p._events_tick_one(CTRL)
    assert p.next_update == 5e9                 # and no third early check
    assert CLIENT in p.record.pending
    cache["clients_by_mac"] = {CLIENT: {"mac": CLIENT, "ap_mac": AP}}
    p._events_tick_one(CTRL)
    assert p.record.pending == {}               # the check agrees: forgotten
    cache["clients_by_mac"] = {}
    p.clock[0] += 60
    p.record.listener.hints = {CLIENT: ("seen", AP)}
    p._events_tick_one(CTRL)
    assert p.next_update == 0.0                 # fresh news is acted on again


def test_no_early_check_while_the_controller_is_not_answering_or_sign_ins_are_held(monkeypatch):
    p = rig(monkeypatch)
    p.controllers[CTRL]["poll_ok"] = False
    hear(p, "wireless_connected")
    assert p.next_update == 5e9
    p = rig(monkeypatch)
    p._hold_left = lambda cache: "4 minutes"
    hear(p, "wireless_connected")
    assert p.next_update == 5e9


# ----- states -------------------------------------------------------------------

def _keys(batch):
    return {s["key"]: s["value"] for s in batch}


def test_the_stream_states_go_in_one_write_and_only_when_they_change(monkeypatch):
    p = rig(monkeypatch)
    p._events_tick_one(CTRL)
    assert len(p.ctrl.batches) == 1
    first = _keys(p.ctrl.batches[0])
    assert first["eventStreamState"] == "connected"
    assert len(first["eventStreamSince"]) == 16          # a date and a time to the minute
    assert first["eventsToday"] == 0 and first["lastEventText"] == ""
    for _ in range(10):
        p.clock[0] += 0.5
        p._events_tick_one(CTRL)
    assert len(p.ctrl.batches) == 1             # nothing changed: nothing written
    p.clock[0] += 10
    hear(p, "switch_restarted", "poe_overload")
    assert len(p.ctrl.batches) == 2
    second = _keys(p.ctrl.batches[1])
    assert second == {"lastEventText": "Garage Switch reports a PoE overload on port 4.",
                      "eventsToday": 2, "lastEventEpoch": 1600000009}
    for state in second:
        assert state in MOD.SQL_LOGGER_CHURN_BY_TYPE["unifiController"]


def test_a_burst_of_events_is_one_write_in_five_seconds(monkeypatch):
    p = rig(monkeypatch)
    p.clock[0] += 10
    for i in range(6):
        p.clock[0] += 0.5
        p.record.listener.events.append(dict(_event("rogue_ap"), _id=f"r{i}", time=1600000100000 + i))
        p._events_tick_one(CTRL)
    assert len(p.ctrl.batches) == 1             # the first look wrote; the rest wait
    assert _keys(p.ctrl.batches[0])["eventsToday"] == 1
    p.clock[0] += 5
    p._events_tick_one(CTRL)
    assert len(p.ctrl.batches) == 2
    assert _keys(p.ctrl.batches[-1])["eventsToday"] == 6


def test_the_state_follows_the_listener_at_once(monkeypatch):
    p = rig(monkeypatch)
    p._events_tick_one(CTRL)
    p.record.listener.state, p.record.listener.since = "reconnecting", p._now()
    p.clock[0] += 0.5
    p._events_tick_one(CTRL)
    last = _keys(p.ctrl.batches[-1])
    assert last["eventStreamState"] == "reconnecting" and "eventStreamSince" in last
    p.record.listener.state = "not supported"
    p._events_tick_one(CTRL)
    assert _keys(p.ctrl.batches[-1])["eventStreamState"] == "not supported"


def test_events_today_starts_again_at_midnight(monkeypatch):
    p = rig(monkeypatch)
    hear(p, "switch_restarted", "switch_connected")
    assert p.record.count == 2
    p.clock[0] += 24 * 3600
    hear(p, "switch_upgraded")
    assert p.record.count == 1
    assert _keys(p.ctrl.batches[-1])["eventsToday"] == 1


def test_a_restart_carries_on_from_the_states_and_does_not_run_old_events_again(monkeypatch):
    p = rig(monkeypatch, Trig(1, ES.EV_RECONNECTED, eventDevice="0"),
            Trig(2, ES.EV_UPGRADED, eventDevice="0"))
    last = _event("switch_connected")["time"] // 1000
    p.clock[0] = float(last + 3600)             # an hour after the last event, the same day
    p.ctrl.states.update({"lastEventEpoch": last, "eventsToday": 12,
                          "lastEventText": "Garage Switch is connected to the controller again."})
    p._event_stream_start(p.ctrl)
    record = p._reg("event_streams")[CTRL]
    assert record.listener is None and record.count == 12
    record.listener = FakeListener()
    record.listener.events = [_event("switch_connected"), _event("switch_restarted"),
                              _event("switch_upgraded")]
    p._events_tick_one(CTRL)
    assert p.ran == [2]                         # only the one newer than the last seen
    assert record.count == 13 and record.repeats == 2
    p.clock[0] += 5 * 24 * 3600
    p._event_stream_start(p.ctrl)               # days later: the count starts from nothing
    assert p._reg("event_streams")[CTRL].count == 0


def test_a_time_far_ahead_is_not_kept_for_the_next_restart(monkeypatch):
    p = rig(monkeypatch, Trig(1, ES.EV_RESTARTED, eventDevice="0"))
    p.clock[0] = 1600000100.0
    p.record.listener.events.append(dict(_event("switch_restarted"), _id="wild",
                                         time=(1600000100 + 400 * 86400) * 1000))
    p._events_tick_one(CTRL)
    assert p.ran == [1] and p.record.last_epoch == 0
    hear(p, "ap_restarted")                               # time 1600000001
    assert p.ran == [1, 1] and p.record.last_epoch == 1600000001
    p.ctrl.states.update({"lastEventEpoch": 1600000100 + 400 * 86400, "eventsToday": 3})
    p._event_stream_start(p.ctrl)                         # an old wild value in the state
    assert p._reg("event_streams")[CTRL].seen.floor_ms == 0


def test_one_event_that_cannot_be_read_does_not_cost_the_others(monkeypatch):
    p = rig(monkeypatch, Trig(1, ES.EV_RESTARTED, eventDevice="0"),
            Trig(2, ES.EV_POE, eventDevice="0"))
    real = ES.event_text

    def text_of(event, names=None):
        if event.get("_id") == "d0000000000000000000a001":       # ap_restarted
            raise ValueError("odd event")
        return real(event, names)
    monkeypatch.setattr(ES, "event_text", text_of)
    hear(p, "switch_restarted", "ap_restarted", "poe_overload", "ap_restarted")
    assert p.ran == [1, 2]
    assert p.logger.warning.call_count == 1
    assert len(p.ctrl.batches) == 1                       # and the states were still written


# ----- the setting, the life cycle and the log ------------------------------------

def test_the_setting_switches_the_stream_off_and_on_with_no_restart(monkeypatch):
    made = []
    monkeypatch.setattr(ES, "EventStream", lambda name="": made.append(FakeListener("connecting")) or made[-1])
    p = rig(monkeypatch, prefs={"listenForEvents": False})
    old = p.record.listener
    p._events_tick_one(CTRL)
    assert old.stopped == 1 and p.record.listener is None and made == []
    assert _keys(p.ctrl.batches[-1])["eventStreamState"] == "off"
    p.pluginPrefs["listenForEvents"] = "false"          # a script wrote a string
    p._events_tick_one(CTRL)
    assert made == []
    p.pluginPrefs["listenForEvents"] = True
    p._events_tick_one(CTRL)
    assert len(made) == 1 and p.record.listener is made[0]
    assert _keys(p.ctrl.batches[-1])["eventStreamState"] == "connecting"
    assert EH._truthy(None) is True and p._events_wanted() is True
    p.pluginPrefs = {}
    assert p._events_wanted() is True                   # on unless switched off


def test_the_listener_is_given_the_checks_own_sign_in_and_never_one_on_hold(monkeypatch):
    p = rig(monkeypatch, session=_session())
    p._events_tick_one(CTRL)
    got = p.record.listener.params
    assert got["headers"]["Cookie"] == COOKIE and got["paths"][1].endswith("/wss/s/default/events")
    assert p.record.listener.watch == {CLIENT, "00:00:00:00:00:02"}
    p._hold_left = lambda cache: "4 minutes"
    p._events_tick_one(CTRL)
    assert p.record.listener.params is None
    p._hold_left = lambda cache: ""
    p.controllers[CTRL]["session"] = MagicMock()        # a test's stand-in: nothing to borrow
    p._events_tick_one(CTRL)
    assert p.record.listener.params is None
    p.controllers[CTRL]["session"] = None
    p._events_tick_one(CTRL)
    assert p.record.listener.params is None


def test_a_fault_finding_where_to_connect_is_said_once_and_the_states_still_go(monkeypatch):
    p = rig(monkeypatch, session=_session())

    def boom(device):
        raise KeyError("site")
    p._site_of = boom
    for _ in range(5):
        p.clock[0] += 60
        p.controllers[CTRL]["poll_epoch"] = p._now()
        p._events_tick_one(CTRL)
    assert p.record.listener.params is None
    assert p.logger.warning.call_count == 1
    assert _keys(p.ctrl.batches[0])["eventStreamState"] == "connected"


def test_the_site_is_read_from_indigo_once_for_each_check(monkeypatch):
    p = rig(monkeypatch, session=_session())
    reads = []
    real = p._site_of
    p._site_of = lambda device: reads.append(1) or real(device)
    for _ in range(8):
        p._events_tick_one(CTRL)
    assert len(reads) == 1
    p.controllers[CTRL]["poll_epoch"] = p._now() + 60
    p._events_tick_one(CTRL)
    assert len(reads) == 2


def test_a_site_other_than_default_goes_into_the_address(monkeypatch):
    p = rig(monkeypatch, session=_session())
    p.ctrl.pluginProps["site"] = "garage"
    p._events_tick_one(CTRL)
    assert p.record.listener.params["paths"][1] == "/proxy/network/wss/s/garage/events"


def test_starting_a_controller_starts_no_thread_and_stopping_it_stops_the_listener(monkeypatch):
    p = rig(monkeypatch)
    before = threading.active_count()
    p._reg("event_streams").clear()
    p.deviceStartComm(p.ctrl)
    record = p._reg("event_streams")[CTRL]
    assert record.listener is None and threading.active_count() == before
    listener = record.listener = FakeListener()
    p.deviceStopComm(p.ctrl)
    assert listener.stopped == 1 and CTRL not in p._reg("event_streams")
    assert CTRL not in p.controllers
    p.deviceStopComm(p.ctrl)                            # twice is harmless


def test_a_listener_made_while_the_controller_stops_is_stopped_too(monkeypatch):
    """deviceStopComm can drop the record between the tick reading it and the
    listener being made; that listener must not be left running."""
    p = rig(monkeypatch)
    p.record.listener = None
    made = []

    def racing(name):
        p._event_stream_stop(CTRL)            # deviceStopComm, at the worst moment
        made.append(FakeListener())
        return made[-1]
    monkeypatch.setattr(EH.es, "EventStream", racing)
    p._events_tick_one(CTRL)
    assert len(made) == 1 and made[0].stopped >= 1
    assert p.record.listener is None and CTRL not in p._reg("event_streams")


def test_a_record_already_stopped_never_keeps_a_new_listener(monkeypatch):
    p = rig(monkeypatch)
    p.record.listener = None
    p.record.stopped = True
    made = []
    monkeypatch.setattr(EH.es, "EventStream", lambda name: made.append(FakeListener()) or made[-1])
    p._events_tick_one(CTRL)
    assert made[0].stopped == 1 and p.record.listener is None


def test_the_plugins_own_sign_in_never_reaches_the_controllers_states(monkeypatch):
    p = rig(monkeypatch)
    hear(p, "admin_login")                      # from 192.168.1.50, which is this Mac
    assert p.record.last_text == ""
    everything = repr([p.ctrl.batches, p.ctrl.states, p.logger.mock_calls])
    assert "192.168.1.50" not in everything and "clive" not in everything
    p._my_addresses = lambda c: {"192.168.1.99"}
    p.record.listener.events.append(dict(_event("admin_login"), _id="another"))
    p.clock[0] += 60
    p._events_tick_one(CTRL)
    assert p.record.last_text == "An administrator signed in to the controller from 192.168.1.50."
    assert "clive" not in repr([p.ctrl.batches, p.ctrl.states, p.logger.mock_calls])


def test_client_joins_and_leaves_look_names_up_only_when_the_text_is_written(monkeypatch):
    p = rig(monkeypatch)
    calls = []
    real = p._events_names
    p._events_names = lambda *a: calls.append(1) or real(*a)
    for i in range(30):
        name = "wireless_connected" if i % 2 else "wireless_disconnected"
        p.record.listener.events.append(dict(_event(name), _id=f"c{i}"))
    p._events_tick_one(CTRL)
    assert len(calls) <= 1                       # at most the one text written
    assert p.record.last_text in (TEXTS["wireless_connected"], TEXTS["wireless_disconnected"])
    calls.clear()
    for i in range(30):
        p.record.listener.events.append(dict(_event("wireless_connected"), _id=f"d{i}"))
    p._events_tick_one(CTRL)                     # within five seconds: nothing written
    assert calls == []


def test_starting_the_same_controller_again_stops_the_old_listener(monkeypatch):
    p = rig(monkeypatch)
    old = p.record.listener
    p.deviceStartComm(p.ctrl)
    assert old.stopped == 1 and p._reg("event_streams")[CTRL] is not p.record


def test_shutdown_stops_every_listener(monkeypatch):
    p = rig(monkeypatch)
    second = EH.StreamRecord()
    second.listener = FakeListener()
    p._reg("event_streams")[8] = second
    first = p.record.listener
    p._save_limits = MagicMock()
    p.shutdown()
    assert first.stopped == 1 and second.listener.stopped == 1
    assert first._stop.is_set() and p._reg("event_streams") == {}
    p._save_limits.assert_called_once()


def test_a_real_listener_made_by_the_plugin_stops_with_it(monkeypatch):
    p = rig(monkeypatch, session=_session())
    p.record.listener = None
    attempts = []

    def opener(prm):
        attempts.append(prm)
        raise OSError("no route")
    real = ES.EventStream
    monkeypatch.setattr(ES, "EventStream", lambda name="": real(name=name, opener=opener, tick=0.01))
    p._events_tick_one(CTRL)
    listener = p.record.listener
    assert wait_for(lambda: attempts) and listener.running()
    started = time.monotonic()
    p._event_stream_stop(CTRL)
    assert not listener.running() and time.monotonic() - started < 1.0


def test_the_wait_between_checks_looks_at_the_stream_four_times(monkeypatch):
    p = rig(monkeypatch)
    slept, looks = [], []
    p.sleep = slept.append
    p._events_tick = lambda: looks.append(1)
    p._events_between_polls(2.0)
    assert slept == [0.5, 0.5, 0.5, 0.5] and len(looks) == 4


def test_indigos_stop_comes_straight_up_through_the_wait(monkeypatch):
    p = rig(monkeypatch)

    class Stop(Exception):
        pass
    p.StopThread = Stop

    def sleep(seconds):
        raise Stop()
    p.sleep = sleep
    with pytest.raises(Stop):
        p._events_between_polls(2.0)

    def boom(controller_id):
        raise Stop()
    p._events_tick_one = boom
    with pytest.raises(Stop):
        p._events_tick()


def test_indigos_stop_is_never_taken_for_a_bad_event_or_a_bad_address(monkeypatch):
    p = rig(monkeypatch, Trig(1, ES.EV_RESTARTED, eventDevice="0"), session=_session())

    class Stop(Exception):
        pass
    p.StopThread = Stop

    def stop(*a, **k):
        raise Stop()
    p._fire_event = stop
    p.record.listener.events.append(_event("switch_restarted"))
    with pytest.raises(Stop):
        p._events_tick_one(CTRL)
    p = rig(monkeypatch, session=_session())
    p.StopThread = Stop
    p._site_of = stop
    with pytest.raises(Stop):
        p._events_tick_one(CTRL)
    assert p.logger.warning.call_count == 0


def test_a_fault_in_the_stream_is_logged_once_and_never_stops_the_checks(monkeypatch):
    p = rig(monkeypatch)

    def boom(controller_id):
        raise KeyError("odd")
    p._events_tick_one = boom
    for _ in range(5):
        p._events_tick()
    assert p.logger.warning.call_count == 1
    assert "normal checks carry on" in p.logger.warning.call_args.args[0]


def test_the_loop_still_checks_the_controller_and_looks_at_the_stream(monkeypatch):
    p = rig(monkeypatch)

    class Stop(Exception):
        pass
    p.StopThread = Stop
    p.update_frequency = 60.0
    p.next_update = 0.0
    polls, looks = [], []
    p._poll_cycle = lambda: polls.append(1)
    p._events_tick = lambda: looks.append(1)

    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        if len(looks) >= 8 or len(sleeps) > 200:     # a broken loop fails, not hangs
            raise Stop()
    p.sleep = sleep
    p.runConcurrentThread()
    assert polls == [1] and len(looks) == 8


def _lines(p):
    return ([("info", c.args[0]) for c in p.logger.info.call_args_list]
            + [("warning", c.args[0]) for c in p.logger.warning.call_args_list])


def test_the_log_gets_one_line_at_first_then_silence_through_reconnects(monkeypatch):
    p = rig(monkeypatch, session=_session(), first_line=True)
    p._events_tick_one(CTRL)
    said = _lines(p)
    assert said[0] == ("info", "UniFi Controller: listening for the controller's live events.")
    assert len(said) == 2 and "not been proven" in said[1][1]
    for _ in range(30):                                  # thirty drops in a quarter of an hour
        p.clock[0] += 15
        p.record.listener.state = "reconnecting"
        p._events_tick_one(CTRL)
        p.clock[0] += 15
        p.record.listener.state = "connected"
        p._events_tick_one(CTRL)
    assert len(_lines(p)) == 2


def test_ten_minutes_down_is_one_warning_and_coming_back_one_line(monkeypatch):
    p = rig(monkeypatch, session=_session(), first_line=True)
    p._events_tick_one(CTRL)
    p.record.listener.state = "reconnecting"
    for _ in range(1300):                                # ten minutes and fifty seconds of looks
        p.clock[0] += 0.5
        p._events_tick_one(CTRL)
    warnings = [text_ for level, text_ in _lines(p) if level == "warning"]
    assert warnings == ["UniFi Controller: the controller's live event stream has been down for "
                        "ten minutes. The plugin's normal checks carry on, and it keeps trying "
                        "to reconnect."]
    p.record.listener.state = "connected"
    p._events_tick_one(CTRL)
    assert p.logger.info.call_args.args[0] == \
        "UniFi Controller: the controller's live event stream is back."
    assert len(_lines(p)) == 4


@pytest.mark.parametrize("reason, words", [
    ("api key", "does not take an API key"), ("missing", "has no live event stream"),
    ("refused", "refused the live event stream three times")])
def test_not_supported_is_said_once_with_its_reason(monkeypatch, reason, words):
    p = rig(monkeypatch)
    p.record.listener = FakeListener("not supported", reason=reason)
    for _ in range(50):
        p.clock[0] += 60
        p._events_tick_one(CTRL)
    said = _lines(p)
    assert len(said) == 1 and said[0][0] == "info" and words in said[0][1]
    assert "normal checks carry on" in said[0][1]


def test_nothing_the_stream_logs_or_writes_holds_the_sign_in(monkeypatch):
    p = rig(monkeypatch, session=_session(), prefs={})
    hear(p, "switch_restarted", "admin_login", "unknown_key", "wireless_connected", "threat")
    p.record.listener.state = "not supported"
    p._events_tick_one(CTRL)
    p.menu_event_stream_status()
    everything = repr([p.logger.mock_calls, p.ctrl.batches, p.ctrl.states])
    for secret in ("FIXTURE-COOKIE-VALUE", "FIXTURE-CSRF", "FIXTURE-KEY-VALUE"):
        assert secret not in everything
    for line in [c.args[0] for c in p.logger.info.call_args_list + p.logger.warning.call_args_list]:
        assert line.isascii()


def test_the_status_menu_item_says_what_arrived(monkeypatch):
    p = rig(monkeypatch)
    hear(p, "switch_restarted", "unknown_key", "wireless_connected")
    p.logger.reset_mock()
    assert p.menu_event_stream_status() is True
    said = " ".join(c.args[0] for c in p.logger.info.call_args_list)
    assert "UniFi Controller: the event stream is connected since" in said
    assert "Events handled today: 3." in said
    assert "device:sync 40, events 3" in said
    assert "EVT_SW_RestartedUnknown 1" in said and "EVT_ZZ_SomethingNew 1" in said
    assert "does not know yet" in said
    p.pluginPrefs["listenForEvents"] = False
    p.logger.reset_mock()
    p.menu_event_stream_status()
    assert "switched off" in p.logger.info.call_args.args[0]


def test_the_three_trigger_filters():
    assert EH.wan_filter_wants({}, "") and EH.wan_filter_wants({"direction": "any"}, "down")
    assert EH.wan_filter_wants({"direction": "down"}, "down")
    assert not EH.wan_filter_wants({"direction": "down"}, "up")
    assert not EH.wan_filter_wants({"direction": "up"}, "")
    assert EH.roam_filter_wants({}, False) and not EH.roam_filter_wants({}, True)
    assert EH.roam_filter_wants({"includeRadio": "true"}, True)
    assert not EH.admin_filter_wants({}, True) and EH.admin_filter_wants({}, False)
    assert EH.admin_filter_wants({"ignoreThisMac": False}, True)


# ===== G: the XML, the names and the documents ==================================

def _xml(name):
    return ET.parse(os.path.join(SERVER, name)).getroot()


def test_every_stream_trigger_is_in_events_xml_with_its_device_menu_and_its_warning():
    events = {e.get("id"): e for e in _xml("Events.xml").iter("Event")}
    for trigger_id in ES.ALL_TRIGGER_EVENTS:
        event = events[trigger_id]
        assert event.findtext("Name").startswith("Live Event: ")
        menu = event.find("ConfigUI/Field[@id='eventDevice']")
        assert menu.find("List").get("method") == "get_event_device_choices"
        note = event.find("ConfigUI/Field[@id='streamNote']/Label").text
        assert "not yet proven" in note
        assert MOD.Plugin.EVENT_DEVICE_TYPES[trigger_id] == EH.STREAM_EVENT_DEVICE_TYPES[trigger_id]
    fields = {f.get("id"): f for f in events[ES.EV_WAN].iter("Field")}
    assert {o.get("value") for o in fields["direction"].iter("Option")} == {"any", "down", "up"}
    assert events[ES.EV_ROAMED].find("ConfigUI/Field[@id='includeRadio']").get("defaultValue") == "false"
    assert events[ES.EV_ADMIN].find("ConfigUI/Field[@id='ignoreThisMac']").get("defaultValue") == "true"


def test_the_device_menu_of_a_stream_trigger_lists_its_kind(monkeypatch):
    p = rig(monkeypatch)
    assert p.get_event_device_choices(typeId=ES.EV_WAN) == \
        [("0", "- any device -"), (str(IDS["gateway"]), "Router")]
    assert [name for _id, name in p.get_event_device_choices(typeId=ES.EV_ROAMED)] == \
        ["- any client -", "Clive's iPhone", "Tablet"]
    assert p.get_event_device_choices(typeId=ES.EV_THREAT)[1] == (str(CTRL), "UniFi Controller")
    assert len(p.get_event_device_choices(typeId=ES.EV_RESTARTED)) == 5


def test_the_states_the_setting_and_the_menu_item_exist():
    devices = {d.get("id"): d for d in _xml("Devices.xml").iter("Device")}
    states = {s.get("id"): s.findtext("ValueType") for s in devices["unifiController"].iter("State")}
    for state in EH.STREAM_STATES:
        assert state in states, state
    assert states["eventsToday"] == "Integer" and states["eventStreamState"] == "String"
    assert set(EH.STREAM_CHURN_STATES) <= set(MOD.SQL_LOGGER_CHURN_STATES)
    assert "eventStreamState" not in MOD.SQL_LOGGER_CHURN_STATES       # its history is wanted
    prefs = {f.get("id"): f for f in _xml("PluginConfig.xml").iter("Field")}
    assert prefs["listenForEvents"].get("defaultValue") == "true"
    assert prefs["listenForEvents"].findtext("Label") == "Listen for controller events:"
    menus = {m.get("id"): m for m in _xml("MenuItems.xml").iter("MenuItem")}
    assert hasattr(MOD.Plugin, menus["eventStreamStatus"].findtext("CallbackMethod"))


def _read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def test_the_new_python_is_ascii_and_credits_what_it_adapts():
    for name in ("event_stream.py", "event_hooks.py"):
        assert _read(SERVER, name).isascii(), name
    head = _read(SERVER, "event_stream.py")[:3000]
    for credit in ("durosity/Indigo-Unifi", "Kane610/aiounifi", "MIT"):
        assert credit in head
    assert "indigo" not in [ln.split()[1] for ln in _read(SERVER, "event_hooks.py").splitlines()
                            if ln.startswith("import ")]


def test_the_guide_covers_the_stream_every_trigger_and_says_none_is_proven():
    page = _read(ROOT, "docs", "event-stream.md")
    names = {e.get("id"): e.findtext("Name") for e in _xml("Events.xml").iter("Event")}
    for trigger_id in ES.ALL_TRIGGER_EVENTS:
        assert names[trigger_id].replace("Live Event: ", "") in page, names[trigger_id]
    assert page.count("Built from the documents, not yet proven") >= len(ES.ALL_TRIGGER_EVENTS)
    for state in ("eventStreamState", "eventStreamSince", "lastEventText", "eventsToday"):
        assert state in page
    for word in ("Listen for controller events", "Show Event Stream Status", "durosity"):
        assert word in page
    assert "Proven here" not in page
    assert "event-stream" in _read(ROOT, "docs", "index.md")
    assert "event-stream" in _read(ROOT, "docs", "actions-and-triggers.md")
    readme = _read(ROOT, "README.md")
    assert "live event stream" in readme
    ack = readme.split("## Acknowledgements")[1].split("## Authors")[0]
    assert "masked" in ack and "ioBroker" in ack


def test_every_fixture_message_says_where_it_came_from():
    for group in ("recorded", "documented"):
        for name, item in FIX[group].items():
            assert len(item["_source"]) > 40, name
    for item in FIX["recorded"].values():
        assert ("aiounifi" in item["_source"] and "204583b" in item["_source"]
                or item["_source"].startswith("Recorded by this project on a UniFi Dream Router 7"))
    for item in FIX["documented"].values():
        assert "Built by hand" in item["_source"] or "alarm record shown in" in item["_source"]
    used = copy.deepcopy(FIX)
    assert "192.168.100." not in json.dumps(used) and "192.168.4." not in json.dumps(used)
