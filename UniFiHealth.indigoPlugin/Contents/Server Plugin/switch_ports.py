#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    switch_ports.py
# Description: Pure logic for the UniFi Switch and UniFi Port devices (v0.12.0):
#              which controller rows are switches, which ports can be shown, the
#              states each device gets, and plain-English speed and summary
#              words. No Indigo and no network: everything works on the rows
#              stat/device and stat/sta already return, so it runs under tests
#              unchanged. The PoE port helpers it builds on are in poe_ports.py.
# Author:      CliveS & Claude Sonnet 5.5; Claude Opus 5.5 (1.1)
# Date:        17-12-2026
# Version:     1.1
#
# v1.1 (17-12-2026, UniFi Health 0.15.0): port_states adds portEnabled and
#   poeModeText (port_control.py); the existing states are unchanged.
#
# Field names come from two places and are marked in the README as built from
# the documents, not yet proven on this house:
#   * a recorded stat/device row of a 16-port PoE switch (US16P150) in
#     aiounifi's tests (MIT licence), kept trimmed in
#     tests/fixtures/usw16_poe_aiounifi.json: port_table entries carry
#     port_idx, name, up, speed (Mb/s), media ("GE", "FE" or "SFP"),
#     full_duplex, is_uplink, poe_mode, poe_enable, poe_power (watts as text),
#     port_poe, rx_bytes-r and tx_bytes-r (bytes a second), rx_errors and
#     tx_errors; the device carries state (1 = connected), version, upgradable,
#     uptime, general_temperature with has_temperature, overheating,
#     total_max_power (the PoE budget in watts), system-stats (cpu, mem as text)
#     and uplink.
#   * the house's own switch rows read on 07-12-2026 (see poe_ports.py): the
#     PoE fields and link_down_count were seen on a US-8-60W and a US-24-250W.

import poe_ports
import port_control

# A port's media code and the fastest it can run. Only the codes seen in
# recorded rows are listed ("GE" and "FE" and "SFP" in aiounifi's fixtures); an
# unlisted code is never guessed at, so no port is called slow on a guess. An
# SFP cage takes modules of different speeds, so it has no entry.
MEDIA_MAX_MBPS = {"FE": 100, "GE": 1000}

# The controller's device state codes. Anything else reads "Unavailable".
STATE_WORDS = {0: "Offline", 1: "Connected", 2: "Pending adoption", 4: "Upgrading",
               5: "Provisioning", 6: "Heartbeat missed", 7: "Adopting",
               8: "Deleting", 9: "Adoption failed", 11: "Isolated"}

# Which ports the "add port devices" menu item makes.
PORT_CHOICES = ("poe", "linked", "all")


def _int(value, default=0):
    try:
        return int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        return default


def _float(value, default=0.0):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if number == number and abs(number) != float("inf") else default


def is_switch(row):
    """True for a switch (the controller's type "usw")."""
    return isinstance(row, dict) and str(row.get("type") or "") == "usw"


def has_ports(row):
    """True when the row lists ports: a switch, a gateway or an access point
    with a wired port. Port devices can be made for any of them."""
    return isinstance(row, dict) and bool(row.get("port_table"))


def speed_words(mbps):
    """1000 -> '1 Gb/s', 100 -> '100 Mb/s', 2500 -> '2.5 Gb/s', 0 -> ''."""
    value = _int(mbps)
    if value <= 0:
        return ""
    if value >= 1000:
        gb = value / 1000.0
        return f"{gb:g} Gb/s"
    return f"{value} Mb/s"


def media_max_mbps(port):
    """The fastest this port can run, or 0 when its media code is not one we
    have seen (never a guess)."""
    return MEDIA_MAX_MBPS.get(str((port or {}).get("media") or "").strip().upper(), 0)


def below_capability(port):
    """True when a linked port runs slower than its media allows, for example
    a gigabit port at 100 Mb/s. The device on the other end can be the cause,
    so this is a thing to look at, not a fault."""
    if not isinstance(port, dict) or port.get("up") is not True:
        return False
    top = media_max_mbps(port)
    speed = _int(port.get("speed"))
    return bool(top and speed and speed < top)


def kb_per_second(port, key):
    """A rate in kilobytes a second from the controller's bytes a second."""
    return int(_float((port or {}).get(key)) / 1024)


def _state_label(state):
    return STATE_WORDS.get(state, "Unavailable")


