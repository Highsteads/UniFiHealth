#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    event_stream.py
# Description: The UniFi controller's live event stream (UniFi Health 0.15.0).
#              A listener thread holds the controller's event WebSocket open
#              and hands what arrives to the plugin: events (a device
#              restarted, a client roamed, a PoE overload) and hints that a
#              watched client has just joined or left. It only listens: it
#              never signs in and never writes to the controller. Standard
#              library only (ssl, socket), so nothing new is installed. No
#              Indigo call is made here; the plugin's own thread does those.
#
#              Credits (all MIT):
#              - durosity/Indigo-Unifi, Copyright (c) 2025 Mike: the table of
#                event names, the routing of an event by its ap/sw/gw and
#                user/guest fields, and the masked control frame sender are
#                adapted from its plugin.py.
#              - Kane610/aiounifi, Copyright (c) 2018 Robert Svensson: the
#                message and event model (meta.message, the EVT_ keys) and the
#                recorded messages the tests replay.
#              - Scrounger/ioBroker.unifi-network, Copyright (c) 2025-2026
#                Scrounger: the field names of the events that no test
#                recording covers (ap_from, ap_to, iface, state, port) and the
#                address's query words.
#              - jens-maus/node-unifi: the newer client_connected and
#                client_disconnected notices.
# Author:      CliveS & Claude Fable 5.2; Claude Opus 5.6 (1.1)
# Date:        02-01-2027
# Version:     1.1

import base64
import hashlib
import json
import os
import re
import socket
import ssl
import struct
import threading
import time
from collections import OrderedDict, deque
from datetime import datetime, timezone

# -- Timing -------------------------------------------------------------------

TICK_SECONDS       = 1.0     # the longest a read waits before the stop flag is looked at
CONNECT_TIMEOUT    = 5.0
HANDSHAKE_TIMEOUT  = 10.0
PING_EVERY         = 20.0    # a masked ping this often
DEAD_AFTER         = 60.0    # nothing at all from the controller for this long: reconnect
BACKOFF_FIRST      = 5.0
BACKOFF_CAP        = 300.0
STABLE_SECONDS     = 60.0    # a connection that lasted this long resets the wait
UNSUPPORTED_RETRY  = 3600.0  # a controller that refuses the stream is asked again this often
AUTH_REFUSALS_MAX  = 3       # refusals in a row before the stream is called not supported
MAX_MESSAGE_BYTES  = 8 * 1024 * 1024
MAX_HEADER_BYTES   = 16 * 1024
EVENT_QUEUE        = 500
MAX_TYPES_COUNTED  = 80

STATE_OFF          = "off"
STATE_CONNECTING   = "connecting"
STATE_CONNECTED    = "connected"
STATE_RECONNECTING = "reconnecting"
STATE_UNSUPPORTED  = "not supported"

# What the controller is asked for after the path. Two projects that read
# client events from current controllers send these (kw123/unifi and
# ioBroker.unifi-network); aiounifi and durosity send none. A controller that
# refuses the first form is asked again without it.
EVENTS_QUERY = "clients=v2&next_ai_notifications=true"

OP_CONT, OP_TEXT, OP_BINARY, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class ProtocolError(Exception):
    """The other end sent something that is not a WebSocket frame."""


class Refused(Exception):
    """The controller answered the upgrade request with something other than
    101. status is the HTTP status as a number (0 when it could not be read)."""

    def __init__(self, status):
        super().__init__(f"the controller answered {status}")
        self.status = status


# -- Frames (RFC 6455) --------------------------------------------------------

