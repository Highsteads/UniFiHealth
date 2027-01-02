#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    plugin.py
# Description: UniFi Health - WiFi health, client/presence and a config audit
#              for UniFi controllers (UDM/UDR + legacy). Read-mostly; cmd/devmgr
#              actions for AP restart / locate and a PoE port power cycle.
# Author:      CliveS & Claude Fable 5.1; Claude Opus 5.5 (0.7.3-0.9.3, 0.11.0-0.11.1); Claude Fable 5.2 (0.10.0-0.10.1); Claude Opus 5.5 (0.13.0-0.15.0); Claude Sonnet 5.5 (0.12.0, 0.15.1); Claude Opus 5.6 (0.15.2-0.15.4)
# Date:        02-01-2027
# Version:     0.15.4
#
# v0.15.0 (17-12-2026): LIVE CONTROLLER EVENTS AND PORT CONTROL. A listener on
#   the controller's event WebSocket (event_stream.py, event_hooks.py) with 18
#   'Live Event:' triggers and quicker presence; switch port off/on and PoE
#   mode (port_control.py) that change only the one port's override; a check
#   with no information keeps the internet line's pending count.
# v0.14.1 (17-12-2026): the gateway's link speed is the cable's. On a PPPoE
#   line the uplink is the session (ppp0), which a UDR7 reports at 10000 Mb/s
#   whatever the cable does; the speed now comes from the port it runs over.
#   A WAN port that is down reads 0, not a stale figure.
# v0.14.0 (16-12-2026): GATEWAY DEVICE, PICKED-DEVICE TRIGGERS, SWITCH AND AP
#   CONTROLS, FULLER CLIENTS, RECORD DUMP, SITE, NEVER CHANGE THE NETWORK
#   (docs/changelog.md). New modules gateway.py, network_events.py,
#   record_dump.py and device_control.py; unifi_api 1.10.
# v0.13.1 (16-12-2026): AUDIT FOLD-INS (docs/changelog.md). A 403 on a write
#   signs in again at most once in five minutes (unifi_api 1.9); no answer to
#   the API key check falls back to the password; a port device clears its
#   switch's offline clock when the switch is back.
# v0.13.0 (16-12-2026): FIRST DEEP REVIEW, 102 FINDINGS FIXED (docs/changelog.md).
# v0.12.0 (10-12-2026): SWITCHES, PORTS, CLIENT CONTROL AND API-KEY SIGN-IN.
#   (1) New UniFi Switch device: one per switch, made like the access points
#   (Auto-create switch devices, on by default; Discover also makes them),
#   with link, PoE, CPU, temperature, firmware and uplink states. (2) New UniFi
#   Port device: one per chosen port of a switch or gateway (the dialog, or the
#   menu item Add Port Devices for a Switch), with link state and speed, a flag
#   when a port runs slower than its cable type allows, PoE mode and watts,
#   traffic, errors and the clients on it. Its link is the device's on/off
#   state. New triggers Port Lost Its Link and Port Link Came Back, each
#   optionally for one port, and a device action Power Cycle This Port (PoE)
#   that shares the Power Cycle PoE Port checks. (3) Block Client, Unblock
#   Client and Reconnect Client on the WiFi Client device (cmd/stamgr), a
#   Blocked state read from the controller's records of every client it has
#   seen (rest/user, every five minutes and after each block or unblock). A
#   client that is one of the network's own devices, or the computer running
#   Indigo, is never blocked. (4) An optional UniFi OS API key (UNIFI_API_KEY in
#   IndigoSecrets.py, or the controller device's API key field): tried first on
#   the controller's own paths, and if the controller will not take it there the
#   username and password are used when they are set (unifi_api 1.7). All of
#   it is built from the documents and recorded payloads, not yet proven on this
#   house: see the README. Pure logic in switch_ports.py and client_control.py.
#
# v0.11.1 (08-12-2026): A CONNECT TIME IS NOT PROOF OF A POWER CYCLE. The
#   first live run (00:16:21 on 08-12, a US-8-60W, port 7, feeding a Dahua
#   camera) really cycled the port: the camera stopped answering pings from
#   00:16:27 to about 00:16:51. But the port's last_connection.connected_at
#   read 00:18:30, equal to last_seen: it records when the controller noticed
#   the camera again, about 100 s after its link came back, and 0.11.0 took
#   it as proof ("sure"). A camera that rebooted by itself just before a
#   request could do the same. Now a connect time, and a device's uptime from
#   stat/sta (the controller's 'connected for', taken to work the same way),
#   is only 'may have', and an old connect time no longer rules out a change
#   (it stayed months old across the cycle until the controller noticed).
#   Only the port's own uptime from port_table can prove a cycle, on models
#   that report one, and that is not yet seen live on a cycle. The US-8-60W
#   reports none, so a cycle there always reads 'may have lost power' (here
#   on its link-down counter, 0 to 3): that is the honest answer, not a
#   fault. poe_ports 1.2. The US-8-60W port path is proven here: the request
#   is accepted and the port really cycles.
#
# v0.11.0 (07-12-2026): POWER CYCLE PoE PORT. A new action asks a switch or
#   gateway to cut and restore PoE on one port (cmd/devmgr power-cycle with
#   port_idx, unifi_api 1.6). The device and port are picked from the
#   controller's own list, each port shown with what is on it and its PoE
#   state (poe_ports.py). A port that cannot supply power, has PoE switched
#   off, or is not supplying power now is refused before anything is sent: the
#   controller refuses that last one itself with api.err.InvalidTargetPort
#   (measured 07-12-2026), and a refusal code is now said in plain words. The
#   switch answers ok whether or not it acts (27-08-2026), so the log says the
#   port was asked, and the polls after it say whether the port was seen to
#   lose power and come back. One request per port in five minutes, four a day.
#   The action reuses the poll's session and sends nothing while the
#   controller refuses sign-ins or is not answering. A refused request counts
#   toward the five-minute wait. Proof of a drop is a time the switch itself
#   reports: the port's connect time, its link uptime or a device's uptime
#   showing the link came back more than 60 s after the request (the
#   controller's figures can be 30 s old, and its clock 30 s out, and either
#   can use up 30 s alone). A link seen down where it was up before, the power
#   off or the link-down counter higher is only "may have", because the
#   reading before can be old too; it counts for nothing when the port's uptime
#   or connect time shows its link has been up since before the request. So a
#   device that comes back within about a minute reads "may have lost power"
#   (a minute and a half where only an uptime is reported and the controller
#   is slow to answer), and no rule can rule out a link that dropped by itself
#   just before the request. A connect time sent in milliseconds is read as such. How the
#   connect time and port uptime move across a PoE cycle is not yet seen on a
#   live switch. A check with no answer since the request says it could not
#   check. Nothing signs in during the wait after a
#   refused sign-in: the session asks before every sign-in (unifi_api 1.6
#   sign_in_allowed), and the access point actions, Set Access Point Transmit Power, the
#   minimum RSSI menu items and Test Connection all wait and arm the wait on a
#   refusal. The access point actions also wait for a controller that is not
#   answering. The dialog placeholders carry values the checks refuse. The
#   version and stored speed test reads no longer swallow a refused sign-in:
#   it arms the wait at once, and the poll does not then write Connected.
#   Second review: a poll is dated by when its reads were sent (poll_started),
#   and only one sent after the request is judged; a poll does not clear a
#   wait armed while its reads were out (hold_armed_at); the neighbouring-AP
#   read arms the wait too; a request that never reached the controller is
#   "not sent" (not counted, not watched); a watch is dropped only if it is
#   still the same request's. Just before sending, the action reads that one
#   device once on the open session (never a sign-in, 5 s), to refuse a port
#   that has gone down since the last check and to start the watch from the
#   port as it is now; if the read fails the poll's reading stands in.
#   Third review: one sign-in at a time per controller (unifi_api 1.6), so
#   two threads that meet a 401 together sign in once; a sign-in that fails
#   without a refusal before or after a 401 makes the request "not sent"; the
#   poll clears the wait and arms it under one lock. Re-review: each
#   controller has its own session lock; a sign-in that fails is reused by a
#   thread that was waiting for it rather than tried again at once, and a
#   session closed during a sign-in stays closed (unifi_api 1.6); a request
#   that is not sent is logged as "nothing the switch could act on was sent".
#   Third review of that: a time inside the 60 s margin is "may have", not
#   nothing; impossible times are dropped (poe_ports); a failed poll or refused
#   sign-in reads the session once before closing it.
#
# v0.10.1 (26-11-2026): A FAILED TEST ON AN UNUSED INTERNET PORT IS NOT THE
#   LINE'S RESULT. A gateway with two internet ports tests both in one run,
#   and stat/health reports only the newest test. On the UDR7 the 6am run
#   tests the line in use (822 down at 06:01:26 on 26-11) and then the second
#   port, which has no cable (0, 0 and "Error" at 06:02:01), so every day from
#   6:02am the plugin showed a failed test and no speeds, and 0.10.0 warned
#   about it. Where the newest test failed, the plugin now reads the gateway's
#   stored tests (unifi_api 1.5 get_speedtests) and, if a test that measured a
#   speed ran in the ten minutes before the failed one or after it, reports
#   that test. A failed test with no such neighbour is still reported.
#
# v0.10.0 (26-11-2026): THE SPEED TEST'S OWN RESULT IS A STATE. The controller
#   reports a speed test that ended in an error as 0 down and 0 up, with
#   speedtest_status "Error" beside them (measured on a UDR7, 26-11-2026: the
#   only value seen). The plugin published the two noughts and dropped the
#   word, so a failed test read as a line running at nothing. New controller
#   state speedtestStatus carries the controller's word, blank when it sends
#   none, and the Event Log has one warning when a test first fails and one
#   line when a later test works. Both compare with the state already stored,
#   so a restart does not repeat them.
#
# v0.9.3 (19-11-2026): ONE SLOW ANSWER IS NOT A WARNING. Since the router
#   became a UDR7 it sometimes takes far longer to list its devices: 26.05 s
#   and 11.49 s in 150 checks over 75 minutes, about half an hour apart, where
#   the plugin gave up at 8 s and warned "Read timed out" each time. A read now
#   waits up to CONTROLLER_READ_TIMEOUT (45 s; connecting still gives up at
#   8 s), one check with no answer is logged at debug only, and the warning
#   comes when a second check in a row fails. Unreachable still needs three.
#
# v0.9.2 (17-11-2026): A REFUSED SIGN-IN IS NOT RETRIED EVERY MINUTE. When the
#   controller refuses the username or password (401 / 403), or locks the
#   account after too many wrong ones (429), the plugin now waits 5 minutes,
#   then 10, 20, 40 and at most 60, instead of asking again at every check.
#   Found live when the router was replaced and its password changed: the
#   once-a-minute retries kept the controller's lockout alive for two hours.
#   The controller shows "Sign-in refused", not "Unreachable", and the log says
#   what to change. A plugin or device restart tries again at once.
#
# v0.9.1 (05-10-2026): PRESENCE WHILE THE CONTROLLER IS NOT ANSWERING. The
#   geofence fast path re-read the cached client list even after a failed
#   poll, so a phone that left during an outage was written HOME with a fresh
#   lastSeenEpoch, and that fake sighting held back the real away. Wi-Fi
#   evidence now carries the time of the poll it came from (poll_epoch); with
#   no answer the geofence decides alone (_presence_without_controller) and
#   last-seen never moves. _fire_event iterates a snapshot and guards each
#   trigger. ssl_verify now restarts the controller (didDeviceCommPropertyChange).
#
# v0.9.0 (05-10-2026): SET ACCESS POINT TRANSMIT POWER. A new device action
#   sets one band's power (Auto, Low, Medium, High or a custom dBm) on one AP,
#   through upd/device with the whole radio table, and reads it back. A radio
#   that is switched off is refused, because writing a power mode would switch
#   it on. The plugin polls straight after so the TX Power state follows.
#
# v0.8.2 (29-09-2026): A RADIO SWITCHED OFF IS NOT SHARING A CHANNEL. A disabled
#   2.4 GHz radio still reports a channel while it scans, so the settings check
#   counted it (count_24ghz_channels now skips it via radio_is_on) and ran every
#   2.4 GHz check on it. Live: the Bedroom U6-LR, 2.4 GHz off, made channel 6
#   look shared by three APs.
#
# v0.8.1 (29-09-2026): A BUSY RADIO IS JUDGED ON ITS 15-MINUTE AVERAGE. The
#   "over the utilisation warning level" line and the apHighUtilisation event
#   now use the average of the last 15 minutes (utilisation_average) and re-arm
#   only once it is 10 points below the level. 0.8.0 judged single readings with
#   a 5-point margin, and a busy 2.4 GHz radio swings 60-99% minute to minute,
#   so it logged ~280 lines a day here. The same 16 days replayed: ~7.
#
# v0.8.0 (27-09-2026): FAULTS FOUND WHILE WRITING THE GUIDE. The "Config Audit
#   Found an Issue" and "AP Band Went Over the Utilisation Threshold" events now
#   fire, once per new finding / crossing. The Log level setting is applied. A
#   signed-in controller that stops answering shows Unreachable after three
#   failed checks in a row (it never did), and its devices are left alone while
#   it is down. On UniFi Network 10+ the audit no longer flags "2.4GHz min-RSSI
#   off" (no such setting exists there) and Apply Minimum RSSI says so once and
#   sends nothing. The controller version is re-read at each plugin start.
#
# v0.7.4 (23-09-2026): THE SAME FOR THE ACCESS POINTS AND PRESENCE DEVICES. An AP's
#   uptimeSeconds ticks on every poll and its clientsJson / apSummary text change
#   on most, and a presence device's lastSeenEpoch moves every time the phone is
#   seen -- ~16,000 SQL Logger rows a day between them. Those four now join each
#   device's `sqlLoggerIgnoreStates` too (SQL_LOGGER_CHURN_BY_TYPE), merged into
#   the user's own list and never narrowing "*". Presence itself, client counts,
#   utilisation, CPU and signal history are unchanged.
#
# v0.7.3 (23-09-2026): ONE HISTORY ROW PER POLL. The controller poll set ~25
#   states one updateStateOnServer at a time, and SQL Logger stores a row for
#   every state write that changes something -- up to six rows in the same
#   second, every minute (686,000 rows since 30-05-2026). The roll-up and the
#   extras now collect into one list and go in ONE updateStatesOnServer call,
#   then the wlanDegraded event fires. Each extras block stays independently
#   guarded. deviceStartComm also adds the three JSON blobs (wifiGenJson,
#   worstClientsJson, rfJson) to the controller's `sqlLoggerIgnoreStates` shared
#   prop -- merged into the user's own list, never narrowing "*".
#
# v0.6.3 (21-07-2026): shared plugin_utils.py refreshed to v1.3 - the
# estate-wide propagation of the four Appliance Monitor deep-review fixes.
# * install_timestamp_filter() is idempotent - a second call used to stack a
#   second filter, so every log line came out with two timestamps.
# * `import indigo` is soft, so the module imports outside the Indigo host and
#   can be exercised by offline tests.
# * A malformed log call keeps its arguments in the log instead of dropping
#   them, so a %-placeholder mismatch is visible.
# * New shared as_bool() - a pref re-serialised as the string "false" is
#   truthy, which is exactly the wrong answer.
#
# v0.6.2: FAILURE ISOLATION in runConcurrentThread - the whole per-tick poll
#         body is now wrapped so one transient failure (live 14-Jul-2026: the
#         controller took >8s and the requests Read-timeout escaped, killing
#         the thread until Indigo's 10s auto-restart) logs-and-skips the
#         cycle. First failure warns, further failures go quiet (debug), and
#         recovery logs an info line with the failed-cycle count.
# v0.6.1: NEW "Geofence Switch" device type (type="relay") - a pure status
#         switch for the fusion (actionControlDevice just sets onOffState).
#         The Virtual Devices plugin's pseudoRelay turned out to be an
#         action-group front, not a dumb switch: bare ones error ("improperly
#         configured - incorrect ON execution type") and never change state,
#         so HomeKit flips silently did nothing. deviceUpdated's geofence
#         fast-path now runs BEFORE the own-plugin guard (the switch is ours
#         now; loop-safe - watched and written device sets are disjoint), and
#         the geofence picker lists our own switches first.
# v0.6.0: GEOFENCE FUSION - a unifiClient may pair an optional on/off device
#         (a virtual switch flipped by the phone's HomeKit leave/arrive
#         automations via HomeKitLink-Siri; ON = inside the home zone).
#         Verdict comes from presence_fusion.fused_presence: home when EITHER
#         witness says home; away the moment the geofence says gone AND the
#         phone isn't on Wi-Fi (no 10-minute wait). subscribeToChanges +
#         deviceUpdated (own-plugin loop guard) applies a geofence flip in
#         seconds. New presenceSource state (wifi/geofence/wifi+geofence);
#         pure logic in presence_fusion.py with contract tests (test_fusion.py).
# v0.5.1: AP offline detection is now debounced - onState only flips to Offline
#         (firing "AP down" automations) after an AP has been continuously
#         non-connected for apOfflineGraceMinutes (default 3). This rides out
#         reboot / firmware-upgrade blips while still catching a genuine outage.
#         During the grace window the AP stays "up" but apState shows the live
#         label (e.g. "Upgrading"). New apOfflineGraceMinutes pref; tidied the
#         state-code labels.
# v0.5.0: surfaces a lot of data the controller already returns. Controller now
#         publishes Internet/WAN health (ISP speedtest down/up, latency, drops,
#         public WAN IP, gateway CPU/mem), client roll-ups (wired/wireless,
#         Wi-Fi generation mix, legacy a/b/g count, worst-clients list), a
#         firmware-updates-pending count, and an RF-neighbourhood analysis
#         (stat/rogueap - neighbour AP count per 2.4GHz channel). Each AP now
#         publishes firmware version + upgradable flag, CPU/mem/load, wired
#         uplink speed vs capability (under-speed flag), uplink switch+port,
#         live throughput and co-channel neighbour count. New unifi_api
#         get_rogue_aps / get_sysinfo. All extras independently guarded.
# v0.4.1: AP online/offline now derived from the controller's 'state' field
#         (1 = connected). An adopted-but-disconnected AP is still listed by the
#         controller (state 0), so the old "missing from list" check reported a
#         dead AP as online. Now reports Offline (with the reason where known).
# v0.4.0: AP discovery now keys off the controller's is_access_point flag (with
#         a legacy 'uap' fallback), so Wi-Fi consoles like the UDR/UDM are found
#         and shown as access points. Forgotten/un-adopted APs are now
#         auto-removed too (dependency-safe, grace period, autoRemoveAPs pref).
# v0.2.0: each AP now publishes its connected wireless clients as a clientsJson
#         state (name/band/signal/satisfaction) for the Dashboards WiFi AP page.
# v0.1.1: AP device name auto-syncs to the UniFi name (handles swaps/renames);
#         online APs now show the green (on) state image regardless of audit flags.
# Engine patterns adapted from FlyingDiver's MIT Indigo-miniUniFi; PoE/locate
# command idea + broad controller support informed by kw123's MIT unifi plugin.

import indigo
import json
import re
import threading
import os as _os
import sys as _sys

_sys.path.insert(0, _os.getcwd())
try:
    from plugin_utils import log_startup_banner, install_timestamp_filter
except ImportError:
    log_startup_banner = None
    install_timestamp_filter = None

from unifi_api import (UniFiSession, UniFiError, UniFiLoginRefused, UniFiSignInHeld,  # noqa: E402
                       RADIO_NAMES, TX_POWER_MIN_DBM, TX_POWER_MAX_DBM,
                       MIN_RSSI_LOWEST, MIN_RSSI_HIGHEST, write_outcome, clean_host,
                       clean_port, describe_tx_power, clean_site, UniFiReadOnly)
try:
    from plugin_utils import as_bool as _as_bool
except ImportError:
    def _as_bool(value, default=False):
        if isinstance(value, bool):
            return value
        text = str(value if value is not None else "").strip().lower()
        if text in ("true", "1", "yes", "on"):
            return True
        if text in ("false", "0", "no", "off"):
            return False
        return default

# Credentials: IndigoSecrets.py first, PluginConfig / device fields as fallback.
_sys.path.insert(0, "/Library/Application Support/Perceptive Automation")
try:
    from IndigoSecrets import UNIFI_HOST
except ImportError:
    UNIFI_HOST = ""
try:
    from IndigoSecrets import UNIFI_USERNAME
except ImportError:
    UNIFI_USERNAME = ""
try:
    from IndigoSecrets import UNIFI_PASSWORD
except ImportError:
    UNIFI_PASSWORD = ""
try:
    from IndigoSecrets import UNIFI_API_KEY
except ImportError:
    UNIFI_API_KEY = ""
try:
    from IndigoSecrets import PUSHOVER_USER_TOKEN
except ImportError:
    PUSHOVER_USER_TOKEN = ""

from presence_fusion import fused_presence, presence_source
import poe_ports  # noqa: E402
import switch_ports  # noqa: E402
import client_control  # noqa: E402
import gateway as gateway_mod  # noqa: E402
import network_events  # noqa: E402
import event_hooks  # noqa: E402
import record_dump  # noqa: E402
import device_control  # noqa: E402
import port_control  # noqa: E402

# v0.11.0: Power Cycle PoE Port. The switch answers "ok" whether or not the
# port drops (measured 27-08-2026), so a request is watched, never trusted.
POE_COOLDOWN_SECONDS   = 300   # one request per port in five minutes
POE_REQUESTS_PER_DAY   = 4     # per port in 24 hours, so a trigger cannot loop it
POE_VERIFY_SECONDS     = 300   # how long the plugin watches for the drop
POE_NO_DEVICE          = "noPoeDevice"   # dialog placeholders: a dynamic list drops a
POE_NO_PORT            = "noPoePort"     # "" value, and the checks refuse these two
POE_FRESH_READ_SECONDS = 5      # the one read of the device just before a request
POE_FIRST_LOOK_SECONDS = 20    # the first check after a request comes this soon

# v0.12.0: the controller's records of every client it has seen (rest/user) are
# read this often when a WiFi Client device exists, and straight after a block
# or unblock. A block, unblock or reconnect of one client is sent at most once a
# minute, so a trigger looping on a stale reading cannot flood the controller.
KNOWN_CLIENTS_SECONDS      = 300
CLIENT_COMMAND_WAIT_SECONDS = 60

# v0.13.0 (review 16-12-2026): the other writes get waits of their own, so a
# trigger looping on a stale reading cannot restart an access point, or switch
# a radio's power back and forth, at every run. A lost reply arms them too.
AP_RESTART_WAIT_SECONDS = 600
TX_POWER_WAIT_SECONDS   = 300
# Restarting a console that is also the router takes the internet, DHCP and
# the controller down for minutes, not a short Wi-Fi drop.
GATEWAY_TYPES = ("udm", "ugw", "uxg")
# The read of the controller's client records just after a block or unblock
# is made on the action thread, so it waits this long at most, not the poll's
# CONTROLLER_READ_TIMEOUT.
ACTION_READ_SECONDS = 10.0

# v0.12.0: what is built from the documents and not yet seen working here. Each
# line is logged once per plugin run, the first time that part is used (a switch
# or port device when it first starts with no reading), asking for a report.
UNPROVEN_WORDS = {
    "switch": ("UniFi Switch devices are built from the controller's switch rows as "
               "recorded in other projects' tests, and have not been proven on a real "
               "switch yet. If one works, or does not, please say so on the plugin's "
               "GitHub page."),
    "port": ("UniFi Port devices are built from the controller's port rows as recorded "
             "in other projects' tests, and have not been proven on a real switch yet. "
             "If one works, or does not, please say so on the plugin's GitHub page."),
    "client": ("Block, Unblock and Reconnect Client are built from the controller's "
               "documented commands and have not been proven on a real controller yet. "
               "If they work, or do not, please say so on the plugin's GitHub page."),
    "apikey": ("Signing in with an API key is built from the documents and has not been "
               "proven on a real controller yet. If it works, or does not, please say so "
               "on the plugin's GitHub page."),
    # v0.14.0
    "gateway": ("UniFi Gateway devices are built from the controller's gateway rows as "
                "recorded in other projects' tests, and have not been proven on a real "
                "gateway yet. If one works, or does not, please say so on the plugin's "
                "GitHub page."),
    "cellular": ("The cellular backup states are built from another plugin's reading of a "
                 "UniFi 5G backup and have not been proven here. If they work, or do not, "
                 "please say so on the plugin's GitHub page."),
    "devicecontrol": ("Locate, light on or off, Restart Switch and Disable or Enable Access "
                      "Point are built from the controller's documented commands and other "
                      "plugins' code, and have not been proven on a real controller yet. If "
                      "they work, or do not, please say so on the plugin's GitHub page."),
    # 0.15.0
    "portcontrol": ("Turn Port Off and Turn Port On are built from Home Assistant's UniFi "
                    "library and other plugins' code, and Set PoE Mode writes a field seen on "
                    "a real US-8-60W, but none of these changes has been proven on a real "
                    "switch yet. If they work, or do not, please say so on the plugin's GitHub "
                    "page."),
    "site": ("A Site other than default is built from the documents and has not been "
             "proven on a controller with more than one site. If it works, or does not, "
             "please say so on the plugin's GitHub page."),
}

# v0.14.0: how long after a Restart Switch, Disable or Enable Access Point
# request the same device is refused, and after a light change.
DEVICE_RESTART_WAIT_SECONDS = 600
LED_WAIT_SECONDS = 60

# 0.15.0: after Turn Port Off, PoE off or passive 24 V on a port, the same
# port is not cut again for this long. Turning it on, or PoE from off back
# to automatic, is never held up by it (automatic from passive 24 V or
# passthrough is a cut, see port_control.is_restoring).
PORT_CHANGE_WAIT_SECONDS = 600

PLUGIN_VERSION = "0.15.4"
FOLDER_NAME = "UniFi Health"


# v0.7.3: controller states whose history is JSON text no chart can use, and
# which change on most polls. SQL Logger reads `sqlLoggerIgnoreStates`.
# v0.15.0: the event stream's last event, count and time change with every event.
SQL_LOGGER_CHURN_STATES = (("wifiGenJson", "worstClientsJson", "rfJson")
                           + event_hooks.STREAM_CHURN_STATES)

# v0.7.4: per device type. An AP's uptime ticks every poll and its two text
# summaries change on most; a presence device's lastSeenEpoch moves whenever the
# phone is seen. The restart path reads lastSeenEpoch from the live state, never
# from history, so nothing depends on SQL Logger keeping it.
SQL_LOGGER_CHURN_BY_TYPE = {
    "unifiController": SQL_LOGGER_CHURN_STATES,
    "unifiAP":         ("uptimeSeconds", "clientsJson", "apSummary"),
    # v0.14.0: connection time and Wi-Fi rates change at every check.
    "unifiClient":     ("lastSeenEpoch", "connectedSeconds", "rxRateKbps", "txRateKbps"),
    # v0.12.0: the two text summaries change on most polls.
    "unifiSwitch":     ("uptimeSeconds", "swSummary"),
    "unifiPort":       ("portSummary",),
    # v0.14.0: uptimes count up, and the two summaries carry a temperature.
    "unifiGateway":    ("uptimeSeconds", "wanUptimeSeconds", "gwSummary", "temperatureSummary"),
}


def merge_sql_logger_ignore(existing, extra=SQL_LOGGER_CHURN_STATES):
    """Return the new sqlLoggerIgnoreStates value, or None when nothing changes.

    Keeps every entry the user already listed, in their order, and appends the
    missing churn states. "*" (ignore the whole device) is left as it is.
    """
    current = [t.strip() for t in str(existing or "").split(",") if t.strip()]
    if len(current) == 1 and current[0] == "*":
        return None
    have = {t.lower() for t in current}
    missing = [t for t in extra if t.lower() not in have]
    if not missing:
        return None
    return ", ".join(current + missing)


# v0.9.2: how long to leave a controller alone after it refuses the sign-in.
LOGIN_HOLD_FIRST_SECONDS = 300
LOGIN_HOLD_MAX_SECONDS   = 3600
LOGIN_REFUSED_STATUS     = "Sign-in refused"


def login_hold_seconds(refusals):
    """Wait after this many refusals in a row: 5, 10, 20, 40, then 60 minutes."""
    if refusals < 1:
        return 0
    return min(LOGIN_HOLD_FIRST_SECONDS * (2 ** (refusals - 1)), LOGIN_HOLD_MAX_SECONDS)


def login_refused_words(name, err, wait_words):
    """Title and body of the Pushover for a refused sign-in, in sentences,
    chosen from what was refused (review 16-12-2026: it always blamed the
    password, even when an API key was refused or the account locked out)."""
    status = getattr(err, "status", None)
    if status == 429:
        return ("The UniFi controller is locking out sign-ins",
                f"{name} is refusing every sign-in for now, after too many wrong ones. "
                f"The plugin tries again in {wait_words}.")
    if getattr(err, "api_key", False):
        return ("The UniFi controller refused the API key",
                f"{name} did not accept the API key. It may have been deleted or "
                f"mistyped. The plugin tries again in {wait_words}.")
    return ("The UniFi controller refused the sign-in",
            f"{name} did not accept the username and password. The password may have "
            f"changed. The plugin tries again in {wait_words}.")


def minutes_text(seconds):
    minutes = int(round(seconds / 60.0))
    return "1 minute" if minutes == 1 else f"{minutes} minutes"


# v0.8.0: a controller showing Connected is only marked Unreachable once this
# many checks IN A ROW have failed, so one slow answer is not an outage. Before
# 0.8.0 a signed-in controller that stopped answering never showed Unreachable
# at all: the error escaped to runConcurrentThread's quiet-retry path.
CONTROLLER_FAILS_BEFORE_UNREACHABLE = 3

# v0.9.3: how long a read waits for the controller's answer (connecting still
# gives up after 8 s). The UDR7 answered stat/device in 26.05 s and 11.49 s in
# 150 checks over 75 minutes on 19-11-2026, about half an hour apart; the other
# reads stayed under 0.3 s. At 8 s those slow answers were missed checks.
CONTROLLER_READ_TIMEOUT = 45.0

