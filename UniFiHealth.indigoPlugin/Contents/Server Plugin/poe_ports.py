#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    poe_ports.py
# Description: Pure logic for the Power Cycle PoE Port action (v0.11.0): which
#              UniFi devices have PoE ports, how each port reads in the action
#              dialog, whether a port may be power-cycled, and whether a later
#              reading shows that the port really lost power. No Indigo, no
#              network: everything works on the rows stat/device and stat/sta
#              already return, so it runs under tests unchanged.
# Author:      CliveS & Claude Opus 5.5
# Date:        16-12-2026
# Version:     1.3
#
# v1.3 (16-12-2026, deep review): UniFi devices fed by a port (an access point,
#   a switch) are found from their own uplink (uplink_mac, uplink_remote_port)
#   and named in the port list and the log, since they are in no client list.
#   A port that feeds a switch or gateway, is the switch's own uplink, or
#   carries this Mac is refused, and so is a switch the controller does not
#   show as connected (state present and not 1). A row with no state at all
#   is not refused: the PoE fixtures recorded elsewhere carry none.
#
# v1.1 (07-12-2026, after review): drop_evidence returns (words, sure). A link
#   seen down counts only where it was up before; a time the switch reports
#   must fall after the request; a change from an older reading is 'may have'.
#   Second review: a reading is dated by when its poll's reads were sent, and a
#   start or connect time counts only when it is provably after the request
#   (the slack is taken off, not added).
#   Third review: a change from the reading before (the link down, the power
#   off, the link-down counter higher) is never proof by itself, because that
#   reading can describe the port up to about 30 s before it was taken. It is
#   'may have', or nothing at all when the port's own uptime or connect time
#   shows its link has been up since before the request. A reading is also
#   dated by when its answer came (answered_at), for that check.
#   Re-review of the third: the figures' age and the clock difference can
#   each use up the 30 s, so a time counts as proof only when it falls more
#   than PROOF_MARGIN_SECONDS (60) after the request. A connect time sent in
#   milliseconds is turned into seconds.
#   Third review of that: a time inside the margin, where the link may have
#   come back after the request, is "may have" (it used to count for nothing,
#   so a port with no link-down counter read "no sign"). A connect time that is
#   not a number or is over an hour ahead of this Mac, and an uptime that is
#   not a number, are treated as missing.
# v1.2 (08-12-2026, 0.11.1): a connect time and a device's uptime are never
#   proof. Measured live on a US-8-60W, port 7, feeding a Dahua camera: the
#   port cycled (the camera stopped answering pings from 00:16:27 to about
#   00:16:51) but last_connection.connected_at read 00:18:30, equal to
#   last_seen, about 100 s after the link came back. It records when the
#   controller noticed the device again, not when the link came up, and it
#   stayed months old until then, so it no longer rules a change out either.
#   Only the port's own uptime (port_table, where a model reports it; the
#   US-8-60W does not) can prove a cycle, and that is not yet seen live on one.
#
# Field names, from three sources that agree:
#   * the live UDR7 (UniFi Network 11), stat/device read on 07-12-2026: each
#     port in port_table carries port_idx, name, up, port_poe (the port can
#     supply power), poe_mode ("auto", "off", "pasv24", "passthrough"),
#     poe_enable (it is supplying power now), poe_power (watts, as text) and,
#     depending on the model, link_down_count, uptime and
#     last_connection.connected_at.
#   * aiounifi (Home Assistant's UniFi library), models/port.py and
#     DevicePowerCyclePortRequest: POST cmd/devmgr
#     {"cmd": "power-cycle", "mac": <device mac>, "port_idx": <n>}.
#     Home Assistant offers the button only where port_poe is true and enables
#     it only while poe_enable is true.
#   * Durosity's UniFi Indigo plugin (MIT), cycle_port_poe: the same body.
# Ubiquiti's documented API (Network 10.1.68, integration.json) has the same
# action as POST .../devices/{id}/interfaces/ports/{idx}/actions
# {"action": "POWER_CYCLE"}, but that needs an API key, which this plugin does
# not use.

