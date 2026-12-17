#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    gateway.py
# Description: Pure logic for the UniFi Gateway device (UniFi Health 0.14.0):
#              which controller rows are gateways, and the states a gateway
#              device gets from its stat/device row (both internet ports and
#              which one is in use, link speed, temperatures, CPU, memory,
#              uptime, firmware) plus the cellular backup fields when a
#              mobile broadband device is there. No Indigo and no network.
# Author:      CliveS & Claude Opus 5.5
# Date:        17-12-2026
# Version:     1.1 (link speed of a PPPoE line is the cable's)
#
# Where the field names come from (all "Built from the documents, not yet
# proven" until a user's gateway shows them):
#   * GATEWAY_USG3 in aiounifi's tests/fixtures.py (MIT licence, Copyright (c)
#     2018 Robert Svensson), a recorded stat/device row of a USG: type "ugw",
#     wan1 and wan2 ({ifname, name, ip, up, enable, speed, max_speed, ...}),
#     uplink (the port in use: name, ip, up, speed, max_speed, uptime),
#     last_wan_status ({"WAN": "online", "WAN2": ...}), last_wan_ip,
#     temperatures ([{name, type, value}]), system-stats (cpu, mem as text),
#     uptime, version, upgradable, upgrade_to_firmware. Kept trimmed in
#     tests/fixtures/gateway_usg3_aiounifi.json.
#   * the cellular backup (a U5G or U-LTE, type "umbb"): the field list in
#     durosity's UniFi plugin (MIT licence, Copyright 2025 Mike), plugin.py
#     _apply_netdev_state, which its author built from a real U5G payload in
#     3.11.6: mbb.mode, mbb.state, mbb.sim[0].spn / has_carrier,
#     mbb.radio.rat_mode_active / rat / signal_percent. The values in our
#     fixture are made up to fit those names.
#   * an older gateway's system-stats temps ({"Board (CPU)": "51 C", ...}),
#     as kw123's uniFiAP plugin (MIT) reads them.

GATEWAY_TYPES = ("udm", "ugw", "uxg")
CELLULAR_TYPE = "umbb"

STATE_WORDS = {0: "Offline", 1: "Connected", 2: "Pending adoption", 4: "Upgrading",
               5: "Provisioning", 6: "Heartbeat missed", 7: "Adopting",
               8: "Deleting", 9: "Adoption failed", 11: "Isolated"}


def _int(value, default=None):
    if isinstance(value, bool):
        return default
    try:
        number = float(str(value).strip().split()[0]) if isinstance(value, str) else float(value)
    except (TypeError, ValueError, OverflowError, IndexError):
        return default
    if number != number or abs(number) == float("inf"):
        return default
    return int(round(number))


def _float(value, default=None):
    if isinstance(value, bool):
        return default
    try:
        number = float(str(value).strip().split()[0]) if isinstance(value, str) else float(value)
    except (TypeError, ValueError, OverflowError, IndexError):
        return default
    if number != number or abs(number) == float("inf"):
        return default
    return number


def is_gateway(row):
    """True for a gateway or a console that is the router (type udm, ugw or uxg)."""
    return isinstance(row, dict) and str(row.get("type") or "").lower() in GATEWAY_TYPES


def _ip(text):
    return str(text or "").split("/", 1)[0].strip()


def wan_ports(row):
    """The internet ports the row describes, as a list of dicts:
    {"label": "WAN 1", "key": "WAN", "up": bool or None, "ip", "speed",
    "max_speed", "ifname", "enabled": bool or None, "status": word or ""}.
    Only ports the row names are listed."""
    status = row.get("last_wan_status") if isinstance(row.get("last_wan_status"), dict) else {}
    out = []
    for n, field, key in ((1, "wan1", "WAN"), (2, "wan2", "WAN2")):
        port = row.get(field)
        if not isinstance(port, dict):
            continue
        up = port.get("up")
        enabled = port.get("enable")
        out.append({"label": f"WAN {n}", "key": key,
                    "up": up if isinstance(up, bool) else None,
                    "ip": _ip(port.get("ip")),
                    "speed": _int(port.get("speed"), 0) or 0,
                    "max_speed": _int(port.get("max_speed"), 0) or 0,
                    "ifname": str(port.get("ifname") or ""),
                    "enabled": enabled if isinstance(enabled, bool) else None,
                    "status": str(status.get(key) or "").strip().lower()})
    return out