# v0.8.1: the "band went over the utilisation threshold" warning judges the
# AVERAGE of the last UTIL_WINDOW_SECONDS, not one reading, and re-arms only once
# that average has dropped UTIL_REARM_MARGIN points below the threshold. A busy
# 2.4 GHz radio swings 60-99% from one minute to the next (measured 29-09-2026
# across six APs over 16 days), so 0.8.0's single-reading rule with a 5-point
# margin logged ~280 lines a day. Replaying the same 16 days: 15-minute average
# with a 10-point margin gives ~7 a day across all the APs.
UTIL_WINDOW_SECONDS = 900
UTIL_REARM_MARGIN = 10

# UniFi Network 10 took the minimum signal level off each access point's radios
# (measured on 10.5.67, 29-08-2026 -- see unifi_api.py above set_radio_min_rssi):
# rest/device is gone, 2.4 GHz has no minimum RSSI anywhere, and 5/6 GHz moved
# to each WLAN. The last Network major that kept it per radio:
PER_AP_MIN_RSSI_LAST_MAJOR = 9


def network_major_version(version):
    """Leading major number of a UniFi Network version ("10.5.67" -> 10), or
    None when there is no version or it does not start with a number."""
    m = re.match(r"\s*v?(\d+)", str(version or ""))
    return int(m.group(1)) if m else None


def per_ap_min_rssi_supported(version):
    """True when this Network version keeps a minimum RSSI on each AP radio,
    False when it does not (10 and later), None when the version is unknown."""
    major = network_major_version(version)
    if major is None:
        return None
    return major <= PER_AP_MIN_RSSI_LAST_MAJOR


def audit_finding_key(flag):
    """The identity of an audit flag with its running numbers masked, so a
    finding whose count or percentage moves is still the SAME finding. The
    channel number stays: ch6 and ch11 crowded are different problems."""
    key = re.sub(r"shared by \d+ APs", "shared by N APs", str(flag))
    return re.sub(r"util [\d.]+%", "util N%", key)


def _is_utilisation_flag(flag):
    return " util " in f" {flag} "


def new_config_findings(previous_flags, current_flags):
    """Audit flags in current_flags that were not already reported.

    previous_flags is the persisted auditFlags text (", "-joined), so a restart
    does not re-announce what was already there. The utilisation flag is left
    out: it has its own apHighUtilisation event."""
    before = {audit_finding_key(f.strip())
              for f in str(previous_flags or "").split(", ") if f.strip()}
    return [f for f in current_flags
            if not _is_utilisation_flag(f) and audit_finding_key(f) not in before]


def radio_is_on(ap_data, radio):
    """False when the AP's config switches this radio off.

    v0.8.1: a disabled radio still reports a channel in radio_table_stats (it
    keeps scanning), so counting it made a Bedroom U6-LR with 2.4 GHz off look
    like a third AP sharing channel 6 (29-09-2026)."""
    for entry in _rows(ap_data.get("radio_table")):
        if entry.get("radio") == radio:
            return entry.get("tx_power_mode") != "disabled"
    return True


def _rows(value):
    """A controller list as a list of dicts: None, a non-list or a non-dict
    entry is left out (review 16-12-2026: a 'data: null' or 'radio_table:
    null' raised and stopped the whole check)."""
    if not isinstance(value, (list, tuple)):
        return []
    return [r for r in value if isinstance(r, dict)]


def row_offline(row):
    """True when a device row says it is not connected. A row with no state
    at all is not judged offline here: the roll-ups count it as before."""
    return isinstance(row, dict) and "state" in row and row.get("state") != 1


def count_24ghz_channels(devices):
    """{channel: number of APs broadcasting on it} for 2.4 GHz, from the live
    channel (radio_table_stats), not the "auto" config. Radios switched off are
    left out, and so are access points that are offline (review 16-12-2026:
    an offline AP's last channel still counted)."""
    ch24 = {}
    for ap in _rows(devices):
        if not _is_access_point(ap) or not radio_is_on(ap, "ng") or row_offline(ap):
            continue
        for radio in _rows(ap.get("radio_table_stats")):
            if radio.get("radio") == "ng" and radio.get("channel"):
                ch24[str(radio["channel"])] = ch24.get(str(radio["channel"]), 0) + 1
    return ch24


# Review 16-12-2026: a neighbour's band, from the row's own radio or band
# field. These names follow stat/rogueap rows as other projects record them;
# no reply from this house's controller has been kept to check them against,
# so the channel number is the fallback when neither is there.
ROGUE_RADIO_BAND = {"ng": "24", "na": "5", "6e": "6",
                    "2g": "24", "5g": "5", "6g": "6", "2.4": "24", "5": "5", "6": "6"}


def rogue_band(row):
    """'24', '5' or '6' for one neighbour row, or None when it cannot be told."""
    for field in ("radio", "band"):
        band = ROGUE_RADIO_BAND.get(str(row.get(field) or "").strip().lower())
        if band:
            return band
    ch = _as_int(row.get("channel"), None)
    if ch is None or ch <= 0:
        return None
    return "24" if ch <= 14 else "5"


def rogue_counts(rows):
    """Neighbour counts from stat/rogueap rows. Each network (BSSID) counts
    once, however many of our access points hear it. by_ap holds, for each of
    our access points (the row's ap_mac), the 2.4 GHz networks it hears on each
    channel; it is empty when the rows do not say which AP heard them."""
    seen = {}
    by_ap = {}
    for r in rows:
        band = rogue_band(r)
        ch = _as_int(r.get("channel"), None)
        ident = str(r.get("bssid") or "").lower() or f"row{id(r)}"
        if band is None:
            continue
        seen.setdefault(ident, (band, ch))
        ap_mac = str(r.get("ap_mac") or "").lower()
        if ap_mac and band == "24" and ch:
            by_ap.setdefault(ap_mac, {}).setdefault(str(ch), set()).add(ident)
    ch24, n5, n6 = {}, 0, 0
    for band, ch in seen.values():
        if band == "24" and ch:
            ch24[str(ch)] = ch24.get(str(ch), 0) + 1
        elif band == "5":
            n5 += 1
        elif band == "6":
            n6 += 1
    return {"total": len(seen), "ch24": ch24, "n5": n5, "n6": n6,
            "by_ap": {ap: {c: len(b) for c, b in chans.items()} for ap, chans in by_ap.items()}}


def utilisation_average(samples, now, util, window=UTIL_WINDOW_SECONDS):
    """Add one reading to `samples` (a list of (epoch, percent), edited in place)
    and return the average over the last `window` seconds.

    Returns None until the readings span at least 60% of the window, so a
    plugin start or a newly seen band is not judged on a minute or two."""
    samples.append((now, util))
    samples[:] = [x for x in samples if x[0] > now - window]
    if samples[-1][0] - samples[0][0] < window * 0.6:
        return None
    return sum(x[1] for x in samples) / len(samples)


def utilisation_crossed(latched, util, threshold, margin=UTIL_REARM_MARGIN):
    """Return (fire, latched) for one band's utilisation (the window average).

    Fires once when the band goes over the threshold, then stays latched until
    it drops `margin` points below it."""
    if latched:
        return False, util >= threshold - margin
    if util > threshold:
        return True, True
    return False, False


def _as_float(value, default):
    """Coerce to float, returning default on blank/non-numeric input. Not a
    number and infinity count as unreadable too (review 16-12-2026: an update
    frequency of 'inf' stopped polling for good)."""
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        return default
    if number != number or number in (float("inf"), float("-inf")):
        return default
    return number


def _as_int(value, default):
    """Coerce to int, returning default on blank/non-numeric input.

    Review 16-12-2026: goes through float and rounds, so '70.5' or a
    controller's 12.0 is read rather than silently replaced by the default."""
    if isinstance(value, bool):
        return default
    number = _as_float(str(value).strip() if value is not None else None, None)
    if number is None:
        return default
    return int(round(number))


def _as_bool(value, default=False):
    """A tick box's value as a bool, so a string 'false' set by a script is
    False (review 16-12-2026). A dialog saves a real bool already."""
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    word = str(value).strip().lower()
    if word in ("true", "yes", "on", "1"):
        return True
    if word in ("false", "no", "off", "0"):
        return False
    return default


# Review 16-12-2026: the Configure dialog's number fields, each with its
# default and the range it may take. A value outside the range, or one that is
# not a whole number, is refused in the dialog and replaced (with a warning)
# when read from a saved file.
PREF_NUMBERS = {
    "updateFrequency":       (60, 30, 3600, "Update frequency", "seconds"),
    "utilWarnPct":           (70, 0, 100, "Utilisation warning threshold", "percent"),
    "satisfactionWarn":      (80, 0, 100, "Satisfaction warning threshold", ""),
    "awayMinutes":           (10, 2, 1440, "Away after", "minutes"),
    "apOfflineGraceMinutes": (3, 0, 1440, "Offline grace", "minutes"),
}


def pref_whole_number(value, low, high):
    """The setting as a whole number within [low, high], or None when it is
    not one (blank, text, a fraction, out of range)."""
    number = _as_float(str(value).strip() if value is not None else None, None)
    if number is None or number != int(number):
        return None
    number = int(number)
    return number if low <= number <= high else None


def speedtest_failed(word):
    """True when the controller's word for its last speed test says it failed.

    Measured on a UDR7 (26-11-2026, one value seen): "Error", sent with 0 down
    and 0 up. A blank or missing word is not a failure: an older controller
    sends none, and the figures are then all there is to go on.
    """
    low = str(word or "").strip().lower()
    return "error" in low or "fail" in low


# One run tests each internet port in turn. On the UDR7 the two tests were 20 to
# 74 seconds apart on six mornings (20 to 25-11-2026); ten minutes is well clear
# of that and well short of the next run, a day later.
SPEEDTEST_SAME_RUN_SECONDS = 600


def working_speedtest(rows, failed_at, window=SPEEDTEST_SAME_RUN_SECONDS):
    """The newest stored test that measured a speed and belongs with the
    failed one: it ran in the `window` seconds before it (the same run, on
    another internet port) or after it. None when there is no such test, and
    the failure then stands.

    rows are get_speedtests() rows; failed_at is epoch seconds. Returns
    {"down", "up", "time" (epoch seconds), "port"}.
    """
    best = None
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        down = _as_float(row.get("download_mbps"), 0.0)
        up = _as_float(row.get("upload_mbps"), 0.0)
        when = _as_float(row.get("time"), 0.0) / 1000.0
        if (down <= 0 and up <= 0) or when <= 0:
            continue
        if when < failed_at - window:
            continue
        if best is None or when > best["time"]:
            best = {"down": down, "up": up, "time": int(when),
                    "port": str(row.get("wan_networkgroup") or "")}
    return best


def clock_words(epoch, now=None):
    """An epoch time the way a person says it: "6:02am today", or
    "6:02am on 25 November" for another day. Blank when there is no time."""
    from datetime import datetime
    try:
        when = datetime.fromtimestamp(int(epoch))
    except (ValueError, TypeError, OverflowError, OSError):
        return ""
    if int(epoch) <= 0:
        return ""
    today = datetime.fromtimestamp(now).date() if now else datetime.now().date()
    hour = when.hour % 12 or 12
    clock = f"{hour}:{when.minute:02d}{'am' if when.hour < 12 else 'pm'}"
    if when.date() == today:
        return f"{clock} today"
    return f"{clock} on {when.day} {when.strftime('%B')}"

# UniFi device 'state' codes - 1 = connected/online. Anything else means the AP
# is adopted but not currently serving Wi-Fi; these are the labels we surface.
# Codes vary a little across firmware, so unmapped values fall back to a generic
# label rather than asserting a wrong cause.
_AP_STATE_UI = {0: "Offline", 1: "Connected", 2: "Pending adoption", 4: "Upgrading",
                5: "Provisioning", 6: "Heartbeat missed", 7: "Adopting",
                8: "Deleting", 9: "Adoption failed", 11: "Isolated"}

# UniFi client radio_proto -> Wi-Fi generation bucket (client-mix roll-up).
# a/b/g are the legacy standards that hog 2.4 GHz airtime; 'b' is the worst.
WIFI_GEN = {"be": "7", "ax": "6", "ac": "5", "n": "4", "ng": "4", "na": "4",
            "g": "legacy", "a": "legacy", "b": "legacy"}

# UniFi radio identifiers -> friendly band labels.
RADIO_BAND = {"ng": "24", "na": "5", "6e": "6"}
# Client records report the radio they're on as ng/na/6e - map to a UI band label.
CLIENT_BAND_UI = {"ng": "2.4", "na": "5", "6e": "6"}


def control_states(row):
    """v0.14.0: the light and enabled settings of a switch or access point,
    when its row carries them (led_override: on, off or default; disabled)."""
    out = []
    if not isinstance(row, dict):
        return out
    if "led_override" in row:
        word = str(row.get("led_override") or "default").strip().lower()
        out.append({"key": "ledOverride", "value": word if word in ("on", "off") else "default"})
    if isinstance(row.get("disabled"), bool):
        out.append({"key": "deviceDisabled", "value": row["disabled"]})
    return out


def client_detail_states(row, devices_by_mac=None):
    """v0.14.0: the fuller client states from one stat/sta row: address,
    hostname, connected since, receive and transmit rates, and for a wired
    client its switch and port. A field the row does not carry is left out, so
    the state keeps its last reading. Field names from aiounifi's recorded
    WIRED_CLIENT and WIRELESS_CLIENT rows (MIT): ip, hostname, assoc_time /
    latest_assoc_time (epoch seconds), uptime (seconds connected), rx_rate and
    tx_rate (kb/s, Wi-Fi only), wired_rate_mbps (a wired client's link speed),
    sw_mac and sw_port."""
    from datetime import datetime
    out = []
    if not isinstance(row, dict):
        return out
    out.append({"key": "ipAddress", "value": str(row.get("ip") or "")})
    out.append({"key": "hostname", "value": str(row.get("hostname") or "")})
    since = _as_int(row.get("latest_assoc_time") or row.get("assoc_time"), None)
    if since and since > 0:
        try:
            out.append({"key": "connectedSince",
                        "value": datetime.fromtimestamp(since).strftime("%Y-%m-%d %H:%M")})
            out.append({"key": "connectedSinceEpoch", "value": since})
        except (OverflowError, OSError, ValueError):
            pass
    up = _as_int(row.get("uptime"), None)
    if up is not None and up >= 0:
        out.append({"key": "connectedSeconds", "value": up})
    wired = bool(row.get("is_wired"))
    if wired:
        # A wired client's row gives its cable's link speed, not a receive and
        # transmit rate, so that is what is shown.
        rate = _as_int(row.get("wired_rate_mbps"), None)
        if rate is not None and rate > 0:
            out.append({"key": "linkRateMbps", "value": rate})
        sw_mac = str(row.get("sw_mac") or "")
        sw_row = (devices_by_mac or {}).get(sw_mac) or {}
        out.append({"key": "switchName", "value": str(sw_row.get("name") or sw_row.get("model")
                                                       or sw_mac)})
        port = _as_int(row.get("sw_port"), None)
        out.append({"key": "switchPort", "value": port if port is not None else 0})
    else:
        for key, field in (("rxRateKbps", "rx_rate"), ("txRateKbps", "tx_rate")):
            value = _as_int(row.get(field), None)
            if value is not None and value >= 0:
                out.append({"key": key, "value": value})
        out.append({"key": "switchName", "value": ""})
        out.append({"key": "switchPort", "value": 0})
    return out


def _is_access_point(data):
    """True when this stat/device entry is an access point. Keyed off the
    controller's own is_access_point flag, with a legacy 'uap' fallback. This
    catches Wi-Fi-capable consoles such as the UDR/UDM - controller type 'udm',
    NOT 'uap' - which broadcast Wi-Fi and report is_access_point=True. Pure
    gateways and switches (usw) report is_access_point False/None and are
    correctly excluded."""
    return bool(data.get("is_access_point")) or data.get("type") == "uap"


# Consecutive successful polls an AP must be absent from the controller's device
# list before its Indigo device is auto-removed - guards against a single odd
# controller response deleting a device. Forgotten/un-adopted APs leave the
# list entirely; merely offline APs stay in it (state 0), so are never reaped.
AP_REMOVE_GRACE_POLLS = 3
# Review 16-12-2026: and for at least this long, as checks can come seconds
# apart (a refresh asked for, a setting saved), so three of them prove little.
AP_REMOVE_GRACE_SECONDS = 1800


def ap_summary(ng_stats, ng_cfg, issue_count):
    """The access point's one-line summary, built only from the parts the
    controller sent, in ASCII (review 16-12-2026: a missing part read '?' and
    a warning sign marked the issues)."""
    if not ng_stats and not ng_cfg:
        parts = ["No 2.4 GHz radio"]
    else:
        parts = []
        chan = ng_stats.get("channel") or ng_cfg.get("channel")
        if chan:
            parts.append(f"ch{chan}")
        width = _as_int(ng_cfg.get("ht"), None)
        if width:
            parts.append(f"{width}MHz")
        util = _as_float(ng_stats.get("cu_total"), None)
        if util is not None:
            parts.append(f"{round(util)}%")
        parts = ["2.4: " + " ".join(parts)] if parts else ["2.4 GHz: no reading"]
    if issue_count:
        parts.append(f"{issue_count} setting{'s' if issue_count != 1 else ''} to check")
    return ", ".join(parts)


def client_home_summary(wired, signal, sat, ap_name):
    """A connected client's summary, from the parts the controller sent
    (review 16-12-2026: a wired client read 'NonedBm sat=None')."""
    if wired:
        return "Home, on a cable"
    parts = ["Home"]
    if signal is not None:
        parts.append(f"{signal} dBm")
    if sat is not None and sat >= 0:
        parts.append(f"satisfaction {sat}")
    if ap_name:
        parts.append(f"on {ap_name}")
    return ", ".join(parts)


def client_away_summary(verdict, minutes, geo_home):
    """An unconnected client's summary, in words."""
    if minutes >= 9999:
        gone = "not seen since the plugin started"
    else:
        gone = f"off the network for {minutes} minute{'s' if minutes != 1 else ''}"
    if verdict == "away":
        return f"Away, {gone}"
    if geo_home:
        return f"Home by the geofence, {gone}"
    return f"Home, {gone}"


def secs_to_ui(seconds):
    seconds = int(seconds or 0)
    d, rem = divmod(seconds, 86400)
    h, rem = divmod(rem, 3600)
    m, _ = divmod(rem, 60)
    return f"{d}d {h:02}:{m:02}"



# UniFi's `model` field is a short internal code, and several of them are
# actively misleading: **U7LT is the UAP-AC-Lite**, not a WiFi 7 anything. The
# "U7" there is an old chipset-generation prefix from the AC era and has nothing
# to do with WiFi 7. Reading the raw code cost a wrong call on 28-08-2026, when
# the Garage AP - correctly NAMED UAP-AC-Lite - was reported as a U7LT and the
# name written off as a leftover. It was the code that was misleading.
# Unknown codes fall through unchanged rather than being guessed at.
_AP_MODEL_NAMES = {
    "U7LT":    "UAP-AC-Lite",
    "U7LR":    "UAP-AC-LR",
    "U7PG2":   "UAP-AC-Pro",
    "U7NHD":   "UAP-nanoHD",
    "UALR6":   "U6-LR",
    "UALR6v2": "U6-LR (v2)",
    "UAL6":    "U6-Lite",
    "U6M":     "U6-Mesh",
    "U7PRO":   "U7 Pro",
    "U7PW":    "U7 Pro Wall",
    "UAPA6A5": "U7 In-Wall",
    "UDR":     "Dream Router",
    "UDM":     "Dream Machine",
    "UDMPRO":  "Dream Machine Pro",
}


def ap_model_name(code):
    """Human name for a UniFi model code, or the code itself if unrecognised.

    Never guesses. An unknown code is returned verbatim so it is obvious it
    needs adding, rather than being quietly rendered as something plausible.
    """
    code = str(code or "").strip()
    return _AP_MODEL_NAMES.get(code, code)


