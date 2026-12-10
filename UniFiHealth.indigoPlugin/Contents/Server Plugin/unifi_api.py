#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    unifi_api.py
# Description: Minimal read-mostly UniFi controller API client for the
#              UniFiHealth plugin. Handles UniFi OS (UDM/UDR) and legacy
#              controllers. Read endpoints for health/diagnostics; cmd/devmgr
#              for AP restart / PoE power-cycle / locate.
# Author:      CliveS & Claude Opus 4.8; Claude Opus 5.5 (1.2-1.4, 1.6); Claude Fable 5.2 (1.5); Claude Sonnet 5.5 (1.7)
# Date:        10-12-2026
# Version:     1.7
#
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
# Credits: the controller-type detection, dual-URL templates and cookie/CSRF
# handling are adapted from FlyingDiver's MIT-licensed Indigo-miniUniFi
# (https://github.com/FlyingDiver/Indigo-miniUniFi), and informed by kw123's
# MIT-licensed unifi plugin (Protect / Cloud Key handling). Endpoints validated
# against a UniFi OS 4 / Network 9 UDR on 30-May-2026.

import threading
import time

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

TX_POWER_MODES   = ("auto", "low", "medium", "high", "custom")
TX_POWER_MIN_DBM = 1
TX_POWER_MAX_DBM = 30
RADIO_NAMES      = {"ng": "2.4 GHz", "na": "5 GHz", "6e": "6 GHz"}


def describe_tx_power(mode, power=None):
    """'High', 'Auto', 'custom 12 dBm' -- for log lines, never a raw token."""
    if mode == "custom":
        return f"custom {power} dBm"
    return str(mode or "unknown").capitalize()


class UniFiError(Exception):
    """Any controller connection / auth / request failure."""
    pass


LOGIN_REFUSED_CODES = (401, 403, 429)


class UniFiLoginRefused(UniFiError):
    """The controller answered the sign-in and said no (v0.9.2).

    401 / 403 mean the username or password is wrong; 429 means the controller
    is refusing every sign-in for this account after too many wrong ones. Either
    way, asking again a minute later cannot help and keeps the lockout alive.
    """

    def __init__(self, status, api_key=False):
        self.status = int(status)
        self.api_key = bool(api_key)
        super().__init__(describe_login_refusal(self.status, self.api_key))


def describe_login_refusal(status, api_key=False):
    """Plain words for a refused sign-in, without a full stop."""
    if api_key and int(status) in (401, 403):
        return (f"the controller did not accept the API key (it answered {int(status)}), "
                f"so the key is wrong or has been deleted, or the controller does not "
                f"take API keys for these requests")
    if int(status) == 429:
        return ("the controller is refusing sign-ins for now, because of too many "
                "wrong ones (it answered 429)")
    return (f"the controller refused the sign-in, so the username or password is "
            f"wrong (it answered {int(status)})")


class UniFiSignInHeld(UniFiError):
    """A sign-in was not tried, because the caller is waiting out a refused one
    (v1.6). Nothing was sent to the controller."""

    def __init__(self):
        super().__init__("sign-ins are on hold after the controller refused one")


class UniFiNotSent(UniFiError):
    """A command was not sent at all, so it cannot have acted (v1.6)."""
    pass