def active_wan(row, ports=None):
    """The port in use: its label ("WAN 1"), or "" when the row cannot say.
    Matched on the uplink's interface name first, then on its address, then
    on last_wan_ip; a single port that is up is the one in use."""
    ports = wan_ports(row) if ports is None else ports
    uplink = row.get("uplink") if isinstance(row.get("uplink"), dict) else {}
    name = str(uplink.get("name") or uplink.get("ifname") or "")
    if name:
        for port in ports:
            if port["ifname"] and port["ifname"] == name:
                return port["label"]
    for ip in (_ip(uplink.get("ip")), _ip(row.get("last_wan_ip"))):
        if ip and ip != "0.0.0.0":
            for port in ports:
                if port["ip"] == ip:
                    return port["label"]
    up = [p for p in ports if p["up"] is True]
    if len(up) == 1:
        return up[0]["label"]
    return ""


VIRTUAL_UPLINK_PREFIXES = ("ppp", "wg", "tun", "l2tp", "gre", "ipsec")


def _uplink_is_virtual(uplink):
    """True when the internet line runs over a software link, such as a
    PPPoE session (ppp0), rather than straight over a port."""
    name = str(uplink.get("name") or uplink.get("ifname") or "").lower()
    if name.startswith(VIRTUAL_UPLINK_PREFIXES):
        return True
    physical = uplink.get("physical_ports")
    return isinstance(physical, list) and bool(physical)


def link_speed(row, ports=None, in_use=None):
    """The speed in Mb/s of the cable the internet line runs over, or None.

    A PPPoE line's uplink is the session (ppp0), a software link with no
    wire speed of its own: a UniFi Dream Router 7 reports speed and
    max_speed 10000 for it whatever the cable does (measured 17-12-2026).
    So for a software link take the physical port it names in
    uplink.physical_ports from port_table, then the WAN port in use; the
    uplink's own figure is used only when it is a real port."""
    ports = wan_ports(row) if ports is None else ports
    uplink = row.get("uplink") if isinstance(row.get("uplink"), dict) else {}
    if not _uplink_is_virtual(uplink):
        return _int(uplink.get("speed"))
    physical = uplink.get("physical_ports")
    wanted = {_int(n) for n in physical} if isinstance(physical, list) else set()
    wanted.discard(None)
    for port in row.get("port_table") or []:
        if not isinstance(port, dict) or _int(port.get("port_idx")) not in wanted:
            continue
        if port.get("up") is True:
            speed = _int(port.get("speed"))
            if speed:
                return speed
    if in_use:
        for port in ports:
            if port["label"] == in_use and port["up"] is not False and port["speed"]:
                return port["speed"]
    return None


def temperatures(row):
    """[(name, degrees)] from the row, newest form first: temperatures (a
    list of {name, value}), else system-stats temps (a dict of name to text
    such as "51 C"). Values that are not numbers are left out."""
    out = []
    for item in row.get("temperatures") or []:
        if isinstance(item, dict):
            value = _float(item.get("value"))
            if value is not None:
                out.append((str(item.get("name") or item.get("type") or "Sensor"), value))
    if out:
        return out
    temps = (row.get("system-stats") or {}).get("temps") if isinstance(row.get("system-stats"), dict) else None
    if isinstance(temps, dict):
        for name, text in temps.items():
            value = _float(text)
            if value is not None:
                out.append((str(name), value))
    return out


def _temp_named(temps, *words):
    for name, value in temps:
        low = name.lower()
        if any(w in low for w in words):
            return value
    return None


def cellular(row, devices_by_mac=None):
    """The cellular backup's fields from the gateway's own mbb block, or from
    a mobile broadband device (type umbb) the controller lists. {} when there
    is none. Built from durosity's field list; not yet proven."""
    source = row.get("mbb") if isinstance(row.get("mbb"), dict) else None
    if source is None:
        for other in (devices_by_mac or {}).values():
            if isinstance(other, dict) and str(other.get("type") or "") == CELLULAR_TYPE:
                source = other.get("mbb") if isinstance(other.get("mbb"), dict) else {}
                break
    if source is None:
        return {}
    sims = source.get("sim") if isinstance(source.get("sim"), list) else []
    sim = sims[0] if sims and isinstance(sims[0], dict) else {}
    radio = source.get("radio") if isinstance(source.get("radio"), dict) else {}
    signal = _int(radio.get("signal_percent"))
    return {"state": str(source.get("state") or ""),
            "carrier": str(sim.get("spn") or radio.get("networkoperator") or ""),
            "tech": str(radio.get("rat_mode_active") or radio.get("rat") or ""),
            "signal": signal}


def degrees_words(value):
    return f"{value:g} degrees" if value is not None else ""