import math

# How old the controller's figures may be when it hands them over, and the
# most its clock may be out from this Mac's.
UPTIME_SLACK_SECONDS = 30

# Either of those can use up the slack on its own, so the port's own uptime
# counts as proof that the request cut the power only when it shows the link
# came back more than this long after the request (v1.2: a connect time or a
# device's uptime is never proof). A device that is back sooner reads "may
# have lost power". No margin rules out a link that dropped by itself just
# before the request and came back after it: that reads the same as a power cut.
PROOF_MARGIN_SECONDS = 2 * UPTIME_SLACK_SECONDS

# A connect time above this is in milliseconds, not seconds (1e11 s is in the
# year 5138; 1e11 ms is March 1973).
_MILLISECONDS_ABOVE = 1e11

# A connect time further ahead of this Mac's clock than this is not believed
# (microseconds, or a broken clock), and is treated as missing.
_AHEAD_LIMIT_SECONDS = 3600

# The controller's refusal codes, in plain words. InvalidTargetPort was measured
# on 07-12-2026: a US-24-250W refused port 20 (link down, poe_mode auto,
# poe_enable false) with HTTP 400 and
# {"meta":{"rc":"error","port":20,"msg":"api.err.InvalidTargetPort"}}.
# The other two are UniFi's general refusals, seen in other cmd/ answers.
REFUSAL_WORDS = {
    "api.err.InvalidTargetPort": ("the switch says that port cannot be power-cycled, "
                                  "which it answers when the port is not supplying "
                                  "power to anything"),
    "api.err.NoPermission":      ("the account the plugin signs in with is not allowed "
                                  "to manage devices"),
    "api.err.UnknownDevice":     "the controller does not know that device",
}


def refusal_words(code):
    """Plain words for a controller refusal code. An unknown code is quoted, so
    a new one shows up in the log rather than being guessed at."""
    code = str(code or "").strip()
    if code in REFUSAL_WORDS:
        return REFUSAL_WORDS[code]
    if code:
        return f'the controller refused it with "{code}"'
    return "the controller refused it without saying why"


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _finite(value):
    """A float that is a real number, or None (no value, text, inf or nan)."""
    v = _as_float(value)
    return v if v is not None and math.isfinite(v) else None


def find_port(device_row, port_idx):
    """The port_table entry with this port number, or None."""
    idx = _as_int(port_idx)
    if idx is None or not isinstance(device_row, dict):
        return None
    for port in device_row.get("port_table") or []:
        if _as_int(port.get("port_idx")) == idx:
            return port
    return None


def has_poe_ports(device_row):
    """True when any port on this device can supply power."""
    return any(bool(p.get("port_poe")) for p in (device_row or {}).get("port_table") or [])


DEVICE_KINDS = {"usw": "switch", "udm": "gateway", "ugw": "gateway", "uxg": "gateway",
                "uap": "access point"}


def device_label(device_row, mac=""):
    """'Server Room US-24 (switch)' for the dialog."""
    row = device_row or {}
    name = str(row.get("name") or row.get("model") or mac or "unnamed device").strip()
    kind = DEVICE_KINDS.get(str(row.get("type") or ""), "")
    return f"{name} ({kind})" if kind else name


def poe_device_menu(devices_by_mac):
    """(mac, label) for every device with a PoE port, sorted by name."""
    items = [(mac, device_label(row, mac)) for mac, row in (devices_by_mac or {}).items()
             if mac and has_poe_ports(row)]
    items.sort(key=lambda t: t[1].lower())
    return items


def port_name(port):
    """'Port 2', or 'Port 2 (PoE Out + Data)' where the port has a name of its own."""
    idx = _as_int(port.get("port_idx"))
    name = str(port.get("name") or "").strip()
    base = f"Port {idx}" if idx is not None else "Port ?"
    if name and name != base:
        return f"{base} ({name})"
    return base


def watts_words(power):
    """'1.6 W' from '1.55'; '' when there is no figure or it is nought."""
    watts = _as_float(power)
    if watts is None or watts <= 0:
        return ""
    return f"{watts:.1f} W"