class Plugin(event_hooks.EventStreamMixin, indigo.PluginBase):
    # v0.11.0: one plugin instance runs, so class-level locks are its own.
    # Each controller has its own session lock (_session_lock_for), so a
    # controller that is slow to sign in holds up nobody else's. _hold_lock:
    # arming and clearing the sign-in wait, never held across the network.
    # Taken in that order (a session lock, then _hold_lock), never the reverse.
    _locks_guard = threading.Lock()
    _hold_lock = threading.RLock()


    def __init__(self, pluginId, pluginDisplayName, pluginVersion, pluginPrefs):
        super().__init__(pluginId, pluginDisplayName, pluginVersion, pluginPrefs)

        if install_timestamp_filter:
            install_timestamp_filter(self, enabled=True)
        # v0.8.0: the Log level setting was saved but never read.
        self._apply_log_level(pluginPrefs.get("logLevel", "20"))

        # Presence (v0.3.0): away_minutes is how long a tracked client is off
        # the network before it flips to away; home is instant. AP offline
        # debounce (v0.5.1): ap_offline_grace_secs is how long an AP or switch
        # must be non-connected before onState flips to Offline. Both are read
        # with the other settings by _read_settings.
        self._read_settings(pluginPrefs)

        self.controllers = {}      # controllerDevId -> cache dict
        self.ap_devices = {}       # apDevId -> controllerDevId
        self.switch_devices = {}   # switchDevId -> controllerDevId (v0.12.0)
        self.port_devices = {}     # portDevId -> controllerDevId (v0.12.0)
        self.client_cmd_at = {}    # (mac, kind) -> epoch of the last client command
        self._unproven_said = {}   # kind -> True once its UNPROVEN_WORDS line is logged
        self.client_devices = {}   # clientDevId -> controllerDevId
        self.client_last_seen = {} # clientDevId -> epoch of last sighting
        # Geofence fusion (v0.6.0): geofenceDevId -> set(clientDevId) so a
        # HomeKit leave/arrive flip re-evaluates presence within seconds
        # rather than waiting for the next controller poll.
        self.geofence_watch = {}
        self.event_triggers = {}   # triggerId -> trigger
        self._alert_times = {}     # alert-key -> last-sent epoch (Pushover debounce)
        self.next_update = 0.0
        # v0.11.0: Power Cycle PoE Port. (mac, port) -> request record being
        # watched, and (mac, port) -> epochs of requests in the last 24 hours.
        self.poe_checks = {}
        self.poe_requests = {}
        self.poe_refused_at = {}

    def _read_settings(self, prefs):
        """Read the Configure dialog's settings into attributes. A number that
        is not a whole number in its range is replaced by its default, with a
        warning naming it (review 16-12-2026: it used to be swapped silently)."""
        values = {}
        for key, (default, low, high, words, unit) in PREF_NUMBERS.items():
            raw = prefs.get(key, default)
            number = pref_whole_number(raw, low, high)
            if number is None:
                number = default
                if str(raw if raw is not None else "").strip() != "":
                    self.logger.warning(
                        f"The {words} setting reads \"{raw}\", which is not a whole number "
                        f"from {low} to {high}, so {default}{' ' + unit if unit else ''} is "
                        f"used. Open Plugins > UniFi Health > Configure to put it right.")
            values[key] = number
        self.update_frequency = float(values["updateFrequency"])
        self.util_warn = values["utilWarnPct"]
        self.sat_warn = values["satisfactionWarn"]
        self.away_minutes = values["awayMinutes"]
        self.ap_offline_grace_secs = values["apOfflineGraceMinutes"] * 60
        self.pushover_alerts = _as_bool(prefs.get("pushoverAlerts", False))
        # v0.14.0: Never change the network. Every session asks this before
        # each write (UniFiSession.writes_allowed), so a change takes effect
        # at once, with no restart.
        self.never_change = _as_bool(prefs.get("neverChangeNetwork", False), False)

    def validatePrefsConfigUi(self, valuesDict):
        """Review 16-12-2026: refuse a number setting that is not a whole
        number in its range, rather than replace it with the default without
        a word. The cleaned values are written back."""
        errors = indigo.Dict()
        for key, (default, low, high, words, unit) in PREF_NUMBERS.items():
            number = pref_whole_number(valuesDict.get(key, default), low, high)
            if number is None:
                errors[key] = (f"{words} must be a whole number from {low} to {high}"
                               f"{' ' + unit if unit else ''}.")
            else:
                valuesDict[key] = str(number)
        if errors:
            errors["showAlertText"] = ("Some settings are not whole numbers in their range. "
                                       "The fields in red say what each one takes.")
            return (False, valuesDict, errors)
        return (True, valuesDict)

    def _apply_log_level(self, value):
        """Set the Event Log level from the Log level setting (10/20/30/40).
        Anything else falls back to Info rather than failing the start."""
        level = _as_int(value, 20)
        if level not in (10, 20, 30, 40):
            level = 20
        try:
            self.indigo_log_handler.setLevel(level)
        except Exception as err:
            self.logger.debug(f"log level {level} not applied: {err}")
        return level

    # -- Lifecycle ---------------------------------------------------------

    def startup(self):
        self.logger.info(f"Starting UniFi Health {PLUGIN_VERSION}")
        # Geofence fusion (v0.6.0): watch for geofence-switch flips so a
        # HomeKit leave/arrive lands in seconds. deviceUpdated has the
        # mandatory own-plugin loop guard.
        indigo.devices.subscribeToChanges()
        folder_id = self._ensure_folder()
        if folder_id:
            for dev in indigo.devices.iter("self"):
                if dev.folderId != folder_id:
                    try:
                        indigo.device.moveToFolder(dev, value=folder_id)
                    except Exception as err:
                        self.logger.error(f"{dev.name}: move to folder failed: {err}")

        # auto-create a controller from stored credentials if there isn't one yet
        controllers = [d for d in indigo.devices.iter("self") if d.deviceTypeId == "unifiController"]
        if not controllers and self._have_creds():
            try:
                indigo.device.create(protocol=indigo.kProtocol.Plugin, name="UniFi Controller",
                                     deviceTypeId="unifiController", folder=folder_id, props={})
                self.logger.info("Auto-created UniFi Controller from stored credentials")
            except Exception as err:
                self.logger.error(f"auto-create controller failed: {err}")
        elif not controllers:
            self.logger.info("There is no UniFi Controller device yet. Add one, or set "
                             "UNIFI_HOST and either UNIFI_API_KEY or UNIFI_USERNAME and "
                             "UNIFI_PASSWORD in IndigoSecrets.py.")
        self._load_limits()

    def shutdown(self):
        """Save the PoE and client command limits, so a restart does not reset
        them (review 16-12-2026). v0.15.0: the limits first, then the event
        stream listeners are told to stop and waited for."""
        self._save_limits()
        self._event_stream_stop_all()

    def _have_creds(self):
        """True only when IndigoSecrets.py supplies a complete credential set:
        the host and either a username and password or (v0.13.0) an API key.
        Used to decide whether to auto-create the controller at startup."""
        return bool(UNIFI_HOST and ((UNIFI_USERNAME and UNIFI_PASSWORD) or UNIFI_API_KEY))

    def _ensure_folder(self):
        """Return the 'UniFi Health' device folder id, creating it if needed."""
        try:
            for folder in indigo.devices.folders:
                if folder.name == FOLDER_NAME:
                    return folder.id
            return indigo.devices.folder.create(FOLDER_NAME).id
        except Exception as err:
            self.logger.error(f"device folder '{FOLDER_NAME}' create/find failed: {err}")
            return 0

    def runConcurrentThread(self):
        # Failure isolation (v0.6.2): the WHOLE per-tick body is wrapped so a
        # transient failure (e.g. the controller taking >8s to answer - seen
        # live 14-Jul-2026 as a Read timed out that killed this thread) logs
        # and skips the cycle instead of taking the loop down. First failure
        # warns; a continuing outage stays quiet until recovery is logged.
        poll_failures = 0
        try:
            while True:
                now = self._now()
                if now >= self.next_update:
                    self.next_update = now + self.update_frequency
                    try:
                        self._poll_cycle()
                        if poll_failures:
                            self.logger.info(
                                f"controller poll recovered after {poll_failures} failed cycle(s)")
                            poll_failures = 0
                    except self.StopThread:
                        raise
                    except Exception as err:
                        poll_failures += 1
                        if poll_failures == 1:
                            self.logger.warning(
                                f"controller poll failed (will keep retrying quietly): {err}")
                        else:
                            self.logger.debug(f"controller poll failed x{poll_failures}: {err}")
                # v0.15.0: the same 2 second wait, with the controller's live
                # event stream looked at four times in it.
                self._events_between_polls(2.0)
        except self.StopThread:
            pass

    # -- Command limits kept across a restart (review 16-12-2026) ----------

    LIMITS_KEEP_SECONDS = 24 * 3600

    def _limits_path(self):
        """The file the command limits are kept in, in the plugin's own
        Preferences folder, or '' when Indigo does not say where that is."""
        try:
            base = indigo.server.getInstallFolderPath()
        except Exception:
            return ""
        if not isinstance(base, str) or not base:
            return ""
        return _os.path.join(base, "Preferences", "Plugins",
                             f"{getattr(self, 'pluginId', 'com.clives.indigoplugin.unifihealth')}"
                             f".limits.json")

    def _limits_snapshot(self):
        """The PoE and client command limits as plain JSON, newer than a day."""
        now = self._now()
        keep = self.LIMITS_KEEP_SECONDS

        def fresh(t):
            return isinstance(t, (int, float)) and now - t < keep

        return {
            "poe_requests": [[k[0], k[1], [t for t in v if fresh(t)]]
                             for k, v in (getattr(self, "poe_requests", None) or {}).items()
                             if isinstance(k, tuple) and len(k) == 2
                             and any(fresh(t) for t in (v or []))],
            "poe_refused_at": [[k[0], k[1], v]
                               for k, v in (getattr(self, "poe_refused_at", None) or {}).items()
                               if isinstance(k, tuple) and len(k) == 2 and fresh(v)],
            "client_cmd_at": [[k[0], k[1], v]
                              for k, v in self._reg("client_cmd_at").items()
                              if isinstance(k, tuple) and len(k) == 2 and fresh(v)],
        }

    def _save_limits(self):
        """Write the limits when they changed since the last write. A failure
        is logged at debug: the limits still hold for this run."""
        path = self._limits_path()
        if not path:
            return
        try:
            text = json.dumps(self._limits_snapshot(), sort_keys=True)
            if text == self.__dict__.get("_limits_written"):
                return
            _os.makedirs(_os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            _os.replace(tmp, path)
            self._limits_written = text
        except Exception as err:
            self.logger.debug(f"command limits not saved ({err})")

    def _load_limits(self):
        """Read the limits saved by the last run, keeping only the last day."""
        path = self._limits_path()
        if not path or not _os.path.exists(path):
            return
        try:
            with open(path, encoding="utf-8") as f:
                saved = json.load(f)
        except Exception as err:
            self.logger.debug(f"command limits not read ({err})")
            return
        if not isinstance(saved, dict):
            return
        now = self._now()
        keep = self.LIMITS_KEEP_SECONDS

        def fresh(t):
            return isinstance(t, (int, float)) and not isinstance(t, bool) and now - t < keep

        requests = getattr(self, "poe_requests", None)
        if requests is None:
            requests = self.poe_requests = {}
        refused = getattr(self, "poe_refused_at", None)
        if refused is None:
            refused = self.poe_refused_at = {}
        commands = self._reg("client_cmd_at")
        for entry in saved.get("poe_requests") or []:
            if isinstance(entry, list) and len(entry) == 3 and isinstance(entry[2], list):
                key = (str(entry[0]), entry[1])
                times = [t for t in entry[2] if fresh(t)]
                if times:
                    requests[key] = sorted(set(requests.get(key, []) + times))
        for name, store in (("poe_refused_at", refused), ("client_cmd_at", commands)):
            for entry in saved.get(name) or []:
                if isinstance(entry, list) and len(entry) == 3 and fresh(entry[2]):
                    key = (str(entry[0]), entry[1])
                    store[key] = max(store.get(key, 0), entry[2])

    def _poll_cycle(self):
        """One check: every controller, then the APs and clients whose
        controller answered. v0.8.0: a controller that did not answer leaves
        its devices as they were, rather than re-reading its last answer (which
        would mark every phone as just seen, so no-one ever went away).

        Review 16-12-2026: every controller, AP, client, switch and port is
        guarded on its own, so one odd row cannot stop the rest of the check
        (it used to end the cycle with one quiet warning, every cycle)."""
        for controller_id in list(self.controllers):
            self._guarded("controller", controller_id, self._poll_controller)
        for registry, kind, update in (
                (self.ap_devices, "access point", self._update_ap),
                (self.client_devices, "WiFi Client", self._update_client),
                (self._reg("switch_devices"), "switch", self._update_switch),
                (self._reg("gateway_devices"), "gateway", self._update_gateway),
                (self._reg("port_devices"), "port", self._update_port)):
            for dev_id in list(registry):
                controller_id = registry.get(dev_id)
                if controller_id not in self.controllers:
                    self._say_unbound(dev_id, kind, controller_id)
                    continue
                if not self._controller_answered(controller_id):
                    continue
                self._guarded(kind, dev_id, update)
        try:
            self._check_poe_cycles()
        except Exception as err:
            if self._is_stop(err):
                raise
            self.logger.debug(f"PoE checks: {err}")
        self._save_limits()

    def _is_stop(self, err):
        """True for Indigo's StopThread, which must always go up."""
        stop = getattr(self, "StopThread", None)
        return isinstance(stop, type) and isinstance(err, stop)

    def _guarded(self, kind, dev_id, update):
        """Run one device's update. An error logs one WARNING for each kind of
        device and error, then debug lines, so a bad row is not logged on every
        poll, and the rest of the check carries on. The device is fetched inside
        the guard, so one deleted under the poll is skipped too."""
        try:
            update(indigo.devices[dev_id])
        except Exception as err:
            if self._is_stop(err):
                raise
            said = self._reg("_update_error_said")
            key = (kind, type(err).__name__)
            if key not in said:
                said[key] = True
                self.logger.warning(f"A {kind} device could not be updated "
                                    f"({type(err).__name__}: {err}). The rest of the check "
                                    f"carries on. This is logged once; later ones go to "
                                    f"the debug log.")
                self.logger.debug(f"Where the {kind} update failed:", exc_info=True)
            else:
                self.logger.debug(f"{kind} {dev_id}: {type(err).__name__}: {err}")

    def _say_unbound(self, dev_id, kind, controller_id):
        """Review 16-12-2026: a device whose controller is not running (deleted,
        or switched off) is skipped by every check. Say so once per run, from
        the second check that finds it, so a controller still starting up is
        not reported."""
        said = self._reg("_unbound_said")
        seen = said.get(dev_id)
        count = seen[1] + 1 if isinstance(seen, tuple) and seen[0] == controller_id else 1
        said[dev_id] = (controller_id, count)
        if count != 2:
            return
        try:
            name = indigo.devices[dev_id].name
        except Exception:
            name = f"device {dev_id}"
        self.logger.warning(f"{name}: its UniFi controller device is not running or no "
                            f"longer exists, so this {kind} is not being updated. Open the "
                            f"device and choose the controller again.")

    def _reg(self, name):
        """One of the v0.12.0 registries, made on first use, so a plugin object
        built without __init__ (a test's) still has it."""
        return self.__dict__.setdefault(name, {})

    def _note_unproven(self, kind):
        """Log once per plugin run that this part is built from the documents
        and not yet proven, and ask for a report."""
        said = self._reg("_unproven_said")
        if said.get(kind) or kind not in UNPROVEN_WORDS:
            return
        said[kind] = True
        self.logger.info(UNPROVEN_WORDS[kind])

    def _controller_answered(self, controller_id):
        cache = self.controllers.get(controller_id)
        return bool(cache and cache.get("poll_ok"))

    @staticmethod
    def _indigo_device(dev_id):
        """One Indigo device by id, for event_hooks (which does not import
        indigo). Raises when there is none."""
        return indigo.devices[dev_id]

    @staticmethod
    def _now():
        import time
        return time.time()

    def deviceStartComm(self, device):
        self.logger.debug(f"deviceStartComm: {device.name}")
        if device.deviceTypeId == "unifiController":
            self.controllers[device.id] = {"session": None, "devices_by_mac": {},
                                           "clients_by_mac": {}, "ch24": {}, "ap_uptime": {},
                                           "ap_missing": {}, "rf24": {}, "ap_off_since": {}}
            # Register states added since this controller device was created
            # (e.g. the v0.5.0 WAN / client-mix / RF states) so the next poll
            # can write them on an existing device without delete+recreate.
            try:
                device.stateListOrDisplayStateIdChanged()
            except Exception as err:
                self.logger.debug(f"stateListOrDisplayStateIdChanged({device.name}): {err}")
            self._keep_churn_out_of_sql_logger(device)
            self._event_stream_start(device)   # v0.15.0: the live event stream
            self.next_update = 0.0
        elif device.deviceTypeId == "unifiAP":
            self.ap_devices[device.id] = self._bound_controller(device)
            self._offer_status_request(device)
            # Register any states added since this device was created (e.g.
            # clientsJson in 0.2.0) so the next poll can write them.
            try:
                device.stateListOrDisplayStateIdChanged()
            except Exception as err:
                self.logger.debug(f"stateListOrDisplayStateIdChanged({device.name}): {err}")
            self._keep_churn_out_of_sql_logger(device)
            self.next_update = 0.0
        elif device.deviceTypeId == "unifiGateway":
            # v0.14.0. The marker is a state a poll always fills.
            first = not device.states.get("gwState")
            self._reg("gateway_devices")[device.id] = self._bound_controller(device)
            self._offer_status_request(device)
            try:
                device.stateListOrDisplayStateIdChanged()
            except Exception as err:
                self.logger.debug(f"stateListOrDisplayStateIdChanged({device.name}): {err}")
            self._keep_churn_out_of_sql_logger(device)
            if first:
                self._note_unproven("gateway")
            self.next_update = 0.0
        elif device.deviceTypeId in ("unifiSwitch", "unifiPort"):
            # v0.12.0. The marker is a state a poll always fills, so a device
            # that has never been polled is the first of its kind, and says so.
            first = not (device.states.get("swState") if device.deviceTypeId == "unifiSwitch"
                         else device.states.get("linkState"))
            registry = self._reg("switch_devices" if device.deviceTypeId == "unifiSwitch"
                                 else "port_devices")
            registry[device.id] = self._bound_controller(device)
            self._offer_status_request(device)
            try:
                device.stateListOrDisplayStateIdChanged()
            except Exception as err:
                self.logger.debug(f"stateListOrDisplayStateIdChanged({device.name}): {err}")
            self._keep_churn_out_of_sql_logger(device)
            if device.deviceTypeId == "unifiPort":
                self._forget_old_port_link(device)
            if first:
                self._note_unproven("switch" if device.deviceTypeId == "unifiSwitch" else "port")
            self.next_update = 0.0
        elif device.deviceTypeId == "unifiClient":
            self._reg("geo_vouched").pop(device.id, None)   # the pairing may have changed
            self.client_devices[device.id] = self._bound_controller(device)
            self._offer_status_request(device)
            # Register the presence states added in 0.3.0 on devices created
            # earlier, then seed last-seen from the persisted epoch so a
            # restart doesn't flap presence.
            try:
                device.stateListOrDisplayStateIdChanged()
                device = indigo.devices[device.id]   # re-fetch - local copy is stale
            except Exception as err:
                self.logger.debug(f"state refresh ({device.name}): {err}")
            self._keep_churn_out_of_sql_logger(device)
            seen = _as_int(device.states.get("lastSeenEpoch"), 0)
            if seen:
                self.client_last_seen[device.id] = float(seen)
            if "presence" in device.states and not device.states.get("presence"):
                device.updateStateOnServer("presence", "away")
            # Geofence fusion (v0.6.0): map the optional geofence switch to
            # this client so deviceUpdated can react to a flip immediately.
            geo_id = _as_int(device.pluginProps.get("geofence_device"), 0)
            if geo_id:
                self.geofence_watch.setdefault(geo_id, set()).add(device.id)
                self.logger.info(f"{device.name}: geofence fusion active (device {geo_id})")
            self.next_update = 0.0

    def _bound_controller(self, device):
        """The controller device id this device uses. Review 16-12-2026: when
        the stored id is not a UniFi Controller device (it was deleted and made
        again) and there is exactly one, the device is pointed at that one and
        the log says so. Otherwise the id stands, and the poll says once that
        the device is not being updated."""
        stored = _as_int(device.pluginProps.get("unifi_controller"), 0)
        try:
            controllers = [d for d in indigo.devices.iter("self")
                           if d.deviceTypeId == "unifiController"]
        except Exception:
            return stored
        if any(d.id == stored for d in controllers) or len(controllers) != 1:
            return stored
        only = controllers[0]
        try:
            props = device.pluginProps
            props["unifi_controller"] = str(only.id)
            device.replacePluginPropsOnServer(props)
            self.logger.info(f"{device.name}: its UniFi controller device no longer exists, "
                             f"so it now uses {only.name}, the only one there is.")
        except Exception as err:
            self.logger.debug(f"{device.name}: controller not re-chosen ({err})")
            return stored
        return only.id

    def _offer_status_request(self, device):
        """Review 16-12-2026: Send Status Request checks the controller at
        once, so these devices offer it. Devices made before this stored the
        prop as false; it is put right once, and only when it differs. The
        device is read again first, so a controller just re-chosen above is
        not written back over."""
        try:
            device = indigo.devices[device.id]
        except Exception:
            pass
        try:
            props = device.pluginProps
            if props.get("SupportsStatusRequest") is True:
                return
            props["SupportsStatusRequest"] = True
            device.replacePluginPropsOnServer(props)
        except Exception as err:
            self.logger.debug(f"{device.name}: status request not switched on ({err})")

    def deviceStopComm(self, device):
        self.logger.debug(f"deviceStopComm: {device.name}")
        if device.deviceTypeId == "unifiController":
            self._event_stream_stop(device.id)   # v0.15.0, before the session it borrows
            cache = self.controllers.pop(device.id, None)
            if cache and cache.get("session"):
                cache["session"].close()
        elif device.deviceTypeId == "unifiAP":
            self.ap_devices.pop(device.id, None)
        elif device.deviceTypeId == "unifiSwitch":
            self._reg("switch_devices").pop(device.id, None)
        elif device.deviceTypeId == "unifiGateway":
            self._reg("gateway_devices").pop(device.id, None)
        elif device.deviceTypeId == "unifiPort":
            self._reg("port_devices").pop(device.id, None)
        elif device.deviceTypeId == "unifiClient":
            self.client_devices.pop(device.id, None)
            for watchers in self.geofence_watch.values():
                watchers.discard(device.id)

    @staticmethod
    def didDeviceCommPropertyChange(orig_dev, new_dev):
        # Restart comm only when the controller binding, target MAC,
        # geofence pairing or TLS setting changes. v0.9.1: ssl_verify added,
        # so a changed Verify SSL builds a fresh session (it was only read
        # when the session was first made).
        keys = ("address", "port", "username", "password", "api_key", "ssl_verify",
                "unifi_controller", "geofence_device", "portIdx", "site")
        return any(orig_dev.pluginProps.get(k) != new_dev.pluginProps.get(k) for k in keys)

    # -- Geofence fusion (v0.6.0) -------------------------------------------
    # A geofence switch is any Indigo on/off device flipped by the phone's
    # HomeKit leave/arrive automations (via HomeKitLink-Siri). ON = inside
    # the home zone. We subscribe to device changes so a flip re-evaluates
    # presence within seconds instead of waiting for the next poll.

    def deviceUpdated(self, orig_dev, new_dev):
        super().deviceUpdated(orig_dev, new_dev)
        # Geofence fast-path BEFORE the own-plugin guard: since v0.6.1 the
        # geofence switch is one of OUR devices (geofenceSwitch type). This is
        # loop-safe because the watched set (geofence switches) and the
        # written set (unifiClient presence devices) are disjoint -
        # _update_client never writes a geofence switch, and client-device
        # updates fall through to the guard below.
        watchers = self.geofence_watch.get(new_dev.id)
        # Compare readings, not on/off: a switch that was unknown and now says
        # "away" is news, and during an outage only this path hears it.
        # One that was "off", lost its reading and says "off" again is not.
        before, after = self._geo_reading(orig_dev), self._geo_reading(new_dev)
        said_before = None
        if watchers:
            last_said = self._reg("geo_last_said")
            said_before = before if before is not None else last_said.get(new_dev.id)
            last_said[new_dev.id] = after if after is not None else said_before
        if watchers and before != after and not (after is False and said_before is False):
            for client_id in list(watchers):
                try:
                    if before:              # it read "on" right up to now
                        self._reg("geo_vouched")[client_id] = self._now()
                    self._update_client(indigo.devices[client_id], geofence_only=True)
                except Exception as err:
                    self.logger.debug(f"geofence fast-path update ({client_id}): {err}")
            return
        if new_dev.pluginId == self.pluginId:   # loop guard - ignore own devices
            return

    def actionControlDevice(self, action, dev):
        """Relay control for geofenceSwitch (v0.6.1): a pure status switch -
        on/off/toggle just set the native onOffState. HomeKit's leave/arrive
        automations land here via HomeKitLink-Siri."""
        if dev.deviceTypeId != "geofenceSwitch":
            return
        if action.deviceAction == indigo.kDeviceAction.TurnOn:
            new_state = True
        elif action.deviceAction == indigo.kDeviceAction.TurnOff:
            new_state = False
        elif action.deviceAction == indigo.kDeviceAction.Toggle:
            new_state = not bool(dev.onState)
        else:
            return   # RequestStatus etc. - nothing to ask; state is the truth
        dev.updateStateOnServer("onOffState", new_state)
        dev.updateStateImageOnServer(indigo.kStateImageSel.PowerOn if new_state
                                     else indigo.kStateImageSel.PowerOff)
        self.logger.info(f"{dev.name}: {'ON (inside home zone)' if new_state else 'OFF (left home zone)'}")

    @staticmethod
    def _geo_reading(geo):
        """True/False from a geofence switch; None when it has nothing to say:
        no on state, disabled in Indigo, or showing an error."""
        on = getattr(geo, "onState", None)
        if on is None or not getattr(geo, "enabled", True) or getattr(geo, "errorState", ""):
            return None
        return bool(on)

    def _geo_home_for(self, device):
        """True/False from the paired geofence switch; None when not configured
        or it has no reading. With the controller answering, None means
        Wi-Fi-only; without, the last verdict holds."""
        geo_id = _as_int(device.pluginProps.get("geofence_device"), 0)
        if not geo_id:
            return None
        try:
            return self._geo_reading(indigo.devices[geo_id])
        except Exception:
            return None

    def get_geofence_device_list(self, filter="", valuesDict=None, typeId="", targetId=0):
        """ConfigUI menu: on/off-capable devices that could act as a geofence
        switch - virtuals first (the expected case), then everything else."""
        items = [("0", "- none (Wi-Fi only) -")]
        own_switches, others = [], []
        for dev in indigo.devices:
            if dev.pluginId == self.pluginId:
                # our own Geofence Switch type is the expected choice; every
                # other own-plugin type (clients/APs) must never be pairable.
                if dev.deviceTypeId == "geofenceSwitch":
                    own_switches.append((str(dev.id), dev.name))
                continue
            if getattr(dev, "onState", None) is None:
                continue
            others.append((str(dev.id), dev.name))
        items += sorted(own_switches, key=lambda x: x[1].lower())
        items += sorted(others, key=lambda x: x[1].lower())
        return items

    def validateDeviceConfigUi(self, valuesDict, typeId, devId):
        """Block saving a Controller until it has a host, and a username and
        password or an API key, from IndigoSecrets.py and/or the dialog fields. 'Save without configuring'
        or Cancel let the user out either way, so they're never trapped."""
        if typeId in ("unifiSwitch", "unifiPort", "unifiGateway"):
            errors = self._validate_switch_or_port(valuesDict, typeId, devId)
            if errors:
                return (False, valuesDict, errors)
            return (True, valuesDict)
        if typeId in ("unifiAP", "unifiClient"):
            errors = self._validate_ap_or_client(valuesDict, typeId, devId)
            if errors:
                return (False, valuesDict, errors)
            return (True, valuesDict)
        if typeId != "unifiController" or valuesDict.get("configure_later", False):
            return (True, valuesDict)
        errors = indigo.Dict()
        # v0.12.0: an API key stands in for the username and password.
        has_key = bool(UNIFI_API_KEY or str(valuesDict.get("api_key", "")).strip())
        if not (UNIFI_HOST or valuesDict.get("address", "").strip()):
            errors["address"] = "Enter the controller IP/hostname: it is not set in IndigoSecrets.py."
        if not has_key and not (UNIFI_USERNAME or valuesDict.get("username", "").strip()):
            errors["username"] = ("Enter the UniFi username (or an API key): neither is in "
                                  "IndigoSecrets.py.")
        if not has_key and not (UNIFI_PASSWORD or valuesDict.get("password", "").strip()):
            errors["password"] = ("Enter the UniFi password (or an API key): neither is in "
                                  "IndigoSecrets.py.")
        if errors:
            errors["showAlertText"] = ("UniFi credentials are incomplete. Fill in the missing field(s), "
                                       "or tick 'Save without configuring', or click Cancel to discard.")
            return (False, valuesDict, errors)
        # v0.13.0 (review 16-12-2026): the address and port are cleaned and
        # checked here, so a slip is a field error, not an Unreachable status
        # with a Python error every minute.
        typed = str(valuesDict.get("address", "") or "")
        if typed.strip():
            cleaned = clean_host(typed)
            if not cleaned:
                errors["address"] = "Enter the controller's address, for example 192.168.1.1."
            elif cleaned != typed:
                valuesDict["address"] = cleaned
        try:
            clean_port(valuesDict.get("port", ""))
        except UniFiError:
            errors["port"] = "Enter a whole number from 1 to 65535, or leave it blank for 443."
        # v0.14.0: the Site, cleaned; blank is "default".
        try:
            valuesDict["site"] = clean_site(valuesDict.get("site", ""))
        except UniFiError:
            errors["site"] = ("Enter the site's short name as UniFi Network shows it in its "
                              "web address (letters, digits, - and _), or leave it as default.")
        if errors:
            errors["showAlertText"] = "Correct the highlighted field(s)."
            return (False, valuesDict, errors)
        return (True, valuesDict)

    def _validate_switch_or_port(self, valuesDict, typeId, devId):
        """v0.12.0: field errors for a UniFi Switch or UniFi Port dialog, {} when
        fine. The switch (and port) must be chosen from the controller's own
        list, and the same switch or port is never made twice."""
        errors = indigo.Dict()
        mac = str(valuesDict.get("address") or "").strip().lower()
        if not _as_int(valuesDict.get("unifi_controller"), 0):
            errors["unifi_controller"] = "Choose the UniFi controller."
        if mac in ("", POE_NO_DEVICE.lower()):
            errors["address"] = ("Choose the switch." if typeId == "unifiSwitch"
                                 else "Choose the gateway." if typeId == "unifiGateway"
                                 else "Choose the switch or gateway.")
        idx = None
        if typeId == "unifiPort":
            idx = poe_ports._as_int(valuesDict.get("portIdx"))
            if idx is None:
                errors["portIdx"] = "Choose the port."
        if not errors:
            for other in indigo.devices.iter("self"):
                if other.id == devId or other.deviceTypeId != typeId:
                    continue
                if str(other.address or "").lower() != mac:
                    continue
                if typeId == "unifiPort" and poe_ports._as_int(other.pluginProps.get("portIdx")) != idx:
                    continue
                errors["address"] = f"This is already a device: {other.name}."
                noun = {"unifiSwitch": "switch", "unifiGateway": "gateway"}.get(typeId, "port")
                errors["showAlertText"] = (f"There is already a device for this {noun}: "
                                           f"{other.name}.")
                break
        if errors and "showAlertText" not in errors:
            errors["showAlertText"] = "Fill in the missing field(s) from the lists."
        return errors

    def _validate_ap_or_client(self, valuesDict, typeId, devId):
        """Review 16-12-2026: field errors for an access point or WiFi Client
        dialog, {} when fine. A controller and a device from its list must be
        chosen, and the same MAC is never made twice as the same type."""
        errors = indigo.Dict()
        noun = "access point" if typeId == "unifiAP" else "client"
        mac = str(valuesDict.get("address") or "").strip().lower()
        if not _as_int(valuesDict.get("unifi_controller"), 0):
            errors["unifi_controller"] = "Choose the UniFi controller."
        if not re.fullmatch(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}", mac):
            errors["address"] = f"Choose the {noun} from the list."
        if not errors:
            for other in indigo.devices.iter("self"):
                if other.id == devId or other.deviceTypeId != typeId:
                    continue
                if str(other.address or "").lower() == mac:
                    errors["address"] = f"This is already a device: {other.name}."
                    errors["showAlertText"] = (f"There is already a device for this {noun}: "
                                               f"{other.name}.")
                    break
        if errors and "showAlertText" not in errors:
            errors["showAlertText"] = "Choose the controller and the " + noun + " from the lists."
        return errors

    # -- Credential resolution (IndigoSecrets -> device -> PluginConfig) -----

    def _resolve_creds(self, device):
        p = device.pluginProps
        host = UNIFI_HOST or p.get("address", "")
        user = UNIFI_USERNAME or p.get("username", "")
        pw = UNIFI_PASSWORD or p.get("password", "")
        port = p.get("port") or "443"
        verify = p.get("ssl_verify", False)
        return host, user, pw, port, verify

    def _resolve_api_key(self, device):
        """v0.12.0: the API key, IndigoSecrets.py first, then the device field.
        Kept apart from _resolve_creds so that tuple keeps its shape."""
        props = getattr(device, "pluginProps", None) or {}
        return str(UNIFI_API_KEY or props.get("api_key", "") or "").strip()

    def _session_lock_for(self, controller_id):
        """This controller's session lock, made on first use."""
        with self._locks_guard:
            locks = getattr(self, "_session_locks", None)
            if locks is None:
                locks = self._session_locks = {}
            return locks.setdefault(controller_id, threading.RLock())

    def _session_for(self, device):
        cache = self.controllers[device.id]
        # v0.11.0: one thread at a time makes a session for each controller.
        # The poll and an action that both find none would otherwise both sign
        # in; another controller's threads are not held up.
        with self._session_lock_for(device.id):
            if cache["session"] is None:
                if self._hold_left(cache):
                    raise UniFiSignInHeld()
                host, user, pw, port, verify = self._resolve_creds(device)
                key = self._resolve_api_key(device)
                if not host or not ((user and pw) or key):
                    raise UniFiError("no credentials are set: put UNIFI_* in IndigoSecrets.py or "
                                     "fill in the controller device's settings")
                kwargs = {"api_key": key} if key else {}
                site = self._site_of(device)
                if site != "default":
                    self._note_unproven("site")
                session = UniFiSession(host, user, pw, port=port, verify=verify, logger=self.logger,
                                       read_timeout=CONTROLLER_READ_TIMEOUT, site=site, **kwargs)
                # v0.14.0: Never change the network, asked before every write.
                session.writes_allowed = lambda: not self._never_change()
                # v0.11.0: the session asks before every sign-in, including the
                # one after a 401 in the middle of a poll, so nothing signs in
                # while a refused sign-in is being waited out, and it arms that
                # wait itself, before any other thread can try (_arm_hold).
                session.sign_in_allowed = lambda: not self._hold_left(cache)
                session.on_refused = lambda err: self._arm_hold(cache)
                cache["session"] = session
                session.login()
                if key:
                    self._say_key_outcome(device, session)
            return cache["session"]

    def _never_change(self):
        """True while the plugin's Never change the network setting is on."""
        return bool(self.__dict__.get("never_change", False))

    @staticmethod
    def _site_of(device):
        """v0.14.0: the controller device's Site, cleaned ("default" when
        blank). A site the paths cannot carry raises UniFiError."""
        props = getattr(device, "pluginProps", None) or {}
        return clean_site(props.get("site", ""))

    def _say_key_outcome(self, device, session):
        """One Event Log line the first time an API key is used in a run: how
        the controller took it. Nothing when a key is not set. v0.13.0: once a
        run for each controller and outcome, not again after every outage."""
        self._note_unproven("apikey")
        how = getattr(session, "auth_used", "")
        said = self._reg("key_outcome_said")
        if not how or said.get(device.id) == how:
            return
        said[device.id] = how
        if how == "API key":
            self.logger.info(f"{device.name}: signed in with the API key.")
        elif getattr(session, "auth_used", ""):
            self.logger.info(f"{device.name}: the controller did not take the API key for "
                             f"these requests, so the plugin signed in with the username and "
                             f"password instead.")

    def _hold_left(self, cache):
        """'' when sign-ins may be tried, else the wait left, in words."""
        left = cache.get("login_hold_until", 0) - self._now()
        return minutes_text(max(60, left)) if left > 0 else ""

    def _refused_words(self, controller, cache):
        """Why nothing may be sent to this controller while a refused sign-in
        is waited out, or '' when it may."""
        left = self._hold_left(cache)
        if not left:
            return ""
        return (f"{controller.name} is refusing sign-ins for now. The plugin tries again "
                f"in {left}")

    # -- Controller poll -> cache --------------------------------------------

    NOT_CONFIGURED_STATUS = "Not configured"

    def _missing_settings(self, device):
        """Review 16-12-2026: the settings a controller still lacks, in words,
        or '' when it has a host and either a key or a username and password.
        Read only; the session is built by _session_for."""
        host, user, pw, _port, _verify = self._resolve_creds(device)
        key = self._resolve_api_key(device)
        missing = []
        if not str(host or "").strip():
            missing.append("UNIFI_HOST (the controller's address)")
        if not key and not (user and pw):
            missing.append("UNIFI_API_KEY, or UNIFI_USERNAME and UNIFI_PASSWORD")
        return " and ".join(missing)

    def _not_configured(self, device, cache, missing):
        """A controller saved with 'Save without configuring' stays idle: no
        sign-in, no warning at every check, no Unreachable trigger. One line
        per device start says what it needs (review 16-12-2026)."""
        cache["poll_ok"] = False
        if not cache.get("not_configured_said"):
            cache["not_configured_said"] = True
            self.logger.info(f"{device.name}: not set up yet, so it is left idle. It needs "
                             f"{missing}, in IndigoSecrets.py or on this device.")
        if device.states.get("status") != self.NOT_CONFIGURED_STATUS:
            device.updateStateOnServer("status", self.NOT_CONFIGURED_STATUS)
            device.updateStateImageOnServer(indigo.kStateImageSel.SensorOff)

    def _poll_controller(self, device):
        cache = self.controllers.get(device.id)
        if cache is None:
            return
        # v0.8.0: ANY failure counts, not only UniFiError. Once signed in, a
        # timeout or refused connection comes from requests itself, and it used
        # to escape to runConcurrentThread's quiet retry: the device kept saying
        # Connected and neither the trigger nor the Pushover ever fired.
        if self._now() < cache.get("login_hold_until", 0):
            return                      # sign-in refused: waiting, see _login_refused
        # v0.11.0: when this poll's reads were sent. A reading reflects the
        # controller at some moment after this, so it is what a PoE check
        # compares with its request, never the time the answer arrived (the
        # UDR7 can take 26 s to answer).
        started = self._now()
        try:
            session = self._session_for(device)
            devices = session.get_devices()
            clients = session.get_clients()
            health = session.get_health()
        except UniFiLoginRefused as err:
            self._login_refused(device, cache, err)
            return
        except Exception as err:
            if self._is_stop(err):
                raise
            if self._hold_left(cache):
                # v0.11.0: an action's refused sign-in closed this session in
                # the middle of the poll. The wait is armed and the status says
                # so; this is not a controller that stopped answering.
                return
            # Review 16-12-2026: no session could be made because the device
            # was saved without its settings. That is not an outage.
            missing = self._missing_settings(device) if cache.get("session") is None else ""
            if missing:
                self._not_configured(device, cache, missing)
                return
            self._poll_failed(device, cache, err)
            return
        cache["not_configured_said"] = False
        # v0.11.0: an action's sign-in refused while these reads were out
        # armed a wait that must stand; clearing it would let the next sign-in
        # through at once. Checked and cleared under the hold lock, so a wait
        # armed between the two cannot be lost.
        with self._hold_lock:
            if cache.get("hold_armed_at", 0) >= started:
                return
            accepted_again = bool(cache.get("refusals"))
            cache["refusals"] = 0
            cache["login_hold_until"] = 0
        # Review 16-12-2026: a fault while reading the answer counts as a
        # failed check, so the device does not keep saying Connected over it.
        try:
            self._use_answer(device, cache, session, started, accepted_again,
                             _rows(devices), _rows(clients), _rows(health))
        except Exception as err:
            if self._is_stop(err):
                raise
            self.logger.debug(f"{device.name}: answer not read: {type(err).__name__}: {err}")
            self._poll_failed(device, cache, UniFiError(
                f"the controller's answer could not be read ({type(err).__name__}: {err})"))

    def _use_answer(self, device, cache, session, started, accepted_again,
                    devices, clients, health):
        """Everything a poll does with the controller's answer."""
        cache["poll_ok"] = True
        if accepted_again:
            self.logger.info(f"{device.name}: the controller accepted the sign-in again")
        # v0.9.1: the time of this answer. Wi-Fi evidence carries it, so a
        # client row is dated by the poll it came from, never by whoever
        # happens to read it later (the geofence fast path).
        cache["poll_epoch"] = self._now()
        cache["devices_by_mac"] = {d.get("mac"): d for d in devices if d.get("mac")}
        cache["clients_by_mac"] = {c.get("mac"): c for c in clients if c.get("mac")}
        # Set after the rows, so an action on another thread that reads the
        # new time also has the new rows (an older time with newer rows only
        # makes its reading look older than it is).
        cache["poll_started"] = started

        # cross-AP 2.4 GHz channel reuse map (for the audit)
        aps = [d for d in devices if _is_access_point(d)]
        ch24 = cache["ch24"] = count_24ghz_channels(devices)

        # auto-create an AP device for any access point not yet represented
        if _as_bool(self.pluginPrefs.get("autoCreateAPs", True), True):
            self._auto_create_aps(device, cache)

        # v0.12.0: a device for each switch not yet represented (own pref)
        self._auto_create_switches(device, cache)
        # v0.14.0: and for each gateway (own pref)
        self._auto_create_gateways(device, cache)

        # auto-remove devices for APs the controller has forgotten (own pref).
        # Review 16-12-2026: an answer that lists no devices at all is never
        # taken as every device forgotten.
        if cache["devices_by_mac"]:
            self._reap_removed_aps(device.id, set(cache["devices_by_mac"]))
            self._reap_removed_switches(device.id, set(cache["devices_by_mac"]))
            self._reap_removed_gateways(device.id, set(cache["devices_by_mac"]))

        # the audit needs the Network version (min-RSSI moved in Network 10)
        version = self._controller_version(device, cache, session)

        # v0.12.0: who is blocked, for the WiFi Client devices
        self._refresh_known_clients(device, cache, session)

        # controller roll-up states. Review 16-12-2026: only access points that
        # are online, and radios that are on, count towards them.
        wlan = next((h.get("status") for h in health if h.get("subsystem") == "wlan"), None)
        worst_util = 0
        total_issues = 0
        for ap in aps:
            if row_offline(ap):
                continue
            flags = self._audit_ap(ap, ch24, version,
                                   util=self._util_for_audit(cache, ap.get("mac")))
            total_issues += len(flags)
            for radio in _rows(ap.get("radio_table_stats")):
                if not radio_is_on(ap, radio.get("radio")):
                    continue
                worst_util = max(worst_util, _as_int(radio.get("cu_total"), 0))
        sats = [_as_int(c.get("satisfaction"), None) for c in clients
                if not c.get("is_wired")]
        worst_sat = min([x for x in sats if x is not None and x >= 0], default=None)

        # v0.7.3: every controller state goes in ONE write per poll, so SQL
        # Logger stores one history row instead of one per changed state.
        batch = [
            {"key": "status",                  "value": "Connected"},
            {"key": "unifiOS",                 "value": bool(getattr(cache["session"], "unifi_os", False))},
            {"key": "wlanHealth",              "value": str(wlan or "unknown")},
            {"key": "numAPs",                  "value": len(aps)},
            {"key": "numClients",              "value": len(clients)},
            {"key": "worstApUtilisation",      "value": worst_util},
            {"key": "auditIssues",             "value": total_issues},
        ]
        # No Wi-Fi device with a score: nothing is written, rather than 100.
        if worst_sat is not None:
            batch.append({"key": "worstClientSatisfaction", "value": worst_sat})

        # v0.5.0 extras (Internet/WAN, client mix, firmware count, RF) - wholly
        # isolated so a missing field or a rogueap hiccup can never break the poll.
        try:
            self._update_controller_extras(device, cache, health, clients, aps, batch)
        except Exception as err:
            self.logger.debug(f"{device.name}: controller extras failed: {err}")

        # Review 16-12-2026: the failed-check count is cleared only once the
        # answer has been used, so an answer that cannot be read keeps counting
        # towards Unreachable.
        self._answered_again(device, cache)

        if self._hold_left(cache):
            # v0.11.0: a sign-in was refused part-way through this poll (a 401
            # on a later read, then a refused sign-in). The device already shows
            # Sign-in refused; writing Connected now would hide it.
            return
        device.updateStatesOnServer(batch)
        device.updateStateImageOnServer(indigo.kStateImageSel.SensorOn)

        # Review 16-12-2026: only a real verdict from the controller that is
        # not ok fires this. No wlan row, or 'unknown' (a site with no access
        # points), is no information, not a fault.
        if wlan and str(wlan).lower() not in ("ok", "unknown") and aps:
            self._fire_event("wlanDegraded", source_id=device.id)

        # v0.14.0: firmware waiting and clients joining, once per change.
        try:
            self._watch_network_changes(device, cache, clients)
        except Exception as err:
            if self._is_stop(err):
                raise
            self.logger.debug(f"{device.name}: change watch failed: {err}")

    def _answered_again(self, device, cache):
        """Clear the failed-check count. v0.9.3: only a miss that was warned
        about gets its recovery line. Review 16-12-2026: whatever the status
        now says, so a controller that reached Unreachable also says when it
        came back, and for how long it was gone."""
        if cache.get("fails"):
            if cache["fails"] >= 2:
                since = cache.get("first_fail_at")
                gone = (f", after about {minutes_text(self._now() - since)} without an answer"
                        if since else "")
                self.logger.info(f"{device.name}: the controller answered again "
                                 f"({cache['fails']} checks in a row had failed{gone}).")
            cache["fails"] = 0
        cache["first_fail_at"] = 0

    @staticmethod
    def _create_name(base, mac):
        """A second name to try when the first is taken: the last six digits
        of the MAC added, so two devices with the same UniFi name both get one."""
        tail = str(mac or "").replace(":", "")[-6:].upper()
        return f"{base} ({tail})" if tail else f"{base} (2)"

    def _create_device(self, kind, mac, name, **kwargs):
        """Make one device. Review 16-12-2026: a name already taken is tried
        again once with the MAC's last six digits added; a MAC that still
        cannot be made is logged once per run and not tried at every check."""
        failed = self._reg("_create_failed")
        if (kind, mac) in failed:
            return False
        last = None
        for attempt in (name, self._create_name(name, mac)):
            try:
                indigo.device.create(name=attempt, **kwargs)
                return attempt
            except Exception as err:
                if self._is_stop(err):
                    raise
                last = err
        failed[(kind, mac)] = True
        self.logger.error(f"Could not make a device for the {kind} {mac} ({last}). This is "
                          f"not tried again until the plugin restarts.")
        return False

    def _auto_create_aps(self, controller, cache):
        """An AP device for every access point the controller lists that has
        none yet."""
        existing = {d.address for d in indigo.devices.iter("self") if d.deviceTypeId == "unifiAP"}
        folder_id = self._ensure_folder()
        for mac, ap in cache["devices_by_mac"].items():
            if not _is_access_point(ap) or mac in existing:
                continue
            label = ap.get("name") or mac
            made = self._create_device(
                "access point", mac, f"UniFi AP {label}",
                protocol=indigo.kProtocol.Plugin, deviceTypeId="unifiAP", folder=folder_id,
                props={"unifi_controller": str(controller.id), "address": mac,
                       "SupportsStatusRequest": True})
            if made:
                existing.add(mac)
                self.logger.info(f"Auto-created AP device: {made}")

    def _auto_create_switches(self, controller, cache, force=False):
        """v0.12.0: an Indigo device for every switch the controller lists that
        has none, unless the Auto-create switch devices setting is off (force
        is the Discover menu item, which asks for them whatever it says).
        Returns how many were made. The controller's own type is "usw"; a
        gateway or access point that has ports is not made one here."""
        made = 0
        try:
            if not force and not _as_bool(self.pluginPrefs.get("autoCreateSwitches", True), True):
                return 0
            switches = [(mac, row) for mac, row in cache["devices_by_mac"].items()
                        if mac and switch_ports.is_switch(row)]
            if not switches:
                return 0
            existing = {d.address for d in indigo.devices.iter("self")
                        if d.deviceTypeId == "unifiSwitch"}
            folder_id = self._ensure_folder()
            for mac, row in switches:
                if mac in existing:
                    continue
                name = self._create_device(
                    "switch", mac, f"UniFi Switch {row.get('name') or mac}",
                    protocol=indigo.kProtocol.Plugin, deviceTypeId="unifiSwitch",
                    folder=folder_id,
                    props={"unifi_controller": str(controller.id), "address": mac,
                           "SupportsStatusRequest": True})
                if name:
                    made += 1
                    existing.add(mac)
                    self.logger.info(f"Auto-created switch device: {name}")
        except Exception as err:
            if self._is_stop(err):
                raise
            self.logger.warning(f"{controller.name}: could not look for new switches ({err})")
        return made

    def _auto_create_gateways(self, controller, cache, force=False):
        """v0.14.0: an Indigo device for every gateway the controller lists that
        has none, unless the Auto-create gateway devices setting is off (force
        is the Discover menu item). A console that is also the router (a UDR7,
        type udm) gets one too, beside its access point device. Returns how
        many were made."""
        made = 0
        try:
            if not force and not _as_bool(self.pluginPrefs.get("autoCreateGateways", True), True):
                return 0
            gateways = [(mac, row) for mac, row in cache["devices_by_mac"].items()
                        if mac and gateway_mod.is_gateway(row)]
            if not gateways:
                return 0
            existing = {d.address for d in indigo.devices.iter("self")
                        if d.deviceTypeId == "unifiGateway"}
            folder_id = self._ensure_folder()
            for mac, row in gateways:
                if mac in existing:
                    continue
                name = self._create_device(
                    "gateway", mac, f"UniFi Gateway {row.get('name') or mac}",
                    protocol=indigo.kProtocol.Plugin, deviceTypeId="unifiGateway",
                    folder=folder_id,
                    props={"unifi_controller": str(controller.id), "address": mac,
                           "SupportsStatusRequest": True})
                if name:
                    made += 1
                    existing.add(mac)
                    self.logger.info(f"Auto-created gateway device: {name}")
        except Exception as err:
            if self._is_stop(err):
                raise
            self.logger.warning(f"{controller.name}: could not look for new gateways ({err})")
        return made

    def _reap_removed_gateways(self, controller_id, present_macs):
        """v0.14.0: the same as the switches (the same pref and grace)."""
        registry = self._reg("gateway_devices")
        if registry:
            self._reap_removed(controller_id, present_macs, registry,
                               "gw_missing", "gateway", "gwSummary")

    def _indigo_ids_for(self, controller_id, mac, registries=("ap_devices", "switch_devices",
                                                               "gateway_devices")):
        """The Indigo device ids of this controller's devices for one UniFi MAC."""
        mac = str(mac or "").lower()
        out = set()
        for name in registries:
            registry = self.__dict__.get(name) or {}
            for dev_id, ctrl in list(registry.items()):
                if ctrl != controller_id:
                    continue
                try:
                    if str(indigo.devices[dev_id].address or "").lower() == mac:
                        out.add(dev_id)
                except Exception:
                    continue
        return out

    def _watch_network_changes(self, controller, cache, clients):
        """v0.14.0: Firmware Update Waiting and Client Joined, each once per
        change. The first answer after the controller device starts (a plugin
        start, a restart, a settings change) only sets the starting point."""
        memory = cache.setdefault("fw_memory", {})
        for mac, row in list((cache.get("devices_by_mac") or {}).items()):
            if not mac or not isinstance(row, dict):
                continue
            kind = ("gateway" if gateway_mod.is_gateway(row)
                    else "switch" if switch_ports.is_switch(row)
                    else "access point" if _is_access_point(row) else "")
            if not kind:
                continue
            if network_events.flag_rose(memory, mac, row.get("upgradable")):
                name = row.get("name") or row.get("model") or mac
                target = str(row.get("upgrade_to_firmware") or "").strip()
                to = f" (version {target})" if target else ""
                self.logger.info(f"{controller.name}: a firmware update{to} is waiting for "
                                 f"the {kind} {name}.")
                self._fire_event("firmwareUpdateWaiting",
                                 source_id=self._indigo_ids_for(controller.id, mac))
        now_macs = {str(c.get("mac") or "").lower() for c in clients if c.get("mac")}
        previous = cache.get("join_macs")
        previous_at = cache.get("join_checked_at")
        cache["join_macs"] = now_macs
        cache["join_checked_at"] = cache.get("poll_epoch") or self._now()
        joined = network_events.joined_clients(previous, clients, previous_at)
        for item in joined:
            how = "on a cable" if item["wired"] else (
                f"on {item['essid']}" if item["essid"] else "on Wi-Fi")
            # Audit 16-12-2026: a known device coming back (a phone home from
            # work) is not news, so it is a debug line, and the controller's
            # Last Client to Join states move only for a new device or one a
            # Client Joined trigger asks for. Otherwise every phone's return
            # rewrote them and wrote SQL Logger rows.
            if item["new"]:
                self.logger.info(f"{controller.name}: {item['name']} joined the network {how}, "
                                 f"for the first time.")
            else:
                self.logger.debug(f"{controller.name}: {item['name']} joined the network {how}.")
            if not (item["new"] or self._join_trigger_wants(controller.id, item)):
                continue
            try:
                controller.updateStatesOnServer([
                    {"key": "lastJoinedName", "value": item["name"]},
                    {"key": "lastJoinedMac", "value": item["mac"]},
                    {"key": "lastJoinedEssid", "value": item["essid"]},
                    {"key": "lastJoinedNew", "value": item["new"]}])
            except Exception as err:
                self.logger.debug(f"{controller.name}: last joined states: {err}")
            self._fire_event("clientJoined", source_id=controller.id,
                             match=lambda props, item=item: network_events.join_wanted(props, item))

    def _join_trigger_wants(self, controller_id, item):
        """True when an enabled Client Joined trigger would run for this join."""
        for trigger in list((getattr(self, "event_triggers", None) or {}).values()):
            if getattr(trigger, "pluginTypeId", "") != "clientJoined":
                continue
            props = self._trigger_props(trigger)
            if (network_events.wanted_device(props, controller_id)
                    and network_events.join_wanted(props, item)):
                return True
        return False

    def _update_gateway(self, device):
        """v0.14.0: one gateway's states from the last poll. Read only. Offline
        is debounced like a switch's."""
        cache = self.controllers.get(self._reg("gateway_devices").get(device.id))
        if not cache:
            return
        row = cache["devices_by_mac"].get(device.address)
        if row is not None and not gateway_mod.is_gateway(row):
            row = None
        state = row.get("state") if row else None
        online_now = (state == 1)
        offline_secs = self._offline_secs(cache, device.address, online_now)
        label = (gateway_mod.STATE_WORDS.get(state, "Unavailable") if row else "Offline")
        if not online_now:
            if offline_secs >= self.ap_offline_grace_secs:
                device.updateStatesOnServer(gateway_mod.gateway_offline_states(label))
                device.updateStateImageOnServer(indigo.kStateImageSel.SensorTripped)
            else:
                self._hold_offline(device, label, "gwState", "gwSummary")
            return
        states = gateway_mod.gateway_states(row, cache["devices_by_mac"])
        if any(st["key"] == "cellularPresent" and st["value"] for st in states):
            self._note_unproven("cellular")
        device.updateStatesOnServer(states)
        device.updateStateImageOnServer(indigo.kStateImageSel.SensorOn)

    def _refresh_known_clients(self, controller, cache, session):
        """v0.12.0: read the controller's records of every client it has seen
        (rest/user), which is where a blocked client shows, when a WiFi Client
        device uses this controller. At most every KNOWN_CLIENTS_SECONDS; the
        time is noted whether or not the read worked, so a controller that
        cannot answer it is not asked every check. Nothing here can fail the
        poll. Review 16-12-2026: a read that fails is said once per run as a
        warning, as the Blocked state then cannot be known."""
        mine = [d for d, c in list(self._reg("client_devices").items()) if c == controller.id]
        if not mine:
            return
        now = self._now()
        if now - cache.get("known_at", 0) < KNOWN_CLIENTS_SECONDS:
            return
        cache["known_at"] = now
        try:
            rows = session.get_known_clients()
        except UniFiLoginRefused as err:
            self._login_refused(controller, cache, err)
            return
        except UniFiSignInHeld:
            return
        except Exception as err:
            if self._is_stop(err):
                raise
            if not cache.get("known_failed_said"):
                cache["known_failed_said"] = True
                self.logger.warning(f"{controller.name}: the controller's list of every client "
                                    f"it has seen could not be read ({err}), so the WiFi Client "
                                    f"devices cannot tell whether a client is blocked. This is "
                                    f"logged once; it is tried again every few minutes.")
            else:
                self.logger.debug(f"{controller.name}: known clients not read ({err})")
            return
        cache["known_failed_said"] = False
        cache["known_clients"] = {str(r.get("mac") or "").lower(): r
                                  for r in _rows(rows) if r.get("mac")}

    def _login_refused(self, device, cache, err):
        """The controller said no to the sign-in. Leave it alone for a while:
        another try a minute later cannot work and feeds the lockout (v0.9.2)."""
        cache["poll_ok"] = False
        cache["fails"] = cache.get("fails", 0) + 1
        session = cache.get("session")  # read once: another thread may clear it
        if session:
            session.close()
            cache["session"] = None
        if not getattr(err, "hold_armed", False):
            self._arm_hold(cache)       # the session did not arm it already
        wait = cache["login_hold_until"] - cache["hold_armed_at"]
        was_connected = (device.states.get("status") == "Connected")
        what = ("UNIFI_API_KEY" if getattr(err, "api_key", False)
                else "UNIFI_USERNAME and UNIFI_PASSWORD")
        if getattr(err, "status", 0) == 429 and getattr(err, "api_key", False):
            # v0.13.0: a limit on requests is not a wrong key
            self.logger.warning(f"{device.name}: {err}. The next try is in {minutes_text(wait)}.")
        else:
            self.logger.warning(
                f"{device.name}: {err}. Check {what} in "
                f"IndigoSecrets.py (or this device's settings), then restart UniFi Health. "
                f"Otherwise the next try is in {minutes_text(wait)}.")
        if device.states.get("status") != LOGIN_REFUSED_STATUS:
            device.updateStateOnServer("status", LOGIN_REFUSED_STATUS)
            device.updateStateImageOnServer(indigo.kStateImageSel.SensorTripped)
            self._fire_event("controllerUnreachable", source_id=device.id)
        if was_connected:
            title, body = login_refused_words(device.name, err, minutes_text(wait))
            self._pushover("ctrl:" + str(device.id), title, body)

    def _arm_hold(self, cache):
        """Count a refused sign-in and start the wait (v0.9.2 back-off). Under
        the hold lock, so a poll clearing the wait cannot interleave."""
        with self._hold_lock:
            cache["refusals"] = cache.get("refusals", 0) + 1
            cache["hold_armed_at"] = self._now()
            cache["login_hold_until"] = (cache["hold_armed_at"]
                                         + login_hold_seconds(cache["refusals"]))

    def _poll_failed(self, device, cache, err):
        """A check of this controller failed. A controller showing Connected
        must fail CONTROLLER_FAILS_BEFORE_UNREACHABLE checks in a row before it
        is marked Unreachable (one slow answer is not an outage), and the first
        miss is logged at debug only; one already Unreachable, or never
        connected, stays or goes Unreachable at once."""
        cache["poll_ok"] = False
        cache["fails"] = cache.get("fails", 0) + 1
        if not cache.get("first_fail_at"):
            cache["first_fail_at"] = self._now()
        session = cache.get("session")  # read once: another thread may clear it
        if session:
            session.close()             # sign in afresh at the next check
            cache["session"] = None
        was_connected = (device.states.get("status") == "Connected")
        if was_connected and cache["fails"] < CONTROLLER_FAILS_BEFORE_UNREACHABLE:
            # v0.9.3: one check with no answer says nothing (the UDR7 is slow
            # about every half hour); the warning comes at the second in a row.
            if cache["fails"] == 2:
                self.logger.warning(
                    f"{device.name}: no answer from the controller twice in a row ({err}). "
                    f"It will show Unreachable if {CONTROLLER_FAILS_BEFORE_UNREACHABLE} checks "
                    f"in a row fail.")
            else:
                self.logger.debug(f"{device.name}: no answer x{cache['fails']}: {err}")
            return
        self.logger.warning(f"{device.name}: {err}")
        device.updateStateOnServer("status", "Unreachable")
        device.updateStateImageOnServer(indigo.kStateImageSel.SensorTripped)
        self._fire_event("controllerUnreachable", source_id=device.id)
        if was_connected:
            self._pushover("ctrl:" + str(device.id), "The UniFi controller is not answering",
                           f"{device.name} has not answered for "
                           f"{CONTROLLER_FAILS_BEFORE_UNREACHABLE} checks in a row, so the "
                           f"access points, switches and WiFi Clients keep their last readings "
                           f"until it does.")

    # -- v0.5.0 controller extras - WAN / clients / firmware / RF ------------

    def _keep_churn_out_of_sql_logger(self, device):
        """v0.7.3/0.7.4: see SQL_LOGGER_CHURN_BY_TYPE. Writes only when something
        is missing, so a restart re-checks without rewriting."""
        extra = SQL_LOGGER_CHURN_BY_TYPE.get(device.deviceTypeId)
        if not extra:
            return
        try:
            shared = device.sharedProps
            merged = merge_sql_logger_ignore(shared.get("sqlLoggerIgnoreStates", ""), extra)
            if merged is None:
                return
            shared["sqlLoggerIgnoreStates"] = merged
            device.replaceSharedPropsOnServer(shared)
            self.logger.debug(f"{device.name}: SQL Logger now skips {merged}")
        except Exception as err:
            self.logger.warning(f"{device.name}: could not set the SQL Logger ignore list "
                                f"({err}); history keeps the churning states")

    def _working_speedtest(self, device, cache, failed_at):
        """A test that measured a speed in the same run as the failed one, or
        after it, from the gateway's stored tests. None when there is none or
        the gateway cannot be asked.

        The answer is kept for as long as the failed test stays the newest, so
        the gateway is asked once for each failed test and not at every check.
        A read that goes wrong is not kept: the next check asks again.
        """
        if not isinstance(cache, dict) or not failed_at:
            return None
        kept = cache.get("speedtest_lookup")
        if isinstance(kept, tuple) and kept[0] == failed_at:
            return kept[1]
        session = cache.get("session")
        if session is None or not hasattr(session, "get_speedtests"):
            return None
        try:
            rows = session.get_speedtests()
        except UniFiLoginRefused as err:
            # v0.11.0: arm the wait at once rather than sign in again next poll.
            self._login_refused(device, cache, err)
            return None
        except UniFiSignInHeld:
            return None                 # the wait is already armed
        except Exception as err:
            self.logger.debug(f"{device.name}: stored speed tests not read ({err})")
            return None
        found = working_speedtest(rows, failed_at)
        cache["speedtest_lookup"] = (failed_at, found)
        if found:
            port = f" on {found['port']}" if found["port"] else ""
            self.logger.debug(
                f"{device.name}: the newest speed test failed, but the test{port} at "
                f"{clock_words(found['time'], self._now())} measured {found['down']:.0f} down "
                f"and {found['up']:.0f} up, so that is the one reported")
        return found

    def _say_speedtest_change(self, device, word, last_run):
        """One Event Log line when the speed test's result changes side.

        Compared with the state already on the device, not with memory, so a
        plugin restart does not say it again. A device made before 0.10.0 has
        no state yet: that reads as blank, so a test already failing when the
        plugin is updated is said once.
        """
        try:
            before = str(device.states.get("speedtestStatus", "") or "")
        except Exception:
            before = ""
        was, now_failed = speedtest_failed(before), speedtest_failed(word)
        if now_failed == was:
            return
        when = clock_words(last_run, self._now())
        ran = f" It ran at {when}." if when else ""
        if now_failed:
            self.logger.warning(
                f"{device.name}: the gateway's last internet speed test failed.{ran} "
                f"The controller reports \"{word}\" and no speeds, and no other internet port "
                f"measured a speed in the same run, so Speedtest Down and Up read 0 until a test "
                f"works. Run a speed test in UniFi Network to try again.")
        else:
            self.logger.info(f"{device.name}: the gateway's internet speed test is working again.{ran}")

    def _update_controller_extras(self, device, cache, health, clients, aps, batch):
        """Populate the richer controller states. Each block is independently
        guarded: one missing subsystem or field must not blank the others."""
        h = {sub.get("subsystem"): sub for sub in (health or [])}

        # -- Internet / WAN (the controller's own www+wan probe + ISP speedtest) --
        try:
            www = h.get("www", {})
            wan = h.get("wan", {})
            wan_word = www.get("status") or wan.get("status") or "unknown"
            batch.append({"key": "wanStatus", "value": wan_word})
            # v0.14.0: the internet line lost and back, once per change; the
            # first reading after a start only sets the starting point.
            change = network_events.wan_change(cache.setdefault("wan_memory", {}), "wan", wan_word)
            if change == "lost":
                self.logger.warning(f"{device.name}: the controller says the internet line "
                                    f"is down.")
                self._fire_event("wanLost", source_id=device.id)
            elif change == "restored":
                self.logger.info(f"{device.name}: the controller says the internet line is "
                                 f"back.")
                self._fire_event("wanRestored", source_id=device.id)
            batch.append({"key": "wanIp", "value": wan.get("wan_ip", "") or ""})
            # Review 16-12-2026: a figure the controller did not send (no
            # gateway, no probe yet) is not written as 0, which reads as a
            # perfect line; the state keeps its last reading.
            latency = _as_int(www.get("latency"), None)
            if latency is not None:
                batch.append({"key": "internetLatencyMs", "value": latency})
            batch.append({"key": "internetDrops", "value": _as_int(www.get("drops"), 0)})
            down = _as_float(www.get("xput_down"), 0.0)
            up = _as_float(www.get("xput_up"), 0.0)
            last = _as_int(www.get("speedtest_lastrun"), 0)
            # The controller's own word for that test (0.10.0). A test that
            # ended in an error comes back as 0 down and 0 up, and without
            # the word those read as a line running at nothing.
            word = str(www.get("speedtest_status") or "").strip()
            # stat/health has only the newest test, and a gateway with two
            # internet ports tests both: a failure on the unused one hid the
            # working line's result every day (0.10.1).
            if speedtest_failed(word):
                better = self._working_speedtest(device, cache, last)
                if better:
                    down, up, last, word = better["down"], better["up"], better["time"], "Success"
            batch.append({"key": "speedtestDown", "value": round(down, 1)})
            batch.append({"key": "speedtestUp", "value": round(up, 1)})
            batch.append({"key": "speedtestAgeHours", "value": int((self._now() - last) / 3600) if last else -1})
            batch.append({"key": "speedtestStatus", "value": word})
            self._say_speedtest_change(device, word, last)
            gw = wan.get("gw_system-stats") or {}
            for key, field in (("gatewayCpu", "cpu"), ("gatewayMem", "mem")):
                value = _as_float(gw.get(field), None)
                if value is not None:
                    batch.append({"key": key, "value": int(round(value))})
        except Exception as err:
            self.logger.debug(f"WAN extras: {err}")

        # -- Client intelligence roll-ups --
        try:
            wired = sum(1 for c in clients if c.get("is_wired"))
            gen = {"7": 0, "6": 0, "5": 0, "4": 0, "legacy": 0}
            legacy = 0
            for c in clients:
                if c.get("is_wired"):
                    continue
                proto = (c.get("radio_proto") or "").lower()
                bucket = WIFI_GEN.get(proto)
                if bucket:
                    gen[bucket] += 1
                if proto in ("a", "b", "g"):
                    legacy += 1
            batch.append({"key": "numWired", "value": wired})
            batch.append({"key": "numWireless", "value": len(clients) - wired})
            batch.append({"key": "numLegacyClients", "value": legacy})
            batch.append({"key": "wifiGenJson", "value": json.dumps(gen, separators=(",", ":"))})
            worst = sorted(
                (c for c in clients
                 if not c.get("is_wired") and _as_int(c.get("satisfaction"), -1) >= 0),
                key=lambda c: _as_int(c.get("satisfaction"), -1))[:6]
            wj = [{"n": c.get("name") or c.get("hostname") or c.get("oui") or c.get("mac"),
                   "sat": c.get("satisfaction"), "sig": c.get("signal"),
                   "ap": c.get("last_uplink_name") or ""} for c in worst]
            batch.append({"key": "worstClientsJson", "value": json.dumps(wj, separators=(",", ":"))})
        except Exception as err:
            self.logger.debug(f"client extras: {err}")

        # -- Firmware updates pending --
        try:
            batch.append({"key": "apsNeedingUpdate", "value": sum(1 for ap in aps if ap.get("upgradable"))})
        except Exception as err:
            self.logger.debug(f"firmware extras: {err}")

        # -- RF neighbourhood (stat/rogueap) - guarded + non-fatal --
        try:
            rogue = cache["session"].get_rogue_aps()
        except UniFiLoginRefused as err:
            self._login_refused(device, cache, err)     # v0.11.0: arm the wait at once
            rogue = None
        except UniFiSignInHeld:
            rogue = None
        except Exception as err:
            self.logger.debug(f"rogueap fetch: {err}")
            rogue = None
        if rogue is not None:
            try:
                rf = rogue_counts(_rows(rogue))
                cache["rf24"] = rf["ch24"]
                cache["rf24_by_ap"] = rf["by_ap"]
                batch.append({"key": "neighbourApCount", "value": rf["total"]})
                batch.append({"key": "rfJson", "value": json.dumps(
                    {"total": rf["total"], "ch24": rf["ch24"], "n5": rf["n5"], "n6": rf["n6"]},
                    separators=(",", ":"))})
            except Exception as err:
                self.logger.debug(f"RF extras: {err}")

        # -- Controller version (sysinfo) - fetched once per plugin start by
        # _controller_version, written whenever it differs (an upgrade shows) --
        ver = cache.get("controller_version") or ""
        if ver and ver != device.states.get("controllerVersion"):
            batch.append({"key": "controllerVersion", "value": ver})

    def _controller_version(self, device, cache, session):
        """The controller's UniFi Network version. Asked for once per plugin
        start (v0.8.0; it used to be asked once EVER, so an upgrade never
        showed), retried until it answers, and the last stored state stands in
        meanwhile."""
        if not cache.get("version_fetched"):
            try:
                info = session.get_sysinfo()
                ver = info.get("version") or info.get("console_display_version") or ""
                if ver:
                    cache["controller_version"] = str(ver)
                    cache["version_fetched"] = True
            except UniFiLoginRefused as err:
                # v0.11.0: a sign-in refused here (after a 401) arms the wait at
                # once, the same as in the poll's own reads.
                self._login_refused(device, cache, err)
            except UniFiSignInHeld:
                pass                    # the wait is already armed
            except Exception as err:
                self.logger.debug(f"sysinfo: {err}")
        if not cache.get("controller_version"):
            cache["controller_version"] = str(device.states.get("controllerVersion", "") or "")
        return cache["controller_version"]

    # -- Config audit (the headline feature) --------------------------------

    _LIVE = object()

    def _audit_ap(self, ap_data, ch24, controller_version="", util=_LIVE):
        """Return a list of human-readable config issues for this AP.

        v0.8.0: the 2.4GHz min-RSSI check is skipped on UniFi Network 10 and
        later, where the per-radio field is left over from older versions and
        no setting exists to clear it.

        Review 16-12-2026: util is the 2.4 GHz figure to judge. The poll passes
        the 15-minute average while that band is latched over the threshold,
        or None when it is not, so configOK and auditFlags no longer flip on
        single readings. The menu's audit leaves it out and judges the live
        reading, as before."""
        flags = []
        cfg = {r.get("radio"): r for r in _rows(ap_data.get("radio_table"))}
        stt = {r.get("radio"): r for r in _rows(ap_data.get("radio_table_stats"))}
        ng, ngs = cfg.get("ng", {}), stt.get("ng", {})
        na = cfg.get("na", {})

        if ng and radio_is_on(ap_data, "ng"):   # v0.8.1: nothing to check on a radio that is off
            if str(ng.get("ht")) == "40":
                flags.append("2.4GHz width 40MHz (use 20)")
            if ng.get("tx_power_mode") == "high":
                flags.append("2.4GHz TX power High")
            if (per_ap_min_rssi_supported(controller_version) is not False
                    and not ng.get("min_rssi_enabled", False)):
                flags.append("2.4GHz min-RSSI off")
            chan = ngs.get("channel") or ng.get("channel")   # live assigned channel
            if chan and ch24.get(str(chan), 0) > 2:
                flags.append(f"2.4GHz ch{chan} shared by {ch24[str(chan)]} APs")
            if util is self._LIVE:
                live = _as_float(ngs.get("cu_total"), None)
                if live is not None and live > self.util_warn:
                    flags.append(f"2.4GHz util {round(live)}%")
            elif util is not None:
                flags.append(f"2.4GHz util {round(util)}%")
        if na and na.get("tx_power_mode") == "high":
            flags.append("5GHz TX power High")
        return flags

    @staticmethod
    def _util_for_audit(cache, mac):
        """The 2.4 GHz figure the audit judges: the last 15-minute average
        while the band is latched over the threshold, else None."""
        key = (mac, "24")
        if not (cache.get("util_over") or {}).get(key):
            return None
        return (cache.get("util_avg") or {}).get(key)

    # -- Auto-remove forgotten APs ------------------------------------------

    def _reap_removed_aps(self, controller_id, present_macs):
        """Auto-remove unifiAP devices for APs the controller has forgotten
        (un-adopted / replaced) - distinct from merely offline, where the AP is
        still listed (state 0) and so stays in present_macs. Dependency-safe:
        an AP still referenced by a trigger, schedule, action group or control
        page is kept and flagged once, never deleted. Gated on the
        autoRemoveAPs pref plus a grace period so one odd controller response
        can't delete a device."""
        self._reap_removed(controller_id, present_macs, self.ap_devices,
                           "ap_missing", "AP", "apSummary")

    def _reap_removed_switches(self, controller_id, present_macs):
        """v0.12.0: the same for unifiSwitch devices (the same pref and grace).
        Port devices are never removed: the user chose each one."""
        registry = self._reg("switch_devices")
        if registry:
            self._reap_removed(controller_id, present_macs, registry,
                               "sw_missing", "switch", "swSummary")

    def _reap_removed(self, controller_id, present_macs, registry, missing_key, noun, summary_key):
        if not _as_bool(self.pluginPrefs.get("autoRemoveAPs", True), True):
            return
        cache = self.controllers.get(controller_id)
        if cache is None:
            return
        missing = cache.setdefault(missing_key, {})
        missing_since = cache.setdefault(missing_key + "_since", {})
        now = self._now()
        ap_ids = [ap_id for ap_id, ctrl in list(registry.items()) if ctrl == controller_id]
        for ap_id in ap_ids:
            try:
                ap_dev = indigo.devices[ap_id]
            except Exception:
                registry.pop(ap_id, None)
                continue
            mac = ap_dev.address
            if mac in present_macs:
                missing.pop(mac, None)
                missing_since.pop(mac, None)
                continue
            # absent from the controller's device list on a successful poll
            missing[mac] = missing.get(mac, 0) + 1
            first = missing_since.setdefault(mac, now)
            if missing[mac] < AP_REMOVE_GRACE_POLLS or now - first < AP_REMOVE_GRACE_SECONDS:
                missing[mac] = min(missing[mac], AP_REMOVE_GRACE_POLLS - 1)
                continue
            dependents = self._device_dependents(ap_dev)
            if dependents:
                if missing[mac] == AP_REMOVE_GRACE_POLLS:   # warn once, on first block
                    self.logger.warning(
                        f"{ap_dev.name}: removed from the controller but still used by "
                        f"{dependents} - left in place. Delete it manually once unreferenced.")
                    try:
                        ap_dev.updateStateOnServer(summary_key, "Removed from controller (still referenced)")
                    except Exception:
                        pass
                missing[mac] = AP_REMOVE_GRACE_POLLS   # pin - no unbounded growth, no re-warn
                continue
            try:
                name = ap_dev.name
                self.logger.warning(f"{name}: the controller has not listed this {noun} for "
                                    f"{minutes_text(now - first)}, and nothing in Indigo uses "
                                    f"the device, so it is being deleted (the Auto-remove "
                                    f"setting).")
                indigo.device.delete(ap_dev)
                registry.pop(ap_id, None)
                missing.pop(mac, None)
                missing_since.pop(mac, None)
                self.logger.info(f"Auto-removed {noun} device (forgotten by controller): {name}")
            except Exception as err:
                self.logger.error(f"auto-remove {noun} {ap_dev.name}: {err}")

    @staticmethod
    def _device_dependents(device):
        """Summarise the triggers / schedules / action groups / control pages
        that reference this device, '' when nothing does. On any error returns
        a non-empty sentinel so a destructive auto-remove errs towards keeping
        the device."""
        try:
            deps = indigo.device.getDependencies(device.id)
        except Exception:
            return "an unknown reference (dependency check failed)"
        parts = []
        for key in ("triggers", "schedules", "actionGroups", "controlPages"):
            try:
                items = deps.get(key) or []
            except Exception:
                items = []
            if items:
                parts.append(f"{len(items)} {key}")
        return ", ".join(parts)

    # -- AP device update ---------------------------------------------------

    def _hold_offline(self, device, label, state_key, summary_key):
        """Inside the offline grace time: show the live label (e.g.
        "Upgrading") but leave onOffState alone. Review 16-12-2026: it used to
        be written True here, so after every restart a device that was already
        Offline read On for the grace time, then went off again and re-ran its
        'turned off' triggers. The icon follows the stored on/off state."""
        device.updateStatesOnServer([{"key": state_key, "value": label},
                                     {"key": summary_key, "value": f"{label}..."}])
        device.updateStateImageOnServer(indigo.kStateImageSel.SensorOn
                                        if device.states.get("onOffState")
                                        else indigo.kStateImageSel.SensorTripped)

    def _update_ap(self, device):
        controller_id = self.ap_devices.get(device.id)
        cache = self.controllers.get(controller_id)
        if not cache:
            return
        data = cache["devices_by_mac"].get(device.address)
        if not isinstance(data, dict):
            data = None
        # 'state' 1 = connected. Any other value (or a missing entry) means the
        # AP isn't fully serving Wi-Fi - but a reboot / firmware upgrade /
        # provision is a TRANSIENT non-connected blip. So onState is debounced:
        # it only flips to Offline (firing any "AP down" automation) once the AP
        # has been continuously non-connected for ap_offline_grace_secs. During
        # the grace window the stored on/off state is left alone and the live
        # state label is shown, so a dashboard can show "Upgrading".
        state = data.get("state") if data else None
        online_now = (state == 1)
        off_since = cache.setdefault("ap_off_since", {})
        if online_now:
            off_since.pop(device.address, None)
        else:
            off_since.setdefault(device.address, self._now())
        offline_secs = 0 if online_now else (self._now() - off_since.get(device.address, self._now()))
        label = (_AP_STATE_UI.get(state, "Unavailable") if data else "Offline")

        if not online_now and offline_secs >= self.ap_offline_grace_secs:
            # sustained non-connected - genuinely down, alert. Review
            # 16-12-2026: the client list and counts go to nothing, as a dead
            # access point serves no one.
            offline = [{"key": "onOffState", "value": False, "uiValue": "Offline"},
                       {"key": "apSummary", "value": label},
                       {"key": "apState", "value": label},
                       {"key": "numClients", "value": 0},
                       {"key": "clientsJson", "value": "[]"},
                       {"key": "throughputKbps", "value": 0},
                       {"key": "rebooted", "value": False}]
            offline += [{"key": f"band{band}Clients", "value": 0} for band in RADIO_BAND.values()]
            device.updateStatesOnServer(offline)
            device.updateStateImageOnServer(indigo.kStateImageSel.SensorTripped)
            return
        if not online_now:
            self._hold_offline(device, label, "apState", "apSummary")
            return

        cfg = {r.get("radio"): r for r in _rows(data.get("radio_table"))}
        stt = {r.get("radio"): r for r in _rows(data.get("radio_table_stats"))}

        states = []
        states.append({"key": "onOffState", "value": True})
        _mcode = str(data.get("model") or "")
        states.append({"key": "apModel", "value": ap_model_name(_mcode),
                       "uiValue": ap_model_name(_mcode)})
        states.append({"key": "apModelCode", "value": _mcode})
        # Review 16-12-2026: an uptime that is missing or not a number is not
        # a reboot; reboot detection waits for a real figure.
        uptime = _as_int(data.get("uptime"), None)
        if uptime is not None:
            states.append({"key": "uptimeSeconds", "value": uptime})
        states.append({"key": "uplinkType", "value": str((data.get("uplink") or {}).get("type") or "")})
        # An access point's clients are what its own radios hold. The row's
        # num_sta also counts wired devices on a router, so it is never used,
        # and with no radio count the last figure stands.
        # Every Wi-Fi radio row counts: an access point can have two on one band.
        on_radio = [_as_int(r.get("num_sta"), None)
                    for r in _rows(data.get("radio_table_stats"))
                    if r.get("radio") in RADIO_BAND]
        on_radio = [n for n in on_radio if n is not None]
        if on_radio:
            states.append({"key": "numClients", "value": sum(on_radio)})

        # reboot detection (uptime dropped since last poll)
        uptimes = cache.setdefault("ap_uptime", {})
        prev = uptimes.get(device.address)
        rebooted = prev is not None and uptime is not None and uptime < prev
        if uptime is not None:
            uptimes[device.address] = uptime
        states.append({"key": "rebooted", "value": rebooted})
        if rebooted:
            short = device.name.replace("UniFi AP ", "")
            self.logger.warning(f"{device.name}: rebooted (uptime reset)")
            self._fire_event("apRebooted", source_id=device.id)
            self._pushover("reboot:" + str(device.address), f"{short} restarted",
                           f"The access point {short} has restarted. Its phones and other "
                           f"Wi-Fi devices may have dropped off for a minute or two.")

        # per-band curated states
        util_over = cache.setdefault("util_over", {})
        util_samples = cache.setdefault("util_samples", {})
        util_avg = cache.setdefault("util_avg", {})
        now = self._now()
        busy_bands = []
        for radio_id, band in RADIO_BAND.items():
            c = cfg.get(radio_id, {})
            s = stt.get(radio_id, {})
            if not c and not s:
                continue
            util_now = _as_float(s.get("cu_total"), None)
            # v0.8.0: apHighUtilisation, once per crossing. The latch is seeded
            # from the last stored reading, so a restart does not re-announce.
            util_key = (device.address, band)
            if util_key not in util_over:
                stored = _as_float(device.states.get(f"band{band}Utilisation"), 0.0)
                util_over[util_key] = stored > self.util_warn
                if util_over[util_key]:
                    util_avg[util_key] = stored
            # v0.8.1: judged on the 15-minute average, not one reading
            average = utilisation_average(util_samples.setdefault(util_key, []), now,
                                          util_now if util_now is not None else 0.0)
            if average is not None:
                util_avg[util_key] = average
                fire, util_over[util_key] = utilisation_crossed(
                    util_over[util_key], average, self.util_warn)
                if fire:
                    busy_bands.append(f"{CLIENT_BAND_UI.get(radio_id, band)} GHz has averaged "
                                      f"{round(average)}%")
            states.append({"key": f"band{band}Channel", "value": str(s.get("channel") or c.get("channel") or "")})
            states.append({"key": f"band{band}Width", "value": _as_int(c.get("ht"), 0)})
            states.append({"key": f"band{band}Utilisation",
                           "value": int(round(util_now)) if util_now is not None else 0})
            states.append({"key": f"band{band}Clients", "value": _as_int(s.get("num_sta"), 0)})
            if band in ("24", "5"):
                states.append({"key": f"band{band}TxPower", "value": str(c.get("tx_power_mode") or "")})
                # Review 16-12-2026: no score (an idle radio sends none, or -1)
                # leaves the last one standing rather than writing 0, which a
                # 'satisfaction below' trigger would take as a real reading.
                sat = _as_int(s.get("satisfaction"), None)
                if sat is not None and sat >= 0:
                    states.append({"key": f"band{band}Satisfaction", "value": sat})
            if band == "24":
                states.append({"key": "band24MinRssiOn", "value": bool(c.get("min_rssi_enabled", False))})

        # audit
        flags = self._audit_ap(data, cache.get("ch24") or {}, cache.get("controller_version") or "",
                               util=self._util_for_audit(cache, device.address))
        new_findings = new_config_findings(device.states.get("auditFlags", ""), flags)
        states.append({"key": "configOK", "value": len(flags) == 0})
        states.append({"key": "auditFlags", "value": ", ".join(flags)})
        ng_s = stt.get("ng", {})
        ng_c = cfg.get("ng", {})
        states.append({"key": "apSummary", "value": ap_summary(ng_s, ng_c, len(flags))})

        # v0.5.0 - hardware health, uplink quality, firmware, RF neighbours
        sysst = data.get("system-stats") or {}
        loadst = data.get("sys_stats") or {}
        up = data.get("uplink") or {}
        up_speed = _as_int(up.get("speed"), 0)
        up_max = _as_int(up.get("max_speed"), 0)
        ng_chan = str(ng_s.get("channel") or ng_c.get("channel") or "")
        states.append({"key": "apState", "value": "Connected"})
        states.append({"key": "firmwareVersion", "value": data.get("version", "") or ""})
        states.append({"key": "firmwareUpgradable", "value": bool(data.get("upgradable"))})
        states += control_states(data)
        states.append({"key": "cpuPct", "value": int(round(_as_float(sysst.get("cpu"), 0.0)))})
        states.append({"key": "memPct", "value": int(round(_as_float(sysst.get("mem"), 0.0)))})
        states.append({"key": "loadAvg1", "value": _as_float(loadst.get("loadavg_1"), 0.0)})
        states.append({"key": "uplinkSpeedMbps", "value": up_speed})
        states.append({"key": "uplinkMaxMbps", "value": up_max})
        states.append({"key": "uplinkUnderspeed", "value": bool(up_speed and up_max and up_speed < up_max)})
        states.append({"key": "uplinkDevice", "value": up.get("uplink_device_name", "") or ""})
        states.append({"key": "uplinkPort", "value": _as_int(up.get("uplink_remote_port"), 0)})
        states.append({"key": "throughputKbps", "value": int(_as_float(data.get("bytes-r"), 0.0) / 1024)})
        # Review 16-12-2026: what this access point hears on its own 2.4 GHz
        # channel, when the controller says which AP heard each neighbour;
        # the count for the whole site otherwise.
        by_ap = (cache.get("rf24_by_ap") or {})
        heard = by_ap.get(str(device.address or "").lower())
        source = heard if heard is not None else (cache.get("rf24") or {})
        states.append({"key": "neighbourCount", "value": _as_int(source.get(ng_chan), 0)})

        # connected wireless clients on this AP (ap_mac maps to this AP's MAC).
        # Published as compact JSON for the Dashboards WiFi AP detail page.
        ap_clients = []
        for mac, c in cache["clients_by_mac"].items():
            if c.get("ap_mac") != device.address:
                continue
            ap_clients.append({
                "n":   c.get("name") or c.get("hostname") or c.get("oui") or mac,
                "b":   CLIENT_BAND_UI.get(c.get("radio"), ""),
                "sig": _as_int(c.get("signal"), None),
                "sat": _as_int(c.get("satisfaction"), None),
            })
        # strongest/happiest first: satisfaction, then signal
        ap_clients.sort(
            key=lambda x: (x["sat"] if x["sat"] is not None else -1,
                           x["sig"] if x["sig"] is not None else -999),
            reverse=True,
        )
        states.append({"key": "clientsJson", "value": json.dumps(ap_clients, separators=(",", ":"))})

        device.updateStatesOnServer(states)
        # v0.8.0: the two audit events, once per new finding, not every check
        if new_findings:
            self.logger.info(f"{device.name}: the settings check found {', '.join(new_findings)}")
            self._fire_event("configIssueFound", source_id=device.id)
        if busy_bands:
            self.logger.info(f"{device.name}: {' and '.join(busy_bands)} busy over the last "
                             f"{UTIL_WINDOW_SECONDS // 60} minutes, over the "
                             f"{self.util_warn}% warning level")
            self._fire_event("apHighUtilisation", source_id=device.id)
        # Green (on) when the AP is up - the audit is shown via configOK / auditFlags /
        # the summary, not the status dot. (Offline path above uses the red tripped image.)
        device.updateStateImageOnServer(indigo.kStateImageSel.SensorOn)

        # Keep the Indigo device name in step with the UniFi name, so an AP swap or
        # rename in UniFi flows through automatically (no stale names to untangle).
        # Review 16-12-2026: a name Indigo refuses (one already taken) is not
        # tried again at every check, only when the UniFi name changes.
        desired = f"UniFi AP {data.get('name') or device.address}"
        refused = self._reg("_rename_refused")
        if device.name != desired and refused.get(device.id) != desired:
            try:
                device.name = desired
                device.replaceOnServer()
                self.logger.info(f"Renamed to match UniFi: {desired}")
            except Exception as err:
                if self._is_stop(err):
                    raise
                refused[device.id] = desired
                self.logger.info(f"{device.name}: not renamed to {desired}, because Indigo "
                                 f"refused it ({err}). It is tried again if the name in "
                                 f"UniFi changes.")

    # -- Switch and port devices (v0.12.0) ----------------------------------

    def _update_switch(self, device):
        """One switch's states from the last poll. Offline is debounced like an
        access point's: a reboot or firmware upgrade is a blip, so the device
        goes Offline only once the switch has been non-connected for the
        offline grace setting."""
        cache = self.controllers.get(self._reg("switch_devices").get(device.id))
        if not cache:
            return
        row = cache["devices_by_mac"].get(device.address)
        if row is not None and not switch_ports.is_switch(row):
            row = None                  # that MAC is no longer a switch
        state = row.get("state") if row else None
        online_now = (state == 1)
        offline_secs = self._offline_secs(cache, device.address, online_now)
        label = (switch_ports.STATE_WORDS.get(state, "Unavailable") if row else "Offline")
        if not online_now:
            if offline_secs >= self.ap_offline_grace_secs:
                device.updateStatesOnServer(switch_ports.switch_offline_states(label))
                device.updateStateImageOnServer(indigo.kStateImageSel.SensorTripped)
            else:
                self._hold_offline(device, label, "swState", "swSummary")
            return
        states = switch_ports.switch_states(row, cache["devices_by_mac"])
        uptime = _as_int(row.get("uptime"), None)
        uptimes = cache.setdefault("ap_uptime", {})
        prev = uptimes.get(device.address)
        rebooted = prev is not None and uptime is not None and uptime < prev
        if uptime is not None:
            uptimes[device.address] = uptime
        states.append({"key": "rebooted", "value": rebooted})
        states += control_states(row)
        device.updateStatesOnServer(states)
        if rebooted:
            self.logger.warning(f"{device.name}: rebooted (uptime reset)")
        device.updateStateImageOnServer(indigo.kStateImageSel.SensorTripped
                                        if row.get("overheating") is True
                                        else indigo.kStateImageSel.SensorOn)

    def _offline_secs(self, cache, mac, online_now):
        """How long this switch or access point has been not connected, kept
        in the controller's cache: 0 while it is connected."""
        off_since = cache.setdefault("ap_off_since", {})
        now = self._now()
        if online_now:
            off_since.pop(mac, None)
            return 0
        return now - off_since.setdefault(mac, now)

    @staticmethod
    def _port_target(device):
        """(switch MAC, port number) a UniFi Port device watches now."""
        return (str(device.address or "").lower(),
                poe_ports._as_int(device.pluginProps.get("portIdx")))

    def _forget_old_port_link(self, device):
        """Review 16-12-2026 (finding 31): when a port device is pointed at
        another switch or port, its stored link belongs to the old port. It is
        set to unknown before the next check, so the new port's first reading
        is a first reading and never a false 'link lost' or 'came back'."""
        watched = self._reg("port_watch").get(device.id)
        if watched is None or watched == self._port_target(device):
            return
        self._reg("port_watch").pop(device.id, None)
        if str(device.states.get("linkState", "") or "") not in ("", "unknown"):
            try:
                device.updateStateOnServer("linkState", "unknown")
            except Exception as err:
                self.logger.debug(f"{device.name}: old link state not cleared ({err})")
        self.logger.info(f"{device.name}: now watches another port, so its link starts as "
                         f"unknown until the next check.")

    def _update_port(self, device):
        """One port's states from the last poll, and the link triggers when its
        link changed. A switch that is not connected, or a port it does not
        list, is 'unknown': the ports of an offline switch are old readings, so
        no link change is reported from them.

        Review 16-12-2026: a switch row with no state reads not connected, the
        same as on the switch device. While the switch is inside the offline
        grace time (a restart or a firmware upgrade) the port keeps its states
        and only its summary says why, so a 'port went off' trigger does not
        run for every port whenever a switch is upgraded. v0.13.1: a connected
        switch clears its offline clock here too."""
        cache = self.controllers.get(self._reg("port_devices").get(device.id))
        if not cache:
            return
        idx = poe_ports._as_int(device.pluginProps.get("portIdx"))
        row = cache["devices_by_mac"].get(device.address)
        if not isinstance(row, dict):
            row = None
        state = row.get("state") if row else None
        connected = row is not None and state == 1
        if connected:
            # v0.13.1: the switch is back, so its offline clock is cleared here
            # too, not only by a switch or access point device; the next drop
            # gets its full grace time.
            self._offline_secs(cache, device.address, True)
        states = None
        if connected and idx is not None:
            clients = list((cache.get("clients_by_mac") or {}).values())
            states = switch_ports.port_states(row, idx, clients)
        if states is None:
            why = ("Port not chosen" if idx is None else
                   "Switch not reported by the controller" if not row else
                   "Switch is not connected" if not connected else
                   f"Port {idx} not listed by the controller")
            if idx is not None and not connected:
                offline_secs = self._offline_secs(cache, device.address, False)
                if offline_secs < self.ap_offline_grace_secs:
                    device.updateStatesOnServer([{"key": "portSummary",
                                                  "value": f"{why}, last reading kept"}])
                    return
            device.updateStatesOnServer(switch_ports.port_missing_states(why))
            device.updateStateImageOnServer(indigo.kStateImageSel.SensorTripped)
            return
        now_link = next(st["value"] for st in states if st["key"] == "linkState")
        before = str(device.states.get("linkState", "") or "")
        target = self._port_target(device)
        watched = self._reg("port_watch").get(device.id)
        if watched is not None and watched != target:
            before = "unknown"      # finding 31: the stored link is the old port's
        self._reg("port_watch")[device.id] = target
        device.updateStatesOnServer(states)
        device.updateStateImageOnServer(indigo.kStateImageSel.SensorOn if now_link == "up"
                                        else indigo.kStateImageSel.SensorOff)
        change = switch_ports.link_change(before, now_link)
        if change:
            self.logger.info(f"{device.name}: link {'lost' if change == 'lost' else 'came back'}")
            self._fire_event("portLinkLost" if change == "lost" else "portLinkRestored",
                             device.id)

    # -- Client device update -----------------------------------------------

    def _set_presence(self, device, new_presence):
        """Apply a debounced presence transition: update states, fire the
        matching custom event, and log the change once."""
        if device.states.get("presence") == new_presence:
            return
        from datetime import datetime
        device.updateStatesOnServer([
            {"key": "presence", "value": new_presence},
            {"key": "presenceChangedUi", "value": datetime.now().strftime("%H:%M %d-%b")},
        ])
        self.logger.info(f"{device.name}: presence -> {new_presence.upper()}")
        self._fire_event("clientArrived" if new_presence == "home" else "clientLeft",
                         source_id=device.id)

    def _update_client(self, device, geofence_only=False):
        """Work out presence for one tracked client. Called from the poll
        cycle, and from the geofence fast path in deviceUpdated, which
        re-reads the last answer rather than asking the controller.

        v0.9.1: the controller's client list is only evidence while the
        controller is answering, and only as of the poll it came from. When
        it is not answering, the geofence decides alone (or, with no
        geofence, the verdict holds); the cached row is never read. The
        geofence path never moves lastSeenEpoch or client_last_seen on,
        and (geofence_only) judges presence alone: no other trigger.
        """
        controller_id = self.client_devices.get(device.id)
        cache = self.controllers.get(controller_id)
        if not cache:
            return
        now = self._now()
        geo_home = self._geo_home_for(device)
        # When a geofence last read "on". Kept in memory only: after a restart
        # the clock starts at the first answered check without a reading.
        vouched = self._reg("geo_vouched")
        if geo_home:
            vouched[device.id] = now
        elif geo_home is False:
            vouched.pop(device.id, None)
        if not cache.get("poll_ok"):
            self._presence_without_controller(device, geo_home)
            return
        data = cache["clients_by_mac"].get(device.address)
        seen_at = cache.get("poll_epoch") or now
        missing_polls = self._reg("client_missing_polls")
        if not data:
            # Not on the network right now. Wi-Fi-only presence is patient
            # (phones nap off WiFi constantly); with a geofence paired the
            # verdict comes from the fusion table instead - away lands
            # immediately when the geofence agrees, and a napping phone
            # stays home for as long as the geofence vouches for it.
            last_seen = self.client_last_seen.get(device.id, 0.0)
            minutes = int((now - last_seen) / 60) if last_seen else 9999
            # Review 16-12-2026: answered checks in a row this client has been
            # missing from, counted once per answer (the geofence path re-reads
            # the same answer and must not count it again).
            poll_mark = cache.get("poll_epoch")
            missed = missing_polls.get(device.id, (None, 0))
            if missed[0] != poll_mark:
                missed = (poll_mark, missed[1] + 1)
                missing_polls[device.id] = missed
            # A geofence that has stopped reading is not news about the phone:
            # away_minutes runs from the later of the last sighting and the
            # last "on" reading, and nobody away comes home without Wi-Fi.
            no_reading = geo_home is None and _as_int(device.pluginProps.get("geofence_device"), 0) != 0
            counted = minutes
            if no_reading:
                counted = int((now - max(last_seen, vouched.setdefault(device.id, now))) / 60)
            verdict = fused_presence(False, counted, self.away_minutes, geo_home)
            if no_reading and device.states.get("presence") != "home":
                verdict = "away"
            if (verdict == "away" and geo_home is None and missed[1] < 2
                    and device.states.get("presence") == "home"):
                # After an outage or a restart the first answer can be the only
                # evidence, and one missed answer can be a phone napping off
                # Wi-Fi. Away needs a second answer without it.
                verdict = "home"
            source = presence_source(False, geo_home)
            summary = client_away_summary(verdict, minutes, geo_home)
            blocked = self._client_blocked(cache, device, None)
            if blocked:
                summary = f"Blocked on the controller. {summary}"
            device.updateStatesOnServer(self._blocked_states(device, blocked) + [
                {"key": "onOffState", "value": False},
                {"key": "minutesSinceSeen", "value": min(minutes, 99999)},
                {"key": "offlineSeconds",
                 "value": min(int(now - last_seen) if last_seen else minutes * 60, 9999999)},
                {"key": "presenceSource", "value": source},
                {"key": "clientSummary", "value": summary},
            ])
            if verdict == "away":
                self._set_presence(device, "away")
                device.updateStateImageOnServer(indigo.kStateImageSel.SensorOff)
            else:
                self._set_presence(device, "home")
                device.updateStateImageOnServer(indigo.kStateImageSel.SensorTripped)
            return

        # On the network: home, instantly. The sighting is dated by the poll
        # that saw it; a re-read from the geofence path writes the same time
        # again, so it can never make a phone look more recently seen.
        missing_polls.pop(device.id, None)
        seen_at = max(seen_at, self.client_last_seen.get(device.id, 0.0))
        self.client_last_seen[device.id] = seen_at
        wired = bool(data.get("is_wired", False))
        sat = _as_int(data.get("satisfaction"), None)
        signal = _as_int(data.get("signal"), None)
        ap_name = ""
        ap_data = cache["devices_by_mac"].get(data.get("ap_mac"))
        if isinstance(ap_data, dict):
            ap_name = str(ap_data.get("name") or "")
        states = [
            {"key": "onOffState", "value": True},
            {"key": "apName", "value": ap_name},
            {"key": "essid", "value": str(data.get("essid") or "")},
            {"key": "channel", "value": str(data.get("channel") or "")},
            {"key": "wired", "value": wired},
            {"key": "vendor", "value": str(data.get("oui") or "")},
            {"key": "offlineSeconds", "value": 0},
            {"key": "minutesSinceSeen", "value": 0},
            {"key": "lastSeenEpoch", "value": int(seen_at)},
            {"key": "presenceSource", "value": presence_source(True, geo_home)},
            {"key": "clientSummary", "value": client_home_summary(wired, signal, sat, ap_name)},
        ]
        # Review 16-12-2026: a figure the controller did not send (a wired
        # client has neither) is not written as 0, which a 'below' trigger
        # would take as a real reading.
        if signal is not None:
            states.append({"key": "signal", "value": signal})
        if sat is not None and sat >= 0:
            states.append({"key": "satisfaction", "value": sat})
        states += client_detail_states(data, cache["devices_by_mac"])
        blocked = self._client_blocked(cache, device, data)
        states += self._blocked_states(device, blocked)
        device.updateStatesOnServer(states)
        self._set_presence(device, "home")
        device.updateStateImageOnServer(indigo.kStateImageSel.SensorOn)
        if not geofence_only and sat is not None and 0 <= sat < self.sat_warn:
            self._fire_event("clientLowSatisfaction", source_id=device.id)

    @staticmethod
    def _blocked_states(device, blocked):
        """Review 16-12-2026: blocked is written only when the controller's
        records say, and blockedKnown says whether they have, so a False that
        means 'never read' can be told from 'not blocked'."""
        out = []
        if blocked is not None:
            out.append({"key": "blocked", "value": bool(blocked)})
        if "blockedKnown" in getattr(device, "states", {}) or blocked is not None:
            out.append({"key": "blockedKnown", "value": blocked is not None})
        return out

    @staticmethod
    def _client_blocked(cache, device, station_row):
        """v0.12.0: True or False from the controller's records, None when
        they say nothing (no read yet, or the client is not in them)."""
        known = (cache.get("known_clients") or {}).get(str(device.address or "").lower())
        return client_control.blocked_flag(known, station_row)

    def _presence_without_controller(self, device, geo_home):
        """v0.9.1: the controller is not answering, so there is no Wi-Fi
        evidence at all. A geofence with a reading decides on its own; with
        none, nothing changes until there is one or the controller answers
        again. Last-seen,
        signal and the other Wi-Fi states are left exactly as they were."""
        if geo_home is None:
            return
        verdict = "home" if geo_home else "away"
        device.updateStatesOnServer([
            {"key": "presenceSource", "value": "geofence"},
            {"key": "clientSummary",
             "value": f"{verdict.capitalize()} by the geofence. The controller is not answering."},
        ])
        self._set_presence(device, verdict)
        device.updateStateImageOnServer(indigo.kStateImageSel.SensorTripped if geo_home
                                        else indigo.kStateImageSel.SensorOff)

    # -- Custom event firing (canonical trigger pattern) --------------------

    def triggerStartProcessing(self, trigger):
        self.event_triggers[trigger.id] = trigger

    def triggerStopProcessing(self, trigger):
        self.event_triggers.pop(trigger.id, None)

    @staticmethod
    def _trigger_props(trigger):
        try:
            return dict(trigger.pluginProps or {})
        except Exception:
            return {}

    @classmethod
    def _trigger_wants(cls, trigger, source_id):
        """v0.12.0: a port trigger may name one port device ('portDevice').
        v0.14.0: every per-device trigger may name one device ('eventDevice').
        Blank or 0 means any. source_id may be one id or a set of ids (one
        UniFi device can have more than one Indigo device: the UDR7 is an
        access point and a gateway); an empty set matches only 'any'."""
        props = cls._trigger_props(trigger)
        if isinstance(source_id, (set, frozenset, list, tuple)):
            ids = list(source_id) or [None]
            return any(network_events.wanted_device(props, one) for one in ids)
        return network_events.wanted_device(props, source_id)

    def _fire_event(self, event_id, source_id=None, match=None):
        """v0.9.1: iterate a snapshot (a trigger can stop processing while
        another runs, which changed the dict mid-loop and raised), and guard
        each execute on its own so one bad trigger cannot skip the rest, or
        abort the poll that fired it.

        v0.12.0: source_id, for the port triggers, is the device that fired
        it; a trigger set to one port runs only for that port. v0.14.0: every
        device-based event passes its device, and match (a function of the
        trigger's props) adds the event's own filter, such as a Wi-Fi name."""
        for trigger in list(self.event_triggers.values()):
            if trigger.pluginTypeId != event_id:
                continue
            if source_id is not None and not self._trigger_wants(trigger, source_id):
                continue
            if match is not None and not match(self._trigger_props(trigger)):
                continue
            try:
                indigo.trigger.execute(trigger)
            except Exception as err:
                self.logger.warning(f"trigger {getattr(trigger, 'id', '?')} for "
                                    f"{event_id} failed to run: {err}")

    def _pushover(self, key, title, body, cooldown=1800):
        """Send a Pushover alert (vibrate), debounced per key by cooldown seconds.
        Sends only when 'Pushover WiFi alerts' is enabled in the plugin config -
        the point is to page the CAUSE (an AP reboot / controller down), once,
        rather than the ten symptom alerts the dropped clients would generate.

        Review 16-12-2026: the half-hour wait starts only once the alert has
        been handed to the Pushover plugin, so one that could not be sent does
        not silence the next. Returns True when it was handed over."""
        if not getattr(self, "pushover_alerts", False):
            return False
        alert_times = self.__dict__.setdefault("_alert_times", {})
        now = self._now()
        if key in alert_times and now - alert_times[key] < cooldown:
            return False
        try:
            po = indigo.server.getPlugin("io.thechad.indigoplugin.pushover")
            if not (po and po.isEnabled()):
                self.logger.warning(f"The Pushover plugin is not running, so this alert was not "
                                    f"sent: {title}.")
                return False
            props = {"msgTitle": str(title), "msgBody": str(body),
                     "msgPriority": "0", "msgSound": "vibrate"}
            if PUSHOVER_USER_TOKEN:
                props["msgUser"] = PUSHOVER_USER_TOKEN
            po.executeAction("send", props=props)
        except Exception as err:
            if self._is_stop(err):
                raise
            self.logger.error(f"The Pushover alert could not be sent ({err}): {title}.")
            return False
        alert_times[key] = now
        self.logger.info(f"Pushover alert sent: {title}.")
        return True

    # -- Device-config list callbacks ---------------------------------------

    def get_controller_list(self, filter="", valuesDict=None, typeId="", targetId=0):
        return [(str(dev_id), indigo.devices[dev_id].name) for dev_id in self.controllers]

    def get_controller_list_or_every(self, filter="", valuesDict=None, typeId="", targetId=0):
        """Review 16-12-2026 (finding 60): the Minimum RSSI menu items' list.
        "0" (a dynamic list drops an empty value) means every controller, as
        _min_rssi_controllers reads it."""
        return [("0", "Every controller")] + self.get_controller_list(
            filter, valuesDict, typeId, targetId)

    def _own_saved_mac(self, targetId, items):
        """Review 16-12-2026: the device's own saved MAC, added to its list when
        the controller does not list it now (an AP offline, a client away), so
        opening the dialog does not lose the choice."""
        try:
            saved = str(indigo.devices[int(targetId)].pluginProps.get("address") or "")
        except Exception:
            return items
        if saved and saved not in {mac for mac, _label in items}:
            items.append((saved, f"{saved} (not listed now)"))
        return items

    def get_ap_list(self, filter="", valuesDict=None, typeId="", targetId=0):
        cache = self.controllers.get(self._dialog_controller_id(valuesDict)) or {}
        items = [(mac, data.get("name") or f"{data.get('model')} {mac}")
                 for mac, data in (cache.get("devices_by_mac") or {}).items()
                 if mac and _is_access_point(data)]
        items.sort(key=lambda t: str(t[1]).lower())
        return self._own_saved_mac(targetId, items)

    def get_client_list(self, filter="", valuesDict=None, typeId="", targetId=0):
        cache = self.controllers.get(self._dialog_controller_id(valuesDict)) or {}
        connected = cache.get("clients_by_mac") or {}
        items = [(mac, data.get("name") or data.get("hostname") or data.get("oui") or mac)
                 for mac, data in connected.items() if mac]
        # v0.12.0: a blocked client is not connected, so only the controller's
        # records show it; listing it lets a device be made to unblock it.
        for mac, data in (cache.get("known_clients") or {}).items():
            if data.get("blocked") is True and mac not in connected:
                label = data.get("name") or data.get("hostname") or data.get("oui") or mac
                items.append((mac, f"{label} (blocked)"))
        items.sort(key=lambda t: str(t[1]).lower())
        return self._own_saved_mac(targetId, items)

    def get_switch_list(self, filter="", valuesDict=None, typeId="", targetId=0):
        """v0.12.0: the switches the controller lists, for the UniFi Switch dialog."""
        cache = self.controllers.get(self._dialog_controller_id(valuesDict)) or {}
        items = [(mac, poe_ports.device_label(row, mac))
                 for mac, row in (cache.get("devices_by_mac") or {}).items()
                 if mac and switch_ports.is_switch(row)]
        items.sort(key=lambda t: t[1].lower())
        return items or [(POE_NO_DEVICE, "- no switch reported yet -")]

    def get_gateway_list(self, filter="", valuesDict=None, typeId="", targetId=0):
        """v0.14.0: the gateways the controller lists, for the UniFi Gateway dialog."""
        cache = self.controllers.get(self._dialog_controller_id(valuesDict)) or {}
        items = [(mac, poe_ports.device_label(row, mac))
                 for mac, row in (cache.get("devices_by_mac") or {}).items()
                 if mac and gateway_mod.is_gateway(row)]
        items.sort(key=lambda t: t[1].lower())
        return items or [(POE_NO_DEVICE, "- no gateway reported yet -")]

    def get_port_host_list(self, filter="", valuesDict=None, typeId="", targetId=0):
        """v0.12.0: every switch, gateway or access point that lists ports, for
        the UniFi Port dialog and the Add Port Devices menu item."""
        cache = self.controllers.get(self._dialog_controller_id(valuesDict)) or {}
        items = [(mac, poe_ports.device_label(row, mac))
                 for mac, row in (cache.get("devices_by_mac") or {}).items()
                 if mac and switch_ports.has_ports(row)]
        items.sort(key=lambda t: t[1].lower())
        return items or [(POE_NO_DEVICE, "- no switch reported yet -")]

    def get_port_choice_list(self, filter="", valuesDict=None, typeId="", targetId=0):
        """v0.12.0: every port on the chosen device, with what is on it."""
        cache = self.controllers.get(self._dialog_controller_id(valuesDict)) or {}
        mac = str((valuesDict or {}).get("address") or "")
        row = (cache.get("devices_by_mac") or {}).get(mac)
        if not row:
            return [(POE_NO_PORT, "- choose a switch first -")]
        return poe_ports.port_menu(row, list((cache.get("clients_by_mac") or {}).values())) \
            or [(POE_NO_PORT, "- no ports listed -")]

    def get_port_device_choices(self, filter="", valuesDict=None, typeId="", targetId=0):
        """v0.12.0: the trigger dialog's port list: any port, or one UniFi Port device.

        Lists every port device on every switch. menu_add_port_devices checks
        only the ports of the one switch it is making devices for."""
        items = [(str(dev.id), dev.name) for dev in indigo.devices.iter("self")
                 if dev.deviceTypeId == "unifiPort"]
        items.sort(key=lambda t: t[1].lower())
        return [("0", "- any port -")] + items

    # v0.14.0: the event dialogs' device menu, by the kind each event is about.
    EVENT_DEVICE_TYPES = {
        "apRebooted": ("unifiAP",), "configIssueFound": ("unifiAP",),
        "apHighUtilisation": ("unifiAP",),
        "clientLowSatisfaction": ("unifiClient",), "clientArrived": ("unifiClient",),
        "clientLeft": ("unifiClient",),
        "controllerUnreachable": ("unifiController",), "wlanDegraded": ("unifiController",),
        "wanLost": ("unifiController",), "wanRestored": ("unifiController",),
        "clientJoined": ("unifiController",),
        "firmwareUpdateWaiting": ("unifiAP", "unifiSwitch", "unifiGateway"),
    }
    # v0.15.0: the triggers that come from the controller's live event stream.
    EVENT_DEVICE_TYPES.update(event_hooks.STREAM_EVENT_DEVICE_TYPES)
    EVENT_ANY_WORDS = {"unifiAP": "access point", "unifiClient": "client",
                       "unifiController": "controller", "unifiSwitch": "device",
                       "unifiGateway": "device"}

    def get_event_device_choices(self, filter="", valuesDict=None, typeId="", targetId=0):
        """v0.14.0: any device of the event's kind, or one of them."""
        kinds = self.EVENT_DEVICE_TYPES.get(typeId) or ()
        items = [(str(dev.id), dev.name) for dev in indigo.devices.iter("self")
                 if dev.deviceTypeId in kinds]
        items.sort(key=lambda t: t[1].lower())
        word = ("device" if len(kinds) > 1
                else self.EVENT_ANY_WORDS.get(kinds[0] if kinds else "", "device"))
        return [("0", f"- any {word} -")] + items

    def menuChanged(self, valuesDict=None, typeId=None, devId=None):
        return valuesDict

    # -- Actions (cmd/devmgr) -----------------------------------------------------

    AP_COMMANDS = {
        "restart":      ("Restart Access Point", "restart"),
        "set-locate":   ("Locate Access Point", "flash its light"),
        "unset-locate": ("Stop Locating Access Point", "stop flashing its light"),
    }

    def _controller_host(self, controller):
        """The controller's own address, cleaned, or '' when it cannot be read."""
        try:
            return clean_host(self._resolve_creds(controller)[0])
        except Exception:
            return ""

    def _ap_command(self, device, cmd, **extra):
        """Send Restart, Locate or Stop Locating to one access point, after the
        checks. v0.13.0 (review 16-12-2026): a restart is refused for a console
        that is also the router (a Dream Router or Dream Machine has an access
        point device too) and for an access point the controller does not show
        as connected, and one access point is restarted at most once in
        AP_RESTART_WAIT_SECONDS. A lost reply is "may have", never "failed",
        and is never sent again blind: the next check reads the uptime."""
        title, doing = self.AP_COMMANDS.get(cmd, (cmd, cmd))
        controller_id = self.ap_devices.get(device.id)
        try:
            controller = indigo.devices[controller_id]
        except Exception:
            self.logger.error(f"{title}: {device.name} has no controller bound, so nothing was sent.")
            return
        # v0.11.0: while the controller is refusing sign-ins, an action must not
        # sign in again either: each refusal keeps the lockout going. And, as
        # for a PoE power cycle, nothing is sent to a controller that is not
        # answering its checks.
        cache = self.controllers.get(controller_id) or {}
        refused = self._refused_words(controller, cache)
        if refused:
            self.logger.error(f"{title}: nothing was sent to {device.name}, because {refused}.")
            return
        session = cache.get("session")
        if not cache.get("poll_ok") or session is None:
            self.logger.error(f"{title}: nothing was sent to {device.name}, because "
                              f"{controller.name} is not answering at the moment.")
            return
        mac = str(device.address or "").lower()
        key = mac
        if cmd == "restart":
            row = (cache.get("devices_by_mac") or {}).get(device.address) or \
                (cache.get("devices_by_mac") or {}).get(mac)
            reason = self._restart_refusal(controller, row)
            if reason:
                self.logger.error(f"{title}: {device.name} was not restarted, because {reason}.")
                return
            last = self._reg("ap_restart_at").get(key)
            now = self._now()
            if last is not None and now - last < AP_RESTART_WAIT_SECONDS:
                wait = AP_RESTART_WAIT_SECONDS - (now - last)
                self.logger.warning(f"{title}: {device.name} was asked to restart less than "
                                    f"{minutes_text(AP_RESTART_WAIT_SECONDS)} ago, so it was not "
                                    f"asked again. Try again in {minutes_text(max(60, wait))}.")
                return
        try:
            result = session.command(device.address, cmd, **extra)
        except UniFiLoginRefused as err:
            self._login_refused(controller, cache, err)
            self.logger.error(f"{title}: nothing was sent to {device.name}, because the "
                              f"controller refused the sign-in.")
            return
        except UniFiSignInHeld as err:
            self.logger.error(f"{title}: nothing was sent to {device.name}, because {err}.")
            return
        except Exception as err:        # command() sorts its own; this is a slip
            result = None
            outcome, msg = "unknown", f"the controller did not answer ({err}), so it may have acted"
        if result is not None:
            outcome, msg = write_outcome(result)
        if cmd == "restart" and outcome in ("done", "unknown", "refused"):
            self._reg("ap_restart_at")[key] = self._now()
        if outcome == "done":
            if cmd == "restart":
                self.logger.info(f"{title}: {device.name} was told to restart. Its Wi-Fi drops "
                                 f"for a minute or two, and the next check shows its uptime "
                                 f"starting again.")
            else:
                self.logger.info(f"{title}: {device.name} was told to {doing}.")
            self.next_update = 0.0
        elif outcome == "unknown":
            self.logger.warning(f"{title}: {device.name} was asked to {doing}, but {msg}. It was "
                                f"not sent again; the next check shows what happened.")
            self.next_update = 0.0
        elif outcome == "not sent":
            self.logger.error(f"{title}: nothing reached the controller for {device.name}, so "
                              f"it cannot have acted ({msg}).")
        else:
            code = getattr(result, "code", "")
            why = poe_ports.refusal_words(code) if code else msg
            self.logger.error(f"{title}: {device.name} did not {doing}, because {why}.")

    def _restart_refusal(self, controller, row):
        """Why this access point must not be restarted, or '' when it may be."""
        if not isinstance(row, dict) or not row:
            return "the controller does not list it at the moment"
        ip = str(row.get("ip") or "")
        host = self._controller_host(controller)
        if str(row.get("type") or "").lower() in GATEWAY_TYPES or (ip and ip == host):
            return ("this is the router as well, so restarting it would take the internet "
                    "and the controller down")
        if _as_int(row.get("state"), -1) != 1:
            return "the controller does not show it as connected at the moment"
        return ""

    def action_restart_ap(self, action, device):
        self._ap_command(device, "restart")

    def action_locate_ap(self, action, device):
        self._ap_command(device, "set-locate")

    def action_unlocate_ap(self, action, device):
        self._ap_command(device, "unset-locate")

    # -- Switch and access point controls (v0.14.0) -------------------------------
    #
    # Locate and the light on switches and access points, Restart for
    # switches, Disable and Enable for access points. Built from the
    # controller's documented devmgr commands (set-locate, unset-locate,
    # restart) and, for the light and disabled flag, from durosity's and
    # kw123's plugins (both MIT), which set led_override and disabled on the
    # device; see unifi_api.set_device_led. Not yet proven on a controller.

    DEVICE_OPS = {
        "locate":      ("Locate", "flash its light"),
        "unlocate":    ("Stop Locating", "stop flashing its light"),
        "led_on":      ("Light On", "turn its light on"),
        "led_off":     ("Light Off", "turn its light off"),
        "led_default": ("Light Follows Site", "follow the site's light setting"),
        "restart":     ("Restart Switch", "restart"),
        "disable":     ("Disable Access Point", "be disabled"),
        "enable":      ("Enable Access Point", "be enabled"),
    }

    # Audit 16-12-2026 (F4): Indigo ANDs the parts of a deviceFilter, so the
    # actions for more than one device type list all this plugin's devices
    # ("self") and the type is checked here, in words, before anything else.
    DEVICE_OP_TYPES = {
        "locate": ("unifiSwitch",), "unlocate": ("unifiSwitch",),
        "restart": ("unifiSwitch",),
        "disable": ("unifiAP",), "enable": ("unifiAP",),
        "led_on": ("unifiAP", "unifiSwitch"), "led_off": ("unifiAP", "unifiSwitch"),
        "led_default": ("unifiAP", "unifiSwitch"),
    }
    TYPE_WORDS = {"unifiAP": "a UniFi Access Point device", "unifiSwitch": "a UniFi Switch device",
                  "unifiGateway": "a UniFi Gateway device", "unifiClient": "a UniFi WiFi Client device"}
    RECORD_TYPES = ("unifiAP", "unifiSwitch", "unifiGateway", "unifiClient")

    def _controller_id_of(self, device):
        for name in ("ap_devices", "switch_devices", "gateway_devices", "client_devices"):
            registry = self.__dict__.get(name) or {}
            if device.id in registry:
                return registry[device.id]
        return None

    def _device_command(self, device, op):
        """Send one control to a switch or access point, after the checks.
        A lost reply is "may have" and is never sent again: the next check
        shows what happened. Returns the outcome word (for tests)."""
        title, doing = self.DEVICE_OPS.get(op, (op, op))
        kind = "switch" if device.deviceTypeId == "unifiSwitch" else "access point"
        title = title.replace("Locate", f"Locate {'Switch' if kind == 'switch' else 'Access Point'}", 1) \
            if op in ("locate", "unlocate") else title
        controller_id = self._controller_id_of(device)
        try:
            controller = indigo.devices[controller_id]
        except Exception:
            self.logger.error(f"{title}: {device.name} has no controller bound, so nothing was sent.")
            return "not sent"
        cache = self.controllers.get(controller_id) or {}
        refused = self._refused_words(controller, cache)
        if refused:
            self.logger.error(f"{title}: nothing was sent to {device.name}, because {refused}.")
            return "not sent"
        session = cache.get("session")
        if not cache.get("poll_ok") or session is None:
            self.logger.error(f"{title}: nothing was sent to {device.name}, because "
                              f"{controller.name} is not answering at the moment.")
            return "not sent"
        if self._never_change():
            self.logger.error(f"{title}: nothing was sent to {device.name}, because "
                              f"{UniFiReadOnly()}.")
            return "not sent"
        allowed = self.DEVICE_OP_TYPES.get(op, ())
        if device.deviceTypeId not in allowed:
            words = " or ".join(self.TYPE_WORDS[t] for t in allowed)
            self.logger.error(f"{title}: {device.name} is not {words}, so nothing was sent. "
                              f"Choose {words} in the action.")
            return "not sent"
        self._note_unproven("devicecontrol")
        mac = str(device.address or "").lower()
        devices = cache.get("devices_by_mac") or {}
        clients = cache.get("clients_by_mac") or {}
        row = devices.get(device.address) or devices.get(mac)
        if not isinstance(row, dict) or not row:
            self.logger.error(f"{title}: nothing was sent to {device.name}, because the "
                              f"controller does not list it at the moment.")
            return "not sent"
        host = self._controller_host(controller)
        waits = self._reg("device_op_at")
        now = self._now()
        wait_key, wait_for = None, 0
        if op == "restart":
            path, known = device_control.my_path(devices, clients, self._my_macs(),
                                                 self._my_addresses(controller))
            reason = device_control.restart_refusal(row, host, mac in path, devices)
            if reason:
                self.logger.error(f"{title}: {device.name} was not restarted, because {reason}.")
                return "refused here"
            if not known:
                # Audit 16-12-2026: refuse, as Block Client does, rather than
                # restart a switch that might carry the plugin's own link.
                self.logger.error(f"{title}: {device.name} was not restarted, because the "
                                  f"controller does not say which switch the computer running "
                                  f"Indigo is plugged into, so the plugin cannot rule out "
                                  f"cutting itself off. Restart it from UniFi Network instead.")
                return "refused here"
            wait_key, wait_for = ("restart", mac), DEVICE_RESTART_WAIT_SECONDS
        elif op == "disable":
            reason = device_control.disable_refusal(row, devices, clients, host,
                                                    self._my_macs(), self._my_addresses(controller))
            if reason:
                self.logger.error(f"{title}: {device.name} was not disabled, because {reason}.")
                return "refused here"
            wait_key, wait_for = ("disable", mac), DEVICE_RESTART_WAIT_SECONDS
        elif op in ("led_on", "led_off", "led_default"):
            wait_key, wait_for = ("led", mac), LED_WAIT_SECONDS
        if wait_key is not None:
            last = waits.get(wait_key)
            if last is not None and now - last < wait_for:
                left = wait_for - (now - last)
                self.logger.warning(f"{title}: {device.name} was asked less than "
                                    f"{minutes_text(wait_for)} ago, so it was not asked again. "
                                    f"Try again in {minutes_text(max(60, left))}.")
                return "waiting"
        cut = (device_control.cut_off_words(devices, clients, mac)
               if op in ("restart", "disable") else "")
        try:
            if op in ("locate", "unlocate", "restart"):
                cmd = {"locate": "set-locate", "unlocate": "unset-locate"}.get(op, op)
                result = session.command(device.address, cmd)
            elif op in ("disable", "enable"):
                result = session.set_device_disabled(row.get("_id"), mac, op == "disable")
            else:
                result = session.set_device_led(row.get("_id"), mac, op.split("_", 1)[1])
        except UniFiLoginRefused as err:
            self._login_refused(controller, cache, err)
            self.logger.error(f"{title}: nothing was sent to {device.name}, because the "
                              f"controller refused the sign-in.")
            return "not sent"
        except UniFiSignInHeld as err:
            self.logger.error(f"{title}: nothing was sent to {device.name}, because {err}.")
            return "not sent"
        except Exception as err:
            result = None
            outcome, msg = "unknown", f"the controller did not answer ({err}), so it may have acted"
        if result is not None:
            outcome, msg = write_outcome(result)
        if wait_key is not None and outcome not in ("not sent", "unchanged"):
            waits[wait_key] = self._now()
        cut_words = f" This cuts off {cut} until it is back." if cut else ""
        if outcome in ("done", "unconfirmed"):
            # Audit 16-12-2026 (F6): the controller's own words, which cover a
            # read-back that failed as well as a device no longer listed.
            extra = (f" {msg[:1].upper()}{msg[1:]}." if outcome == "unconfirmed" and msg else "")
            self.logger.info(f"{title}: {device.name} was told to {doing}.{extra}{cut_words}")
            self.next_update = 0.0
        elif outcome == "unchanged":
            self.logger.info(f"{title}: {device.name}: {msg}.")
        elif outcome == "unknown":
            self.logger.warning(f"{title}: {device.name} was asked to {doing}, but {msg}. It "
                                f"was not sent again; the next check shows what happened."
                                f"{cut_words}")
            self.next_update = 0.0
        elif outcome == "not sent":
            self.logger.error(f"{title}: nothing reached the controller for {device.name}, so "
                              f"it cannot have acted ({msg}).")
        elif outcome == "not stored":
            self.logger.error(f"{title}: {device.name}: {msg}, so the change did not stick.")
        else:
            code = getattr(result, "code", "")
            why = poe_ports.refusal_words(code) if code else msg
            self.logger.error(f"{title}: {device.name} did not {doing}, because {why}.")
        return outcome

    def action_locate_switch(self, action, device):
        self._device_command(device, "locate")

    def action_unlocate_switch(self, action, device):
        self._device_command(device, "unlocate")

    def action_restart_switch(self, action, device):
        self._device_command(device, "restart")

    def action_led_on(self, action, device):
        self._device_command(device, "led_on")

    def action_led_off(self, action, device):
        self._device_command(device, "led_off")

    def action_led_default(self, action, device):
        self._device_command(device, "led_default")

    def action_disable_ap(self, action, device):
        self._device_command(device, "disable")

    def action_enable_ap(self, action, device):
        self._device_command(device, "enable")

    # -- Client actions (v0.12.0): block, unblock, reconnect ----------------------

    def action_block_client(self, action, device):
        self._client_command(device, "block")

    def action_unblock_client(self, action, device):
        self._client_command(device, "unblock")

    def action_reconnect_client(self, action, device):
        self._client_command(device, "reconnect")

    def _my_macs(self):
        """This Mac's own interface MACs, read from the local system. Kept for
        the run once found; v0.13.0: an empty answer is not kept, so a failed
        read is tried again rather than switching the guard off for good."""
        found = self._reg("_my_macs_found")
        if not found.get("macs"):
            found["macs"] = client_control.local_macs()
        return found["macs"]

    def _my_addresses(self, controller):
        """This Mac's own addresses, found once for each controller a run (an
        empty answer is asked again next time, v0.13.0)."""
        found = self._reg("_my_addrs")
        if not found.get(controller.id):
            found[controller.id] = client_control.local_addresses(self._controller_host(controller))
        return found[controller.id]

    def _client_command(self, device, kind):
        """Send Block, Unblock or Reconnect for one WiFi Client device, after
        the checks. Never signs in during a refused-sign-in wait, and never
        sends to a controller that is not answering.

        v0.13.0 (review 16-12-2026): a lost reply is "may have", arms the
        once-a-minute wait and is read back, never sent again blind; a block is
        refused when this Mac's own addresses cannot be read, and for the
        client at the controller's own address."""
        title = {"block": "Block Client", "unblock": "Unblock Client",
                 "reconnect": "Reconnect Client"}[kind]
        controller_id = self.client_devices.get(device.id)
        try:
            controller = indigo.devices[controller_id]
        except Exception:
            self.logger.error(f"{title}: {device.name} has no controller bound, so nothing was sent.")
            return
        cache = self.controllers.get(controller_id) or {}
        refused = self._refused_words(controller, cache)
        if refused:
            self.logger.error(f"{title}: nothing was sent for {device.name}, because {refused}.")
            return
        session = cache.get("session")
        if not cache.get("poll_ok") or session is None:
            self.logger.error(f"{title}: nothing was sent for {device.name}, because "
                              f"{controller.name} is not answering at the moment.")
            return
        mac = client_control.valid_mac(device.address)
        if not mac:
            self.logger.error(f"{title}: {device.name} has no valid MAC address, so nothing was sent.")
            return
        row = (cache.get("clients_by_mac") or {}).get(mac)
        known = (cache.get("known_clients") or {}).get(mac)
        if kind == "block":
            reason = client_control.block_refusal(mac, row or known,
                                                  set(cache.get("devices_by_mac") or {}),
                                                  self._my_addresses(controller),
                                                  self._my_macs(),
                                                  self._controller_host(controller))
        elif kind == "reconnect":
            reason = client_control.reconnect_refusal(row)
        else:
            reason = ""
        if reason:
            self.logger.error(f"{title}: nothing was sent for {device.name}, because {reason}.")
            return
        key = (mac, kind)
        now = self._now()
        last = self._reg("client_cmd_at").get(key)
        if last is not None and now - last < CLIENT_COMMAND_WAIT_SECONDS:
            self.logger.warning(f"{title}: {device.name} was sent this less than "
                                f"{minutes_text(CLIENT_COMMAND_WAIT_SECONDS)} ago, so it was not sent again.")
            return
        self._note_unproven("client")
        try:
            result = session.station_command(mac, client_control.command_words(kind))
        except UniFiLoginRefused as err:
            self._login_refused(controller, cache, err)
            self.logger.error(f"{title}: nothing was sent for {device.name}, because the "
                              f"controller refused the sign-in.")
            return
        except UniFiSignInHeld as err:
            self.logger.error(f"{title}: nothing was sent for {device.name}, because {err}.")
            return
        except Exception as err:        # station_command sorts its own; this is a slip
            result = None
            outcome, msg = "unknown", f"the controller did not answer ({err}), so it may have acted"
        if result is not None:
            outcome, msg = write_outcome(result)
        if outcome == "not sent":
            self.logger.error(f"{title}: nothing reached the controller for {device.name}, so "
                              f"it cannot have acted ({msg}).")
            return
        if outcome == "refused":
            code = getattr(result, "code", "")
            why = poe_ports.refusal_words(code) if code else msg
            self.logger.error(f"{title} failed for {device.name}, because {why}.")
            return
        self._reg("client_cmd_at")[key] = self._now()
        self.next_update = 0.0
        if kind == "reconnect":
            if outcome == "unknown":
                self.logger.warning(f"{title}: {device.name} was told to drop off and rejoin, "
                                    f"but {msg}. It was not sent again; watch its status.")
                return
            self.logger.info(f"{title}: {device.name} was told to drop off and rejoin. The "
                             f"controller says yes whether or not it was on Wi-Fi, so watch "
                             f"its status to see it happen.")
            return
        cache["known_at"] = 0           # read the controller's records again at the next check
        if outcome == "unknown":
            self.logger.warning(f"{title}: the controller may have acted for {device.name}, "
                                f"because {msg}. It was not sent again; the plugin reads its "
                                f"records back to see.")
        self._say_block_result(device, session, cache, mac, kind == "block", title,
                               sure=(outcome == "done"))

    def _say_block_result(self, device, session, cache, mac, want_blocked, title, sure=True):
        """Read the controller's record of this client back, and say whether it
        now shows what was asked. A yes from the controller is not the proof.
        v0.13.0: the read waits ACTION_READ_SECONDS at most (it runs on the
        callback thread), and after a lost reply (sure False) a record that
        does not show it reads as "not done, as far as can be seen"."""
        try:
            rows = session.get_known_clients(read_timeout=ACTION_READ_SECONDS)
        except UniFiLoginRefused as err:
            controller = indigo.devices[self.client_devices.get(device.id)]
            self._login_refused(controller, cache, err)
            return
        except Exception as err:
            said = "the controller said yes" if sure else "the controller's answer was lost"
            self.logger.info(f"{title}: {said} for {device.name}, but its records could not "
                             f"be read back to check ({err}). The next check reads them again.")
            return
        cache["known_clients"] = {str(r.get("mac") or "").lower(): r
                                  for r in rows if isinstance(r, dict) and r.get("mac")}
        flag = client_control.blocked_flag(cache["known_clients"].get(mac))
        word = "blocked" if want_blocked else "no longer blocked"
        if flag is want_blocked:
            self.logger.info(f"{title}: {device.name} is now {word} on the controller.")
        elif sure:
            self.logger.warning(f"{title}: the controller said yes for {device.name}, but its "
                                f"records do not yet show it {word}. Check in UniFi Network.")
        else:
            self.logger.warning(f"{title}: the controller's records do not show {device.name} "
                                f"{word}, so as far as can be seen it was not done. It can be "
                                f"sent again in {minutes_text(CLIENT_COMMAND_WAIT_SECONDS)}.")

    def validateActionConfigUi(self, valuesDict, typeId, devId):
        """Review 16-12-2026 (finding 93): every refusal carries a plain-words
        alert as well as the red field, so nobody has to hover over a label
        to read why."""
        if typeId == "powerCyclePoePort":
            errors = self._validate_poe_cycle(valuesDict)
            if errors:
                out = indigo.Dict()
                for key, words in errors.items():
                    out[key] = words
                out["showAlertText"] = next(iter(errors.values()))
                return (False, valuesDict, out)
            return (True, valuesDict)
        if typeId in ("turnSwitchPortOff", "turnSwitchPortOn", "setSwitchPortPoeMode",
                      "setPoeModeThisPort"):
            errors = self._validate_port_change(valuesDict, typeId)
            if typeId == "setPoeModeThisPort" and not errors:
                words = self._device_action_refusal(typeId, devId)
                if words:
                    errors = {"poeMode": words}
            if errors:
                out = indigo.Dict()
                for key, words in errors.items():
                    out[key] = words
                out["showAlertText"] = next(iter(errors.values()))
                return (False, valuesDict, out)
            return (True, valuesDict)
        if typeId in self.DEVICE_ACTION_TYPES:
            words = self._device_action_refusal(typeId, devId)
            if words:
                out = indigo.Dict()
                out["showAlertText"] = words
                return (False, valuesDict, out)
            return (True, valuesDict)
        if typeId == "setApTxPower" and valuesDict.get("powerMode") == "custom":
            try:
                dbm = int(str(valuesDict.get("customDbm", "")).strip())
            except ValueError:
                dbm = None
            if dbm is None or not (TX_POWER_MIN_DBM <= dbm <= TX_POWER_MAX_DBM):
                out = indigo.Dict()
                out["customDbm"] = (f"Enter a whole number of dBm from {TX_POWER_MIN_DBM} "
                                    f"to {TX_POWER_MAX_DBM}.")
                out["showAlertText"] = out["customDbm"]
                return (False, valuesDict, out)
        return (True, valuesDict)

    # Review 16-12-2026 (finding 93): the device each device action needs.
    DEVICE_ACTION_TYPES = {
        "blockClient": ("unifiClient", "a UniFi WiFi Client device"),
        "unblockClient": ("unifiClient", "a UniFi WiFi Client device"),
        "reconnectClient": ("unifiClient", "a UniFi WiFi Client device"),
        "powerCycleThisPort": ("unifiPort", "a UniFi Port device"),
        # 0.15.0
        "turnThisPortOff": ("unifiPort", "a UniFi Port device"),
        "turnThisPortOn": ("unifiPort", "a UniFi Port device"),
        "setPoeModeThisPort": ("unifiPort", "a UniFi Port device"),
        # v0.14.0
        "locateSwitch": ("unifiSwitch", "a UniFi Switch device"),
        "unlocateSwitch": ("unifiSwitch", "a UniFi Switch device"),
        "restartSwitch": ("unifiSwitch", "a UniFi Switch device"),
        "disableAP": ("unifiAP", "a UniFi Access Point device"),
        "enableAP": ("unifiAP", "a UniFi Access Point device"),
        "ledOn": (("unifiAP", "unifiSwitch"), "a UniFi Access Point or Switch device"),
        "ledOff": (("unifiAP", "unifiSwitch"), "a UniFi Access Point or Switch device"),
        "ledDefault": (("unifiAP", "unifiSwitch"), "a UniFi Access Point or Switch device"),
        "showRecord": (("unifiAP", "unifiSwitch", "unifiGateway", "unifiClient"),
                       "a UniFi Access Point, Switch, Gateway or Client device"),
    }

    def _device_action_refusal(self, typeId, devId):
        """Plain words saying why this device cannot take the action, or ""."""
        type_id, words = self.DEVICE_ACTION_TYPES[typeId]
        try:
            device = indigo.devices[int(devId)]
        except Exception:
            return f"Choose {words} for this action."
        allowed = type_id if isinstance(type_id, tuple) else (type_id,)
        if device.deviceTypeId not in allowed:
            return f"Choose {words} for this action."
        if isinstance(type_id, tuple):
            return ""
        if type_id in ("unifiSwitch", "unifiAP"):
            return "" if str(device.address or "").strip() else (
                f"{device.name} has no MAC address. Open its settings and choose the device again.")
        if type_id == "unifiClient":
            if not client_control.valid_mac(device.address):
                return (f"{device.name} has no valid MAC address. Open its settings and "
                        f"choose the client again.")
            return ""
        if not str(device.address or "").strip():
            return f"{device.name} has no switch chosen. Open its settings and choose one."
        if poe_ports._as_int(device.pluginProps.get("portIdx")) is None:
            return f"{device.name} has no port chosen. Open its settings and choose one."
        return ""

    def action_set_tx_power(self, action, device):
        """v0.9.0: set one band's transmit power on this AP, then poll at once.

        v0.13.0 (review 16-12-2026): like the other writes, nothing is sent to
        a controller that is not answering, and this never signs in; one band
        of one access point is changed at most once in TX_POWER_WAIT_SECONDS; a
        call with no band or power mode (a script) is refused rather than given
        defaults; the reads ask for this one access point with a short wait;
        and a change the controller took but that could not be read back is
        said as such, not as "not changed"."""
        props = getattr(action, "props", None) or {}
        radio = str(props.get("band") or "").strip()
        mode = str(props.get("powerMode") or "").strip()
        title = "Set Access Point Transmit Power"
        if radio not in RADIO_NAMES or not mode:
            self.logger.error(f"{title}: nothing was sent for {device.name}, because the action "
                              f"does not say which band and power mode to set.")
            return
        power = props.get("customDbm") if mode == "custom" else None
        band = RADIO_NAMES.get(radio, radio)
        controller_id = self.ap_devices.get(device.id)
        cache = self.controllers.get(controller_id)
        if cache is None:
            self.logger.error(f"{device.name}: no controller bound, so the {band} power was not changed.")
            return
        controller = indigo.devices[controller_id]
        refused = self._refused_words(controller, cache)
        if refused:
            self.logger.error(f"{device.name}: the {band} power was not changed, because {refused}.")
            return
        session = cache.get("session")
        if not cache.get("poll_ok") or session is None:
            self.logger.error(f"{device.name}: the {band} power was not changed, because "
                              f"{controller.name} is not answering at the moment.")
            return
        ap_id = (cache.get("devices_by_mac", {}).get(device.address) or {}).get("_id")
        if not ap_id:
            self.logger.error(f"{device.name}: the controller has not reported this access point yet, "
                              f"so the {band} power was not changed.")
            return
        key = (str(device.address or "").lower(), radio)
        now = self._now()
        last = self._reg("tx_power_at").get(key)
        if last is not None and now - last < TX_POWER_WAIT_SECONDS:
            wait = TX_POWER_WAIT_SECONDS - (now - last)
            self.logger.warning(f"{device.name}: the {band} power was changed less than "
                                f"{minutes_text(TX_POWER_WAIT_SECONDS)} ago, so it was not changed "
                                f"again. Try again in {minutes_text(max(60, wait))}.")
            return
        try:
            result = session.set_radio_tx_power(ap_id, radio, mode, power, mac=device.address)
        except UniFiLoginRefused as err:
            self._login_refused(controller, cache, err)
            self.logger.error(f"{device.name}: the {band} power was not changed, because the "
                              f"controller refused the sign-in.")
            return
        except UniFiSignInHeld as err:
            self.logger.error(f"{device.name}: the {band} power was not changed, because {err}.")
            return
        except Exception as err:        # the API sorts its own; this is a slip
            result = None
            outcome, msg = "unknown", f"the controller did not answer ({err}), so it may have taken it"
        if result is not None:
            outcome, msg = write_outcome(result)
        msg = msg.rstrip(". ")
        refusal = getattr(result, "refusal", None)
        if refusal is not None:
            self._login_refused(controller, cache, refusal)
        if outcome not in ("unchanged", "would change", "not sent"):
            self._reg("tx_power_at")[key] = self._now()
        if outcome == "done":
            self.logger.info(f"{device.name}: {band} transmit power {msg}.")
            self.next_update = 0.0
        elif outcome == "unchanged":
            self.logger.info(f"{device.name}: {band} transmit power {msg}.")
        elif outcome in ("unknown", "unconfirmed"):
            self.logger.warning(f"{device.name}: the {band} transmit power was probably changed to "
                                f"{describe_tx_power(mode, power)}, but {msg}. It was not sent "
                                f"again; the next check shows it.")
            self.next_update = 0.0
        elif outcome == "not stored":
            self.logger.error(f"{device.name}: the {band} transmit power was sent, but {msg}.")
            self.next_update = 0.0
        else:
            self.logger.error(f"{device.name}: the {band} transmit power was not changed, because "
                              f"{msg}.")

    # -- Power Cycle PoE Port (v0.11.0) -------------------------------------------

    def _dialog_controller_id(self, valuesDict):
        """The controller chosen in the dialog, or the only one there is."""
        try:
            chosen = int((valuesDict or {}).get("unifi_controller") or 0)
        except (TypeError, ValueError):
            chosen = 0
        if chosen in self.controllers:
            return chosen
        if len(self.controllers) == 1:
            return next(iter(self.controllers))
        return 0

    def get_poe_device_list(self, filter="", valuesDict=None, typeId="", targetId=0):
        """Every switch, gateway or access point with a PoE port, from the
        controller's last answer. Nothing is typed, so no MAC can be mistyped."""
        cache = self.controllers.get(self._dialog_controller_id(valuesDict)) or {}
        items = poe_ports.poe_device_menu(cache.get("devices_by_mac"))
        return items or [(POE_NO_DEVICE, "- no PoE switch reported yet -")]

    def get_poe_port_list(self, filter="", valuesDict=None, typeId="", targetId=0):
        """Every port on the chosen device, with what is on it and its PoE state."""
        cache = self.controllers.get(self._dialog_controller_id(valuesDict)) or {}
        mac = str((valuesDict or {}).get("poeDevice") or "")
        row = (cache.get("devices_by_mac") or {}).get(mac)
        if not row:
            return [(POE_NO_PORT, "- choose a device first -")]
        clients = list((cache.get("clients_by_mac") or {}).values())
        return poe_ports.port_menu(row, clients, cache.get("devices_by_mac"))

    def _validate_poe_cycle(self, valuesDict):
        """Field errors for the Power Cycle PoE Port dialog, {} when it is fine."""
        errors = {}
        controller_id = self._dialog_controller_id(valuesDict)
        if not controller_id:
            errors["unifi_controller"] = "Choose the UniFi controller."
            return errors
        mac = str(valuesDict.get("poeDevice") or "")
        if mac in ("", POE_NO_DEVICE):
            errors["poeDevice"] = "Choose the switch or gateway."
            return errors
        if poe_ports._as_int(valuesDict.get("portIdx")) is None:
            errors["portIdx"] = "Choose the port."
            return errors
        cache = self.controllers.get(controller_id) or {}
        row = (cache.get("devices_by_mac") or {}).get(mac)
        if row is None:
            # The controller has not answered since the plugin started. The
            # action checks again when it runs, so the choice is kept.
            return errors
        reason = self._poe_refusal(controller_id, cache, row, valuesDict.get("portIdx"))
        if reason:
            errors["portIdx"] = f"This port cannot be power-cycled: {reason}."
        return errors

    def _poe_refusal(self, controller_id, cache, row, idx):
        """poe_ports.power_cycle_refusal with what the plugin knows: the other
        UniFi devices (a port feeding a switch or gateway is refused), the
        clients, and this Mac's own addresses (v0.13.0)."""
        try:
            controller = indigo.devices[controller_id]
            mine, own = self._my_addresses(controller), self._my_macs()
        except Exception:
            mine, own = set(), set()
        return poe_ports.power_cycle_refusal(row, idx, cache.get("devices_by_mac"),
                                             list((cache.get("clients_by_mac") or {}).values()),
                                             mine, own)

    def _recent_poe_requests(self, key, now):
        recent = [t for t in self.poe_requests.get(key, []) if now - t < 24 * 3600]
        self.poe_requests[key] = recent
        return recent

    def action_power_cycle_poe(self, action, device=None):
        """Ask a switch or gateway to cut and restore PoE on one port, then
        watch the next readings to see whether it really did."""
        props = action.props
        controller_id = self._dialog_controller_id(props)
        mac = str(props.get("poeDevice") or "")
        try:
            idx = int(props.get("portIdx"))
        except (TypeError, ValueError):
            idx = None
        self._power_cycle_port(controller_id, mac, idx)

    def action_power_cycle_port_device(self, action, device):
        """v0.12.0: the same, for a UniFi Port device: its own switch and port."""
        controller_id = self._reg("port_devices").get(device.id) or 0
        idx = poe_ports._as_int(device.pluginProps.get("portIdx"))
        self._power_cycle_port(controller_id, str(device.address or ""), idx)

    def _power_cycle_port(self, controller_id, mac, idx):
        """The checks, the request and the watch behind both power-cycle actions."""
        cache = self.controllers.get(controller_id)
        title = "Power Cycle PoE Port"
        if cache is None:
            self.logger.error(f"{title}: no UniFi controller is chosen, so nothing was sent.")
            return
        controller = indigo.devices[controller_id]
        now = self._now()
        refused = self._refused_words(controller, cache)
        if refused:
            self.logger.error(f"{title}: nothing was sent, because {refused}.")
            return
        # v0.11.0, after review: read the session once. A poll on the other
        # thread may close it at any moment, and a None found later would be
        # sent as a request that never left.
        session = cache.get("session")
        if not cache.get("poll_ok") or session is None:
            self.logger.error(f"{title}: nothing was sent, because {controller.name} is not "
                              f"answering at the moment.")
            return
        if mac in ("", POE_NO_DEVICE):
            self.logger.error(f"{title}: no switch or gateway is chosen, so nothing was sent.")
            return
        row = (cache.get("devices_by_mac") or {}).get(mac)
        where = poe_ports.device_label(row, mac).rsplit(" (", 1)[0] if row else (mac or "the device")
        if idx is None:
            self.logger.error(f"{title}: no port is chosen for {where}, so nothing was sent.")
            return
        reason = self._poe_refusal(controller_id, cache, row, idx)
        if reason:
            self.logger.error(f"{title}: port {idx} on {where} was not power-cycled, because {reason}.")
            return
        key = (mac.lower(), idx)
        recent = self._recent_poe_requests(key, now)
        # A refused request counts toward the wait between requests (not the
        # daily limit), so a trigger looping on a stale reading cannot post
        # one every run.
        tries = recent + ([self.poe_refused_at[key]] if key in self.poe_refused_at else [])
        if tries and now - max(tries) < POE_COOLDOWN_SECONDS:
            wait = POE_COOLDOWN_SECONDS - (now - max(tries))
            self.logger.warning(f"{title}: port {idx} on {where} was asked to power-cycle less "
                                f"than {minutes_text(POE_COOLDOWN_SECONDS)} ago, so it was not "
                                f"asked again. Try again in {minutes_text(max(60, wait))}.")
            return
        if len(recent) >= POE_REQUESTS_PER_DAY:
            self.logger.warning(f"{title}: port {idx} on {where} has already been asked to "
                                f"power-cycle {len(recent)} times in 24 hours, so it was not "
                                f"asked again. This stops a trigger cutting a port in a loop.")
            return

        clients = list((cache.get("clients_by_mac") or {}).values())
        on_it = poe_ports.join_words(poe_ports.fed_names(clients, cache.get("devices_by_mac"), mac, idx))
        before = self._poe_before(session, cache, row, mac, idx, clients, controller_id)
        if isinstance(before, str):
            self.logger.error(f"{title}: port {idx} on {where} was not power-cycled, because "
                              f"{before}.")
            return
        try:
            outcome, detail = session.power_cycle_port(mac, idx)
        except UniFiLoginRefused as err:
            self._login_refused(controller, cache, err)
            self.logger.error(f"{title}: port {idx} on {where} was not power-cycled, because "
                              f"the controller refused the sign-in.")
            return
        except Exception as err:
            outcome, detail = "unknown", f"the controller did not answer ({err})"
        if outcome == "not sent":
            self.logger.error(f"{title}: port {idx} on {where} was not power-cycled, because "
                              f"nothing the switch could act on was sent ({detail}).")
            return
        if outcome == "refused":
            self.poe_refused_at[key] = self._now()
            self.logger.error(f"{title}: port {idx} on {where} was not power-cycled, because "
                              f"{poe_ports.refusal_words(detail)}.")
            return

        sent_at = self._now()
        recent.append(sent_at)
        feeds = f", which feeds {on_it}" if on_it else ""
        if outcome == "accepted":
            self.logger.info(f"{title}: asked {where} to power-cycle port {idx}{feeds}. The "
                             f"switch says yes whether or not it acts, so the plugin will "
                             f"check over the next {minutes_text(POE_VERIFY_SECONDS)} that "
                             f"the port really lost power.")
        else:
            self.logger.warning(f"{title}: asked {where} to power-cycle port {idx}{feeds}, but "
                                f"{detail}, so the switch may or may not have acted. The "
                                f"plugin will check over the next "
                                f"{minutes_text(POE_VERIFY_SECONDS)}.")
        if not poe_ports.can_watch(before):
            self.logger.info(f"{title}: {where} reports nothing about port {idx} that would "
                             f"show a power cut, so the plugin cannot confirm it happened.")
            return
        self.poe_checks[key] = {"controller_id": controller_id, "mac": mac, "port": idx,
                                "where": where, "sent_at": sent_at, "before": before,
                                "dropped": "", "maybe": "", "seen_poll": False, "back": True}
        self.next_update = min(self.next_update, sent_at + POE_FIRST_LOOK_SECONDS)

    def _poe_before(self, session, cache, row, mac, idx, clients, controller_id=None):
        """The port as it is just before the request, or the reason (a str) it
        must not be sent after all.

        v0.11.0: one fresh read of this device on the open session, so a port
        that has gone down or lost its power since the last check is refused
        before anything is sent, and the watch starts from the port as it is
        now. It is dated by when it was sent and when it answered. A change
        from it is still only "may have" (its figures can be up to about 30 s
        old), so proof comes from the port's own times in a later poll. The
        read never signs in and is tried once; if it fails or does not list
        the port, the poll's reading stands in. The caller has already
        refused a held, closed or unanswering controller."""
        read_from = self._now()
        fresh = None
        try:
            fresh = session.get_device_now(mac, timeout=POE_FRESH_READ_SECONDS)
        except Exception as err:
            self.logger.debug(f"Power Cycle PoE Port: fresh read of {mac} failed ({err}); "
                              f"using the last check's reading")
        if isinstance(fresh, dict) and poe_ports.find_port(fresh, idx) is not None:
            reason = self._poe_refusal(controller_id, cache, fresh, idx)
            if reason:
                return reason
            return poe_ports.port_snapshot(fresh, idx, clients, read_from, self._now())
        polled = cache.get("poll_started", cache.get("poll_epoch", read_from))
        return poe_ports.port_snapshot(row, idx, clients, polled,
                                       cache.get("poll_epoch", polled))

    # -- Turn Port Off / On and Set PoE Mode (0.15.0) ---------------------------
    #
    # One switch port's entry in the switch's port_overrides is changed and the
    # whole list sent back (port_control.build_overrides, after aiounifi, MIT),
    # never a port profile. Turning a port off, PoE off and passive 24 V can
    # cut something off, so they keep the power-cycle refusals and more, and
    # so does automatic on a port now on passive 24 V or passthrough. Turning
    # a port on, and PoE from off back to automatic, restore, and are stopped
    # only by a port on the router, Never change the network or a controller
    # that is not answering. Built from the documents, not yet proven.

    PORT_OPS = {
        "off": ("Turn Port Off", "turned off"),
        "on":  ("Turn Port On", "turned on"),
        "poe": ("Set PoE Mode", "set"),
    }

    def action_port_off_device(self, action, device):
        controller_id = self._reg("port_devices").get(device.id) or 0
        self._port_change(controller_id, str(device.address or ""),
                          poe_ports._as_int(device.pluginProps.get("portIdx")), "off")

    def action_port_on_device(self, action, device):
        controller_id = self._reg("port_devices").get(device.id) or 0
        self._port_change(controller_id, str(device.address or ""),
                          poe_ports._as_int(device.pluginProps.get("portIdx")), "on")

    def action_set_poe_mode_device(self, action, device):
        props = getattr(action, "props", None) or {}
        controller_id = self._reg("port_devices").get(device.id) or 0
        self._port_change(controller_id, str(device.address or ""),
                          poe_ports._as_int(device.pluginProps.get("portIdx")), "poe",
                          str(props.get("poeMode") or "").strip().lower())

    def _port_action_from_props(self, action, op):
        props = getattr(action, "props", None) or {}
        mode = str(props.get("poeMode") or "").strip().lower() if op == "poe" else None
        self._port_change(self._dialog_controller_id(props), str(props.get("portDevice") or ""),
                          poe_ports._as_int(props.get("portIdx")), op, mode)

    def action_port_off(self, action, device=None):
        self._port_action_from_props(action, "off")

    def action_port_on(self, action, device=None):
        self._port_action_from_props(action, "on")

    def action_set_poe_mode(self, action, device=None):
        self._port_action_from_props(action, "poe")

    def _port_refusal(self, controller, cache, row, idx, op, mode=None):
        """port_control.change_refusal with what the plugin knows."""
        host = self._controller_host(controller)
        if port_control.is_restoring(op, mode, row, idx):
            mine, own = set(), set()
        else:
            mine, own = self._my_addresses(controller), self._my_macs()
        return port_control.change_refusal(row, idx, op, mode, cache.get("devices_by_mac"),
                                           cache.get("clients_by_mac"), own, mine, host)

    def _port_change(self, controller_id, mac, idx, op, mode=None):
        """The checks, the write and the words behind the three port actions.
        Returns the outcome word (for tests)."""
        title, done_word = self.PORT_OPS.get(op, (op, op))
        cache = self.controllers.get(controller_id)
        if cache is None:
            self.logger.error(f"{title}: no UniFi controller is chosen, so nothing was sent.")
            return "not sent"
        try:
            controller = indigo.devices[controller_id]
        except Exception:
            self.logger.error(f"{title}: the UniFi controller device is missing, so nothing "
                              f"was sent.")
            return "not sent"
        refused = self._refused_words(controller, cache)
        if refused:
            self.logger.error(f"{title}: nothing was sent, because {refused}.")
            return "not sent"
        session = cache.get("session")
        if not cache.get("poll_ok") or session is None:
            self.logger.error(f"{title}: nothing was sent, because {controller.name} is not "
                              f"answering at the moment.")
            return "not sent"
        if self._never_change():
            self.logger.error(f"{title}: nothing was sent, because {UniFiReadOnly()}.")
            return "not sent"
        mac = str(mac or "").strip()
        if mac.lower() in ("", POE_NO_DEVICE.lower()):
            self.logger.error(f"{title}: no switch is chosen, so nothing was sent.")
            return "not sent"
        devices = cache.get("devices_by_mac") or {}
        row = devices.get(mac) or devices.get(mac.lower())
        where = poe_ports.device_label(row, mac).rsplit(" (", 1)[0] if row else mac
        if idx is None:
            self.logger.error(f"{title}: no port is chosen on {where}, so nothing was sent.")
            return "not sent"
        if op == "poe" and mode not in port_control.POE_CHOICE_LABELS:
            self.logger.error(f"{title}: the action does not say which PoE mode to set on port "
                              f"{idx} of {where}, so nothing was sent.")
            return "not sent"
        what = (f"PoE on port {idx} of {where} was not set to "
                f"{port_control.poe_mode_words(mode)}" if op == "poe"
                else f"port {idx} on {where} was not {done_word}")
        reason = self._port_refusal(controller, cache, row, idx, op, mode)
        if reason:
            self.logger.error(f"{title}: {what}, because {reason}.")
            return "refused here"
        cutting = not port_control.is_restoring(op, mode, row, idx)
        key = (mac.lower(), idx)
        waits = self._reg("port_change_at")
        now = self._now()
        if cutting and key in waits and now - waits[key] < PORT_CHANGE_WAIT_SECONDS:
            left = PORT_CHANGE_WAIT_SECONDS - (now - waits[key])
            self.logger.warning(f"{title}: port {idx} on {where} was cut less than "
                                f"{minutes_text(PORT_CHANGE_WAIT_SECONDS)} ago, so it was not "
                                f"asked again. Try again in {minutes_text(max(60, left))}.")
            return "waiting"
        self._note_unproven("portcontrol")
        on_it = poe_ports.join_words(poe_ports.fed_names(
            list((cache.get("clients_by_mac") or {}).values()), devices, mac.lower(), idx))

        def check(fresh):
            # The refusals again on the switch as it is now, read just before
            # the change, as Power Cycle PoE Port does.
            return self._port_refusal(controller, cache, fresh, idx, op, mode)

        try:
            result = session.set_port_override((row or {}).get("_id"), mac.lower(), idx, op,
                                               mode, check=check)
        except UniFiLoginRefused as err:
            self._login_refused(controller, cache, err)
            self.logger.error(f"{title}: nothing was sent for port {idx} on {where}, because "
                              f"the controller refused the sign-in.")
            return "not sent"
        except UniFiSignInHeld as err:
            self.logger.error(f"{title}: nothing was sent for port {idx} on {where}, because "
                              f"{err}.")
            return "not sent"
        except Exception as err:
            result = None
            outcome, msg = ("unknown", f"the controller did not answer ({err}), so it may have "
                                       f"taken the change")
        if result is not None:
            outcome, msg = write_outcome(result)
        if getattr(result, "code", "") == "refused-here":
            self.logger.error(f"{title}: {what}, because {msg}.")
            return "refused here"
        if cutting and outcome not in ("not sent", "unchanged"):
            waits[key] = self._now()
        asked = (f"PoE on port {idx} of {where} to be set to "
                 f"{port_control.poe_mode_words(mode)}" if op == "poe"
                 else f"port {idx} on {where} to be {done_word}")
        feeds = f" The port feeds {on_it}." if on_it and cutting else ""
        if outcome == "done":
            self.logger.info(f"{title}: asked for {asked}, and {msg}.{feeds}")
            self.next_update = 0.0
        elif outcome == "unchanged":
            self.logger.info(f"{title}: {msg[:1].upper()}{msg[1:]}.")
        elif outcome in ("unknown", "unconfirmed"):
            self.logger.warning(f"{title}: asked for {asked}, but {msg}, so the controller may "
                                f"have taken it. It was not sent again; the next check shows "
                                f"what happened.{feeds}")
            self.next_update = 0.0
        elif outcome == "not sent":
            self.logger.error(f"{title}: nothing reached the controller for port {idx} on "
                              f"{where}, so nothing changed ({msg}).")
        elif outcome == "not stored":
            self.logger.error(f"{title}: asked for {asked}, but {msg}, so the change did not "
                              f"stick.")
        else:
            code = getattr(result, "code", "")
            why = poe_ports.refusal_words(code) if code else msg
            self.logger.error(f"{title}: {what}, because {why}.")
        return outcome

    def get_port_control_device_list(self, filter="", valuesDict=None, typeId="", targetId=0):
        """Every switch, gateway or access point with ports, from the
        controller's last answer."""
        cache = self.controllers.get(self._dialog_controller_id(valuesDict)) or {}
        items = [(mac, poe_ports.device_label(row, mac))
                 for mac, row in (cache.get("devices_by_mac") or {}).items()
                 if mac and switch_ports.has_ports(row)]
        items.sort(key=lambda t: t[1].lower())
        return items or [(POE_NO_DEVICE, "- no switch reported yet -")]

    def get_port_control_port_list(self, filter="", valuesDict=None, typeId="", targetId=0):
        """Every port on the chosen switch, with what is on it."""
        cache = self.controllers.get(self._dialog_controller_id(valuesDict)) or {}
        mac = str((valuesDict or {}).get("portDevice") or "")
        row = (cache.get("devices_by_mac") or {}).get(mac)
        if not row:
            return [(POE_NO_PORT, "- choose a switch first -")]
        clients = list((cache.get("clients_by_mac") or {}).values())
        return poe_ports.port_menu(row, clients, cache.get("devices_by_mac"))

    def _poe_mode_port(self, valuesDict, typeId, targetId):
        """The port_table row Set PoE Mode is about, or None."""
        values = valuesDict or {}
        if typeId == "setPoeModeThisPort":
            try:
                device = indigo.devices[int(targetId)]
            except Exception:
                return None
            cache = self.controllers.get(self._reg("port_devices").get(device.id)) or {}
            mac, idx = str(device.address or ""), device.pluginProps.get("portIdx")
        else:
            cache = self.controllers.get(self._dialog_controller_id(values)) or {}
            mac, idx = str(values.get("portDevice") or ""), values.get("portIdx")
        devices = cache.get("devices_by_mac") or {}
        row = devices.get(mac) or devices.get(mac.lower())
        return poe_ports.find_port(row, idx)

    def get_poe_mode_choices(self, filter="", valuesDict=None, typeId="", targetId=0):
        """The PoE modes the port offers (port_poe and poe_caps); off and
        automatic while the port is not known yet. The action checks again when
        it runs."""
        port = self._poe_mode_port(valuesDict, typeId, targetId)
        if port is None:
            return [(m, port_control.POE_CHOICE_LABELS[m]) for m in ("off", "auto")]
        return port_control.poe_options(port) or [(POE_NO_PORT, "- this port has no PoE -")]

    def _validate_port_change(self, valuesDict, typeId):
        """Field errors for the three port dialogs, {} when fine."""
        errors = {}
        if typeId in ("turnSwitchPortOff", "turnSwitchPortOn", "setSwitchPortPoeMode"):
            if not self._dialog_controller_id(valuesDict):
                errors["unifi_controller"] = "Choose the UniFi controller."
                return errors
            if str(valuesDict.get("portDevice") or "") in ("", POE_NO_DEVICE):
                errors["portDevice"] = "Choose the switch."
                return errors
            if poe_ports._as_int(valuesDict.get("portIdx")) is None:
                errors["portIdx"] = "Choose the port."
                return errors
        if typeId in ("setSwitchPortPoeMode", "setPoeModeThisPort"):
            if str(valuesDict.get("poeMode") or "") not in port_control.POE_CHOICE_LABELS:
                errors["poeMode"] = "Choose the PoE mode."
        return errors

    def _check_poe_cycles(self):
        """After each poll: say whether each watched port lost power and came
        back. Each request gets one closing line, then is forgotten."""
        checks = getattr(self, "poe_checks", None)
        if not checks:
            return
        now = self._now()
        for key, rec in list(checks.items()):
            # A new request for the same port, made on the action thread while
            # this runs, replaces rec; only this request's record is dropped.
            try:
                cache = self.controllers.get(rec["controller_id"])
                if cache is None:
                    self._forget_check(checks, key, rec)
                    continue
                port_words = f"Port {rec['port']} on {rec['where']}"
                # Only a poll whose reads were sent after the request can show
                # what the request did.
                if cache.get("poll_ok") and cache.get("poll_started", 0) > rec["sent_at"]:
                    rec["seen_poll"] = True
                    row = (cache.get("devices_by_mac") or {}).get(rec["mac"])
                    clients = list((cache.get("clients_by_mac") or {}).values())
                    after = poe_ports.port_snapshot(row, rec["port"], clients, cache["poll_started"],
                                                    cache.get("poll_epoch", cache["poll_started"]))
                    words, sure = poe_ports.drop_evidence(rec["before"], after, rec["sent_at"])
                    if words and sure and not rec["dropped"]:
                        rec["dropped"] = words
                    elif words and not rec["maybe"]:
                        rec["maybe"] = words
                    rec["back"] = poe_ports.is_back(after)
                    if rec["dropped"] and poe_ports.is_back(after):
                        self.logger.info(f"Power Cycle PoE Port: {port_words} lost power and came "
                                         f"back ({rec['dropped']}).")
                        self._forget_check(checks, key, rec)
                        continue
                if now - rec["sent_at"] < POE_VERIFY_SECONDS:
                    if rec["dropped"]:
                        self.next_update = min(self.next_update, now + POE_FIRST_LOOK_SECONDS)
                    continue
                span = minutes_text(POE_VERIFY_SECONDS)
                if rec["dropped"]:
                    self.logger.warning(f"Power Cycle PoE Port: {port_words} lost power, and "
                                        f"has not come back in the {span} since.")
                elif rec["maybe"]:
                    still = ("" if rec.get("back", True) else
                             " The port had not come back by the last check.")
                    self.logger.warning(f"Power Cycle PoE Port: {port_words} may have lost "
                                        f"power ({rec['maybe']}), but nothing the switch "
                                        f"reports shows that it happened after the request "
                                        f"rather than just before it. On a switch that does "
                                        f"not report how long a port's link has been up, a "
                                        f"power cycle always reads this way.{still} "
                                        f"If the device is still stuck, run the action again.")
                elif not rec["seen_poll"]:
                    self.logger.warning(f"Power Cycle PoE Port: the plugin could not check "
                                        f"whether port {rec['port']} on {rec['where']} lost "
                                        f"power, because the controller has not answered in the "
                                        f"{span} since the request.")
                else:
                    self.logger.warning(f"Power Cycle PoE Port: no sign that port {rec['port']} "
                                        f"on {rec['where']} lost power in the {span} since the "
                                        f"request. The switch sometimes accepts a power cycle "
                                        f"and does nothing, so if the device is still stuck, "
                                        f"run the action again.")
                self._forget_check(checks, key, rec)
            except Exception as err:
                self.logger.debug(f"PoE check {key}: {err}")
                self._forget_check(checks, key, rec)

    @staticmethod
    def _forget_check(checks, key, rec):
        """Drop this request's watch, never a newer one for the same port."""
        if checks.get(key) is rec:
            checks.pop(key, None)

    def actionControlSensor(self, action, dev):
        # The access point, switch, port and WiFi Client devices are type="sensor";
        # without this a Send Status Request logs "plugin does not define method
        # actionControlSensor". RequestStatus asks for a fresh check at once.
        if action.sensorAction == indigo.kSensorAction.RequestStatus:
            self.next_update = 0.0
        else:
            self.logger.warning(f"{dev.name}: unsupported sensor action {action.sensorAction}")

    def action_refresh_now(self, action=None, device=None):
        self.next_update = 0.0
        self.logger.info("UniFi data refresh requested")

    # -- Menu callbacks -----------------------------------------------------

    def menu_discover_aps(self, valuesDict=None, typeId=None):
        folder_id = self._ensure_folder()
        existing = {d.address for d in indigo.devices.iter("self") if d.deviceTypeId == "unifiAP"}
        created = 0
        for controller_id, cache in self.controllers.items():
            for mac, data in cache["devices_by_mac"].items():
                if not _is_access_point(data) or mac in existing:
                    continue
                existing.add(mac)
                made = self._create_device(
                    "access point", mac, f"UniFi AP {data.get('name') or mac}",
                    protocol=indigo.kProtocol.Plugin, deviceTypeId="unifiAP", folder=folder_id,
                    props={"unifi_controller": str(controller_id), "address": mac,
                           "SupportsStatusRequest": True})
                if made:
                    created += 1
        self.logger.info(f"Discover APs: created {created} device(s)")
        # v0.12.0: switches too, whatever the Auto-create switch devices setting
        # says: choosing this item is asking for them.
        made = 0
        for controller_id, cache in self.controllers.items():
            made += self._auto_create_switches(indigo.devices[controller_id], cache, force=True)
        self.logger.info(f"Discover switches: created {made} device(s)")
        made = 0
        for controller_id, cache in self.controllers.items():
            made += self._auto_create_gateways(indigo.devices[controller_id], cache, force=True)
        self.logger.info(f"Discover gateways: created {made} device(s)")
        return True

    def menu_add_port_devices(self, valuesDict=None, typeId=None):
        """v0.12.0: make a UniFi Port device for each of a switch's PoE ports,
        linked ports or every port, skipping ports that already have one.

        "Already has one" is judged on this switch's address alone (a port
        device of another switch is no duplicate). get_port_device_choices
        lists the port devices of all switches for the trigger dialog."""
        valuesDict = valuesDict or {}
        controller_id = self._dialog_controller_id(valuesDict)
        cache = self.controllers.get(controller_id)
        mac = str(valuesDict.get("address") or "").strip()
        which = str(valuesDict.get("which") or "poe")
        if cache is None:
            self.logger.error("Add Port Devices: choose a UniFi controller first.")
            return True
        row = (cache.get("devices_by_mac") or {}).get(mac)
        if row is None or not switch_ports.has_ports(row):
            self.logger.error("Add Port Devices: choose a switch the controller lists.")
            return True
        wanted = switch_ports.ports_to_make(row, which)
        if not wanted:
            self.logger.info(f"Add Port Devices: {row.get('name') or mac} has no ports of that kind.")
            return True
        have = {poe_ports._as_int(d.pluginProps.get("portIdx"))
                for d in indigo.devices.iter("self")
                if d.deviceTypeId == "unifiPort" and str(d.address or "").lower() == mac.lower()}
        folder_id = self._ensure_folder()
        made = 0
        for idx in wanted:
            if idx in have:
                continue
            name = f"UniFi Port {row.get('name') or mac} port {idx}"
            try:
                indigo.device.create(protocol=indigo.kProtocol.Plugin, name=name,
                                     deviceTypeId="unifiPort", folder=folder_id,
                                     props={"unifi_controller": str(controller_id),
                                            "address": mac, "portIdx": str(idx),
                                            "SupportsStatusRequest": True})
                made += 1
            except Exception as err:
                self.logger.error(f"Add Port Devices: {name}: {err}")
        self.logger.info(f"Add Port Devices: made {made} port device(s) for "
                         f"{row.get('name') or mac}, and left {len(wanted) - made} that already "
                         f"existed or failed.")
        return True

    # -- v0.14.0: one record in the log, and a device for every client ----------

    def _record_row(self, device):
        """(controller cache, the controller's row for this device, what it is)."""
        controller_id = self._controller_id_of(device)
        cache = self.controllers.get(controller_id) or {}
        mac = str(device.address or "")
        if device.deviceTypeId == "unifiClient":
            table, what = cache.get("clients_by_mac") or {}, "client"
            row = table.get(mac) or table.get(mac.lower()) or \
                (cache.get("known_clients") or {}).get(mac.lower())
        else:
            table = cache.get("devices_by_mac") or {}
            what = {"unifiAP": "access point", "unifiSwitch": "switch",
                    "unifiGateway": "gateway"}.get(device.deviceTypeId, "device")
            row = table.get(mac) or table.get(mac.lower())
        return cache, row, what

    def show_record(self, device):
        """Write the controller's record for one device to the Event Log, made
        safe to post (record_dump.mask). Returns True when one was written."""
        if device.deviceTypeId not in self.RECORD_TYPES:
            self.logger.error(f"Show Record: {device.name} is not an access point, switch, "
                              f"gateway or client device, so it has no controller record. "
                              f"Choose one of those.")
            return False
        cache, row, what = self._record_row(device)
        if not cache.get("poll_ok"):
            self.logger.error(f"Show Record: {device.name}'s controller has not answered yet, "
                              f"so there is no record to show.")
            return False
        if not isinstance(row, dict) or not row:
            self.logger.error(f"Show Record: the controller's last answer has no record for "
                              f"{device.name}. A client that is away has none.")
            return False
        model = str(row.get("model") or row.get("oui") or "").strip()
        about = f" (model {model})" if model and what != "client" else ""
        self.logger.info(f"The controller's record for the {what} {device.name}{about}, "
                          f"version {PLUGIN_VERSION} of UniFi Health. {record_dump.HOW_MASKED}\n"
                          f"{record_dump.record_text(row)}")
        return True

    def action_show_record(self, action, device):
        self.show_record(device)

    def get_record_device_list(self, filter="", valuesDict=None, typeId="", targetId=0):
        kinds = ("unifiAP", "unifiSwitch", "unifiGateway", "unifiClient")
        items = [(str(dev.id), dev.name) for dev in indigo.devices.iter("self")
                 if dev.deviceTypeId in kinds]
        items.sort(key=lambda t: t[1].lower())
        return items or [("0", "- no access point, switch, gateway or client device yet -")]

    def menu_show_record(self, valuesDict=None, typeId=None):
        dev_id = _as_int((valuesDict or {}).get("recordDevice"), 0)
        try:
            device = indigo.devices[dev_id]
        except Exception:
            self.logger.error("Show Record: choose a device first.")
            return True
        self.show_record(device)
        return True

    def _clients_to_make(self, controller_id, cache):
        """[(mac, name)] for every client the controller lists now that has no
        UniFi Client device yet."""
        have = {str(d.address or "").lower() for d in indigo.devices.iter("self")
                if d.deviceTypeId == "unifiClient"}
        out = []
        for mac, row in (cache.get("clients_by_mac") or {}).items():
            low = str(mac or "").lower()
            if not client_control.valid_mac(low) or low in have:
                continue
            name = str(row.get("name") or row.get("hostname") or row.get("oui") or low)
            out.append((low, name))
            have.add(low)
        out.sort(key=lambda t: t[1].lower())
        return out

    def menu_create_all_clients(self, valuesDict=None, typeId=None):
        """v0.14.0: a UniFi Client device for every client the controller lists
        that has none. With List Only ticked (the default) it lists them and
        makes nothing."""
        valuesDict = valuesDict or {}
        dry = _as_bool(valuesDict.get("dryRun", True), True)
        title = "Create Devices for All Clients"
        found = False
        for controller_id, cache in list(self.controllers.items()):
            if not cache.get("poll_ok"):
                continue
            found = True
            controller = indigo.devices[controller_id]
            wanted = self._clients_to_make(controller_id, cache)
            if not wanted:
                self.logger.info(f"{title}: every client {controller.name} lists already has "
                                 f"a device.")
                continue
            names = ", ".join(name for _mac, name in wanted)
            if dry:
                count = len(wanted)
                self.logger.info(f"{title}: {controller.name} lists {count} client"
                                 f"{'s' if count != 1 else ''} with no device: {names}. Nothing "
                                 f"was made. Untick List Only and choose this again to make "
                                 f"them.")
                continue
            folder_id = self._ensure_folder()
            made = 0
            for mac, name in wanted:
                if self._create_device("client", mac, f"UniFi Client {name}",
                                       protocol=indigo.kProtocol.Plugin,
                                       deviceTypeId="unifiClient", folder=folder_id,
                                       props={"unifi_controller": str(controller_id),
                                              "address": mac, "SupportsStatusRequest": True}):
                    made += 1
            self.logger.info(f"{title}: made {made} of {len(wanted)} client devices for "
                             f"{controller.name}.")
        if not found:
            self.logger.error(f"{title}: no controller has answered yet, so there is no list "
                              f"of clients.")
        return True

    def menu_run_audit(self, valuesDict=None, typeId=None):
        for controller_id, cache in self.controllers.items():
            ch24 = cache.get("ch24", {})
            self.logger.info("===== UniFi WiFi Config Audit =====")
            shared = sorted(((ch, n) for ch, n in ch24.items() if n > 2),
                            key=lambda x: _as_int(x[0], 0))
            if shared:
                words = [f"channel {ch} by {n} access points" for ch, n in shared]
                joined = (", ".join(words[:-1]) + " and " + words[-1]) if len(words) > 1 else words[0]
                self.logger.info(f"2.4 GHz channels shared by more than two access points: "
                                 f"{joined}.")
            for mac, data in cache["devices_by_mac"].items():
                if not _is_access_point(data):
                    continue
                flags = self._audit_ap(data, ch24, cache.get("controller_version") or "")
                name = data.get("name") or mac
                if flags:
                    self.logger.warning(f"  {name}: {', '.join(flags)}")
                else:
                    self.logger.info(f"  {name}: OK")
        return True

    # -- config WRITE menu actions (v0.7.0) ---------------------------------------

    def _each_controller(self):
        """Yield (indigo controller device, live UniFiSession) for each one.

        v0.11.0: a controller whose sign-in was refused is skipped until its
        wait is over, and a refusal here arms that wait, as in a poll."""
        for dev_id in list(self.controllers):
            try:
                dev = indigo.devices[dev_id]
            except Exception:
                continue
            cache = self.controllers.get(dev_id) or {}
            refused = self._refused_words(dev, cache)
            if refused:
                self.logger.warning(f"{dev.name}: skipped, because {refused}.")
                continue
            try:
                session = self._session_for(dev)
            except UniFiLoginRefused as err:
                self._login_refused(dev, cache, err)
                continue
            except Exception as err:
                self.logger.error(f"{dev.name}: cannot reach the controller ({err}).")
                continue
            yield dev, session

    def _menu_login_refused(self, dev, err):
        """A sign-in refused in the middle of a menu item: arm the wait."""
        self._login_refused(dev, self.controllers.get(dev.id) or {}, err)

    def _min_rssi_refusal(self, dev, session):
        """The plain-English reason this controller cannot take a per-AP
        minimum RSSI, or "" when it can (or its version is unknown)."""
        ver = self._controller_version(dev, self.controllers.get(dev.id) or {}, session)
        if per_ap_min_rssi_supported(ver) is not False:
            return ""
        return (f"{dev.name} runs UniFi Network {ver}, which has no minimum RSSI on each "
                f"access point. 2.4 GHz has none at all, and for 5 and 6 GHz it is set on "
                f"each Wi-Fi network in the UniFi Network app.")

    def _min_rssi_target(self, valuesDict):
        """(target dBm, band) from the menu dialog, or None after logging why
        (v0.13.0: the range is checked here, for the preview and the apply
        alike, so a value the preview takes cannot fail on every AP later)."""
        raw = str((valuesDict or {}).get("minRssi", "-70")).strip()
        try:
            target = int(raw)
        except (TypeError, ValueError):
            self.logger.error(f'Minimum RSSI must be a whole number of dBm, such as -70, not "{raw[:20]}".')
            return None
        if target > 0:
            target = -target
        if not MIN_RSSI_LOWEST <= target <= MIN_RSSI_HIGHEST:
            self.logger.error(f"Minimum RSSI must be from {MIN_RSSI_LOWEST} to {MIN_RSSI_HIGHEST} "
                              f"dBm, and {target} is not.")
            return None
        band = str((valuesDict or {}).get("band") or "ng")
        if band not in RADIO_NAMES:
            self.logger.error(f'The band "{band[:10]}" is not one the plugin knows.')
            return None
        return target, band

    def _min_rssi_controllers(self, valuesDict):
        """_each_controller, limited to the one chosen in the dialog when it
        has a controller menu (v0.13.0; no choice means every controller)."""
        chosen = _as_int((valuesDict or {}).get("unifi_controller"), 0)
        for dev, session in self._each_controller():
            if chosen and dev.id != chosen:
                continue
            yield dev, session

    def menu_preview_min_rssi(self, valuesDict=None, typeId=None):
        """Show what setting a min-RSSI would do, WITHOUT sending anything.

        Exists because min-RSSI KICKS clients rather than steering them, and the
        cost of that is invisible until it happens. On 29-08-2026 a proposed -60
        would have disconnected eight clients here, the Sigenergy inverter and a
        Zigbee repeater among them. Nobody should apply this setting without
        first seeing that list.

        v0.13.0 (review 16-12-2026): it says it is safe only when at least one
        controller was read, and a client with no signal figure is listed on
        its own instead of being read as 0 dBm.
        """
        chosen = self._min_rssi_target(valuesDict)
        if chosen is None:
            return False
        target, band = chosen
        band_words = RADIO_NAMES.get(band, band)

        self.logger.info(f"Minimum RSSI preview: what a minimum of {target} dBm on "
                         f"{band_words} would do.")
        total = read = 0
        unknown = []
        for dev, session in self._min_rssi_controllers(valuesDict):
            try:
                aps = {str(d.get("mac", "")).lower(): d for d in session.get_devices()}
                clients = session.get_clients()
            except UniFiLoginRefused as err:
                self._menu_login_refused(dev, err)
                continue
            except Exception as err:
                self.logger.error(f"{dev.name}: it could not be read for the preview ({err}).")
                continue
            read += 1
            casualties = []
            for c in clients:
                if not isinstance(c, dict) or c.get("is_wired") or (c.get("radio") or "") != band:
                    continue
                name = c.get("name") or c.get("hostname") or c.get("mac") or "a client"
                ap = aps.get(str(c.get("ap_mac", "")).lower(), {}).get("name", "an unnamed access point")
                raw = c.get("rssi_dbm") if c.get("rssi_dbm") is not None else c.get("signal")
                try:
                    sig = int(raw)
                except (TypeError, ValueError):
                    unknown.append(f"{name} (on {ap})")
                    continue
                if sig <= target:
                    casualties.append((sig, name, ap))
            total += len(casualties)
            for sig, name, ap in sorted(casualties):
                self.logger.warning(f"    {name} on {ap} would be disconnected: its signal is {sig} dBm.")
            refusal = self._min_rssi_refusal(dev, session)
            if refusal:
                self.logger.info(f"    {refusal} Apply Minimum RSSI cannot set it there.")
        if unknown:
            self.logger.warning(f"    The controller gives no signal figure for "
                                f"{poe_ports.join_words(unknown)}, so the preview cannot say "
                                f"whether {'it' if len(unknown) == 1 else 'they'} would be disconnected.")
        if read == 0:
            self.logger.warning("    No controller could be read, so the preview cannot say what "
                                "this setting would do.")
        elif total == 0 and not unknown:
            self.logger.info(f"    No client sits at or below {target} dBm, so none would be "
                             f"disconnected at the moment.")
        elif total:
            self.logger.warning(f"    {total} client{'s' if total != 1 else ''} would be "
                                f"disconnected at {target} dBm.")
        self.logger.info("Minimum RSSI preview: nothing was changed.")
        return True

    def menu_apply_min_rssi(self, valuesDict=None, typeId=None):
        """Apply a min-RSSI to every AP radio on the chosen band.

        Read-modify-write per AP, and each write is read back before it is
        called a success: a 200 from the controller means the document was
        accepted, not that the field was stored.

        v0.13.0 (review 16-12-2026): the checkboxes are read with as_bool; a
        call that does not say whether it is a dry run is one; a dry run's
        closing line counts what would change; a change the controller took
        but that could not be read back is counted on its own.
        """
        chosen = self._min_rssi_target(valuesDict)
        if chosen is None:
            return False
        target, band = chosen
        band_words = RADIO_NAMES.get(band, band)
        values = valuesDict or {}
        enable = _as_bool(values.get("enable", True), True)
        dry = _as_bool(values.get("dryRun", True), True)

        self.logger.info(f"Minimum RSSI {'dry run' if dry else 'apply'}: {band_words} at "
                         f"{target} dBm, switched {'on' if enable else 'off'}.")
        counts = {"done": 0, "unchanged": 0, "would change": 0, "unsure": 0, "failed": 0}
        refused_n = 0
        for dev, session in self._min_rssi_controllers(valuesDict):
            # v0.8.0: say so plainly, once, instead of an error per access point
            refusal = self._min_rssi_refusal(dev, session)
            if refusal:
                refused_n += 1
                self.logger.warning(f"    {refusal} Nothing was sent.")
                continue
            try:
                devices = session.get_devices()
            except UniFiLoginRefused as err:
                self._menu_login_refused(dev, err)
                continue
            except Exception as err:
                self.logger.error(f"{dev.name}: it could not be read ({err}).")
                continue
            for d in devices:
                if not isinstance(d, dict) or d.get("type") not in ("uap", "udm"):
                    continue
                if not any((r.get("radio") == band) for r in (d.get("radio_table") or [])):
                    continue
                name = d.get("name") or d.get("mac")
                try:
                    result = session.set_radio_min_rssi(d.get("_id"), band, target,
                                                        enabled=enable, dry_run=dry)
                except UniFiLoginRefused as err:
                    self._menu_login_refused(dev, err)
                    counts["failed"] += 1
                    break
                except Exception as err:
                    result = (False, str(err))
                outcome, msg = write_outcome(result)
                msg = msg.rstrip(". ")
                refusal_err = getattr(result, "refusal", None)
                if refusal_err is not None:
                    self._menu_login_refused(dev, refusal_err)
                if outcome in ("done", "unchanged", "would change"):
                    counts[outcome] += 1
                    self.logger.info(f"    {name}: {msg}.")
                elif outcome in ("unknown", "unconfirmed"):
                    counts["unsure"] += 1
                    self.logger.warning(f"    {name}: probably changed, but {msg}.")
                else:
                    counts["failed"] += 1
                    self.logger.error(f"    {name}: not changed, because {msg}.")
                if refusal_err is not None:
                    break
        parts = []
        if dry:
            parts.append(f"{counts['would change']} would change")
        else:
            parts.append(f"{counts['done']} changed")
        parts.append(f"{counts['unchanged']} already right")
        if counts["unsure"]:
            parts.append(f"{counts['unsure']} probably changed but not confirmed")
        parts.append(f"{counts['failed']} failed")
        if refused_n:
            parts.append(f"{refused_n} controller{'s' if refused_n != 1 else ''} cannot take it")
        self.logger.info(f"Minimum RSSI: {poe_ports.join_words(parts)}.")
        if counts["failed"]:
            self.logger.error("Some access points did not take the setting. See the lines above.")
        return True

    def testConnection(self, valuesDict=None, typeId=None):
        if log_startup_banner:
            log_startup_banner(self.pluginId, self.pluginDisplayName, self.pluginVersion)
        for controller_id in list(self.controllers):
            device = indigo.devices[controller_id]
            cache = self.controllers.get(controller_id) or {}
            # v0.11.0: a test is a sign-in like any other, so it waits too.
            left = self._hold_left(cache)
            if left:
                self.logger.warning(f"{device.name}: not tested, because sign-ins are on hold "
                                    f"for {left} after the controller refused one.")
                continue
            try:
                session = self._session_for(device)
                devices = session.get_devices()
                aps = [d for d in devices if _is_access_point(d)]
                how = getattr(session, "auth_used", "")
                self.logger.info(f"{device.name}: connection OK - {len(aps)} APs, "
                                 f"{len(session.get_clients())} clients"
                                 + (f" (signed in with the {how})" if how else ""))
            except UniFiLoginRefused as err:
                self._login_refused(device, cache, err)
                self.logger.error(f"{device.name}: connection FAILED - {err}")
            except Exception as err:
                self.logger.error(f"{device.name}: connection FAILED - {err}")

    def showPluginInfo(self, valuesDict=None, typeId=None):
        if log_startup_banner:
            log_startup_banner(self.pluginId, self.pluginDisplayName, self.pluginVersion)
        else:
            indigo.server.log(f"{self.pluginDisplayName} v{self.pluginVersion}")

    # -- Prefs --------------------------------------------------------------

    def closedPrefsConfigUi(self, valuesDict, userCancelled):
        if not userCancelled:
            # Guarded coercion: a blank or non-numeric field must never crash
            # the prefs save (estate-wide rule, 05-Jun-2026).
            self._read_settings(valuesDict)
            self._apply_log_level(valuesDict.get("logLevel", "20"))
            self.next_update = 0.0