def port_words(port):
    """'WAN 2 is up at 1 Gb/s' style words for one port."""
    if port["up"] is True:
        speed = port["speed"]
        at = (f" at {speed / 1000:g} Gb/s" if speed >= 1000 else f" at {speed} Mb/s") if speed else ""
        return f"{port['label']} is up{at}"
    if port["up"] is False:
        return f"{port['label']} is down"
    return f"{port['label']} gives no link state"


def gateway_summary(ports, in_use, temps):
    parts = []
    if in_use:
        parts.append(f"Internet on {in_use}")
    elif ports:
        parts.append("Internet port in use not known")
    hottest = max((v for _n, v in temps), default=None)
    if hottest is not None:
        parts.append(f"hottest {degrees_words(round(hottest))}")
    return ", ".join(parts) if parts else "Connected"


def gateway_states(row, devices_by_mac=None):
    """The gateway device's states from a connected row. A figure the row
    does not carry is left out, so the state keeps its last reading rather
    than reading as zero."""
    ports = wan_ports(row)
    in_use = active_wan(row, ports)
    temps = temperatures(row)
    sysst = row.get("system-stats") if isinstance(row.get("system-stats"), dict) else {}
    uplink = row.get("uplink") if isinstance(row.get("uplink"), dict) else {}
    states = [
        {"key": "onOffState", "value": True, "uiValue": "Connected"},
        {"key": "gwState", "value": "Connected"},
        {"key": "gwModelCode", "value": str(row.get("model") or "")},
        {"key": "firmwareVersion", "value": str(row.get("version") or "")},
        {"key": "firmwareUpgradable", "value": bool(row.get("upgradable"))},
        {"key": "upgradeToFirmware", "value": str(row.get("upgrade_to_firmware") or "")},
        {"key": "activeWan", "value": in_use or "unknown"},
        {"key": "wanPortCount", "value": len(ports)},
        {"key": "gwSummary", "value": gateway_summary(ports, in_use, temps)},
    ]
    uptime = _int(row.get("uptime"))
    if uptime is not None:
        states.append({"key": "uptimeSeconds", "value": uptime})
    for key, field in (("cpuPct", "cpu"), ("memPct", "mem")):
        value = _int(sysst.get(field))
        if value is not None:
            states.append({"key": key, "value": value})
    speed = link_speed(row, ports, in_use)
    if speed is not None:
        states.append({"key": "linkSpeedMbps", "value": speed})
    wan_up = _int(uplink.get("uptime"))
    if wan_up is not None:
        states.append({"key": "wanUptimeSeconds", "value": wan_up})
    by_label = {p["label"]: p for p in ports}
    for n in (1, 2):
        port = by_label.get(f"WAN {n}")
        prefix = f"wan{n}"
        if port is None:
            states.append({"key": f"{prefix}Present", "value": False})
            continue
        states.append({"key": f"{prefix}Present", "value": True})
        states.append({"key": f"{prefix}Ip", "value": port["ip"]})
        # A port that is down has no speed: the controller can still carry a
        # stale figure for it (a UDR7's empty SFP+ port reads 10).
        states.append({"key": f"{prefix}SpeedMbps",
                       "value": 0 if port["up"] is False else port["speed"]})
        if port["up"] is not None:
            states.append({"key": f"{prefix}Up", "value": port["up"]})
        states.append({"key": f"{prefix}Summary", "value": port_words(port)})
    cpu_t = _temp_named(temps, "cpu")
    board_t = _temp_named(temps, "local", "board")
    if cpu_t is not None:
        states.append({"key": "cpuTempC", "value": round(cpu_t, 1)})
    if board_t is not None:
        states.append({"key": "boardTempC", "value": round(board_t, 1)})
    if temps:
        states.append({"key": "hottestTempC", "value": round(max(v for _n, v in temps), 1)})
        words = [f"{name} {degrees_words(round(v))}" for name, v in temps]
        states.append({"key": "temperatureSummary", "value": ", ".join(words)})
    cell = cellular(row, devices_by_mac)
    states.append({"key": "cellularPresent", "value": bool(cell)})
    if cell:
        states.append({"key": "cellularState", "value": cell["state"]})
        states.append({"key": "cellularCarrier", "value": cell["carrier"]})
        states.append({"key": "cellularTech", "value": cell["tech"]})
        if cell["signal"] is not None:
            states.append({"key": "cellularSignalPct", "value": cell["signal"]})
    return states


def gateway_offline_states(label="Offline"):
    return [{"key": "onOffState", "value": False, "uiValue": "Offline"},
            {"key": "gwState", "value": label},
            {"key": "gwSummary", "value": label}]