def port_power_words(port):
    """What the port's power is doing, as a person would say it."""
    if not port.get("port_poe"):
        return "no PoE"
    if str(port.get("poe_mode") or "").lower() == "off":
        return "PoE switched off"
    if port.get("poe_enable") is True:
        watts = watts_words(port.get("poe_power"))
        return f"PoE on, {watts}" if watts else "PoE on"
    return "PoE allowed, powering nothing"


def devices_on_port(devices_by_mac, device_mac, port_idx):
    """(name, kind) for every UniFi device whose own uplink is this port.

    Access points and PoE-powered switches are not in the client list
    (stat/sta), so clients_on_port never sees them; each device row says which
    device and port it hangs off (uplink.uplink_mac, uplink.uplink_remote_port,
    the fields the plugin reads for an AP's uplink)."""
    idx = _as_int(port_idx)
    mac = str(device_mac or "").lower()
    found = []
    for other_mac, row in (devices_by_mac or {}).items():
        if not isinstance(row, dict) or str(other_mac or "").lower() == mac:
            continue
        up = row.get("uplink") if isinstance(row.get("uplink"), dict) else {}
        if str(up.get("uplink_mac") or "").lower() != mac or _as_int(up.get("uplink_remote_port")) != idx:
            continue
        name = str(row.get("name") or row.get("model") or other_mac).strip()
        found.append((name, DEVICE_KINDS.get(str(row.get("type") or ""), "device")))
    return sorted(found, key=lambda t: t[0].lower())


def fed_names(clients, devices_by_mac, device_mac, port_idx):
    """Everything this port feeds, UniFi devices first, as names for a person."""
    names = [f"{name} ({kind})" for name, kind in devices_on_port(devices_by_mac, device_mac, port_idx)]
    return names + clients_on_port(clients, device_mac, port_idx)


def clients_on_port(clients, device_mac, port_idx):
    """Names of the wired clients the controller places on this port."""
    idx = _as_int(port_idx)
    mac = str(device_mac or "").lower()
    names = []
    for c in clients or []:
        if not c.get("is_wired", True):
            continue
        if str(c.get("sw_mac") or "").lower() != mac or _as_int(c.get("sw_port")) != idx:
            continue
        names.append(str(c.get("name") or c.get("hostname") or c.get("oui") or c.get("mac") or "a device"))
    return sorted(set(names), key=str.lower)


def join_words(items):
    """'a', 'a and b', 'a, b and c'."""
    items = [str(i) for i in items if str(i)]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def port_menu(device_row, clients=None, devices_by_mac=None):
    """(str(port_idx), label) for every port on this device, in port order.

    Every port is listed, PoE or not, so the dialog shows the whole switch; the
    dialog's check and the action refuse a port that cannot be power-cycled.
    v1.3: UniFi devices the port feeds (devices_by_mac) are named too.
    """
    row = device_row or {}
    mac = row.get("mac", "")
    items = []
    for port in row.get("port_table") or []:
        idx = _as_int(port.get("port_idx"))
        if idx is None:
            continue
        parts = [port_name(port)]
        on_it = fed_names(clients, devices_by_mac, mac, idx)
        if on_it:
            parts.append(join_words(on_it))
        parts.append(port_power_words(port))
        items.append((idx, (str(idx), " - ".join(parts))))
    items.sort(key=lambda t: t[0])
    return [item for _, item in items]