class UniFiSession:
    """One controller connection: detects the controller type, logs in, holds
    the session cookie + CSRF token, and exposes the read endpoints we need
    plus cmd/devmgr commands (restart / power-cycle / locate)."""

    def __init__(self, host, username, password, port=443, verify=False,
                 timeout=8.0, logger=None, read_timeout=None, api_key=""):
        self.host     = host
        self.username = username
        self.password = password
        self.port     = int(port) if port else 443
        self.verify   = verify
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

    def _log(self, message, level="debug"):
        if self.logger:
            getattr(self.logger, level, self.logger.debug)(f"[unifi_api] {message}")

    # ── controller-type detection ──────────────────────────────────────────
    def detect(self):
        """HEAD the root: 200 => UniFi OS (UDM/UDR), 302 => legacy controller."""
        url = f"https://{self.host}:{self.port}"
        try:
            r = requests.head(url, verify=self.verify, timeout=self.timeout, allow_redirects=False)
        except Exception as err:
            raise UniFiError(f"controller unreachable at {url}: {err}")
        self.unifi_os = (r.status_code == 200)
        self._log(f"detected {'UniFi OS' if self.unifi_os else 'legacy'} controller (HEAD {r.status_code})")
        return self.unifi_os

    # ── URL helpers ────────────────────────────────────────────────────────
    @property
    def _prefix(self):
        return "/proxy/network/api" if self.unifi_os else "/api"

    def _login_url(self):
        return f"{self.base}/api/auth/login" if self.unifi_os else f"{self.base}/api/login"

    def _api(self, path, site="default"):
        return f"{self.base}{self._prefix}/s/{site}/{path}"

    # ── login ──────────────────────────────────────────────────────────────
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
        be used for these paths: self._key_status says which). A 429 raises
        UniFiLoginRefused, and any other answer UniFiError."""
        if not self.unifi_os:
            self.key_ok = False
            self._key_status = 0
            return False
        http = requests.Session()
        http.verify = self.verify
        http.headers.update({"Accept": "application/json", "X-API-KEY": self.api_key})
        try:
            r = http.get(f"{self.base}{self._prefix}/self/sites", timeout=self._read_timeouts())
        except Exception as err:
            http.close()
            raise UniFiError(f"API key check connection error: {err}")
        if r.status_code == 200:
            self._install_session(http)
            self.key_ok = True
            self.auth_used = "API key"
            self._log("API key accepted")
            return True
        http.close()
        if r.status_code == 429:
            raise UniFiLoginRefused(429, api_key=True)
        if r.status_code in (401, 403):
            self.key_ok = False
            self._key_status = r.status_code
            return False
        raise UniFiError(f"API key check failed: HTTP {r.status_code}")

    def _sign_in(self):
        if self.unifi_os is None:
            self.detect()
        # UniFi OS always serves on 443 via its proxy; legacy uses the given port.
        self.base = f"https://{self.host}" if self.unifi_os else f"https://{self.host}:{self.port}"
        # v1.7: an API key goes first. When the controller will not take it for
        # these paths the username and password are used, if there are any.
        if self.api_key and self.key_ok is not False:
            if self._sign_in_with_key():
                return True
            if not (self.username and self.password):
                if not self.unifi_os:
                    raise UniFiError("an API key needs a UniFi OS console (UDM, UDR or "
                                     "Cloud Gateway); this controller is the older software "
                                     "kind, which signs in with a username and password")
                raise UniFiLoginRefused(self._key_status, api_key=True)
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
            raise UniFiError(f"login connection error: {err}")
        if r.status_code in LOGIN_REFUSED_CODES:
            raise UniFiLoginRefused(r.status_code)
        if r.status_code != 200:
            raise UniFiError(f"login failed: HTTP {r.status_code}")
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
                  f"request (HTTP {int(status)}), so the plugin stops using the key and signs "
                  f"in with the username and password instead", "warning")

    def _http_after_401(self, used, status=401):
        """A session to send again with, after `used` answered 401 (or, for a
        request made with the API key, 403)."""
        self._note_key_refused(status)
        self.login(replacing=used)
        http = self.session
        if http is None:
            raise UniFiError("the connection to the controller was closed")
        return http

    def _read_timeouts(self):
        """(connect, read) for a GET: connecting gives up as before, the answer
        may take read_timeout (requests takes the pair as two limits)."""
        return (self.timeout, self.read_timeout)

    # ── raw GET (re-login once on 401) ─────────────────────────────────────
    def _get(self, path, site="default"):
        http = self._http()
        url = self._api(path, site)
        r = http.get(url, timeout=self._read_timeouts())
        if r.status_code == 401 or (r.status_code == 403 and self.auth_used == "API key"):
            self._log(f"session refused ({r.status_code}) — re-login")
            r = self._http_after_401(http, r.status_code).get(url, timeout=self._read_timeouts())
        if r.status_code != 200:
            raise UniFiError(f"GET {path} -> HTTP {r.status_code}")
        return r.json().get("data", [])

    # ── read endpoints ─────────────────────────────────────────────────────
    def get_sites(self):
        r = self._http().get(f"{self.base}{self._prefix}/self/sites", timeout=self._read_timeouts())
        if r.status_code != 200:
            raise UniFiError(f"get_sites -> HTTP {r.status_code}")
        return r.json().get("data", [])

    def get_devices(self, site="default"):
        """stat/device — APs, switches, gateway, with radio_table (+ _stats)."""
        return self._get("stat/device", site)

    def get_clients(self, site="default"):
        """stat/sta — connected clients with signal / satisfaction / ap_mac."""
        return self._get("stat/sta", site)

    def get_health(self, site="default"):
        """stat/health — per-subsystem (wlan / wan / www / lan) status, incl.
        the controller's periodic ISP speedtest result and internet latency."""
        return self._get("stat/health", site)

    def get_speedtests(self, site="default"):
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
        url = f"{self.base}/proxy/network/v2/api/site/{site}/speedtest"
        r = http.get(url, timeout=self._read_timeouts())
        if r.status_code == 401:
            self._log("session expired (401) — re-login")
            r = self._http_after_401(http).get(url, timeout=self._read_timeouts())
        if r.status_code != 200:
            return []
        try:
            body = r.json()
        except ValueError:
            return []
        rows = body.get("data", []) if isinstance(body, dict) else body
        return rows if isinstance(rows, list) else []

    def get_device_now(self, mac, site="default", timeout=5.0):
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
            raise UniFiError(f"GET stat/device/<mac> -> HTTP {r.status_code}")
        try:
            rows = r.json().get("data", [])
        except Exception:
            return None
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict) and str(row.get("mac") or "").lower() == mac:
                return row
        return None

    def get_rogue_aps(self, site="default"):
        """stat/rogueap — neighbouring / rogue BSSIDs the APs can hear. Powers
        the RF-neighbourhood (co-channel congestion) analysis."""
        return self._get("stat/rogueap", site)

    def get_sysinfo(self, site="default"):
        """stat/sysinfo — one row of controller/console build info. Returns the
        single row (or {}); the caller wants version, not a list."""
        rows = self._get("stat/sysinfo", site)
        return rows[0] if rows else {}

    # ── commands (cmd/devmgr) — restart / power-cycle / locate ─────────────
    def _post_command(self, body, site="default", sign_in=True, endpoint="devmgr"):
        """POST one cmd/devmgr body. Returns the response; signs in again once
        on a 401 (a 401 means the command was not acted on, so it is safe to
        send again). Connection errors are left to the caller.

        sign_in=False: a session someone else has closed is not signed in
        again; UniFiNotSent is raised instead and nothing is sent.

        endpoint: the cmd/ endpoint, devmgr (devices) or stamgr (clients)."""
        http = self.session             # read once: another thread may close it
        if http is None and not sign_in:
            raise UniFiNotSent("the connection to the controller had been closed")
        url = f"{self.base}{self._prefix}/s/{site}/cmd/{endpoint}"
        try:
            if http is None:
                http = self._http()
        except (UniFiLoginRefused, UniFiSignInHeld):
            raise
        except Exception as err:        # nothing is sent until a sign-in works
            raise UniFiNotSent(f"the sign-in before sending failed ({err})")
        r = http.post(url, json=body, timeout=self.timeout)
        if r.status_code == 401:
            # A 401 means the command was not acted on, so it may go again,
            # but only if the sign-in works: a failed one means nothing went.
            self._log("session expired (401) on a command — re-login")
            try:
                http = self._http_after_401(http)
            except (UniFiLoginRefused, UniFiSignInHeld):
                raise
            except Exception as err:
                raise UniFiNotSent(f"the sign-in after a 401 failed ({err})")
            r = http.post(url, json=body, timeout=self.timeout)
        return r

    @staticmethod
    def _meta(response):
        """The controller's meta block ({rc, msg}), or {} when the body is not JSON."""
        try:
            body = response.json()
        except Exception:
            return {}
        meta = body.get("meta") if isinstance(body, dict) else None
        return meta if isinstance(meta, dict) else {}

    def command(self, mac, cmd, site="default", **extra):
        """Issue a devmgr command. Returns (ok: bool, message: str). Uses the
        CSRF token captured at login. cmd/devmgr is a command endpoint (distinct
        from the config-REST endpoint that 404s on some firmware).

        v1.6: a refusal keeps the controller's own code (meta.msg), so the
        caller can say why, and a 200 whose rc is not "ok" is a refusal too."""
        body = {"cmd": cmd, "mac": mac}
        body.update(extra)
        try:
            r = self._post_command(body, site)
        except UniFiLoginRefused:
            raise
        except Exception as err:
            return False, f"command connection error: {err}"
        meta = self._meta(r)
        if r.status_code != 200 or meta.get("rc", "ok") != "ok":
            code = str(meta.get("msg") or "").strip()
            return False, (f"command '{cmd}' -> HTTP {r.status_code}"
                           + (f" {code}" if code else ""))
        return True, "ok"

    STATION_COMMANDS = ("block-sta", "unblock-sta", "kick-sta")

    def station_command(self, mac, cmd, site="default"):
        """Block, unblock or reconnect one client: POST cmd/stamgr (v1.7).
        Returns (ok, message), like command(). `cmd` is one of
        STATION_COMMANDS and `mac` is lower-cased. A refusal keeps the
        controller's own code. kick-sta is answered ok whether or not the
        client was on Wi-Fi, so the caller decides what ok proves."""
        if cmd not in self.STATION_COMMANDS:
            return False, f"'{cmd}' is not a client command"
        body = {"cmd": cmd, "mac": str(mac or "").strip().lower()}
        try:
            r = self._post_command(body, site, endpoint="stamgr")
        except UniFiLoginRefused:
            raise
        except Exception as err:
            return False, f"command connection error: {err}"
        meta = self._meta(r)
        if r.status_code != 200 or meta.get("rc", "ok") != "ok":
            code = str(meta.get("msg") or "").strip()
            return False, (f"command '{cmd}' -> HTTP {r.status_code}"
                           + (f" {code}" if code else ""))
        return True, "ok"

    def get_known_clients(self, site="default"):
        """rest/user: a record for every client the controller has seen, with
        its blocked flag (v1.7). A blocked client is not connected, so it is
        in no stat/sta answer. Can be long on a busy network."""
        return self._get("rest/user", site)

    def power_cycle_port(self, mac, port_idx, site="default"):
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
            r = self._post_command(body, site, sign_in=False)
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

    # ── config WRITE (rest/device) ─────────────────────────────────────────
    # Added 29-08-2026. Everything above this line is read-only; everything
    # below can change the controller's stored configuration, so it is kept
    # together and every method here reads before it writes.

    def get_device_config(self, device_id, site="default"):
        """The full stored config document for one device, by its Mongo _id.

        This is the document rest/device PUT edits, and it is NOT the same shape
        as the stat/device row get_devices() returns — that one is stats plus
        config merged. Always start an edit from this.
        """
        rows = self._get(f"rest/device/{device_id}", site)
        return rows[0] if rows else {}

    def put_device_config(self, device_id, payload, site="default"):
        """PUT a partial config document. Returns (ok: bool, message: str).

        DANGER, and the whole reason the helpers below exist: a list-valued key
        REPLACES the stored list wholesale. Sending a radio_table that holds
        only the radio you meant to edit DELETES every other radio's settings on
        that AP. Never hand-build a list for this — read the current document,
        edit the copy in place, and send the entire list back.
        """
        url = f"{self.base}{self._prefix}/s/{site}/rest/device/{device_id}"
        try:
            http = self._http()
            r = http.put(url, json=payload, timeout=self.timeout)
            if r.status_code == 401:
                self._log("session expired (401) on PUT — re-login")
                r = self._http_after_401(http).put(url, json=payload, timeout=self.timeout)
        except (UniFiLoginRefused, UniFiSignInHeld):
            raise                       # the caller arms or keeps the sign-in wait
        except Exception as err:
            return False, f"PUT connection error: {err}"
        if r.status_code != 200:
            body = ""
            try:
                body = str(r.json().get("meta", {}).get("msg", ""))
            except Exception:
                body = r.text[:160]
            return False, f"PUT -> HTTP {r.status_code} {body}".strip()
        return True, "ok"

    # ── what min-RSSI actually is on Network 10 (measured 29-08-2026) ──────
    #
    # DO NOT send per-radio min_rssi writes to Network 10+ without re-testing.
    # The plugin refuses them up front there (plugin.py per_ap_min_rssi_supported).
    # On this controller (Network 10.5.67) they are a dead end, in two ways:
    #
    #   * `rest/device` — the classic device-config endpoint — is GONE. Every
    #     shape of it (by _id, by mac, the bare collection) returns
    #     api.err.NotFound.
    #   * The older `upd/device/<id>` route DOES still work for radio_table —
    #     but only for some fields, which is the trap. Measured on this
    #     controller: `channel` writes STORE (Living Room In-Wall ng went
    #     auto -> 11 and read back 11), while `min_rssi` on the same PUT, in the
    #     same table, through the same route, is SILENTLY DISCARDED (Bedroom AP:
    #     sent -70, got HTTP 200, read back -80 unchanged).
    #
    #     So the rule is not "this endpoint is dead" — it is "min_rssi is a dead
    #     FIELD and the endpoint will not tell you". A caller trusting the 200
    #     would report six APs configured having changed nothing. This is why
    #     every write in this module reads back: a 200 is not evidence, and the
    #     same request can be half-honoured.
    #
    # The min_rssi / min_rssi_enabled fields still PRESENT in stat/device output
    # are vestigial. They describe what an older controller once stored.
    #
    # Steering now lives per-SSID in `rest/wlanconf`, which does work (PUT
    # stores and reads back correctly — proven by writing -76 and restoring
    # -75 on an inert field). But the only bands offered are `na` (5GHz) and
    # `6e`: **there is no roaming_assistant_ng_*, so 2.4GHz has no min-RSSI at
    # all on this version.** For a 2.4-only SSID the available levers are
    # `bss_transition` (802.11v — the AP suggests a better AP instead of
    # kicking) and `minrate_ng_data_rate_kbps` (a floor that distant clients
    # cannot hold, which sheds them without a hard disconnect).

    def get_wlans(self, site="default"):
        """Every WLAN's full config document. This IS editable — see put_wlan."""
        http = self._http()
        url = f"{self.base}{self._prefix}/s/{site}/rest/wlanconf"
        r = http.get(url, timeout=self._read_timeouts())
        if r.status_code == 401:
            r = self._http_after_401(http).get(url, timeout=self._read_timeouts())
        if r.status_code != 200:
            raise UniFiError(f"GET rest/wlanconf -> HTTP {r.status_code}")
        return r.json().get("data", [])

    def set_wlan_fields(self, wlan_id, fields, site="default", dry_run=False):
        """Set named fields on one WLAN, verifying each one landed.

        Returns (ok, message). Partial writes are reported as failures naming
        the fields that did not stick, because the controller returns 200 for a
        field it chose to ignore just as readily as for one it stored.
        """
        if not isinstance(fields, dict) or not fields:
            return False, "no fields given"
        current = {w["_id"]: w for w in self.get_wlans(site)}
        wlan = current.get(wlan_id)
        if wlan is None:
            return False, f"WLAN {wlan_id} not found"
        deltas = {k: v for k, v in fields.items() if wlan.get(k) != v}
        if not deltas:
            return True, "already set — nothing sent"
        if dry_run:
            return True, "would set " + ", ".join(
                f"{k}: {wlan.get(k)!r} -> {v!r}" for k, v in sorted(deltas.items()))

        url = f"{self.base}{self._prefix}/s/{site}/rest/wlanconf/{wlan_id}"
        try:
            r = self._http().put(url, json=deltas, timeout=self.timeout)
        except (UniFiLoginRefused, UniFiSignInHeld):
            raise                       # the caller arms or keeps the sign-in wait
        except Exception as err:
            return False, f"PUT connection error: {err}"
        if r.status_code != 200:
            return False, f"PUT -> HTTP {r.status_code} {r.text[:120]}"

        after = {w["_id"]: w for w in self.get_wlans(site)}.get(wlan_id) or {}
        ignored = [k for k, v in deltas.items() if after.get(k) != v]
        if ignored:
            return False, ("controller accepted the PUT but did not store: "
                           + ", ".join(sorted(ignored)))
        return True, "set " + ", ".join(
            f"{k}: {wlan.get(k)!r} -> {v!r}" for k, v in sorted(deltas.items()))

    def set_radio_min_rssi(self, device_id, radio, value, enabled=True,
                           site="default", dry_run=False):
        """Set min-RSSI on ONE radio of one AP, preserving every other setting.

        `radio` is UniFi's band name: "ng" = 2.4GHz, "na" = 5GHz, "6e" = 6GHz.
        Returns (ok, message). With dry_run the change is described and nothing
        is sent, which is how the caller previews a fleet-wide edit.

        min_rssi is stored as a NEGATIVE integer. A positive number here would
        be accepted by some firmware and silently mean something absurd, so it
        is normalised and range-checked rather than trusted.
        """
        try:
            value = int(value)
        except (TypeError, ValueError):
            return False, f"min_rssi {value!r} is not a number"
        if value > 0:
            value = -value
        if not (-94 <= value <= -60):
            return False, f"min_rssi {value} outside the sane range -94..-60"

        # v1.2: no blanket 2.4GHz refusal here any more. It was right for
        # Network 10 and wrong for 9 and earlier, where the per-radio field is
        # real. The plugin now refuses the whole controller up front on
        # Network 10+ (per_ap_min_rssi_supported), and the read-back below
        # still reports any field a controller silently ignores.
        try:
            doc = self.get_device_config(device_id, site)
        except UniFiError as err:
            return False, (f"this controller has no per-access-point settings route "
                           f"({err}), which is how UniFi Network 10 and later behave. "
                           f"Nothing was changed.")
        if not doc:
            return False, "device config not found"
        table = doc.get("radio_table")
        if not isinstance(table, list) or not table:
            return False, "device has no radio_table (not an AP?)"

        found = None
        for entry in table:
            if entry.get("radio") == radio:
                found = entry
                break
        if found is None:
            return False, f"no {radio} radio on this device"

        was = (found.get("min_rssi_enabled"), found.get("min_rssi"))
        if was == (bool(enabled), value):
            return True, f"already {value} ({'on' if enabled else 'off'}) — nothing sent"
        if dry_run:
            return True, f"would set {radio} min_rssi {was[1]} -> {value}, enabled {was[0]} -> {bool(enabled)}"

        found["min_rssi_enabled"] = bool(enabled)
        found["min_rssi"] = value
        ok, msg = self.put_device_config(device_id, {"radio_table": table}, site)
        if not ok:
            return False, msg

        # Read back. A 200 means the controller accepted the document, not that
        # it stored what we meant — and a silently-ignored field would look
        # exactly like success.
        check = self.get_device_config(device_id, site)
        for entry in (check.get("radio_table") or []):
            if entry.get("radio") == radio:
                if entry.get("min_rssi") == value and bool(entry.get("min_rssi_enabled")) == bool(enabled):
                    return True, f"{radio} min_rssi {was[1]} -> {value}, enabled {was[0]} -> {bool(enabled)}"
                return False, (f"write not reflected: asked {value}/{enabled}, "
                               f"controller holds {entry.get('min_rssi')}/{entry.get('min_rssi_enabled')}")
        return False, "read-back could not find the radio"

    # ── transmit power (v1.3, 05-10-2026) ──────────────────────────────────
    #
    # Network 10 has no rest/device, but PUT upd/device/<_id> with the WHOLE
    # radio_table stores tx_power_mode (measured 29-09 and 05-10-2026: Dining
    # Room U7-Pro 2.4 GHz auto -> high, stored, AP re-provisioned in under two
    # minutes). The table is taken from stat/device, edited in place and sent
    # back whole, because a list-valued key replaces the stored list.

    def _ap_row(self, device_id, site="default"):
        for row in self.get_devices(site):
            if row.get("_id") == device_id:
                return row
        return None

    def set_radio_tx_power(self, device_id, radio, mode, power=None,
                           site="default", dry_run=False):
        """Set the transmit power of ONE radio on one AP. Returns (ok, message).

        `radio` is "ng" (2.4GHz), "na" (5GHz) or "6e" (6GHz). `mode` is one of
        TX_POWER_MODES; "custom" needs `power` in dBm. A radio that is switched
        off is refused: writing a power mode to it would switch it back on.
        """
        mode = str(mode or "").strip().lower()
        if mode not in TX_POWER_MODES:
            return False, f"power mode {mode!r} is not one of {', '.join(TX_POWER_MODES)}"
        if mode == "custom":
            try:
                power = int(power)
            except (TypeError, ValueError):
                return False, f"custom power {power!r} is not a whole number of dBm"
            if not (TX_POWER_MIN_DBM <= power <= TX_POWER_MAX_DBM):
                return False, f"custom power {power} dBm is outside {TX_POWER_MIN_DBM}-{TX_POWER_MAX_DBM}"

        row = self._ap_row(device_id, site)
        if row is None:
            return False, "access point not found on the controller"
        table = row.get("radio_table")
        if not isinstance(table, list) or not table:
            return False, "access point has no radio table"
        entry = next((e for e in table if e.get("radio") == radio), None)
        if entry is None:
            return False, f"this access point has no {RADIO_NAMES.get(radio, radio)} radio"
        was = entry.get("tx_power_mode")
        if was == "disabled":
            return False, (f"the {RADIO_NAMES.get(radio, radio)} radio is switched off, "
                           f"and setting its power would switch it on. Nothing was changed.")
        was_power = entry.get("tx_power")
        if was == mode and (mode != "custom" or str(was_power) == str(power)):
            return True, f"already {describe_tx_power(mode, power)}, nothing sent"
        if dry_run:
            return True, f"would change {describe_tx_power(was, was_power)} to {describe_tx_power(mode, power)}"

        entry["tx_power_mode"] = mode
        if mode == "custom":
            entry["tx_power"] = power
        url = f"{self.base}{self._prefix}/s/{site}/upd/device/{device_id}"
        try:
            http = self._http()
            r = http.put(url, json={"radio_table": table}, timeout=self.timeout)
            if r.status_code == 401:
                r = self._http_after_401(http).put(url, json={"radio_table": table},
                                                  timeout=self.timeout)
        except (UniFiLoginRefused, UniFiSignInHeld):
            raise                       # the caller arms or keeps the sign-in wait
        except Exception as err:
            return False, f"PUT connection error: {err}"
        if r.status_code != 200:
            return False, f"PUT -> HTTP {r.status_code} {r.text[:120]}"

        # A 200 is not evidence: this route silently drops some fields.
        check = self._ap_row(device_id, site) or {}
        got = next((e for e in (check.get("radio_table") or []) if e.get("radio") == radio), {})
        if got.get("tx_power_mode") != mode or (mode == "custom" and str(got.get("tx_power")) != str(power)):
            return False, (f"the controller answered OK but holds "
                           f"{describe_tx_power(got.get('tx_power_mode'), got.get('tx_power'))}")
        return True, f"changed from {describe_tx_power(was, was_power)} to {describe_tx_power(mode, power)}"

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