def link_state(port):
    """'up', 'down' or 'unknown' for a port row (None when the row has no
    answer for 'up', as a port the controller has no reading for)."""
    if not isinstance(port, dict) or not isinstance(port.get("up"), bool):
        return "unknown"
    return "up" if port["up"] else "down"


def port_list(row):
    """The row's port_table entries that have a usable port number."""
    return [p for p in (row or {}).get("port_table") or []
            if isinstance(p, dict) and poe_ports._as_int(p.get("port_idx")) is not None]


def poe_watts(row):
    """Watts the switch is supplying now, added over the ports that are."""
    return round(sum(_float(p.get("poe_power")) for p in port_list(row)
                     if p.get("poe_enable") is True), 1)


def ports_to_make(row, which):
    """Port numbers the menu item makes devices for.

    'poe'    every port that can supply power
    'linked' every port with a link now
    'all'    every port
    Anything else gives none. Sorted by port number."""
    if which not in PORT_CHOICES:
        return []
    found = []
    for p in port_list(row):
        if which == "poe" and not p.get("port_poe"):
            continue
        if which == "linked" and p.get("up") is not True:
            continue
        found.append(poe_ports._as_int(p.get("port_idx")))
    return sorted(set(found))


def uplink_name(row, devices_by_mac):
    """Name of the device a switch plugs into, from the controller's own name
    for it or by looking its MAC up among the controller's devices."""
    up = (row or {}).get("uplink") or {}
    name = str(up.get("uplink_device_name") or "").strip()
    if name:
        return name
    other = (devices_by_mac or {}).get(str(up.get("uplink_mac") or "").lower()) or {}
    return str(other.get("name") or "").strip()


def switch_summary(row):
    """One line for the switch device's display."""
    ports = port_list(row)
    up = sum(1 for p in ports if p.get("up") is True)
    parts = [f"{up} of {len(ports)} ports linked"]
    budget = _int(row.get("total_max_power"))
    watts = poe_watts(row)
    if budget > 0:
        parts.append(f"PoE {watts:g} W of {budget} W")
    elif watts > 0:
        parts.append(f"PoE {watts:g} W")
    if row.get("overheating") is True:
        parts.append("OVERHEATING")
    return ", ".join(parts)


def switch_states(row, devices_by_mac=None):
    """The states for one switch device, as the list updateStatesOnServer takes.

    Where the switch has no sensor for something, the state is written as
    nought and the matching 'has' state says so (hasTemperature), so a reader
    can tell nought degrees from no reading."""
    ports = port_list(row)
    sysst = row.get("system-stats") or {}
    loads = row.get("sys_stats") or {}
    up = row.get("uplink") or {}
    up_speed, up_max = _int(up.get("speed")), _int(up.get("max_speed"))
    budget = _int(row.get("total_max_power"))
    watts = poe_watts(row)
    state = row.get("state")
    return [
        {"key": "onOffState", "value": state == 1},
        {"key": "swState", "value": _state_label(state)},
        {"key": "swSummary", "value": switch_summary(row)},
        {"key": "swModelCode", "value": str(row.get("model") or "")},
        {"key": "uptimeSeconds", "value": _int(row.get("uptime"))},
        {"key": "firmwareVersion", "value": str(row.get("version") or "")},
        {"key": "firmwareUpgradable", "value": bool(row.get("upgradable"))},
        {"key": "cpuPct", "value": _int(sysst.get("cpu"))},
        {"key": "memPct", "value": _int(sysst.get("mem"))},
        {"key": "loadAvg1", "value": _float(loads.get("loadavg_1"))},
        {"key": "hasTemperature", "value": bool(row.get("has_temperature"))},
        {"key": "temperatureC", "value": _int(row.get("general_temperature"))},
        {"key": "overheating", "value": row.get("overheating") is True},
        {"key": "numPorts", "value": len(ports)},
        {"key": "portsUp", "value": sum(1 for p in ports if p.get("up") is True)},
        {"key": "poePortsOn", "value": sum(1 for p in ports if p.get("poe_enable") is True)},
        {"key": "poeWatts", "value": watts},
        {"key": "poeBudgetWatts", "value": budget},
        {"key": "poeLoadPct", "value": _int(100.0 * watts / budget) if budget > 0 else 0},
        {"key": "numClients", "value": _int(row.get("num_sta"))},
        {"key": "uplinkSpeedMbps", "value": up_speed},
        {"key": "uplinkMaxMbps", "value": up_max},
        {"key": "uplinkUnderspeed", "value": bool(up_speed and up_max and up_speed < up_max)},
        {"key": "uplinkDevice", "value": uplink_name(row, devices_by_mac)},
        {"key": "uplinkPort", "value": _int(up.get("uplink_remote_port"))},
    ]