def power_cycle_refusal(device_row, port_idx, devices_by_mac=None, clients=None,
                        my_addresses=None, my_macs=None):
    """Why this port must not be power-cycled, or '' when it may be.

    Refused: a device the controller does not list, one it shows as not
    connected (v1.3), a port it does not have, a port that cannot supply
    power, one whose PoE is switched off, and one that is not supplying power
    now (poe_enable not true). The last is what the controller itself refuses
    with api.err.InvalidTargetPort (07-12-2026).

    v1.3: also refused, a port that is the device's own uplink, one that feeds
    a switch or gateway (everything behind it would go down), and one that
    carries the computer running Indigo. An access point on the port is
    allowed: restarting a stuck one is what the action is for.
    """
    if not isinstance(device_row, dict) or not device_row:
        return "the controller does not list that device any more"
    state = device_row.get("state")
    if state is not None and _as_int(state) != 1:
        return (f"the controller does not show it as connected (its state is {state}), so "
                f"its port readings may be out of date")
    idx = _as_int(port_idx)
    if idx is None:
        return "no port was chosen"
    port = find_port(device_row, idx)
    if port is None:
        return f"it has no port {idx}"
    if not port.get("port_poe"):
        return f"port {idx} cannot supply power over the network cable"
    if str(port.get("poe_mode") or "").lower() == "off":
        return f"PoE is switched off on port {idx}, so there is no power to cut"
    if port.get("poe_enable") is not True:
        return f"port {idx} is not supplying power to anything at the moment"
    if port.get("is_uplink") is True:
        return f"port {idx} is this device's own link to the rest of the network"
    mac = str(device_row.get("mac") or "").lower()
    big = [name for name, kind in devices_on_port(devices_by_mac, mac, idx)
           if kind in ("switch", "gateway")]
    if big:
        return (f"port {idx} feeds {join_words(big)}, and cutting its power would take down "
                f"everything behind it")
    mine = {str(a) for a in (my_addresses or ()) if a}
    own = {str(m).lower() for m in (my_macs or ()) if m}
    for c in clients or []:
        if not isinstance(c, dict):
            continue
        if str(c.get("sw_mac") or "").lower() != mac or _as_int(c.get("sw_port")) != idx:
            continue
        if str(c.get("mac") or "").lower() in own or str(c.get("ip") or "") in mine:
            return (f"port {idx} carries the computer running Indigo, and cutting it would "
                    f"cut the plugin's own link to the controller")
    return ""


# -- Did the port really lose power? ----------------------------------------
#
# The switch answers "ok" whether or not the port drops (measured 27-08-2026
# by startup_z2m_check.py: the first call changed nothing, an identical second
# call thirty seconds later worked). So the answer proves nothing, and the
# plugin watches the next readings instead. stat/event answered 404 on the UDR7
# (07-12-2026), so the controller's event list is not used.

def port_snapshot(device_row, port_idx, clients, polled_at, answered_at=None):
    """What can later show a drop, read from one poll.

    polled_at is when the reads were sent and answered_at when the answer came
    (the same when not given): the figures describe some moment between
    polled_at - UPTIME_SLACK_SECONDS and answered_at."""
    port = find_port(device_row, port_idx) or {}
    mac = str((device_row or {}).get("mac") or "").lower()
    idx = _as_int(port_idx)
    last = port.get("last_connection") if isinstance(port.get("last_connection"), dict) else {}
    client_uptimes = {}
    for c in clients or []:
        if str(c.get("sw_mac") or "").lower() == mac and _as_int(c.get("sw_port")) == idx:
            up = _finite(c.get("uptime"))
            if up is not None and c.get("mac"):
                client_uptimes[c["mac"]] = up
    answered = float(answered_at if answered_at is not None else (polled_at or 0))
    return {
        "polled_at":       float(polled_at or 0),
        "answered_at":     answered,
        "up":              port.get("up"),
        "poe_enable":      port.get("poe_enable"),
        "link_down_count": _as_int(port.get("link_down_count")),
        "connected_at":    _epoch_seconds(last.get("connected_at"), answered),
        "port_uptime":     _finite(port.get("uptime")),
        "clients":         client_uptimes,
    }


def _epoch_seconds(value, now):
    """A connect time in seconds, whether the controller sent seconds or
    milliseconds; None when there is none, it is not a number, or it is more
    than _AHEAD_LIMIT_SECONDS ahead of `now` (this Mac's time of the answer)."""
    t = _finite(value)
    if t is not None and t > _MILLISECONDS_ABOVE:
        t /= 1000.0
    if t is not None and t > now + _AHEAD_LIMIT_SECONDS:
        return None
    return t


