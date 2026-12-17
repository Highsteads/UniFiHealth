#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    unifi_api.py
# Description: Minimal read-mostly UniFi controller API client for the
#              UniFiHealth plugin. Handles UniFi OS (UDM/UDR) and legacy
#              controllers. Read endpoints for health/diagnostics; cmd/devmgr
#              for AP restart / PoE power-cycle / locate.
# Author:      CliveS & Claude Opus 4.8; Claude Opus 5.5 (1.2-1.4, 1.6, 1.8, 1.10, 1.11); Claude Fable 5.2 (1.5); Claude Sonnet 5.5 (1.7)
# Date:        17-12-2026
# Version:     1.11
#
# v1.11 (17-12-2026, UniFi Health 0.15.0): set_port_override -- turn one
#   switch port off or on, or set its PoE mode, by sending the switch's whole
#   port_overrides list back with only that port's entry changed
#   (port_control.build_overrides, after aiounifi, MIT). The list is read fresh
#   from the switch's own row just before, the caller's check runs on that
#   fresh row, and the change is read back. Sent through upd/device/<_id>, then
#   rest/device/<_id> when the controller has no upd route, as the light is.
#   Built from the documents, not yet proven on a real switch.
#
# v1.10 (16-12-2026, UniFi Health 0.14.0): site -- the session's UniFi site
#   (the short name in the controller's own paths, "default" unless set), used
#   by every site-scoped read and write; clean_site checks it. writes_allowed
#   -- a callable the caller sets; while it answers False every write is
#   refused in _write, the one place a write is sent, before any sign-in, with
#   UniFiReadOnly (the plugin's "Never change the network" setting).
#   set_device_led and set_device_disabled -- led_override and disabled on one
#   device through upd/device/<_id> (rest/device when the controller has no
#   upd route), read back from the device's own row. Built from the documents
#   and the rivals' code, not yet proven on a controller.
# v1.9 (16-12-2026, audit of 0.13.0): a 403 on a write signs in again at most
#   once in five minutes (WRITE_403_SIGN_IN_SECONDS); a later 403 inside that
#   time is the controller's answer, so a trigger that loops Locate against a
#   controller refusing writes cannot sign in on every run and reach the
#   UDR7's 429 lockout. No answer to the API key check (a timeout) falls back
#   to the username and password when they are set, as a refusal does, said
#   once a session; the key is asked again at the next sign-in.
# v1.8 (16-12-2026, deep review): every write (command, station_command, the
#   two radio settings) returns a WriteResult: done, refused, unknown (sent,
#   answer lost: it may have acted, never resend), not sent, and for settings
#   unconfirmed (taken, read-back failed) or not stored. A lost PUT is read
#   back. A 403 on a write signs in again once (fresh CSRF token); the newest
#   CSRF token is kept from every reply. A read must be a 200 object with rc
#   ok and a data list (UniFiHTTPError otherwise). The port is kept for UniFi
#   OS (UniFi OS Server, forwarded ports); host, port and Verify SSL are
#   cleaned and checked once. detect() reads a redirect as legacy, 429 as a
#   refusal and anything else as "ask again". A legacy 400 (api.err.Invalid)
#   and UniFi OS 499 (two-step) are refused sign-ins. With the API key alone,
#   a 403 on one read fails that read and keeps the key. Action reads wait
#   ACTION_READ_SECONDS. get_sites, get_wlans and set_wlan_fields removed (no
#   caller). Plain-word errors; ASCII only.
# v1.7 (10-12-2026): api_key -- an optional UniFi OS API key (the X-API-KEY
#   header). A session with a key first asks the controller's own site list with
#   it; if that answers 200 the key is the sign-in and no password is sent. A
#   401 or 403 there means the controller does not take the key for these paths
#   (the key is wrong, or UniFi keeps API keys to its documented Integration API,
#   which has no channel busyness, client block or speed test): with a username
#   and password the session signs in with those instead, and without them it
#   raises UniFiLoginRefused(api_key=True). A 429 is always a refusal. Not yet
#   seen on a controller: no key has been made on the house's. station_command
#   (cmd/stamgr: block-sta, unblock-sta, kick-sta) and get_known_clients
#   (rest/user: every client the controller has seen, with its blocked flag).
#   _post_command takes the command endpoint.
# v1.6 (08-12-2026, re-review): a sign-in that fails without a refusal is
#   noted, and a thread that was waiting for it gets the same failure instead
#   of trying again at once; close() marks the session closed, so a sign-in
#   under way when it is closed cannot bring it back.
# v1.6 (07-12-2026, third review): one sign-in at a time (a lock in login());
#   a thread that waited uses the session the first one got; a refusal arms
#   the caller's wait (on_refused) before the lock is let go; a new session is
#   put in place only once signed in; a command whose sign-in fails without a
#   refusal (502, timeout) is "not sent".
# v1.6 (07-12-2026, before the third review): get_device_now -- one device's
#   row on the open session, never a sign-in, short timeout; the PoE action
#   reads it just before sending, so its "before" is seconds old.
# v1.6 (07-12-2026, after the second review): power_cycle_port never signs in
#   on a closed session and answers "not sent" when nothing reached the
#   controller; the two device PUTs pass a refused or held sign-in up.
# v1.6 (07-12-2026): sign_in_allowed -- a callable the caller sets; while it
#   answers False, login() raises UniFiSignInHeld instead of signing in, so no
#   read, command or write anywhere in this module can sign in during the
#   plugin's wait after a refused sign-in (each try keeps a 429 lockout going).
# v1.6 (07-12-2026): power_cycle_port -- POST cmd/devmgr {"cmd": "power-cycle",
#   "mac", "port_idx"} (the body aiounifi and Durosity's plugin send, and the
#   house's own script since 27-08-2026), answered as accepted, refused (with
#   the controller's own code, e.g. api.err.InvalidTargetPort) or unknown (no
#   answer, or a 5xx, when the switch may have acted). command() now keeps the
#   controller's refusal code instead of only "HTTP 400", reads rc on a 200,
#   and signs in again once on a 401 like every read does.
# v1.5 (26-11-2026): get_speedtests -- the gateway's stored speed tests, one
#   row for each test on each internet port (v2 API, UniFi OS only).
# v1.4 (19-11-2026): read_timeout -- a GET waits that long for its answer once
#       connected (the UDR7 took 26 s over stat/device); connecting, signing in
#       and writes keep timeout.
# v1.3 (05-10-2026): set_radio_tx_power -- one radio's transmit power, through
#       upd/device with the whole radio_table, read back after the write.
# v1.2 (27-09-2026): set_radio_min_rssi no longer refuses 2.4GHz outright --
#       the plugin decides by Network version before calling it.
# v1.1: added get_rogue_aps (stat/rogueap, RF-neighbour analysis) and
#       get_sysinfo (stat/sysinfo, controller version).
#

import threading
import time

import requests
import urllib3

import port_control

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

TX_POWER_MODES   = ("auto", "low", "medium", "high", "custom")
TX_POWER_MIN_DBM = 1
TX_POWER_MAX_DBM = 30
RADIO_NAMES      = {"ng": "2.4 GHz", "na": "5 GHz", "6e": "6 GHz"}

# v1.8: the range a minimum RSSI may take, checked by the preview, the apply
# menu item and this module alike.
MIN_RSSI_LOWEST  = -94
MIN_RSSI_HIGHEST = -60

# v1.8: how long a read made for an action (not the poll) may wait for its
# answer. The poll waits up to its read_timeout (45 s on the house's UDR7), but
# an action runs on the plugin's one callback thread, where every other action
# and dialog waits behind it.
ACTION_READ_SECONDS = 10.0

# v1.9: a 403 on a write signs in again at most once in this many seconds on
# one session. Inside that time a 403 is the controller's answer and is not
# followed by a sign-in, so nothing can loop sign-ins into a 429 lockout.
WRITE_403_SIGN_IN_SECONDS = 300.0