def _xor(payload, key):
    """payload with the 4-byte key applied, as masking and unmasking both do."""
    n = len(payload)
    if not n:
        return b""
    full = (bytes(key) * (n // 4 + 1))[:n]
    return (int.from_bytes(payload, "big") ^ int.from_bytes(full, "big")).to_bytes(n, "big")


def encode_frame(opcode, payload=b"", mask_key=None):
    """One complete frame from a client, which must always be masked (an
    unmasked ping is answered with close 1002: durosity 3.12.28 found that the
    hard way). A control frame carries at most 125 bytes, so a longer one is
    cut. mask_key is for tests; a real frame gets four random bytes."""
    payload = bytes(payload or b"")
    if opcode >= 0x8:
        payload = payload[:125]
    key = bytes(mask_key) if mask_key is not None else os.urandom(4)
    n = len(payload)
    head = bytes([0x80 | (opcode & 0x0F)])
    if n < 126:
        head += bytes([0x80 | n])
    elif n < 65536:
        head += bytes([0x80 | 126]) + struct.pack("!H", n)
    else:
        head += bytes([0x80 | 127]) + struct.pack("!Q", n)
    return head + key + _xor(payload, key)


class FrameParser:
    """Bytes in, whole messages out. feed() may be given any split of the
    stream (half a header, three frames at once) and returns the
    (opcode, payload) pairs that are now complete: a text or binary message
    with its fragments joined, or a control frame, which may arrive between
    the fragments of a message. Masked and unmasked frames are both read. A
    read that times out part-way through a frame loses nothing, because the
    bytes wait here."""

    def __init__(self, max_message=MAX_MESSAGE_BYTES):
        self.max_message = max_message
        self._buf = bytearray()
        self._parts = None       # fragments of the message being joined
        self._first = None       # that message's opcode
        self._size = 0

    def feed(self, data):
        out = []
        if data:
            self._buf += data
        buf = self._buf
        pos = 0
        while True:
            if len(buf) - pos < 2:
                break
            b0, b1 = buf[pos], buf[pos + 1]
            if b0 & 0x70:
                raise ProtocolError("reserved bits are set")
            fin = bool(b0 & 0x80)
            opcode = b0 & 0x0F
            masked = bool(b1 & 0x80)
            length = b1 & 0x7F
            head = 2
            if length == 126:
                if len(buf) - pos < 4:
                    break
                length = struct.unpack_from("!H", buf, pos + 2)[0]
                head = 4
            elif length == 127:
                if len(buf) - pos < 10:
                    break
                length = struct.unpack_from("!Q", buf, pos + 2)[0]
                head = 10
            if length > self.max_message:
                raise ProtocolError("a frame is too large")
            if opcode >= 0x8 and (length > 125 or not fin):
                raise ProtocolError("a control frame is too long or in pieces")
            if masked:
                head += 4
            if len(buf) - pos < head + length:
                break
            start = pos + head
            payload = bytes(buf[start:start + length])
            if masked:
                payload = _xor(payload, buf[start - 4:start])
            pos = start + length
            if opcode >= 0x8:
                if opcode not in (OP_CLOSE, OP_PING, OP_PONG):
                    raise ProtocolError("an unknown control frame")
                out.append((opcode, payload))
            elif opcode == OP_CONT:
                if self._parts is None:
                    raise ProtocolError("a continuation with nothing to continue")
                self._parts.append(payload)
                self._size += len(payload)
                if self._size > self.max_message:
                    raise ProtocolError("a message is too large")
                if fin:
                    out.append((self._first, b"".join(self._parts)))
                    self._parts, self._first, self._size = None, None, 0
            elif opcode in (OP_TEXT, OP_BINARY):
                if self._parts is not None:
                    raise ProtocolError("a new message began inside another")
                if fin:
                    out.append((opcode, payload))
                else:
                    self._parts, self._first, self._size = [payload], opcode, len(payload)
            else:
                raise ProtocolError("an unknown kind of frame")
        if pos:
            del buf[:pos]
        return out


# -- The upgrade request ------------------------------------------------------

def new_key():
    return base64.b64encode(os.urandom(16)).decode("ascii")


def accept_for(key):
    """The Sec-WebSocket-Accept a server must answer this key with."""
    digest = hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


def host_header(host, port, tls=True):
    host = f"[{host}]" if ":" in host and not host.startswith("[") else host
    return host if port == (443 if tls else 80) else f"{host}:{port}"


def handshake_request(params, path, key):
    """The bytes of the upgrade request. No extension is offered, so the
    controller may not compress what it sends."""
    tls = params.get("tls", True)
    name = host_header(params["host"], params["port"], tls)
    lines = [f"GET {path} HTTP/1.1",
             f"Host: {name}",
             "Upgrade: websocket",
             "Connection: Upgrade",
             f"Sec-WebSocket-Key: {key}",
             "Sec-WebSocket-Version: 13",
             f"Origin: {'https' if tls else 'http'}://{name}",
             "User-Agent: UniFiHealth-Indigo"]
    for header, value in (params.get("headers") or {}).items():
        if "\r" in str(value) or "\n" in str(value):
            continue
        lines.append(f"{header}: {value}")
    return ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1", "replace")


def parse_handshake_reply(raw):
    """(status, headers) from the reply's header block. Header names are
    lower-cased. A reply that cannot be read gives status 0."""
    text = raw.decode("latin-1", "replace")
    lines = text.split("\r\n")
    match = re.match(r"HTTP/\d(?:\.\d)?\s+(\d{3})", lines[0] if lines else "")
    status = int(match.group(1)) if match else 0
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            name, value = line.split(":", 1)
            headers[name.strip().lower()] = value.strip()
    return status, headers


def check_handshake_reply(raw, key):
    """Raise Refused or ProtocolError unless this reply accepts the upgrade."""
    status, headers = parse_handshake_reply(raw)
    if status != 101:
        raise Refused(status)
    if headers.get("sec-websocket-accept", "") != accept_for(key):
        raise ProtocolError("the reply does not match the request")


def refusal_kind(status):
    """What a refused upgrade means: 'auth' (the sign-in was not taken),
    'missing' (there is no event stream at this address) or 'later' (the
    controller is busy or starting: try again)."""
    if status in (401, 403):
        return "auth"
    if status in (400, 404, 405, 426):
        return "missing"
    return "later"


# -- Where to connect, from the plugin's signed-in session --------------------

def event_paths(unifi_os, site):
    base = ("/proxy/network" if unifi_os else "") + f"/wss/s/{site}/events"
    return [f"{base}?{EVENTS_QUERY}", base]


def cookie_header(http):
    """'name=value; name=value' from a requests session's cookie jar, or ''."""
    jar = getattr(http, "cookies", None)
    if jar is None:
        return ""
    parts = []
    try:
        for cookie in jar:
            name, value = getattr(cookie, "name", None), getattr(cookie, "value", None)
            if isinstance(name, str) and isinstance(value, str) and name:
                parts.append(f"{name}={value}")
    except Exception:
        return ""
    return "; ".join(parts)


def stream_params(session, site="default"):
    """Everything the listener needs to connect, read from the plugin's own
    signed-in session, or None when there is nothing to connect with yet. The
    listener never signs in: it borrows the session's cookie and CSRF token,
    or its API key when that is what the session signed in with. No project
    read for this sends an API key to this address, so that part is unproven;
    a controller that refuses it leaves the plugin on its normal checks.

    'mark' changes when the sign-in does, without holding any of it."""
    host = getattr(session, "host", None)
    if not isinstance(host, str) or not host:
        return None
    unifi_os = getattr(session, "unifi_os", None)
    if not isinstance(unifi_os, bool):
        return None
    try:
        port = int(getattr(session, "port", 443) or 443)
    except (TypeError, ValueError):
        return None
    if not isinstance(site, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", site):
        return None
    headers = {}
    key = getattr(session, "api_key", "")
    if getattr(session, "auth_used", "") == "API key" and isinstance(key, str) and key:
        headers["X-API-KEY"] = key
        auth = "API key"
    else:
        http = getattr(session, "session", None)
        cookie = cookie_header(http)
        if not cookie:
            return None
        headers["Cookie"] = cookie
        try:
            csrf = http.headers.get("X-CSRF-Token")
        except Exception:
            csrf = None
        if isinstance(csrf, str) and csrf:
            headers["X-CSRF-Token"] = csrf
        auth = "cookie"
    # The mark follows the credential only (the cookie or the API key), not
    # the CSRF token, which the checks renew on their own: otherwise the
    # hourly retry after three refusals would come round at every check.
    who = {k: v for k, v in headers.items() if k in ("Cookie", "X-API-KEY")}
    mark = hashlib.sha256("\n".join(f"{k}={v}" for k, v in sorted(who.items()))
                          .encode("utf-8", "replace")).hexdigest()[:16]
    return {"host": host, "port": port, "tls": True,
            "verify": bool(getattr(session, "verify", False)),
            "paths": event_paths(unifi_os, site), "headers": headers,
            "auth": auth, "mark": mark}


def open_transport(params):
    """A connected socket to the controller, TLS unless params say not, whose
    reads give up after TICK_SECONDS so the stop flag is seen."""
    sock = socket.create_connection((params["host"], params["port"]), timeout=CONNECT_TIMEOUT)
    try:
        if params.get("tls", True):
            context = ssl.create_default_context()
            if not params.get("verify"):
                context.check_hostname = False
                context.verify_mode = ssl.CERT_NONE
            sock = context.wrap_socket(sock, server_hostname=params["host"])
        sock.settimeout(TICK_SECONDS)
    except Exception:
        try:
            sock.close()
        except Exception:
            pass
        raise
    return sock


def _timed_out(err):
    """True when a read only ran out of time, which is how the loop ticks."""
    if isinstance(err, (socket.timeout, TimeoutError, ssl.SSLWantReadError,
                        ssl.SSLWantWriteError)):
        return True
    return isinstance(err, ssl.SSLError) and "timed out" in str(err).lower()


# -- Waits between attempts ---------------------------------------------------

class Backoff:
    """5 seconds, doubling to 5 minutes. A connection that stayed up for a
    minute starts the count again; one that drops at once does not."""

    def __init__(self, first=BACKOFF_FIRST, cap=BACKOFF_CAP, stable=STABLE_SECONDS):
        self.first, self.cap, self.stable = first, cap, stable
        self._delay = first

    def next_delay(self, lasted=0.0):
        if lasted >= self.stable:
            self._delay = self.first
        delay = self._delay
        self._delay = min(self.cap, self._delay * 2)
        return delay


# -- What the plugin may say about the stream ---------------------------------

class QuietLog:
    """Decides the few lines the stream may log, from the state seen at each
    look. One line when it first connects; a warning only once it has been
    down for ten minutes while the controller is otherwise answering; one line
    when it comes back after that warning; one line when the controller turns
    out not to offer it. Nothing per reconnect. step() returns the lines due
    now as words: 'first', 'down', 'back', 'unsupported'."""

    def __init__(self, warn_after=600.0):
        self.warn_after = warn_after
        self.said_first = False
        self.said_unsupported = False
        self.warned = False
        self.down_since = None

    def step(self, state, now, controller_ok=True):
        out = []
        if state == STATE_CONNECTED:
            if not self.said_first or self.said_unsupported:
                out.append("first")
            elif self.warned:
                out.append("back")
            self.said_first, self.said_unsupported = True, False
            self.warned, self.down_since = False, None
        elif state in (STATE_CONNECTING, STATE_RECONNECTING):
            if not controller_ok:
                # The plugin already says the controller is not answering.
                self.down_since = None
            else:
                if self.down_since is None:
                    self.down_since = now
                if not self.warned and now - self.down_since >= self.warn_after:
                    self.warned = True
                    out.append("down")
        elif state == STATE_UNSUPPORTED:
            if not self.said_unsupported:
                self.said_unsupported = True
                out.append("unsupported")
            self.warned, self.down_since = False, None
        else:
            self.warned, self.down_since = False, None
        return out


# -- Events -------------------------------------------------------------------

# The triggers, by the id Events.xml gives each one.
EV_RESTARTED      = "evDeviceRestarted"
EV_DISCONNECTED   = "evDeviceDisconnected"
EV_RECONNECTED    = "evDeviceReconnected"
EV_UPGRADED       = "evDeviceUpgraded"
EV_UPGRADE_FAILED = "evDeviceUpgradeFailed"
EV_ADOPTED        = "evDeviceAdopted"
EV_OVERHEAT       = "evOverheat"
EV_POE            = "evPoeProblem"
EV_ROGUE_AP       = "evRogueAp"
EV_ROGUE_DHCP     = "evRogueDhcp"
EV_RADAR          = "evRadar"
EV_INTERFERENCE   = "evInterference"
EV_STP            = "evStpBlocking"
EV_WAN            = "evWanTransition"
EV_ROAMED         = "evClientRoamed"
EV_THREAT         = "evThreat"
EV_ADMIN          = "evAdminSignedIn"
EV_UPDATE         = "evUpdateAvailable"

# Kinds that are not triggers: evidence for presence, or known and left alone.
K_CLIENT_ON  = "clientConnected"
K_CLIENT_OFF = "clientDisconnected"
K_ROAM_RADIO = "clientRoamedRadio"
K_KNOWN      = "known"

_DEVICE_PREFIXES = ("AP", "SW", "GW", "DM", "XG", "BB", "LTE", "DEV")
_DEVICE_SUFFIXES = {
    "RESTARTED": EV_RESTARTED, "RESTARTEDUNKNOWN": EV_RESTARTED,
    "LOST_CONTACT": EV_DISCONNECTED, "DISCONNECTED": EV_DISCONNECTED,
    "CONNECTED": EV_RECONNECTED,
    "UPGRADED": EV_UPGRADED, "UPGRADEFAILED": EV_UPGRADE_FAILED,
    "ADOPTED": EV_ADOPTED, "AUTOREADOPTED": EV_ADOPTED,
    # Known, and not worth a trigger of their own.
    "UPGRADESCHEDULED": K_KNOWN, "CONFIGURED": K_KNOWN, "DELETED": K_KNOWN,
    "DISCOVEREDPENDING": K_KNOWN, "CHANNELCHANGED": K_KNOWN, "ISOLATED": K_KNOWN,
    "HOSTKEYMISMATCH": K_KNOWN,
}


def _build_event_kinds():
    """Every controller event name this plugin knows, upper-cased, with what
    it means. Adapted from the tables in durosity/Indigo-Unifi (MIT), which
    match aiounifi's EventKey list, with the families ioBroker.unifi-network
    lists (BB, XG, DM, LTE)."""
    kinds = {}
    for prefix in _DEVICE_PREFIXES:
        for suffix, kind in _DEVICE_SUFFIXES.items():
            kinds[f"EVT_{prefix}_{suffix}"] = kind
    kinds.update({
        "EVT_SW_OVERHEAT": EV_OVERHEAT,
        "EVT_SW_POEOVERLOAD": EV_POE, "EVT_SW_POEDISCONNECT": EV_POE,
        "EVT_AP_DETECTROGUEAP": EV_ROGUE_AP,
        "EVT_SW_DETECTROGUEDHCP": EV_ROGUE_DHCP,
        "EVT_AP_RADARDETECTED": EV_RADAR,
        "EVT_AP_POSSIBLEINTERFERENCE": EV_INTERFERENCE,
        "EVT_BB_POSSIBLE_INTERFERENCE": EV_INTERFERENCE,
        "EVT_SW_STPPORTBLOCKING": EV_STP,
        "EVT_GW_WANTRANSITION": EV_WAN, "EVT_DM_WANTRANSITION": EV_WAN,
        "EVT_WU_ROAM": EV_ROAMED, "EVT_WG_ROAM": EV_ROAMED,
        "EVT_WU_ROAMRADIO": K_ROAM_RADIO, "EVT_WG_ROAMRADIO": K_ROAM_RADIO,
        "EVT_IPS_IPSALERT": EV_THREAT,
        "EVT_AD_LOGIN": EV_ADMIN,
        "EVT_AD_UPDATE_AVAILABLE": EV_UPDATE,
        # The newer notices node-unifi documents (alert.client_connected).
        "CLIENT_CONNECTED": K_CLIENT_ON, "CLIENT_DISCONNECTED": K_CLIENT_OFF,
        # Known, with no trigger.
        "EVT_GW_DHCPPOOLEXHAUSTED": K_KNOWN, "EVT_GW_DHCPPOOLNEAREXHAUSTED": K_KNOWN,
        "EVT_AD_GUESTUNAUTHORIZED": K_KNOWN,
        "EVT_AD_SCHEDULEUPGRADEFAILEDNOTFOUND": K_KNOWN,
        "EVT_USP_RPSPOWERDENIEDBYPSUOVERLOAD": K_KNOWN,
        "EVT_HS_AUTHEDBYNOAUTH": K_KNOWN, "EVT_HS_AUTHEDBYPASSWORD": K_KNOWN,
        "EVT_HS_VOUCHERUSED": K_KNOWN,
        "EVT_WG_AUTHORIZATIONENDED": K_KNOWN, "EVT_WG_AUTHORIZATIONENDEDBYQUOTA": K_KNOWN,
    })
    for who in ("WU", "WG", "LU", "LG"):
        kinds[f"EVT_{who}_CONNECTED"] = K_CLIENT_ON
        kinds[f"EVT_{who}_DISCONNECTED"] = K_CLIENT_OFF
    for who in ("WC", "LC"):
        kinds[f"EVT_{who}_BLOCKED"] = K_KNOWN
        kinds[f"EVT_{who}_UNBLOCKED"] = K_KNOWN
    return kinds


EVENT_KINDS = _build_event_kinds()

# Triggers about one UniFi device (an access point, switch or gateway).
DEVICE_EVENTS = (EV_RESTARTED, EV_DISCONNECTED, EV_RECONNECTED, EV_UPGRADED,
                 EV_UPGRADE_FAILED, EV_ADOPTED, EV_OVERHEAT, EV_POE, EV_ROGUE_AP,
                 EV_ROGUE_DHCP, EV_RADAR, EV_INTERFERENCE, EV_STP, EV_WAN)
CLIENT_EVENTS = (EV_ROAMED,)
CONTROLLER_EVENTS = (EV_THREAT, EV_ADMIN, EV_UPDATE)
ALL_TRIGGER_EVENTS = DEVICE_EVENTS + CLIENT_EVENTS + CONTROLLER_EVENTS

_MAC = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")

# The only fields of an event that leave the listener. A message can carry a
# password (a settings sync does), so nothing is passed on by default.
_KEEP_FIELDS = ("key", "_id", "id", "time", "timestamp", "datetime", "msg", "subsystem",
                "ap", "sw", "gw", "dm", "xg", "bb", "user", "client", "guest",
                "hostname", "name", "ssid", "essid", "network", "channel", "channel_from",
                "channel_to", "radio", "radio_from", "radio_to", "ap_from", "ap_to",
                "ap_name", "sw_name", "gw_name", "ap_displayName", "sw_displayName",
                "gw_displayName", "version_from", "version_to", "version", "port",
                "iface", "state", "admin", "ip", "src_ip", "dest_ip", "proto",
                "inner_alert_signature", "inner_alert_category", "inner_alert_severity",
                "catname", "category", "severity")


def _plain(value):
    return value if isinstance(value, (str, int, float, bool)) else None


_NOT_NAME = re.compile(r"[^A-Za-z0-9_.:-]")


def safe_name(value, limit=60):
    """An event name or a message type as it may be counted and shown: the
    characters such names are made of and no others, and not long. The Event
    Log and the status menu item print these, so nothing else a controller
    might put there can reach them."""
    return _NOT_NAME.sub("", value if isinstance(value, str) else "")[:limit]


def network_name(value, limit=32):
    """A Wi-Fi network's name as it may be printed. Anybody near the house can
    choose one, so line breaks and other characters that do not print become
    spaces, and it is cut to the 32 characters a real one can have."""
    text = "".join(c if c.isprintable() else " " for c in value) if isinstance(value, str) else ""
    return " ".join(text.split())[:limit].strip().replace('"', "'")


def slim_event(row, message_type=""):
    """A copy of one event holding only the fields above, each a plain value
    of a sensible length. The newer notices keep the id and name of their
    CLIENT and DEVICE, as client_id, client_name, device_id, device_name."""
    out = {}
    for field in _KEEP_FIELDS:
        value = _plain(row.get(field))
        if value is None:
            continue
        out[field] = value[:300] if isinstance(value, str) else value
    parameters = row.get("parameters")
    if isinstance(parameters, dict):
        for name in ("CLIENT", "DEVICE"):
            part = parameters.get(name)
            if isinstance(part, dict):
                for inner in ("id", "name"):
                    value = part.get(inner)
                    if isinstance(value, str) and value:
                        out[f"{name.lower()}_{inner}"] = value[:120]
    if "key" in out:
        out["key"] = safe_name(out["key"])
    out["_type"] = safe_name(message_type)
    return out


def event_key(event):
    return str(event.get("key") or "")


def event_kind(event):
    """The trigger id or kind for this event, or None for a name not known."""
    return EVENT_KINDS.get(event_key(event).upper())


def _mac(value):
    text = str(value or "").strip().lower()
    return text if _MAC.match(text) else ""


def event_device_mac(event):
    """The UniFi device an event is about (adapted from durosity's routing)."""
    for field in ("ap", "sw", "gw", "dm", "xg", "bb"):
        mac = _mac(event.get(field))
        if mac:
            return mac
    if event_kind(event) not in (K_CLIENT_ON, K_CLIENT_OFF):
        return _mac(event.get("device_id"))
    return ""


def event_client_mac(event):
    for field in ("user", "guest", "client", "client_id"):
        mac = _mac(event.get(field))
        if mac:
            return mac
    return ""


def _number_ms(value):
    """A time given as a number, in milliseconds: seconds, milliseconds,
    microseconds and nanoseconds are told apart by size. 0 for anything that
    is not a usable number (true, infinity, not-a-number, nothing)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    try:
        if not 0 < value < 1e20:
            return 0
        while value >= 1e14:
            value = value / 1000
        return int(value if value > 1e11 else value * 1000)
    except (OverflowError, ValueError):
        return 0


def event_time_ms(event):
    """The controller's own time for the event, in milliseconds, or 0."""
    for field in ("time", "timestamp"):
        when = _number_ms(event.get(field))
        if when:
            return when
    text = event.get("datetime")
    if isinstance(text, str) and text:
        try:
            when = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return int(when.timestamp() * 1000)
        except (ValueError, OverflowError):
            return 0
    return 0


def event_identity(event):
    """What makes this event itself: the controller's id for it, else its
    name, time and subject."""
    for field in ("_id", "id"):
        value = event.get(field)
        if isinstance(value, str) and value:
            return value
    return "|".join((event_key(event), str(event_time_ms(event)),
                     event_device_mac(event), event_client_mac(event),
                     str(event.get("msg") or "")[:80]))


class SeenEvents:
    """Remembers the events already handled, so one the controller sends
    again (after a reconnect, or after the plugin restarts) does nothing.

    Two rules. An event whose id is remembered is a repeat. And an event no
    newer than the floor is old: the floor starts at the time of the last
    event handled before this run began (kept in a device state), and rises
    only when the memory is full and forgets its oldest entry. Every time
    compared is the controller's own, so a wrong clock on this Mac or on the
    controller cannot silence anything. One event stamped more than a day
    ahead of now_ms (this Mac's clock, when given) is handled but never
    moves the floor, so a single wild time cannot silence what follows."""

    AHEAD_MS = 86400 * 1000

    def __init__(self, floor_ms=0, keep=2000):
        self.floor_ms = int(floor_ms or 0)
        self.keep = keep
        self._seen = OrderedDict()
        self.newest_ms = self.floor_ms

    def is_new(self, event, now_ms=0):
        ident = event_identity(event)
        if ident in self._seen:
            return False
        when = event_time_ms(event)
        if now_ms and when > now_ms + self.AHEAD_MS:
            when = 0
        if when and when <= self.floor_ms:
            return False
        self._seen[ident] = when
        if when > self.newest_ms:
            self.newest_ms = when
        while len(self._seen) > self.keep:
            _old, old_when = self._seen.popitem(last=False)
            if old_when > self.floor_ms:
                self.floor_ms = old_when
        return True


def wan_direction(event):
    """'down' when a WAN port stopped working, 'up' when one came back, ''
    when the event does not say. ioBroker.unifi-network reads state
    'inactive' as down; the controller's own sentence is the fallback."""
    state = str(event.get("state") or "").strip().lower()
    if state:
        if state in ("inactive", "down", "disconnected", "offline", "failed"):
            return "down"
        if state in ("active", "up", "connected", "online"):
            return "up"
    text = str(event.get("msg") or "").lower()
    tail = text.rsplit(" to ", 1)[-1] if " to " in text else text
    if re.search(r"disconnect|inactive|down|fail|offline", tail):
        return "down"
    if re.search(r"connect|active|\bup\b|online", tail):
        return "up"
    return ""


_RADIO_WORDS = {"ng": "2.4 GHz", "na": "5 GHz", "6e": "6 GHz"}


def _radio(word):
    return _RADIO_WORDS.get(str(word or "").lower(), str(word or ""))


def event_text(event, names=None):
    """The event in plain words, for the lastEventText state and the log.
    names maps a MAC to what the reader calls that device or client."""
    names = names or {}
    kind = event_kind(event)
    dev_mac = event_device_mac(event)
    cli_mac = event_client_mac(event)

    def called(mac, *fallbacks):
        if mac and names.get(mac):
            return str(names[mac])
        for field in fallbacks:
            value = event.get(field)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return mac or "a device"

    device = called(dev_mac, "ap_displayName", "sw_displayName", "gw_displayName",
                    "ap_name", "sw_name", "gw_name", "device_name")
    client = called(cli_mac, "hostname", "name", "client_name")
    port = event.get("port")
    on_port = f" on port {port}" if isinstance(port, int) and not isinstance(port, bool) else ""
    key = event_key(event).upper()
    if kind == EV_RESTARTED:
        return f"{device} restarted."
    if kind == EV_DISCONNECTED:
        return f"{device} lost contact with the controller."
    if kind == EV_RECONNECTED:
        return f"{device} is connected to the controller again."
    if kind == EV_UPGRADED:
        old, new = event.get("version_from"), event.get("version_to")
        if old and new:
            return f"{device} was updated from firmware {old} to {new}."
        return f"{device} was updated to new firmware."
    if kind == EV_UPGRADE_FAILED:
        return f"A firmware update of {device} failed."
    if kind == EV_ADOPTED:
        return f"{device} was adopted by the controller."
    if kind == EV_OVERHEAT:
        return f"{device} reports that it is overheating."
    if kind == EV_POE:
        if key.endswith("POEOVERLOAD"):
            return f"{device} reports a PoE overload{on_port}."
        return f"{device} cut PoE power{on_port}."
    if kind == EV_ROGUE_AP:
        name = network_name(event.get("essid"))
        named = f' named "{name}"' if name else ""
        return f"{device} detected a rogue access point{named}."
    if kind == EV_ROGUE_DHCP:
        return f"{device} detected a rogue DHCP server{on_port}."
    if kind == EV_RADAR:
        channel = event.get("channel")
        return (f"{device} detected radar on channel {channel} and will change channel."
                if channel else f"{device} detected radar and will change channel.")
    if kind == EV_INTERFERENCE:
        return f"{device} reports possible interference."
    if kind == EV_STP:
        return f"{device} blocked a port to stop a network loop{on_port}."
    if kind == EV_WAN:
        way = wan_direction(event)
        iface = event.get("iface")
        named = f" ({iface})" if isinstance(iface, str) and iface else ""
        if way == "down":
            return f"An internet port{named} on {device} stopped working."
        if way == "up":
            return f"An internet port{named} on {device} is working again."
        return f"An internet port{named} on {device} changed state."
    if kind == EV_ROAMED:
        src = called(_mac(event.get("ap_from")), "")
        dst = called(_mac(event.get("ap_to")), "")
        if _mac(event.get("ap_from")) and _mac(event.get("ap_to")):
            return f"{client} roamed from {src} to {dst}."
        return f"{client} roamed to another access point."
    if kind == K_ROAM_RADIO:
        old, new = _radio(event.get("radio_from")), _radio(event.get("radio_to"))
        if old and new:
            return f"{client} moved from {old} to {new} on {device}."
        return f"{client} changed band on {device}."
    if kind == K_CLIENT_ON:
        ssid = event.get("ssid")
        if isinstance(ssid, str) and ssid:
            return f"{client} joined the Wi-Fi network {ssid}."
        return f"{client} joined the network."
    if kind == K_CLIENT_OFF:
        return f"{client} left the network."
    if kind == EV_THREAT:
        what = event.get("inner_alert_signature") or event.get("catname") or ""
        src = event.get("src_ip")
        text = "The gateway raised a threat alert"
        if isinstance(what, str) and what:
            text += f": {what}"
        if isinstance(src, str) and src:
            text += f" (from {src})"
        return text + "."
    if kind == EV_ADMIN:
        # The admin's user name is left out: it is half of what a sign-in needs.
        ip = event.get("ip")
        text = "An administrator signed in to the controller"
        if isinstance(ip, str) and ip:
            text += f" from {ip}"
        return text + "."
    if kind == EV_UPDATE:
        version = event.get("version")
        if isinstance(version, str) and version:
            return f"A controller update is available: version {version}."
        return "A controller update is available."
    return f"The controller reported {event_key(event) or 'an event'}."


# -- Reading a message --------------------------------------------------------

_TYPE_SNIFF = re.compile(r'"message"\s*:\s*"([^"\\]{1,60})"')

# Large and frequent, and nothing here is read from them: counted, not parsed.
SKIP_TYPES = frozenset({"device:sync", "device:update", "unifi-device:sync",
                        "unifi-device:sync:parent", "session-metadata:sync"})
CLIENT_ROW_TYPES = frozenset({"sta:sync", "client:sync"})


def sniff_type(text):
    """The message's type, read from the start of the text without parsing
    it all, or None when it is not near the start."""
    match = _TYPE_SNIFF.search(text, 0, 300)
    return match.group(1) if match else None


def carries_events(message_type):
    """True for the message types whose rows are events. A settings sync also
    has rows with a 'key', and must never be read as one."""
    kind = str(message_type or "")
    return kind in ("events", "alert", "admin-activity") or kind.endswith("-alert")


def split_message(message):
    """(type, rows) of one parsed message; ('', []) when it is not one."""
    if not isinstance(message, dict):
        return "", []
    meta = message.get("meta")
    kind = meta.get("message") if isinstance(meta, dict) else ""
    rows = message.get("data")
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list):
        rows = []
    return (kind if isinstance(kind, str) else ""), rows


# -- The listener -------------------------------------------------------------

class EventStream:
    """One controller's event stream, on a thread of its own.

    The plugin gives it somewhere to connect (set_params) and the client MACs
    it cares about (set_watch), and takes what arrived with drain(). The
    thread touches nothing but its socket and the few fields below, under a
    lock. It starts the first time there is something to connect to, and
    stop() ends it within a tick or two: every read gives up after
    TICK_SECONDS and looks at the stop flag, and nothing closes the socket
    from another thread (closing a socket another thread is reading waits for
    that read; it does not end it)."""

    def __init__(self, name="", opener=open_transport, clock=time.monotonic,
                 wall=time.time, key_maker=new_key, tick=TICK_SECONDS):
        self.name = name
        self._opener = opener
        self._clock = clock
        self._wall = wall
        self._key_maker = key_maker
        self._tick = tick
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._params = None
        self._watch = frozenset()
        self._events = deque(maxlen=EVENT_QUEUE)
        self._hints = {}
        self._state = STATE_CONNECTING
        self._state_since = wall()
        self._reason = ""
        self._ever = False
        self._connects = 0
        self._failures = 0
        self._last_failure = ""
        self._types = {}
        self._dropped = 0
        self._path_index = 0
        self._auth_refusals = 0
        self.backoff = Backoff()

    # .. the plugin's side ..................................................

    def set_params(self, params):
        """Where and how to connect now, or None for nothing. The thread is
        started the first time this is not None."""
        self._params = params
        if params is not None and self._thread is None and not self._stop.is_set():
            self.start()

    def set_watch(self, macs):
        self._watch = frozenset(str(m).lower() for m in (macs or ()))

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True,
                                            name=f"unifi-events-{self.name}")
            self._thread.start()

    def stop(self, timeout=3 * TICK_SECONDS + 2.0):
        """Ask the thread to end and wait for it. True when it has ended (or
        never ran)."""
        self._stop.set()
        thread = self._thread
        if thread is None or thread is threading.current_thread():
            return True
        thread.join(timeout)
        return not thread.is_alive()

    def running(self):
        thread = self._thread
        return bool(thread and thread.is_alive())

    def drain(self):
        """(events, hints) that arrived since the last call. hints maps a
        watched client's MAC to ('seen' or 'gone', access point MAC)."""
        with self._lock:
            events = list(self._events)
            self._events.clear()
            hints, self._hints = self._hints, {}
        return events, hints

    def status(self):
        with self._lock:
            return {"state": self._state, "since": self._state_since,
                    "reason": self._reason, "ever_connected": self._ever,
                    "connects": self._connects, "failures": self._failures,
                    "last_failure": self._last_failure, "types": dict(self._types),
                    "dropped": self._dropped}

    # .. the thread ..........................................................

    def _set_state(self, state, reason=""):
        with self._lock:
            if state != self._state or reason != self._reason:
                self._state, self._reason = state, reason
                self._state_since = self._wall()

    def _waiting_state(self):
        return STATE_RECONNECTING if self._ever else STATE_CONNECTING

    def _wait(self, seconds, until_mark_changes=None):
        """Wait, looking at the stop flag at least every tick. Ends early
        (after 5 seconds) when the sign-in changes, if asked to watch it."""
        started = self._clock()
        while not self._stop.is_set():
            waited = self._clock() - started
            if waited >= seconds:
                return
            if until_mark_changes is not None and waited >= BACKOFF_FIRST:
                params = self._params
                if params is not None and params.get("mark") != until_mark_changes:
                    return
            self._stop.wait(min(self._tick, max(0.01, seconds - waited)))

    def _run(self):
        while not self._stop.is_set():
            params = self._params
            if params is None:
                self._set_state(self._waiting_state())
                self._stop.wait(self._tick)
                continue
            try:
                outcome, lasted = self._connect_once(params)
            except Exception:
                # Nothing here may end the thread; the text is not kept, as it
                # could name what was sent.
                outcome, lasted = "failed", 0.0
            if outcome == "stopped" or self._stop.is_set():
                break
            self._after(outcome, lasted, params)
        self._set_state(STATE_OFF)

    def _after(self, outcome, lasted, params):
        """Decide the state and the wait after one attempt has ended."""
        with self._lock:
            self._failures += 1
            self._last_failure = outcome
        mark = None
        if outcome == "missing":
            paths = params.get("paths") or []
            if self._path_index + 1 < len(paths):
                self._path_index += 1          # ask again without the query words
                self._set_state(self._waiting_state())
                return
            self._path_index = 0
            self._set_state(STATE_UNSUPPORTED, "missing")
            self._wait(UNSUPPORTED_RETRY)
            return
        if outcome == "auth":
            self._auth_refusals += 1
            mark = params.get("mark")
            if params.get("auth") == "API key" or self._auth_refusals >= AUTH_REFUSALS_MAX:
                self._set_state(STATE_UNSUPPORTED,
                                "api key" if params.get("auth") == "API key" else "refused")
                self._wait(UNSUPPORTED_RETRY, until_mark_changes=mark)
                return
        self._set_state(self._waiting_state())
        self._wait(self.backoff.next_delay(lasted), until_mark_changes=mark)

    def _connect_once(self, params):
        """One connection from start to finish. Returns (outcome, seconds it
        stayed connected). outcome is 'stopped', 'auth', 'missing', 'later',
        'unreachable', 'protocol' or 'dropped'."""
        paths = params.get("paths") or []
        if not paths:
            return "missing", 0.0
        path = paths[min(self._path_index, len(paths) - 1)]
        transport = None
        connected_at = None
        try:
            try:
                transport = self._opener(params)
            except Exception:
                return "unreachable", 0.0
            try:
                leftover = self._handshake(transport, params, path)
            except Refused as err:
                return refusal_kind(err.status), 0.0
            except ProtocolError:
                return "protocol", 0.0
            except OSError:
                return "unreachable", 0.0
            if leftover is None:
                return "stopped", 0.0
            connected_at = self._clock()
            self._auth_refusals = 0
            with self._lock:
                self._ever = True
                self._connects += 1
            self._set_state(STATE_CONNECTED)
            outcome = self._read_loop(transport, leftover)
            return outcome, self._clock() - connected_at
        finally:
            if transport is not None:
                try:
                    transport.close()
                except Exception:
                    pass

    def _recv(self, transport):
        """Bytes, b'' when the other end closed, or None when the read only
        ran out of time."""
        try:
            return transport.recv(65536)
        except Exception as err:
            if _timed_out(err):
                return None
            raise

    def _handshake(self, transport, params, path):
        """Send the upgrade request and read the reply. Returns the bytes that
        came after the reply's headers, or None when told to stop."""
        key = self._key_maker()
        transport.sendall(handshake_request(params, path, key))
        raw = b""
        started = self._clock()
        while b"\r\n\r\n" not in raw:
            if self._stop.is_set():
                return None
            if self._clock() - started > HANDSHAKE_TIMEOUT or len(raw) > MAX_HEADER_BYTES:
                raise ProtocolError("no usable reply to the upgrade request")
            data = self._recv(transport)
            if data == b"":
                raise OSError("closed during the upgrade")
            if data:
                raw += data
        head, _sep, rest = raw.partition(b"\r\n\r\n")
        check_handshake_reply(head, key)
        return rest

    def _read_loop(self, transport, leftover):
        parser = FrameParser()
        now = self._clock()
        last_heard = now
        last_ping = now
        pending = leftover
        while True:
            if self._stop.is_set():
                try:
                    transport.sendall(encode_frame(OP_CLOSE, struct.pack("!H", 1000)))
                except Exception:
                    pass
                return "stopped"
            try:
                if pending:
                    data, pending = pending, b""
                else:
                    data = self._recv(transport)
                now = self._clock()
                if data == b"":
                    return "dropped"
                if data:
                    last_heard = now
                    for opcode, payload in parser.feed(data):
                        if opcode == OP_TEXT:
                            self._on_text(transport, payload)
                        elif opcode == OP_PING:
                            transport.sendall(encode_frame(OP_PONG, payload))
                        elif opcode == OP_CLOSE:
                            try:
                                transport.sendall(encode_frame(OP_CLOSE, payload[:2]))
                            except Exception:
                                pass
                            return "dropped"
                        else:
                            self._count("binary" if opcode == OP_BINARY else "pong")
                if now - last_heard >= DEAD_AFTER:
                    return "dropped"
                if now - last_ping >= PING_EVERY:
                    last_ping = now
                    transport.sendall(encode_frame(OP_PING, b"uh"))
            except ProtocolError:
                return "protocol"
            except OSError:
                return "dropped"

    def _count(self, kind):
        kind = safe_name(kind) or "untyped"
        with self._lock:
            if kind in self._types or len(self._types) < MAX_TYPES_COUNTED:
                self._types[kind] = self._types.get(kind, 0) + 1

    def _on_text(self, transport, payload):
        """One text message. Nothing of it is logged or kept beyond the
        trimmed events and the hints."""
        if len(payload) <= 4:
            word = payload.strip().lower()
            if word == b"ping":
                transport.sendall(encode_frame(OP_TEXT, b"pong"))
                return
            if word == b"pong":
                return
        text = payload.decode("utf-8", "replace")
        sniffed = sniff_type(text)
        if sniffed in SKIP_TYPES:
            self._count(sniffed)
            return
        try:
            message = json.loads(text)
        except ValueError:
            self._count("unreadable")
            return
        kind, rows = split_message(message)
        self._count(kind or "untyped")
        if kind in CLIENT_ROW_TYPES:
            watch = self._watch
            for row in rows:
                if not isinstance(row, dict):
                    continue
                mac = _mac(row.get("mac"))
                if mac and mac in watch:
                    with self._lock:
                        self._hints[mac] = ("seen", _mac(row.get("ap_mac")))
            return
        if not carries_events(kind):
            return
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("key"), str):
                continue
            event = slim_event(row, kind)
            with self._lock:
                if len(self._events) == self._events.maxlen:
                    self._dropped += 1
                self._events.append(event)