def can_watch(before):
    """True when the reading before the request holds anything that would show
    a drop later. A port with none of these cannot be checked."""
    return bool(before.get("link_down_count") is not None
                or before.get("connected_at") is not None
                or before.get("port_uptime") is not None
                or before.get("clients"))


def _began_after(uptime, read_from, sent_at):
    """True when an uptime provably began after the request: a link or a
    client that came up since.

    read_from is when the poll's reads were sent. The figure may be up to
    UPTIME_SLACK_SECONDS old, so the start is at least read_from - slack -
    uptime; that must fall a further slack after sent_at, so a link that came
    back within that time of the request is never proof (PROOF_MARGIN_SECONDS
    in all)."""
    if uptime is None:
        return False
    return uptime < (read_from - sent_at) - PROOF_MARGIN_SECONDS


def _up_since_before(after, sent_at):
    """True when the port's own uptime shows its link has been up since before
    the request, so it cannot have lost power after it.

    The uptime is taken from the answer time, the latest moment the figure can
    describe, so the start it gives is the latest the link can have come up.
    The connect time is not used (v1.2): the controller can leave it months old
    across a cycle until it next notices the device."""
    if after.get("up") is not True:
        return False
    answered = after.get("answered_at", after.get("polled_at", 0))
    uptime = after.get("port_uptime")
    return uptime is not None and answered - uptime < sent_at


def drop_evidence(before, after, sent_at):
    """(words, sure) for what shows the port lost power, or ("", False).

    `before` is the reading the request was made from, `after` a reading from a
    poll whose reads were sent after the request; each one's polled_at is when
    its reads were sent and answered_at when the answer came. `up` is the
    port's link, not its power, so a link seen down counts only where it was up
    before.

    What is seen is a link that went down or came up, which a link bouncing by
    itself in the same few minutes shows in the same way: the caller says what
    was seen, not that the request did it.

    Nothing counts when the port's own uptime shows its link has been up since
    before the request. sure is True only for the port's uptime (from
    port_table, on models that report it) showing the link started more than
    PROOF_MARGIN_SECONDS after the request. Everything else is "may have" at
    most: a change from `before` (the link down, the power off, the link-down
    counter higher), whose figures can be 30 s old; the port's connect time and
    a device's uptime, which record when the controller noticed the device
    again, measured 08-12-2026 at about 100 s after the link really came back,
    so a device that dropped by itself just before the request can show one
    well after it; and a port uptime inside the margin.
    """
    if after.get("polled_at", 0) <= sent_at:
        return "", False
    if _up_since_before(after, sent_at):
        return "", False
    after_at = after.get("polled_at", 0)
    if _began_after(after.get("port_uptime"), after_at, sent_at):
        return "the port's link started again after the request", True
    if before.get("up") is True and after.get("up") is False:
        return "the port's link was down", False
    if before.get("poe_enable") is True and after.get("poe_enable") is False:
        return "the port was not supplying power", False
    b_ldc, a_ldc = before.get("link_down_count"), after.get("link_down_count")
    if b_ldc is not None and a_ldc is not None and a_ldc > b_ldc:
        return "the switch counted the link going down", False
    # Times that leave room for the link having come back after the request.
    answered = after.get("answered_at", after_at)
    b_con, a_con = before.get("connected_at"), after.get("connected_at")
    if after.get("up") is True:
        if (a_con is not None and a_con + UPTIME_SLACK_SECONDS >= sent_at
                and (b_con is None or a_con > b_con)):
            return "the link came up again around the time of the request", False
        uptime = after.get("port_uptime")
        if uptime is not None and answered - uptime >= sent_at:
            return "the port's link started again around the time of the request", False
    for mac in (before.get("clients") or {}):
        up = (after.get("clients") or {}).get(mac)
        if up is not None and answered - up >= sent_at:
            return "the device on the port reconnected around the time of the request", False
    return "", False


def is_back(after):
    """The port has its link and is supplying power again."""
    return after.get("up") is True and after.get("poe_enable") is True