def describe_tx_power(mode, power=None):
    """'High', 'Auto', 'custom 12 dBm' -- for log lines, never a raw token."""
    if mode == "custom":
        return f"custom {power} dBm"
    return str(mode or "unknown").capitalize()


class UniFiError(Exception):
    """Any controller connection / auth / request failure."""
    pass


class UniFiHTTPError(UniFiError):
    """The controller answered, and the answer was not a usable one (v1.8):
    an error status, a body that says rc "error", or one with no data list.
    status is the HTTP status and code the controller's own refusal code
    (meta.msg), '' when it gave none."""

    def __init__(self, message, status=0, code=""):
        self.status = int(status or 0)
        self.code = str(code or "")
        super().__init__(message)


LOGIN_REFUSED_CODES = (401, 403, 429)

# v1.8: UniFi OS answers 499 to the sign-in of an account that needs a second
# step (a code sent to the owner's phone or email), which a plugin cannot give.
LOGIN_TWO_STEP_CODE = 499


class UniFiLoginRefused(UniFiError):
    """The controller answered the sign-in and said no (v0.9.2).

    401 / 403 mean the username or password is wrong (and so does a legacy
    controller's 400, api.err.Invalid); 429 means the controller is refusing
    every sign-in for this account after too many wrong ones; 499 means the
    account needs two-step verification. Asking again a minute later cannot
    help, and a wrong password keeps a lockout alive.
    """

    def __init__(self, status, api_key=False):
        self.status = int(status)
        self.api_key = bool(api_key)
        super().__init__(describe_login_refusal(self.status, self.api_key))


def describe_login_refusal(status, api_key=False):
    """Plain words for a refused sign-in, without a full stop."""
    status = int(status)
    if api_key and status == 429:
        return ("the controller is limiting requests made with the API key for now "
                "(it answered 429), so the plugin waits before asking again")
    if api_key and status in (401, 403):
        return (f"the controller did not accept the API key (it answered {status}), "
                f"so the key is wrong or has been deleted, or the controller does not "
                f"take API keys for these requests")
    if api_key:
        return (f"the controller did not accept the API key (it answered {status}), "
                f"and there is no username and password to sign in with instead")
    if status == 429:
        return ("the controller is refusing sign-ins for now, because of too many "
                "wrong ones (it answered 429)")
    if status == LOGIN_TWO_STEP_CODE:
        return ("the controller wants a second sign-in step (two-step verification) for "
                "this account, which the plugin cannot give, so use a local account "
                "without it, or an API key (it answered 499)")
    return (f"the controller refused the sign-in, so the username or password is "
            f"wrong (it answered {status})")


class UniFiSignInHeld(UniFiError):
    """A sign-in was not tried, because the caller is waiting out a refused one
    (v1.6). Nothing was sent to the controller."""

    def __init__(self):
        super().__init__("sign-ins are on hold after the controller refused one")


class UniFiNotSent(UniFiError):
    """A command was not sent at all, so it cannot have acted (v1.6)."""
    code = ""


READ_ONLY_WORDS = ("the plugin's Never change the network setting is on, so it sends "
                   "nothing that would change the network")


class UniFiReadOnly(UniFiNotSent):
    """A write refused before it was sent, because the caller's writes_allowed
    answered False (v1.10). Nothing reached the controller."""
    code = "read-only"

    def __init__(self):
        super().__init__(READ_ONLY_WORDS)


# v1.8: what a write came to. Each write returns a WriteResult, which still
# unpacks as (ok, message) for older callers, and carries .outcome:
#   "done"         -- the controller took it (for a setting, and it reads back)
#   "unchanged"    -- it was already so; nothing was sent
#   "would change" -- a dry run; nothing was sent
#   "not sent"     -- nothing reached the controller, so it cannot have acted
#   "refused"      -- the controller answered no; .code is its own code
#   "unknown"      -- sent, but the answer was lost or was a 5xx: it may have
#                     acted, so it must never be sent again blind
#   "unconfirmed"  -- the controller took a setting, and reading it back failed
#   "not stored"   -- the controller took a setting and holds something else
WRITE_OK_OUTCOMES = ("done", "unchanged", "would change")


class WriteResult(tuple):
    """(ok, message) with the outcome, the controller's code and, when a
    sign-in was refused after the write was taken, that refusal."""

    def __new__(cls, outcome, message="", code="", refusal=None):
        self = super().__new__(cls, (outcome in WRITE_OK_OUTCOMES, str(message)))
        self.outcome = outcome
        self.message = str(message)
        self.code = str(code or "")
        self.refusal = refusal
        return self


def write_outcome(result):
    """(outcome, message) for a WriteResult or a plain (ok, message) pair."""
    outcome = getattr(result, "outcome", None)
    try:
        ok, message = result
    except (TypeError, ValueError):
        return "unknown", str(result)
    message = str(message)
    if outcome:
        return outcome, message
    if ok and "nothing sent" in message:
        return "unchanged", message
    if ok and message.startswith("would"):
        return "would change", message
    return ("done" if ok else "refused"), message


def clean_host(host):
    """The controller's host as typed, without a scheme, path or spaces
    (v1.8): 'https://192.168.1.1/' gives '192.168.1.1'."""
    text = str(host or "").strip()
    low = text.lower()
    for scheme in ("https://", "http://"):
        if low.startswith(scheme):
            text = text[len(scheme):]
            break
    return text.split("/", 1)[0].strip()


PORT_WORDS = ("the controller's Port setting must be a whole number from 1 to 65535, "
              "or blank for 443")


def clean_port(port):
    """The port as a whole number from 1 to 65535; blank gives 443 (v1.8).
    Anything else raises UniFiError in plain words."""
    if port is None or isinstance(port, bool):
        if port is None:
            return 443
        raise UniFiError(PORT_WORDS)
    text = str(port).strip()
    if not text:
        return 443
    try:
        number = int(text)
    except ValueError:
        raise UniFiError(f'{PORT_WORDS} (it is "{text[:20]}")') from None
    if not 1 <= number <= 65535:
        raise UniFiError(f"{PORT_WORDS} (it is {number})")
    return number


SITE_WORDS = ("the controller's Site setting must be the site's short name, such as "
              "default: letters, digits, hyphens and underscores only")


def clean_site(site):
    """The UniFi site's short name, as the controller's paths use it (v1.10).
    Blank gives "default"; anything with a character a path cannot carry
    raises UniFiError in plain words, so it never reaches a URL."""
    text = str(site if site is not None else "").strip()
    if not text:
        return "default"
    if len(text) > 64 or not all(ch.isascii() and (ch.isalnum() or ch in "-_") for ch in text):
        raise UniFiError(f'{SITE_WORDS} (it is "{text[:20]}")')
    return text


def as_verify(value):
    """Verify SSL as a real bool (v1.8). requests reads a string as the path
    of a certificate bundle, so "false" must never reach it."""
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("true", "yes", "on", "1")


def _read_words(path):
    """What a read path asks for, as a person would say it."""
    words = {"stat/device": "its device list", "stat/sta": "its client list",
             "stat/health": "its health summary", "rest/user": "its records of known clients",
             "stat/sysinfo": "its version", "stat/rogueap": "the nearby Wi-Fi networks"}
    if path in words:
        return words[path]
    if path.startswith("rest/device/"):
        return "an access point's stored settings"
    return f"the {path} list"


