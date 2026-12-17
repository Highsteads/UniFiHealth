#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    network_events.py
# Description: Pure logic behind the 0.14.0 triggers (UniFi Health): when the
#              internet line is lost or back, when a firmware update starts
#              waiting, which clients joined since the last check, and whether
#              a trigger set to one device or one Wi-Fi network wants an event.
#              Every rule fires once on a change: a first reading (a start, a
#              restart, a new device) only sets the starting point.
# Author:      CliveS & Claude Opus 5.5
# Date:        17-12-2026
# Version:     1.1
#
# v1.1 (17-12-2026, audit of 0.14.0): in wan_change a check with no
#   information leaves the pending count alone instead of clearing it.

# The controller's own words for the internet check (stat/health www, then
# wan). "ok" is up; "error" (and a gateway port's "offline") is down. Anything
# else ("warning", "unknown", blank) says nothing either way, so it never
# fires: "warning" comes and goes with latency.
WAN_UP_WORDS = ("ok", "online")
WAN_DOWN_WORDS = ("error", "offline", "down")

# More clients than this appearing in one check is a reconnection wave (an
# access point or the controller came back), not people arriving, so it fires
# only for clients the network has never seen before.
JOIN_WAVE = 10

# A client counts as never seen before when the controller's first_seen for
# it is no older than the check before this one, less this much for clocks.
FIRST_SEEN_SLACK_SECONDS = 120


def wan_state(word):
    """"up", "down" or None (no information) for the controller's word."""
    low = str(word or "").strip().lower()
    if low in WAN_UP_WORDS:
        return "up"
    if low in WAN_DOWN_WORDS:
        return "down"
    return None


WAN_HOLD_CHECKS = 2


def wan_change(memory, key, word, hold=WAN_HOLD_CHECKS):
    """"lost", "restored" or None. memory is a dict kept between checks;
    the first reading with information only sets the starting point.
    Audit 16-12-2026: a new state counts only once it has held for `hold`
    checks in a row, so one bad poll or a flap of one check gives no
    lost-and-back pair. 0.15.0: a reading that says nothing either way
    (None: "unknown", "warning", blank) leaves the run as it was, so error,
    unknown, error counts as two errors in a row; only a reading of the
    other state breaks it."""
    now = wan_state(word)
    pending_key = f"{key}:pending"
    if now is None:
        return None
    before = memory.get(key)
    if before is None:
        memory[key] = now
        return None
    if now == before:
        memory.pop(pending_key, None)
        return None
    seen_state, seen_count = memory.get(pending_key) or (None, 0)
    seen_count = seen_count + 1 if seen_state == now else 1
    if seen_count < max(1, int(hold)):
        memory[pending_key] = (now, seen_count)
        return None
    memory.pop(pending_key, None)
    memory[key] = now
    return "lost" if now == "down" else "restored"


def flag_rose(memory, key, flag):
    """True once when a yes/no reading goes from False to True. A first
    reading, or one that is not a bool, only sets (or keeps) the starting point."""
    if not isinstance(flag, bool):
        return False
    before = memory.get(key)
    memory[key] = flag
    return before is False and flag is True


def joined_clients(previous_macs, rows, previous_check_at=None):
    """The clients in rows that were not in previous_macs, as dicts
    {"mac", "name", "essid", "wired", "new"} where "new" is True when the
    controller's first_seen says the network has never seen it before this
    check. previous_macs None means there is no previous answer: nothing
    joined. A reconnection wave (more than JOIN_WAVE) keeps only new ones."""
    if previous_macs is None:
        return []
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        mac = str(row.get("mac") or "").lower()
        if not mac or mac in previous_macs:
            continue
        first = row.get("first_seen")
        new = False
        if previous_check_at and isinstance(first, (int, float)) and not isinstance(first, bool):
            new = first >= previous_check_at - FIRST_SEEN_SLACK_SECONDS
        out.append({"mac": mac,
                    "name": str(row.get("name") or row.get("hostname") or row.get("oui") or mac),
                    "essid": str(row.get("essid") or ""),
                    "wired": bool(row.get("is_wired")),
                    "new": new})
    if len(out) > JOIN_WAVE:
        out = [j for j in out if j["new"]]
    return out


def wanted_device(props, source_id):
    """True when a trigger's device menu ("eventDevice", or "portDevice" on the
    port triggers made before 0.14.0) is blank or 0 (any), or names source_id."""
    props = props or {}
    for field in ("eventDevice", "portDevice"):
        if field in props:
            wanted = str(props.get(field) or "0").strip()
            return wanted in ("", "0") or (source_id is not None and wanted == str(source_id))
    return True


def join_wanted(props, joined):
    """True when a "client joined" trigger wants this join: its Wi-Fi network
    box is blank or matches (case not minded; a wired client has none), and,
    when "only new" is ticked, the network has never seen it before."""
    props = props or {}
    ssid = str(props.get("ssid") or "").strip().lower()
    if ssid and ssid != joined.get("essid", "").strip().lower():
        return False
    only_new = props.get("onlyNew", True)
    if isinstance(only_new, str):
        only_new = only_new.strip().lower() not in ("false", "0", "no", "off")
    return bool(joined.get("new")) or not only_new