def switch_offline_states(label="Offline"):
    """What an unreported or unconnected switch shows."""
    return [{"key": "onOffState", "value": False},
            {"key": "swState", "value": label},
            {"key": "swSummary", "value": label}]


def port_summary(port, clients_on_it=""):
    """One line for a port: 'Port 3 (Drive Camera): linked at 1 Gb/s, PoE on 3.2 W'."""
    if not isinstance(port, dict):
        return "Port not reported"
    name = poe_ports.port_name(port)
    on_it = f" ({clients_on_it})" if clients_on_it else ""
    if port.get("up") is not True:
        word = "no link" if port.get("up") is False else "no reading"
        return f"{name}{on_it}: {word}"
    speed = speed_words(port.get("speed"))
    line = f"{name}{on_it}: linked" + (f" at {speed}" if speed else "")
    if port.get("port_poe"):
        power = poe_ports.port_power_words(port)
        if power != "PoE allowed, powering nothing":
            line += f", {power}"
    if below_capability(port):
        line += f" (the port can do {speed_words(media_max_mbps(port))})"
    return line


def port_states(row, port_idx, clients=None):
    """The states for one port device, or None when the row has no such port."""
    port = poe_ports.find_port(row, port_idx)
    if port is None:
        return None
    mac = str((row or {}).get("mac") or "").lower()
    names = poe_ports.join_words(poe_ports.clients_on_port(clients, mac, port_idx))
    link = link_state(port)
    return [
        {"key": "onOffState", "value": link == "up"},
        {"key": "linkState", "value": link},
        {"key": "portSummary", "value": port_summary(port, names)},
        {"key": "portName", "value": str(port.get("name") or "")},
        {"key": "linkSpeedMbps", "value": _int(port.get("speed")) if link == "up" else 0},
        {"key": "portMaxMbps", "value": media_max_mbps(port)},
        {"key": "belowCapability", "value": below_capability(port)},
        {"key": "fullDuplex", "value": port.get("full_duplex") is True},
        {"key": "isUplink", "value": port.get("is_uplink") is True},
        {"key": "poeCapable", "value": bool(port.get("port_poe"))},
        {"key": "poeMode", "value": str(port.get("poe_mode") or "")},
        # 0.15.0: whether the port is turned on (port_control.port_enabled),
        # and its PoE mode as a person says it.
        {"key": "portEnabled", "value": port_control.port_enabled(row, port_idx) is not False},
        {"key": "poeModeText", "value": port_control.poe_mode_words(port.get("poe_mode"))
         if port.get("port_poe") else "no PoE"},
        {"key": "poeOn", "value": port.get("poe_enable") is True},
        {"key": "poeWatts", "value": _float(port.get("poe_power")) if port.get("poe_enable") is True else 0.0},
        {"key": "rxKBs", "value": kb_per_second(port, "rx_bytes-r")},
        {"key": "txKBs", "value": kb_per_second(port, "tx_bytes-r")},
        {"key": "errorsTotal", "value": _int(port.get("rx_errors")) + _int(port.get("tx_errors"))},
        {"key": "linkDownCount", "value": _int(port.get("link_down_count"))},
        {"key": "clientNames", "value": names},
        {"key": "switchName", "value": str((row or {}).get("name") or (row or {}).get("model") or "")},
    ]


def port_missing_states(why="Not reported by the controller"):
    """What a port shows when its switch, or the port itself, is not listed."""
    return [{"key": "onOffState", "value": False},
            {"key": "linkState", "value": "unknown"},
            {"key": "portSummary", "value": why}]


def link_change(before, now):
    """'lost', 'restored' or '' for a port's link between two readings.

    Only a change between 'up' and 'down' counts. A first reading (blank), an
    unknown on either side, or no change gives nothing, so creating a device
    or restarting the plugin never fires a trigger."""
    if before == "up" and now == "down":
        return "lost"
    if before == "down" and now == "up":
        return "restored"
    return ""