class UniFiSession:
    """One controller connection: detects the controller type, logs in, holds
    the session cookie + CSRF token, and exposes the read endpoints we need
    plus cmd/devmgr commands (restart / power-cycle / locate)."""

    def __init__(self, host, username, password, port=443, verify=False,
                 timeout=8.0, logger=None, read_timeout=None, api_key="", site="default"):
        # v1.8: the host and port are cleaned and checked here, once, so a
        # typing slip reads as plain words instead of a Python error.
        self.host     = clean_host(host)
        if not self.host:
            raise UniFiError("no controller address is set")
        self.username = username
        self.password = password
        self.port     = clean_port(port)
        # v1.10: the UniFi site every site-scoped path uses.
        self.site     = clean_site(site)
        self.verify   = as_verify(verify)
        self.timeout  = float(timeout)
        # v1.4: how long a read (GET) waits for the answer once connected.
        # Connecting, signing in and every write still use timeout.
        self.read_timeout = float(read_timeout) if read_timeout else self.timeout
        self.logger   = logger
        # v1.7: an optional UniFi OS API key. key_ok is None until the
        # controller has been asked, True when it took the key, False when it
        # refused it for these paths (the session then signs in with the
        # username and password if it has them). auth_used says which one is in
        # use, for the log. _key_status is the refusal that said no.
        self.api_key  = str(api_key or "").strip()
        self.key_ok   = None
        self.auth_used = ""
        self._key_status = 0
        self.unifi_os = None          # True (UDM/UDR) / False (legacy), set by detect()
        self.session  = None
        self.base     = None
        # v1.6: None, or a callable answering False while sign-ins must wait.
        self.sign_in_allowed = None
        # v1.10: None, or a callable answering False while nothing may change
        # the network (the plugin's Never change the network setting).
        self.writes_allowed = None
        # v1.6: None, or a callable given the UniFiLoginRefused, called inside
        # the sign-in lock so the caller's wait is armed before any other
        # thread waiting for the lock can try.
        self.on_refused = None
        # v1.6: one sign-in at a time. The poll and an action can meet a 401
        # together; the second to get the lock uses the first one's session.
        self._sign_in_lock = threading.Lock()
        # v1.6: when the last sign-in failed without a refusal (time.monotonic)
        # and why. A thread that asked to sign in before then and waited for
        # the lock gets that failure rather than a second try straight away.
        self._failed_at = None
        self._failed_why = ""
        # v1.6: set by close(), for good. Guarded by _state_lock, which is
        # never held across the network, so close() does not wait for a sign-in.
        self._closed = False
        self._state_lock = threading.Lock()
        # v1.9: when a 403 on a write last led to a sign-in (time.monotonic),
        # and whether a key check with no answer has been said this session.
        self._write_403_sign_in_at = None
        self._key_no_answer_said = False

    def _log(self, message, level="debug"):
        if self.logger:
            getattr(self.logger, level, self.logger.debug)(f"[unifi_api] {message}")

    @property
    def _root(self):
        """https://host, with the port unless it is 443 (v1.8: a UniFi OS
        console reached on another port, such as UniFi OS Server on 11443 or
        a forwarded port, keeps it; it used to be dropped)."""
        return f"https://{self.host}" if self.port == 443 else f"https://{self.host}:{self.port}"

    # -- controller-type detection ----------------------------------------
    def detect(self):
        """HEAD the root: 200 => UniFi OS (UDM/UDR), a redirect => legacy.

        v1.8: anything else (a console still starting, a proxy error) says
        neither, so it raises and unifi_os stays unknown, to be asked again at
        the next check; a 429 is a refusal, so the caller waits."""
        url = self._root
        try:
            r = requests.head(url, verify=self.verify, timeout=self.timeout, allow_redirects=False)
        except Exception as err:
            raise UniFiError(f"the controller could not be reached at {url} ({err})")
        status = r.status_code
        if status == 200:
            self.unifi_os = True
        elif 300 <= status < 400:
            self.unifi_os = False
        elif status == 429:
            raise UniFiLoginRefused(429)
        else:
            raise UniFiError(f"the controller at {url} answered its first check with {status}, "
                             f"which does not say what kind of controller it is, so the "
                             f"plugin asks again at the next check")
        self._log(f"detected {'UniFi OS' if self.unifi_os else 'legacy'} controller (HEAD {status})")
        return self.unifi_os

    # -- URL helpers --------------------------------------------------------
    @property
    def _prefix(self):
        return "/proxy/network/api" if self.unifi_os else "/api"

    def _login_url(self):
        return f"{self.base}/api/auth/login" if self.unifi_os else f"{self.base}/api/login"

    def _site(self, site=None):
        """The site for one path: the one asked for, else the session's."""
        return clean_site(site) if site else self.site

    def _api(self, path, site=None):
        return f"{self.base}{self._prefix}/s/{self._site(site)}/{path}"

    @staticmethod
    def _take_csrf(http, response):
        """Keep the newest CSRF token the controller hands out (v1.8). UniFi
        OS can send a fresh one with any reply (X-Updated-CSRF-Token); the
        sign-in's was the only one ever kept, so a token the console replaced
        left every later write refused."""
        headers = getattr(response, "headers", None)
        if not headers or not hasattr(headers, "get"):
            return
        token = None
        for name in ("x-updated-csrf-token", "X-Updated-CSRF-Token",
                     "x-csrf-token", "X-CSRF-Token"):
            value = headers.get(name)
            if isinstance(value, str) and value.strip():
                token = value.strip()
                break
        if token is not None:
            try:
                http.headers["X-CSRF-Token"] = token
            except Exception:
                pass

    # -- login --------------------------------------------------------------
    def login(self, replacing=None):
        """Every sign-in in this module comes through here, one at a time.

        replacing is the HTTP session the caller used and found expired (a
        401), or None when it had none. If, by the time this thread has the
        lock, another thread has already put a different session in place,
        that one is used and nothing is sent. Otherwise the caller's
        sign_in_allowed is asked, and a refusal is handed to on_refused before
        the lock is let go, so a thread that waited sees the wait armed. A
        sign-in that failed without a refusal after this thread asked is handed
        back to it as it is, and a closed session is never signed in again."""
        asked_at = time.monotonic()
        with self._sign_in_lock:
            if self._closed:
                raise UniFiNotSent("the connection to the controller had been closed")
            current = self.session
            if current is not None and current is not replacing:
                return True             # signed in by another thread meanwhile
            if self._failed_at is not None and self._failed_at >= asked_at:
                raise UniFiError(f"the sign-in had just failed ({self._failed_why})")
            if self.sign_in_allowed is not None and not self.sign_in_allowed():
                raise UniFiSignInHeld()
            try:
                return self._sign_in()
            except UniFiLoginRefused as err:
                if self.on_refused is not None:
                    self.on_refused(err)
                    err.hold_armed = True
                raise
            except Exception as err:
                self._failed_at = time.monotonic()
                self._failed_why = str(err)
                raise

    def _install_session(self, http):
        """Put a signed-in HTTP session in place, unless close() has been
        called meanwhile (then it is closed and UniFiNotSent raised)."""
        with self._state_lock:
            if not self._closed:
                self.session = http
        if self.session is not http:
            try:
                http.close()
            except Exception:
                pass
            raise UniFiNotSent("the connection to the controller was closed during the sign-in")

    def _sign_in_with_key(self):
        """Try the API key on the controller's own site list. True when the
        controller takes it. False when it answers 401 or 403 (the key cannot
        be used for these paths: self._key_status says which), and, v1.8, any
        other answer but 429 when a username and password are set, so they are
        used instead. A 429 raises UniFiLoginRefused, and any other answer
        UniFiError when there is nothing else to sign in with.

        v1.9: no answer at all (a timeout, a dropped connection) returns None
        when a username and password are set, so they are used, as after a
        refusal; it is said once a session, and the key is not marked refused,
        so the next sign-in asks with it again. Without them it still raises."""
        if not self.unifi_os:
            self.key_ok = False
            self._key_status = 0
            return False
        http = requests.Session()
        http.verify = self.verify
        http.headers.update({"Accept": "application/json", "X-API-KEY": self.api_key})
        try:
            # v1.8: one check, so the connect limit, not the poll's long read
            r = http.get(f"{self.base}{self._prefix}/self/sites", timeout=self.timeout)
        except Exception as err:
            http.close()
            if self.username and self.password:
                if not self._key_no_answer_said:
                    self._key_no_answer_said = True
                    self._log("the controller did not answer when the API key was checked, "
                              "so the plugin signs in with the username and password instead",
                              "warning")
                return None
            raise UniFiError(f"the API key could not be checked, because the controller did "
                             f"not answer ({err})")
        if r.status_code == 200:
            self._install_session(http)
            self.key_ok = True
            self.auth_used = "API key"
            self._log("API key accepted")
            return True
        http.close()
        if r.status_code == 429:
            raise UniFiLoginRefused(429, api_key=True)
        if r.status_code in (401, 403) or (self.username and self.password):
            self.key_ok = False
            self._key_status = r.status_code
            return False
        raise UniFiError(f"the controller answered {r.status_code} when the API key was checked, "
                         f"so the plugin could not sign in")

    def _sign_in(self):
        if self.unifi_os is None:
            self.detect()
        # v1.8: the port is kept for both kinds (it was dropped for UniFi OS).
        self.base = self._root
        # v1.7: an API key goes first. When the controller will not take it for
        # these paths the username and password are used, if there are any.
        if self.api_key and self.key_ok is not False:
            took = self._sign_in_with_key()
            if took:
                return True
            if took is None:
                pass                    # no answer: already said, the password is next
            elif not (self.username and self.password):
                if not self.unifi_os:
                    raise UniFiError("an API key needs a UniFi OS console (UDM, UDR or "
                                     "Cloud Gateway); this controller is the older software "
                                     "kind, which signs in with a username and password")
                raise UniFiLoginRefused(self._key_status, api_key=True)
            else:
                self._log("the API key was not accepted for these requests, so the plugin "
                          "signs in with the username and password instead")
        elif self.api_key and not (self.username and self.password):
            # the key was refused earlier in this session and there is nothing
            # else to sign in with: a refusal, never a blank password sent
            raise UniFiLoginRefused(self._key_status, api_key=True)
        # v1.6: the new session is put in place only once it is signed in, so
        # a failed sign-in never leaves an unsigned session for others to use.
        http = requests.Session()
        http.verify = self.verify
        headers = {"Accept": "application/json", "Content-Type": "application/json", "referer": "/login"}
        body = {"username": self.username, "password": self.password, "strict": True}
        try:
            r = http.post(self._login_url(), json=body, headers=headers, timeout=self.timeout)
        except Exception as err:
            raise UniFiError(f"the controller did not answer the sign-in ({err})")
        status = r.status_code
        if status in LOGIN_REFUSED_CODES or status == LOGIN_TWO_STEP_CODE:
            raise UniFiLoginRefused(status)
        if status == 400:
            # v1.8: a legacy controller answers a wrong password with 400 and
            # api.err.Invalid; it is a refusal, not an error to retry each check.
            code = str(self._meta(r).get("msg") or "")
            if code == "api.err.Invalid" or not self.unifi_os:
                raise UniFiLoginRefused(400)
        if status != 200:
            raise UniFiError(f"the controller answered {status} to the sign-in")
        csrf = r.headers.get("x-csrf-token") or r.headers.get("X-CSRF-Token")
        if csrf:
            http.headers["X-CSRF-Token"] = csrf
        self._install_session(http)
        self.auth_used = "username and password"
        self._log("login OK")
        return True

    def _http(self):
        """The signed-in HTTP session, signing in first if there is none."""
        http = self.session
        if http is None:
            self.login()
            http = self.session
        if http is None:
            raise UniFiError("the connection to the controller was closed")
        return http

    def _note_key_refused(self, status):
        """The session in use signed in with the API key and a later request was
        refused (401 or 403): mark the key refused for the rest of this session,
        so the next sign-in goes straight to the username and password (when
        they are set) and never asks the controller about the key again. One
        plain WARNING, once. Nothing is sent here."""
        if self.auth_used != "API key":
            return
        self.key_ok = False
        self._key_status = int(status)
        self.auth_used = ""
        self._log(f"the controller took the API key at sign-in but refused it on a later "
                  f"request (it answered {int(status)}), so the plugin stops using the key and "
                  f"signs in with the username and password instead", "warning")

    def _http_after_401(self, used, status=401):
        """A session to send again with, after `used` answered 401 (or, for a
        request made with the API key, 403)."""
        self._note_key_refused(status)
        self.login(replacing=used)
        http = self.session
        if http is None:
            raise UniFiError("the connection to the controller was closed")
        return http

    def _key_403_falls_back(self):
        """v1.8: a 403 to a request made with the API key drops the key only
        when there is a username and password to use instead. With the key
        alone, the one request fails and the key is kept: the controller took
        it for its site list, so one path it will not open is not a refused
        sign-in, and treating it as one put a key-only controller on hold."""
        return self.auth_used == "API key" and bool(self.username and self.password)

    def _read_timeouts(self, read_timeout=None):
        """(connect, read) for a GET: connecting gives up as before, the answer
        may take read_timeout (requests takes the pair as two limits)."""
        return (self.timeout, float(read_timeout) if read_timeout else self.read_timeout)

    # -- raw GET (re-login once on 401) -----------------------------------
    def _get(self, path, site=None, read_timeout=None):
        """The data list of one read. v1.8: only a 200 whose body is an object,
        whose meta.rc (when given) is "ok" and whose data is a list counts; any
        other answer raises UniFiHTTPError, so an error the controller sends
        with a 200 can never read as an empty list (which, three checks running,
        used to delete every access point and switch device)."""
        http = self._http()
        url = self._api(path, site)
        timeouts = self._read_timeouts(read_timeout)
        r = http.get(url, timeout=timeouts)
        self._take_csrf(http, r)
        if r.status_code == 401 or (r.status_code == 403 and self._key_403_falls_back()):
            self._log(f"session refused ({r.status_code}), signing in again")
            http = self._http_after_401(http, r.status_code)
            r = http.get(url, timeout=timeouts)
            self._take_csrf(http, r)
        what = _read_words(path)
        if r.status_code == 403 and self.auth_used == "API key":
            raise UniFiHTTPError(f"the controller would not let the API key read {what} "
                                 f"(it answered 403)", 403)
        if r.status_code != 200:
            raise UniFiHTTPError(f"the controller answered {r.status_code} when asked for {what}",
                                 r.status_code, str(self._meta(r).get("msg") or ""))
        try:
            body = r.json()
        except Exception:
            raise UniFiHTTPError(f"the controller's answer about {what} could not be read", 200) from None
        if not isinstance(body, dict):
            raise UniFiHTTPError(f"the controller's answer about {what} was not in the usual form", 200)
        meta = body.get("meta")
        if isinstance(meta, dict) and meta.get("rc") not in (None, "ok"):
            code = str(meta.get("msg") or "")
            raise UniFiHTTPError(f"the controller said it could not give {what}"
                                 + (f' ("{code}")' if code else ""), 200, code)
        data = body.get("data")
        if not isinstance(data, list):
            raise UniFiHTTPError(f"the controller's answer about {what} held no list", 200)
        return data

    # -- read endpoints -----------------------------------------------------
    def get_devices(self, site=None):
        """stat/device: APs, switches, gateway, with radio_table (+ _stats)."""
        return self._get("stat/device", site)

    def get_clients(self, site=None):
        """stat/sta: connected clients with signal / satisfaction / ap_mac."""
        return self._get("stat/sta", site)

    def get_health(self, site=None):
        """stat/health: per-subsystem (wlan / wan / www / lan) status, incl.
        the controller's periodic ISP speedtest result and internet latency."""
        return self._get("stat/health", site)

    def get_speedtests(self, site=None):
        """The gateway's stored speed tests, oldest first: one row for each
        test on each internet port.

        Measured on a UDR7 (Network 11.0.104, 26-11-2026): rows of
        {time (ms), download_mbps, upload_mbps, latency_ms, wan_networkgroup,
        interface_name}, 24 of them covering eight days. A test on a port with
        no link is stored as 0, 0 and latency 0. This is the v2 API, which
        only a UniFi OS console has: a legacy controller, or one without the
        endpoint, gives an empty list.
        """
        http = self._http()
        if not self.unifi_os:
            return []
        url = f"{self.base}/proxy/network/v2/api/site/{self._site(site)}/speedtest"
        r = http.get(url, timeout=self._read_timeouts())
        if r.status_code == 401:
            self._log("session expired (401), signing in again")
            r = self._http_after_401(http).get(url, timeout=self._read_timeouts())
        if r.status_code != 200:
            return []
        try:
            body = r.json()
        except ValueError:
            return []
        rows = body.get("data", []) if isinstance(body, dict) else body
        return rows if isinstance(rows, list) else []

    def get_device_now(self, mac, site=None, timeout=5.0):
        """One device's stat/device row, read on the session already open, or
        None when the answer holds no row for that MAC (v1.6).

        Never signs in: a closed session raises UniFiNotSent, and any answer
        but 200 (a 401 included) raises UniFiError, so a caller can fall back
        on what it already has. Reads stat/device/<mac>, the per-device form of
        the read the poll makes, so it does not wait for every device; it is
        not yet proven on a live controller, and a missing row is the caller's
        cue to fall back. Connecting and the answer each get `timeout`."""
        http = self.session             # read once: another thread may close it
        if http is None:
            raise UniFiNotSent("the connection to the controller had been closed")
        mac = str(mac or "").strip().lower()
        wait = min(self.timeout, float(timeout))
        r = http.get(self._api(f"stat/device/{mac}", site), timeout=(wait, float(timeout)))
        if r.status_code != 200:
            raise UniFiHTTPError(f"the controller answered {r.status_code} when asked for one "
                                 f"device's row", r.status_code)
        try:
            rows = r.json().get("data", [])
        except Exception:
            return None
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict) and str(row.get("mac") or "").lower() == mac:
                return row
        return None

    def get_rogue_aps(self, site=None):
        """stat/rogueap: neighbouring / rogue BSSIDs the APs can hear. Powers
        the RF-neighbourhood (co-channel congestion) analysis."""
        return self._get("stat/rogueap", site)

    def get_sysinfo(self, site=None):
        """stat/sysinfo: one row of controller/console build info. Returns the
        single row (or {}); the caller wants version, not a list."""
        rows = self._get("stat/sysinfo", site)
        return rows[0] if rows and isinstance(rows[0], dict) else {}

    # -- writes: commands (cmd/devmgr, cmd/stamgr) and settings (PUT) -------
    def _write(self, method, url, body, sign_in=True, retry_403=True):
        """Send one write and return the response.

        A 401 (and, v1.8, a 403 when retry_403) means the controller did not
        act on it, so it is sent again once after a fresh sign-in (which also
        brings a fresh CSRF token); a failed sign-in means nothing went, and
        raises UniFiNotSent. Nothing else is ever resent. An exception from the
        send itself is left to the caller: the request may have reached the
        controller.

        sign_in=False: a session someone else has closed is not signed in
        again; UniFiNotSent is raised instead and nothing is sent.

        v1.8: the URL is built after the session is in hand, because the sign-in
        is what sets base and the path prefix."""
        # v1.10: the one gate every write passes, before any sign-in or send.
        allowed = self.writes_allowed
        if allowed is not None and not allowed():
            raise UniFiReadOnly()
        http = self.session             # read once: another thread may close it
        if http is None and not sign_in:
            raise UniFiNotSent("the connection to the controller had been closed")
        try:
            if http is None:
                http = self._http()
        except (UniFiLoginRefused, UniFiSignInHeld):
            raise
        except Exception as err:        # nothing is sent until a sign-in works
            raise UniFiNotSent(f"the sign-in before sending failed ({err})")
        full = url() if callable(url) else url
        r = getattr(http, method)(full, json=body, timeout=self.timeout)
        self._take_csrf(http, r)
        status = r.status_code
        again = status == 401
        if status == 403 and retry_403:
            # a key-only session has nothing else to sign in with: its 403 is
            # the controller's answer, never a reason to sign in again
            again = self.auth_used != "API key" or self._key_403_falls_back()
            # v1.9: at most once in WRITE_403_SIGN_IN_SECONDS, so a write
            # repeated against a controller that refuses it never loops sign-ins
            now = time.monotonic()
            last = self._write_403_sign_in_at
            if again and last is not None and now - last < WRITE_403_SIGN_IN_SECONDS:
                self._log("the controller refused a change again within five minutes of the "
                          "last sign-in for one, so the plugin does not sign in again for it")
                again = False
            if again:
                self._write_403_sign_in_at = now
        if again:
            self._log(f"the controller refused a change ({status}), so the plugin signs in "
                      f"again once and resends it")
            try:
                http = self._http_after_401(http, status)
            except (UniFiLoginRefused, UniFiSignInHeld):
                raise
            except Exception as err:
                raise UniFiNotSent(f"the sign-in after a {status} failed ({err})")
            full = url() if callable(url) else url
            r = getattr(http, method)(full, json=body, timeout=self.timeout)
            self._take_csrf(http, r)
        return r

    def _post_command(self, body, site=None, sign_in=True, endpoint="devmgr", retry_403=True):
        """POST one cmd/<endpoint> body (devmgr for devices, stamgr for
        clients) and return the response. See _write."""
        return self._write("post", lambda: f"{self.base}{self._prefix}/s/{self._site(site)}/cmd/{endpoint}",
                           body, sign_in=sign_in, retry_403=retry_403)

    @staticmethod
    def _meta(response):
        """The controller's meta block ({rc, msg}), or {} when the body is not JSON."""
        try:
            body = response.json()
        except Exception:
            return {}
        meta = body.get("meta") if isinstance(body, dict) else None
        return meta if isinstance(meta, dict) else {}

    def _command_result(self, send):
        """Run send() (which returns a response) and sort what came of it."""
        try:
            r = send()
        except UniFiLoginRefused:
            raise
        except UniFiSignInHeld:
            return WriteResult("not sent", "nothing was sent, because sign-ins are on hold "
                                           "after the controller refused one")
        except UniFiNotSent as err:
            return WriteResult("not sent", f"nothing was sent, because {err}", err.code)
        except Exception as err:
            return WriteResult("unknown", f"the controller did not answer ({err}), so it may "
                                          f"have acted")
        status = r.status_code
        if status >= 500:
            return WriteResult("unknown", f"the controller answered {status}, which does not say "
                                          f"whether it acted, so it may have")
        meta = self._meta(r)
        if status == 200 and meta.get("rc") == "ok":
            return WriteResult("done", "ok")
        if status == 200 and not meta:
            return WriteResult("unknown", "the controller's answer could not be read, so it "
                                          "may have acted")
        code = str(meta.get("msg") or "").strip()
        if code:
            return WriteResult("refused", f'the controller refused it with "{code}" '
                                          f"(it answered {status})", code)
        return WriteResult("refused", f"the controller refused it without saying why "
                                      f"(it answered {status})")

    def command(self, mac, cmd, site=None, **extra):
        """Issue a devmgr command (restart, set-locate, unset-locate). Returns a
        WriteResult: done, refused (with the controller's code), unknown (no
        answer, or a 5xx: it may have acted) or not sent. A refused sign-in
        raises UniFiLoginRefused."""
        body = {"cmd": cmd, "mac": mac}
        body.update(extra)
        return self._command_result(lambda: self._post_command(body, site))

    STATION_COMMANDS = ("block-sta", "unblock-sta", "kick-sta")

    def station_command(self, mac, cmd, site=None):
        """Block, unblock or reconnect one client: POST cmd/stamgr (v1.7).
        Returns a WriteResult, like command(). `cmd` is one of
        STATION_COMMANDS and `mac` is lower-cased. kick-sta is answered ok
        whether or not the client was on Wi-Fi, so the caller decides what ok
        proves."""
        if cmd not in self.STATION_COMMANDS:
            return WriteResult("not sent", f"'{cmd}' is not a client command, so nothing was sent")
        body = {"cmd": cmd, "mac": str(mac or "").strip().lower()}
        return self._command_result(lambda: self._post_command(body, site, endpoint="stamgr"))

    def get_known_clients(self, site=None, read_timeout=None):
        """rest/user: a record for every client the controller has seen, with
        its blocked flag (v1.7). A blocked client is not connected, so it is
        in no stat/sta answer. Can be long on a busy network; an action passes
        a short read_timeout (v1.8)."""
        return self._get("rest/user", site, read_timeout=read_timeout)

    def power_cycle_port(self, mac, port_idx, site=None):
        """Ask a switch (or gateway) to cut and restore PoE on one port.

        Returns (outcome, detail):
          "accepted" -- the controller answered rc "ok". NOT proof the port
                        dropped: the switch answers ok whether or not it acts
                        (measured 27-08-2026), so the caller must watch for it.
          "refused"  -- an answer that says no; detail is the controller's code
                        (e.g. "api.err.InvalidTargetPort", HTTP 400, measured
                        07-12-2026) or "HTTP <n>" when it gave none.
          "unknown"  -- no answer, or a 5xx: the switch may have acted.
          "not sent" -- nothing reached the controller: the session had been
                        closed (it is never signed in again here), or a 401
                        needed a sign-in that was on hold or failed without
                        being refused (an error status or no answer).
        A refused sign-in raises UniFiLoginRefused, as every call does.
        """
        body = {"cmd": "power-cycle", "mac": mac, "port_idx": int(port_idx)}
        try:
            r = self._post_command(body, site, sign_in=False, retry_403=False)
        except UniFiLoginRefused:
            raise
        except UniFiSignInHeld:
            # Only a 401 leads to a sign-in here, and a 401 was not acted on.
            return "not sent", "sign-ins are on hold after the controller refused one"
        except UniFiNotSent as err:
            return "not sent", str(err)
        except Exception as err:
            return "unknown", f"the controller did not answer ({err})"
        if r.status_code >= 500:
            return "unknown", f"the controller answered HTTP {r.status_code}"
        meta = self._meta(r)
        if r.status_code == 200 and meta.get("rc") == "ok":
            return "accepted", "ok"
        if r.status_code == 200 and not meta:
            return "unknown", "the controller's answer could not be read"
        code = str(meta.get("msg") or "").strip()
        return "refused", code or f"HTTP {r.status_code}"

    # -- config WRITE (rest/device) -----------------------------------------
    # Added 29-08-2026. Everything above this line is read-only apart from the
    # commands; everything below can change the controller's stored
    # configuration, so it is kept together and every method here reads before
    # it writes.

    def get_device_config(self, device_id, site=None):
        """The full stored config document for one device, by its Mongo _id.

        This is the document rest/device PUT edits, and it is NOT the same shape
        as the stat/device row get_devices() returns: that one is stats plus
        config merged. Always start an edit from this.
        """
        rows = self._get(f"rest/device/{device_id}", site, read_timeout=ACTION_READ_SECONDS)
        return rows[0] if rows and isinstance(rows[0], dict) else {}

    def _put_result(self, url, payload):
        """PUT a body and sort what came of it (v1.8): done (a 200, nothing
        more: the caller reads back), refused, unknown or not sent."""
        try:
            r = self._write("put", url, payload)
        except (UniFiLoginRefused, UniFiSignInHeld):
            raise                       # the caller arms or keeps the sign-in wait
        except UniFiNotSent as err:
            return WriteResult("not sent", f"nothing was sent, because {err}", err.code)
        except Exception as err:
            return WriteResult("unknown", f"the controller did not answer ({err}), so it may "
                                          f"have taken the change")
        status = r.status_code
        if status >= 500:
            return WriteResult("unknown", f"the controller answered {status}, which does not say "
                                          f"whether it took the change, so it may have")
        meta = self._meta(r)
        if status == 200 and meta.get("rc", "ok") == "ok":
            return WriteResult("done", "ok")
        code = str(meta.get("msg") or "").strip()
        if code:
            return WriteResult("refused", f'the controller refused the change with "{code}" '
                                          f"(it answered {status})", code)
        return WriteResult("refused", f"the controller refused the change without saying why "
                                      f"(it answered {status})")

    def put_device_config(self, device_id, payload, site=None):
        """PUT a partial config document. Returns a WriteResult (done, refused,
        unknown or not sent).

        DANGER, and the whole reason the helpers below exist: a list-valued key
        REPLACES the stored list wholesale. Sending a radio_table that holds
        only the radio you meant to edit DELETES every other radio's settings on
        that AP. Never hand-build a list for this: read the current document,
        edit the copy in place, and send the entire list back.
        """
        return self._put_result(
            lambda: f"{self.base}{self._prefix}/s/{self._site(site)}/rest/device/{device_id}", payload)

    # -- what min-RSSI actually is on Network 10 (measured 29-08-2026) ----
    #
    # DO NOT send per-radio min_rssi writes to Network 10+ without re-testing.
    # The plugin refuses them up front there (plugin.py per_ap_min_rssi_supported).
    # On this controller (Network 10.5.67) they are a dead end, in two ways:
    #
    #   * `rest/device`, the classic device-config endpoint, is GONE. Every
    #     shape of it (by _id, by mac, the bare collection) returns
    #     api.err.NotFound.
    #   * The older `upd/device/<id>` route DOES still work for radio_table,
    #     but only for some fields, which is the trap. Measured on this
    #     controller: `channel` writes STORE (Living Room In-Wall ng went
    #     auto -> 11 and read back 11), while `min_rssi` on the same PUT, in the
    #     same table, through the same route, is SILENTLY DISCARDED (Bedroom AP:
    #     sent -70, got HTTP 200, read back -80 unchanged).
    #
    #     So the rule is not "this endpoint is dead": it is "min_rssi is a dead
    #     FIELD and the endpoint will not tell you". A caller trusting the 200
    #     would report six APs configured having changed nothing. This is why
    #     every write in this module reads back: a 200 is not evidence, and the
    #     same request can be half-honoured.
    #
    # The min_rssi / min_rssi_enabled fields still PRESENT in stat/device output
    # are vestigial. They describe what an older controller once stored.
    #
    # Steering now lives per-SSID in `rest/wlanconf`, which does work (PUT
    # stores and reads back correctly, proven by writing -76 and restoring
    # -75 on an inert field). But the only bands offered are `na` (5GHz) and
    # `6e`: **there is no roaming_assistant_ng_*, so 2.4GHz has no min-RSSI at
    # all on this version.** For a 2.4-only SSID the available levers are
    # `bss_transition` (802.11v: the AP suggests a better AP instead of
    # kicking) and `minrate_ng_data_rate_kbps` (a floor that distant clients
    # cannot hold, which sheds them without a hard disconnect). v1.8: the
    # plugin writes none of these; the unused wlanconf reader and writer
    # (get_wlans, set_wlan_fields) and get_sites were removed.

    def set_radio_min_rssi(self, device_id, radio, value, enabled=True,
                           site=None, dry_run=False):
        """Set min-RSSI on ONE radio of one AP, preserving every other setting.

        `radio` is UniFi's band name: "ng" = 2.4GHz, "na" = 5GHz, "6e" = 6GHz.
        Returns a WriteResult. With dry_run the change is described and nothing
        is sent, which is how the caller previews a fleet-wide edit.

        min_rssi is stored as a NEGATIVE integer. A positive number here would
        be accepted by some firmware and silently mean something absurd, so it
        is normalised and range-checked rather than trusted.
        """
        try:
            value = int(value)
        except (TypeError, ValueError):
            return WriteResult("not sent", f'the minimum RSSI "{value}" is not a whole number, '
                                           f"so nothing was sent")
        if value > 0:
            value = -value
        if not (MIN_RSSI_LOWEST <= value <= MIN_RSSI_HIGHEST):
            return WriteResult("not sent", f"a minimum RSSI of {value} dBm is outside "
                                           f"{MIN_RSSI_LOWEST} to {MIN_RSSI_HIGHEST} dBm, so "
                                           f"nothing was sent")
        band = RADIO_NAMES.get(radio, radio)

        # v1.2: no blanket 2.4GHz refusal here any more. It was right for
        # Network 10 and wrong for 9 and earlier, where the per-radio field is
        # real. The plugin now refuses the whole controller up front on
        # Network 10+ (per_ap_min_rssi_supported), and the read-back below
        # still reports any field a controller silently ignores.
        try:
            doc = self.get_device_config(device_id, site)
        except (UniFiLoginRefused, UniFiSignInHeld, UniFiNotSent):
            raise                       # v1.8: a sign-in matter, never "Network 10"
        except UniFiHTTPError as err:
            if err.status == 404 or err.code == "api.err.NotFound":
                return WriteResult("not sent", "this controller has no per-access-point settings "
                                               "route, which is how UniFi Network 10 and later "
                                               "behave, so nothing was changed")
            return WriteResult("not sent", f"its stored settings could not be read ({err}), so "
                                           f"nothing was changed")
        except Exception as err:
            return WriteResult("not sent", f"its stored settings could not be read ({err}), so "
                                           f"nothing was changed")
        if not doc:
            return WriteResult("not sent", "the controller has no stored settings for it, so "
                                           "nothing was changed")
        table = doc.get("radio_table")
        if not isinstance(table, list) or not table:
            return WriteResult("not sent", "it has no radio table (is it an access point?), so "
                                           "nothing was changed")

        found = None
        for entry in table:
            if isinstance(entry, dict) and entry.get("radio") == radio:
                found = entry
                break
        if found is None:
            return WriteResult("not sent", f"it has no {band} radio, so nothing was changed")

        def words(level, on):
            return f"{level} dBm, {'on' if on else 'off'}"

        was = (found.get("min_rssi_enabled"), found.get("min_rssi"))
        if was == (bool(enabled), value):
            return WriteResult("unchanged", f"already {words(value, enabled)}, nothing sent")
        if dry_run:
            return WriteResult("would change", f"would change the {band} minimum RSSI from "
                                               f"{words(was[1], was[0])} to {words(value, enabled)}")

        found["min_rssi_enabled"] = bool(enabled)
        found["min_rssi"] = value
        result = self.put_device_config(device_id, {"radio_table": table}, site)
        outcome, message = write_outcome(result)
        if outcome in ("refused", "not sent"):
            return WriteResult(outcome, message, getattr(result, "code", ""))
        lost = outcome == "unknown"

        # Read back. A 200 means the controller accepted the document, not that
        # it stored what we meant, and a silently-ignored field would look
        # exactly like success. v1.8: a read-back that fails is "unconfirmed",
        # never "not changed": the controller may well hold the new value.
        try:
            check = self.get_device_config(device_id, site)
        except UniFiLoginRefused as err:
            return self._unread(lost, message, "the controller refused the sign-in", err)
        except Exception as err:
            return self._unread(lost, message, str(err))
        changed = f"changed the {band} minimum RSSI from {words(was[1], was[0])} to {words(value, enabled)}"
        for entry in (check.get("radio_table") or []):
            if isinstance(entry, dict) and entry.get("radio") == radio:
                if entry.get("min_rssi") == value and bool(entry.get("min_rssi_enabled")) == bool(enabled):
                    return WriteResult("done", changed)
                if lost:
                    return WriteResult("unknown", message)
                return WriteResult("not stored", f"the controller answered OK but holds "
                                                 f"{words(entry.get('min_rssi'), entry.get('min_rssi_enabled'))}")
        if lost:
            return WriteResult("unknown", message)
        return WriteResult("unconfirmed", "the controller took the change, but its read-back "
                                          "had no such radio to check")

    @staticmethod
    def _unread(lost, message, why, refusal=None):
        """The result when a write's read-back failed (v1.8)."""
        if lost:
            return WriteResult("unknown", f"{message}, and reading it back failed too ({why})",
                               refusal=refusal)
        return WriteResult("unconfirmed", f"the controller took the change, but it could not be "
                                          f"read back to check ({why})", refusal=refusal)

    # -- transmit power (v1.3, 05-10-2026) ----------------------------------
    #
    # Network 10 has no rest/device, but PUT upd/device/<_id> with the WHOLE
    # radio_table stores tx_power_mode (measured 29-09 and 05-10-2026: Dining
    # Room U7-Pro 2.4 GHz auto -> high, stored, AP re-provisioned in under two
    # minutes). The table is taken from stat/device, edited in place and sent
    # back whole, because a list-valued key replaces the stored list.

    def _ap_row(self, device_id, site=None, mac=""):
        """The AP's stat/device row. v1.8: with its MAC, one device is read
        (short wait); the whole device list is read only when that fails, and
        then with ACTION_READ_SECONDS, not the poll's long wait."""
        if mac:
            try:
                row = self.get_device_now(mac, site, timeout=ACTION_READ_SECONDS)
            except (UniFiLoginRefused, UniFiSignInHeld):
                raise
            except Exception:
                row = None
            if isinstance(row, dict) and row.get("_id") == device_id:
                return row
            rows = self._get("stat/device", site, read_timeout=ACTION_READ_SECONDS)
        else:
            rows = self.get_devices(site)
        for row in rows:
            if isinstance(row, dict) and row.get("_id") == device_id:
                return row
        return None

    def set_radio_tx_power(self, device_id, radio, mode, power=None,
                           site=None, dry_run=False, mac=""):
        """Set the transmit power of ONE radio on one AP. Returns a WriteResult.

        `radio` is "ng" (2.4GHz), "na" (5GHz) or "6e" (6GHz). `mode` is one of
        TX_POWER_MODES; "custom" needs `power` in dBm. A radio that is switched
        off is refused: writing a power mode to it would switch it back on.
        `mac` (v1.8) lets the reads ask for this one device only.
        """
        mode = str(mode or "").strip().lower()
        if mode not in TX_POWER_MODES:
            return WriteResult("not sent", f'the power mode "{mode}" is not one of '
                                           f"{', '.join(TX_POWER_MODES)}, so nothing was sent")
        if mode == "custom":
            try:
                power = int(power)
            except (TypeError, ValueError):
                return WriteResult("not sent", f'the custom power "{power}" is not a whole number '
                                               f"of dBm, so nothing was sent")
            if not (TX_POWER_MIN_DBM <= power <= TX_POWER_MAX_DBM):
                return WriteResult("not sent", f"a custom power of {power} dBm is outside "
                                               f"{TX_POWER_MIN_DBM} to {TX_POWER_MAX_DBM}, so "
                                               f"nothing was sent")

        row = self._ap_row(device_id, site, mac)
        if row is None:
            return WriteResult("not sent", "the controller does not list this access point, so "
                                           "nothing was sent")
        table = row.get("radio_table")
        if not isinstance(table, list) or not table:
            return WriteResult("not sent", "this access point has no radio table, so nothing was sent")
        entry = next((e for e in table if isinstance(e, dict) and e.get("radio") == radio), None)
        if entry is None:
            return WriteResult("not sent", f"this access point has no {RADIO_NAMES.get(radio, radio)} "
                                           f"radio, so nothing was sent")
        was = entry.get("tx_power_mode")
        if was == "disabled":
            return WriteResult("not sent", f"the {RADIO_NAMES.get(radio, radio)} radio is switched "
                                           f"off, and setting its power would switch it on. Nothing "
                                           f"was changed.")
        was_power = entry.get("tx_power")
        if was == mode and (mode != "custom" or str(was_power) == str(power)):
            return WriteResult("unchanged", f"already {describe_tx_power(mode, power)}, nothing sent")
        if dry_run:
            return WriteResult("would change", f"would change {describe_tx_power(was, was_power)} "
                                               f"to {describe_tx_power(mode, power)}")

        entry["tx_power_mode"] = mode
        if mode == "custom":
            entry["tx_power"] = power
        result = self._put_result(
            lambda: f"{self.base}{self._prefix}/s/{self._site(site)}/upd/device/{device_id}",
            {"radio_table": table})
        outcome, message = write_outcome(result)
        if outcome in ("refused", "not sent"):
            return WriteResult(outcome, message, getattr(result, "code", ""))
        lost = outcome == "unknown"

        # A 200 is not evidence: this route silently drops some fields.
        try:
            check = self._ap_row(device_id, site, mac) or {}
        except UniFiLoginRefused as err:
            return self._unread(lost, message, "the controller refused the sign-in", err)
        except Exception as err:
            return self._unread(lost, message, str(err))
        got = next((e for e in (check.get("radio_table") or [])
                    if isinstance(e, dict) and e.get("radio") == radio), {})
        if got.get("tx_power_mode") != mode or (mode == "custom" and str(got.get("tx_power")) != str(power)):
            if lost:
                return WriteResult("unknown", message)
            if not got:
                return WriteResult("unconfirmed", "the controller took the change, but its "
                                                  "read-back had no such radio to check")
            return WriteResult("not stored", f"the controller answered OK but holds "
                                             f"{describe_tx_power(got.get('tx_power_mode'), got.get('tx_power'))}")
        return WriteResult("done", f"changed from {describe_tx_power(was, was_power)} to "
                                   f"{describe_tx_power(mode, power)}")

    # -- one device's LED and enabled setting (v1.10, 16-12-2026) ----------
    #
    # Both are single fields on the device's stored settings, so a partial
    # body is safe (unlike radio_table, a list the controller replaces whole).
    # Sent through upd/device/<_id>, the route that stores transmit power on
    # Network 10 and 11 (rest/device answers api.err.NotFound there, measured
    # 29-08-2026); a controller that has no upd route (answers NotFound) is
    # asked on rest/device instead, which is what durosity's and kw123's
    # plugins use. A refusal has not acted, so trying the other route is not a
    # resend. The answer is read back from the device's own row. Built from
    # the documents and those plugins' code; not yet proven on a controller.

    LED_MODES = ("on", "off", "default")

    @staticmethod
    def _not_found(result):
        return (getattr(result, "outcome", "") == "refused"
                and (getattr(result, "code", "") == "api.err.NotFound"
                     or "answered 404" in getattr(result, "message", "")))

    def _set_device_setting(self, device_id, mac, field, value, describe, site=None):
        """Set one field on one device and read it back. Returns a WriteResult."""
        if not device_id:
            return WriteResult("not sent", "the controller gave no id for this device, so "
                                           "nothing was sent")
        # Audit 16-12-2026 (F5): a read before the change that goes wrong means
        # nothing was sent, so no wait and no "may have". A refused or held
        # sign-in still goes up, for the caller to handle as before.
        try:
            row = self._ap_row(device_id, site, mac)
        except (UniFiLoginRefused, UniFiSignInHeld):
            raise
        except Exception as err:
            return WriteResult("not sent", f"the device could not be read before the change "
                                           f"({err}), so nothing was sent")
        if row is None:
            return WriteResult("not sent", "the controller does not list this device, so "
                                           "nothing was sent")
        was = row.get(field)
        if describe(was) == describe(value):
            return WriteResult("unchanged", f"already {describe(value)}, nothing sent")
        body = {field: value}
        result = self._put_result(
            lambda: f"{self.base}{self._prefix}/s/{self._site(site)}/upd/device/{device_id}", body)
        if self._not_found(result):
            result = self._put_result(
                lambda: f"{self.base}{self._prefix}/s/{self._site(site)}/rest/device/{device_id}",
                body)
        outcome, message = write_outcome(result)
        if outcome in ("refused", "not sent"):
            return WriteResult(outcome, message, getattr(result, "code", ""))
        lost = outcome == "unknown"
        try:
            check = self._ap_row(device_id, site, mac) or {}
        except UniFiLoginRefused as err:
            return self._unread(lost, message, "the controller refused the sign-in", err)
        except Exception as err:
            return self._unread(lost, message, str(err))
        if describe(check.get(field)) == describe(value):
            return WriteResult("done", f"changed from {describe(was)} to {describe(value)}")
        if lost:
            return WriteResult("unknown", message)
        if not check:
            return WriteResult("unconfirmed", "the controller took the change, but it no longer "
                                              "lists the device to check")
        return WriteResult("not stored", f"the controller answered OK but holds "
                                         f"{describe(check.get(field))}")

    @staticmethod
    def describe_led(mode):
        """'on', 'off' or 'the site's setting', for a led_override value."""
        word = str(mode or "default").strip().lower()
        return {"on": "on", "off": "off"}.get(word, "the site's setting")

    def set_device_led(self, device_id, mac, mode, site=None):
        """Set one device's light: "on", "off" or "default" (the site's own
        LED setting). Returns a WriteResult."""
        mode = str(mode or "").strip().lower()
        if mode not in self.LED_MODES:
            return WriteResult("not sent", f'the light setting "{mode[:20]}" is not on, off or '
                                           f"default, so nothing was sent")
        return self._set_device_setting(device_id, mac, "led_override", mode,
                                        self.describe_led, site)

    @staticmethod
    def describe_disabled(flag):
        return "disabled" if flag is True else "enabled"

    def set_device_disabled(self, device_id, mac, disabled, site=None):
        """Disable (True) or enable (False) one device. Returns a WriteResult."""
        return self._set_device_setting(device_id, mac, "disabled", bool(disabled),
                                        self.describe_disabled, site)

    # -- switch port off/on and PoE mode (v1.11) ------------------------------

    def set_port_override(self, device_id, mac, port_idx, op, mode=None, site=None, check=None):
        """Turn one port "off" or "on", or (op "poe") set its PoE mode, and
        read it back. Returns a WriteResult whose message is plain words.

        The switch's row is read fresh first; nothing is sent when that read
        fails, the row is gone, or check(row) (the caller's refusals, run again
        on the fresh row) gives a reason (code "refused-here"). The body is
        {"port_overrides": <the whole list as read, with only this port's
        entry changed>}: a list-valued key replaces the stored list, so other
        ports' settings must go back exactly as read. A lost reply is
        "unknown" and is never resent; the read-back still says what the
        controller holds."""
        if not device_id:
            return WriteResult("not sent", "the controller gave no id for this switch, so "
                                           "nothing was sent")
        try:
            row = self._ap_row(device_id, site, mac)
        except (UniFiLoginRefused, UniFiSignInHeld):
            raise
        except Exception as err:
            return WriteResult("not sent", f"the switch could not be read just before the change "
                                           f"({err}), so nothing was sent")
        if row is None:
            return WriteResult("not sent", "the controller does not list this switch, so "
                                           "nothing was sent")
        if check is not None:
            why = check(row)
            if why:
                return WriteResult("not sent", why, "refused-here")
        overrides, why = port_control.build_overrides(row, port_idx, op, mode)
        if overrides is None:
            return WriteResult("not sent", why, "refused-here")
        if port_control.already(row, port_idx, op, mode):
            what = (f"PoE on port {port_idx} is already {port_control.poe_mode_words(mode)}"
                    if op == "poe" else f"port {port_idx} is already {op}")
            return WriteResult("unchanged", f"{what}, so nothing was sent")
        body = {"port_overrides": overrides}
        result = self._put_result(
            lambda: f"{self.base}{self._prefix}/s/{self._site(site)}/upd/device/{device_id}", body)
        if self._not_found(result):
            result = self._put_result(
                lambda: f"{self.base}{self._prefix}/s/{self._site(site)}/rest/device/{device_id}",
                body)
        outcome, message = write_outcome(result)
        if outcome in ("refused", "not sent"):
            return WriteResult(outcome, message, getattr(result, "code", ""))
        lost = outcome == "unknown"
        try:
            after = self._ap_row(device_id, site, mac)
        except UniFiLoginRefused as err:
            return self._unread(lost, message, "the controller refused the sign-in", err)
        except Exception as err:
            return self._unread(lost, message, str(err))
        stored, words = port_control.read_back(after, port_idx, op, mode)
        if stored:
            return WriteResult("done", words)
        if lost:
            return WriteResult("unknown", f"{message}, and the controller does not show the "
                                          f"change yet ({words})")
        if after is None:
            return WriteResult("unconfirmed", "the controller took the change, but it no longer "
                                              "lists the switch to check")
        return WriteResult("not stored", words)

    def close(self):
        """Close for good: a sign-in under way cannot put a session back."""
        with self._state_lock:
            self._closed = True
            http, self.session = self.session, None
        if http:
            try:
                http.close()
            except Exception:
                pass
