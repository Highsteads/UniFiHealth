#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    device_control.py
# Description: UniFi Health 0.14.0: the checks before a switch is restarted or
#              an access point is disabled, and the words for what each would
#              cut off. Pure logic on the rows stat/device and stat/sta return:
#              no Indigo, no network.
# Author:      CliveS & Claude Opus 5.5
# Date:        16-12-2026
# Version:     1.0
#
# Field names: uplink.uplink_mac (the device a switch or access point hangs
# from), ap_mac (a Wi-Fi client's access point), sw_mac and sw_port (a wired
# client's switch and port), as in aiounifi's recorded rows (MIT) and the
# house's own rows. A row without them adds nothing to the path, so a path that
# cannot be known is said to be unknown rather than guessed.

GATEWAY_TYPES = ("udm", "ugw", "uxg")
MAX_HOPS = 16


def _mac(text):
    return str(text or "").strip().lower()


def _rows(table):
    return {_mac(k): v for k, v in (table or {}).items() if isinstance(v, dict)}


def uplink_of(row):
    """The MAC of the device this switch or access point hangs from, or ''."""
    uplink = row.get("uplink") if isinstance(row, dict) else None
    if isinstance(uplink, dict):
        return _mac(uplink.get("uplink_mac"))
    return ""


def path_up(devices_by_mac, start_mac):
    """The MACs from start_mac up to the gateway, start included."""
    devices = _rows(devices_by_mac)
    out, mac = [], _mac(start_mac)
    while mac and mac not in out and len(out) < MAX_HOPS:
        out.append(mac)
        mac = uplink_of(devices.get(mac))
    return out


def my_client_rows(clients_by_mac, my_macs=(), my_addresses=()):
    """This Mac's own rows in the client list, found by MAC or address."""
    macs = {_mac(m) for m in my_macs or ()}
    ips = {str(a) for a in my_addresses or () if a}
    out = []
    for mac, row in (clients_by_mac or {}).items():
        if not isinstance(row, dict):
            continue
        if _mac(mac) in macs or (str(row.get("ip") or "") and str(row.get("ip")) in ips):
            out.append(row)
    return out


def my_path(devices_by_mac, clients_by_mac, my_macs=(), my_addresses=()):
    """(MACs of the UniFi devices between this Mac and the gateway, known).
    known is False when this Mac is not in the client list, or its row does
    not say which switch or access point it is on."""
    path, known = [], False
    for row in my_client_rows(clients_by_mac, my_macs, my_addresses):
        first = _mac(row.get("sw_mac") if row.get("is_wired") else row.get("ap_mac"))
        if not first and row.get("is_wired") is None:
            first = _mac(row.get("ap_mac") or row.get("sw_mac"))
        if first:
            known = True
            for mac in path_up(devices_by_mac, first):
                if mac not in path:
                    path.append(mac)
    return path, known


def downstream(devices_by_mac, mac):
    """The UniFi devices whose path up to the gateway passes through mac."""
    mac = _mac(mac)
    out = []
    for other, row in _rows(devices_by_mac).items():
        if other == mac:
            continue
        if mac in path_up(devices_by_mac, other)[1:]:
            out.append(row)
    return out


def _name(row, mac=""):
    return str((row or {}).get("name") or (row or {}).get("model") or mac or "a device")


def join_words(items):
    items = [str(i) for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def cut_off_words(devices_by_mac, clients_by_mac, mac):
    """Plain words for what goes offline with this device: the UniFi devices
    behind it and how many clients hang from it or them. '' when nothing."""
    behind = downstream(devices_by_mac, mac)
    macs = {_mac(mac)} | {_mac(r.get("mac")) for r in behind}
    clients = 0
    for row in (clients_by_mac or {}).values():
        if not isinstance(row, dict):
            continue
        if _mac(row.get("ap_mac")) in macs or _mac(row.get("sw_mac")) in macs:
            clients += 1
    parts = []
    if behind:
        parts.append(join_words(sorted(_name(r, r.get("mac")) for r in behind)))
    if clients:
        parts.append(f"{clients} client{'s' if clients != 1 else ''}")
    return join_words(parts)


def is_router(row, controller_host=""):
    ip = str((row or {}).get("ip") or "")
    return (str((row or {}).get("type") or "").lower() in GATEWAY_TYPES
            or bool(ip and controller_host and ip == controller_host))


def restart_refusal(row, controller_host="", on_my_path=False, devices_by_mac=None):
    """Why this switch must not be restarted, or '' when it may be. A switch
    that other switches hang from is refused too: restarting it would drop
    every switch, access point and client behind them all at once."""
    if not isinstance(row, dict) or not row:
        return "the controller does not list it at the moment"
    if is_router(row, controller_host):
        return ("this is the router or the controller as well, so restarting it would take "
                "the internet and the controller down")
    if row.get("state") != 1:
        return "the controller does not show it as connected at the moment"
    if on_my_path:
        return ("the computer running Indigo reaches the controller through it, so the "
                "plugin would lose the controller while it restarts")
    switches = [r for r in downstream(devices_by_mac, row.get("mac"))
                if str(r.get("type") or "") == "usw"]
    if switches:
        names = join_words(sorted(_name(r, r.get("mac")) for r in switches))
        return (f"other switches hang from it ({names}), so restarting it would drop them "
                f"and everything on them too. Restart it from UniFi Network if that is meant")
    return ""


def disable_refusal(row, devices_by_mac, clients_by_mac, controller_host="",
                    my_macs=(), my_addresses=()):
    """Why this access point must not be disabled, or '' when it may be."""
    if not isinstance(row, dict) or not row:
        return "the controller does not list it at the moment"
    if is_router(row, controller_host):
        return ("this is the router or the controller as well, and disabling it would "
                "take the whole network down")
    mac = _mac(row.get("mac"))
    others = [r for m, r in _rows(devices_by_mac).items()
              if m != mac and (r.get("is_access_point") or r.get("type") == "uap")
              and r.get("state") == 1 and r.get("disabled") is not True]
    if not others:
        return ("it is the only access point the controller shows as connected, so every "
                "Wi-Fi device would lose the network")
    path, _known = my_path(devices_by_mac, clients_by_mac, my_macs, my_addresses)
    if mac in path:
        return ("the computer running Indigo reaches the controller through it, so the "
                "plugin would lose the controller")
    return ""
