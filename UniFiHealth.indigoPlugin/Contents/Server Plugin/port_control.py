#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    port_control.py
# Description: Pure logic for Turn Port Off, Turn Port On and Set PoE Mode
#              (UniFi Health 0.15.0): which PoE modes a port offers, whether a
#              port reads on or off, the one-port change to the switch's
#              port_overrides list, the checks before a change that could cut
#              something off, and the plain words for what the controller shows
#              afterwards. No Indigo and no network.
# Author:      CliveS & Claude Opus 5.5
# Date:        17-12-2026
# Version:     1.0
#
# Where the fields come from:
#   * The house's own US-8-60W, read on 17-12-2026 (UniFi Network 11, the
#     record in tests/fixtures/us8_60w_port_record_2026-12-17.json):
#     port_overrides lists only the ports that differ from their profile (here
#     one, {"port_idx": 7, "poe_mode": "off", "forward": "all",
#     "native_networkconf_id": ...}); port_table rows carry enable, up,
#     poe_mode, poe_enable, port_poe, poe_caps (1 on its 802.3af ports),
#     is_uplink and last_connection; the switch row carries lldp_table
#     (chassis_id, local_port_idx) and downlink_table (mac, port_idx). So the
#     PoE mode field is measured here. No port in the house is switched off, so
#     how Network 11 stores "port off" is not measured.
#   * aiounifi (Home Assistant's UniFi library, MIT licence, (c) 2018 Robert
#     Svensson), models/device.py DeviceSetPoePortModeRequest and
#     DeviceSetPortEnabledRequest, adapted here: copy port_overrides, change
#     only the target port's entry (adding {"port_idx", "portconf_id"} when it
#     has none), and PUT the whole list back. A port is turned off by setting
#     port_security_enabled with no allowed MAC address, and on by clearing it;
#     a port that uses MAC address filtering is refused. When the Network app
#     has turned such a port into "block all" (native network "" and
#     tagged_vlan_mgmt "block_all"), turning it on gives it the default network
#     back as the Network app does. Port enabled is read from port_table
#     "enable", as Home Assistant reads it. poe_caps: 3 or 35 automatic PoE, 7
#     passive 24 V, 8 passthrough; read here as bits (1 and 2 PoE/PoE+, 4
#     passive 24 V, 8 passthrough, 32 PoE++), which also fits the US-8-60W's 1.
#   * durosity's UniFi Indigo plugin (MIT), set_port_override, which writes
#     forward "disabled" instead; and its open PR #1, where Ghawken points out
#     that its Enable Port writes forward "all" over the port's own setting and
#     loses its VLANs. This module never writes forward, never writes a port
#     profile, and a port with forward "disabled" (switched off some other way)
#     reads as off.
# Home Assistant's way is the one used here, as by far the most used; it is
# built from the documents and not yet proven on a real switch.

import copy

import device_control
import poe_ports

_as_int = poe_ports._as_int

POE_MODE_WORDS = {"auto": "automatic", "off": "off", "pasv24": "passive 24 V",
                  "passthrough": "passthrough"}

# What Set PoE Mode offers, in this order, with the dialog's words.
POE_CHOICE_LABELS = {
    "off":    "Off",
    "auto":   "Automatic (standard PoE: powers only devices that ask for it)",
    "pasv24": "Passive 24 V (always on: can damage a device that does not expect it)",
}

# The changes that can restore rather than cut. Turning a port on always
# restores. Automatic PoE restores only a port whose PoE is off now: from
# passive 24 V or passthrough it can cut the power to a device that does not
# ask for it (see is_restoring).
RESTORING = (("on", None), ("poe", "auto"))

# poe_caps bits (see above).
_CAPS_AUTO = 1 | 2 | 32
_CAPS_PASSIVE_24V = 4


def poe_mode_words(mode):
    """'automatic', 'off', 'passive 24 V' or 'passthrough'; an unknown mode is
    quoted rather than guessed at; '' when there is none."""
    word = str(mode or "").strip().lower()
    if not word:
        return ""
    return POE_MODE_WORDS.get(word, f'"{word}"')


def poe_options(port):
    """[(mode, label)] Set PoE Mode offers for this port_table row. Nothing
    when the port cannot supply power. A port with no poe_caps reading, or 0,
    gets off and automatic: port_poe says it can supply power, and automatic
    powers only a device that asks. Passive 24 V only where poe_caps says so."""
    if not isinstance(port, dict) or not port.get("port_poe"):
        return []
    caps = _as_int(port.get("poe_caps"))
    modes = ["off"]
    if not caps or caps & _CAPS_AUTO:
        modes.append("auto")
    if caps and caps & _CAPS_PASSIVE_24V:
        modes.append("pasv24")
    return [(m, POE_CHOICE_LABELS[m]) for m in modes]


def override_for(row, port_idx):
    """This port's entry in the switch's port_overrides, or None."""
    idx = _as_int(port_idx)
    overrides = (row or {}).get("port_overrides")
    if idx is None or not isinstance(overrides, list):
        return None
    for entry in overrides:
        if isinstance(entry, dict) and _as_int(entry.get("port_idx")) == idx:
            return entry
    return None


def _blocked_all(entry):
    return (isinstance(entry, dict) and entry.get("native_networkconf_id") == ""
            and entry.get("tagged_vlan_mgmt") == "block_all")


def _off_in(entry):
    """True when an override entry holds the port off (by any of the three
    ways seen in the documents)."""
    if not isinstance(entry, dict):
        return False
    if str(entry.get("forward") or "").lower() == "disabled":
        return True
    if entry.get("port_security_enabled") is True and not entry.get("port_security_mac_address"):
        return True
    return _blocked_all(entry)


def port_enabled(row, port_idx):
    """True (on), False (off) or None (no such port). Off when port_table says
    enable false or forward "disabled", or the port's override holds it off."""
    port = poe_ports.find_port(row, port_idx)
    if port is None:
        return None
    if port.get("enable") is False or str(port.get("forward") or "").lower() == "disabled":
        return False
    return not _off_in(override_for(row, port_idx))


def uses_mac_filter(row, port_idx):
    entry = override_for(row, port_idx)
    return bool(isinstance(entry, dict) and entry.get("port_security_mac_address"))


def already(row, port_idx, op, mode=None):
    """True when the port is already as asked, so nothing need be sent."""
    if op == "off":
        return port_enabled(row, port_idx) is False
    if op == "on":
        return port_enabled(row, port_idx) is True
    port = poe_ports.find_port(row, port_idx) or {}
    entry = override_for(row, port_idx) or {}
    held = str(entry.get("poe_mode") or port.get("poe_mode") or "").lower()
    return str(port.get("poe_mode") or "").lower() == mode and held == mode


def build_overrides(row, port_idx, op, mode=None):
    """(new port_overrides list, '') or (None, reason in words).

    The list is copied as read; only the target port's entry changes, and
    only the keys the change is about. Every other entry, and every other key
    of the target's entry (native_networkconf_id, forward, portconf_id, name
    and the rest), is sent back exactly as read. A row with no port_overrides
    list is refused: sending a list built from nothing would wipe every other
    port's settings."""
    idx = _as_int(port_idx)
    if not isinstance(row, dict):
        return None, "the controller does not list that switch any more"
    if idx is None:
        return None, "no port was chosen"
    if not isinstance(row.get("port_overrides"), list):
        return None, ("the controller's record of the switch does not list its port settings, "
                      "so one port cannot be changed without risking the others")
    port = poe_ports.find_port(row, idx)
    if port is None:
        return None, f"it has no port {idx}"
    overrides = copy.deepcopy(row["port_overrides"])
    entry = None
    for item in overrides:
        if isinstance(item, dict) and _as_int(item.get("port_idx")) == idx:
            entry = item
            break
    if op in ("off", "on") and isinstance(entry, dict) and entry.get("port_security_mac_address"):
        return None, (f"port {idx} lets in only the devices on its MAC address list, and "
                      f"turning it off or on here would change that list's setting. Change it "
                      f"in UniFi Network instead")
    if entry is None:
        entry = {"port_idx": idx}
        portconf = port.get("portconf_id")
        if portconf:
            entry["portconf_id"] = portconf
        overrides.append(entry)
    if op == "off":
        entry["port_security_enabled"] = True
    elif op == "on":
        entry["port_security_enabled"] = False
        if _blocked_all(entry):
            # aiounifi: the Network app blocks every network on a port with
            # port security and no allowed address; turning it on gives it
            # the default network back, as the Network app does.
            for key in ("excluded_networkconf_ids", "forward", "native_networkconf_id",
                        "voice_networkconf_id"):
                entry.pop(key, None)
            entry["tagged_vlan_mgmt"] = "auto"
    elif op == "poe":
        if mode not in POE_MODE_WORDS:
            return None, f'"{str(mode)[:20]}" is not a PoE mode'
        entry["poe_mode"] = mode
    else:
        return None, f'"{str(op)[:20]}" is not a port change'
    return overrides, ""


# -- the checks before a change ----------------------------------------------

def current_poe_modes(row, port_idx):
    """Every reading of this port's PoE mode now, lower case: the stored
    override (what the controller holds) and the port's own report (what the
    switch is doing). Blank readings are left out."""
    modes = []
    entry = override_for(row, port_idx)
    if isinstance(entry, dict) and str(entry.get("poe_mode") or "").strip():
        modes.append(str(entry.get("poe_mode")).strip().lower())
    port = poe_ports.find_port(row, port_idx)
    if isinstance(port, dict) and str(port.get("poe_mode") or "").strip():
        modes.append(str(port.get("poe_mode")).strip().lower())
    return modes


def is_restoring(op, mode=None, row=None, port_idx=None):
    """True for a change that cannot cut anything off. Turning a port on is
    always one. Automatic PoE is one only when every reading of the port's PoE
    now is off, automatic (no change) or blank: a port on passive 24 V or
    passthrough may feed a device that never asks for power, and automatic
    would leave it dark. With no switch record the answer is False, so the
    checks still run."""
    if (op, mode if op == "poe" else None) not in RESTORING:
        return False
    if op != "poe":
        return True
    if not isinstance(row, dict) or poe_ports.find_port(row, port_idx) is None:
        return False
    return all(m in ("off", "auto") for m in current_poe_modes(row, port_idx))


def _known_device_macs(devices_by_mac):
    return {str(m or "").lower() for m in (devices_by_mac or {})}


def _device_name(devices_by_mac, mac):
    for m, row in (devices_by_mac or {}).items():
        if str(m or "").lower() == mac and isinstance(row, dict):
            kind = poe_ports.DEVICE_KINDS.get(str(row.get("type") or ""), "device")
            if row.get("is_access_point") and kind == "device":
                kind = "access point"
            return f"{row.get('name') or row.get('model') or mac} ({kind})"
    return mac


def devices_behind(row, port_idx, devices_by_mac):
    """Names of the UniFi devices the controller shows behind this port: by
    their own uplink, the switch's downlink table, LLDP, the port's last
    connection and its MAC table. Each is checked only against devices the
    controller lists, so a camera that speaks LLDP is not mistaken for one."""
    idx = _as_int(port_idx)
    mac = str((row or {}).get("mac") or "").lower()
    known = _known_device_macs(devices_by_mac) - {mac}
    found = set()
    for name, kind in poe_ports.devices_on_port(devices_by_mac, mac, idx):
        found.add(f"{name} ({kind})")
    macs = set()
    for item in (row or {}).get("downlink_table") or []:
        if isinstance(item, dict) and _as_int(item.get("port_idx")) == idx:
            macs.add(str(item.get("mac") or "").lower())
    for item in (row or {}).get("lldp_table") or []:
        if isinstance(item, dict) and _as_int(item.get("local_port_idx")) == idx:
            macs.add(str(item.get("chassis_id") or "").lower())
    port = poe_ports.find_port(row, idx) or {}
    last = port.get("last_connection") if isinstance(port.get("last_connection"), dict) else {}
    macs.add(str(last.get("mac") or "").lower())
    for item in port.get("lldp_table") or []:
        if isinstance(item, dict):
            macs.add(str(item.get("lldp_chassis_id") or item.get("chassis_id") or "").lower())
    for item in port.get("mac_table") or []:
        if isinstance(item, dict):
            macs.add(str(item.get("mac") or "").lower())
    for other in macs & known:
        found.add(_device_name(devices_by_mac, other))
    return sorted(found, key=str.lower)


def ports_on_path(devices_by_mac, clients_by_mac, macs=(), addresses=()):
    """(set of (switch MAC, port number), known) between a computer and the
    gateway: the switch port it is plugged into, then each UniFi device's own
    uplink port on the way up. A port of None means the controller named the
    switch but not the port, so every port on that switch counts. known is
    False when the computer is in neither the client nor the device list."""
    devices = {str(m or "").lower(): r for m, r in (devices_by_mac or {}).items()
               if isinstance(r, dict)}
    ports, starts, known = set(), [], False
    for crow in device_control.my_client_rows(clients_by_mac, macs, addresses):
        wired = crow.get("is_wired")
        if wired is True or (wired is None and crow.get("sw_mac")):
            first = str(crow.get("sw_mac") or "").lower()
            if first:
                ports.add((first, _as_int(crow.get("sw_port"))))
        else:
            first = str(crow.get("ap_mac") or "").lower()
        if first:
            starts.append(first)
            known = True
    ips = {str(a) for a in addresses or () if a}
    for mac, drow in devices.items():
        if ips and str(drow.get("ip") or "") in ips:
            starts.append(mac)
            known = True
    for start in starts:
        for mac in device_control.path_up(devices, start):
            up = (devices.get(mac) or {}).get("uplink")
            if isinstance(up, dict) and up.get("uplink_mac"):
                ports.add((str(up.get("uplink_mac")).lower(),
                           _as_int(up.get("uplink_remote_port"))))
    return ports, known


def _on_path(ports, mac, idx):
    return (mac, idx) in ports or (mac, None) in ports


def change_refusal(row, port_idx, op, mode=None, devices_by_mac=None, clients_by_mac=None,
                   my_macs=(), my_addresses=(), controller_host=""):
    """Why this port must not be changed this way, or '' when it may be.

    Every change needs the switch listed and connected and the port present; a
    PoE change needs a port that can supply power and a mode it offers; off and
    on are refused on a port with a MAC address list, and no change is made to
    any port of the router. Turning a port on, and automatic PoE on a port
    whose PoE is off now, restore, so nothing else stops them. Any other change
    is also refused on the switch's own uplink, a port with a UniFi device
    behind it, a port this Mac or the controller reaches the network through,
    and while this Mac's path is not known."""
    if not isinstance(row, dict) or not row:
        return "the controller does not list that switch any more"
    state = row.get("state")
    if state is not None and _as_int(state) != 1:
        return (f"the controller does not show it as connected (its state is {state}), so "
                f"its port readings may be out of date")
    idx = _as_int(port_idx)
    if idx is None:
        return "no port was chosen"
    port = poe_ports.find_port(row, idx)
    if port is None:
        return f"it has no port {idx}"
    if op == "poe":
        if not port.get("port_poe"):
            return f"port {idx} cannot supply power over the network cable"
        offered = [m for m, _label in poe_options(port)]
        if mode not in offered:
            return (f"port {idx} does not offer {poe_mode_words(mode) or 'that'} PoE; it "
                    f"offers {poe_ports.join_words([poe_mode_words(m) for m in offered])}")
    elif op in ("off", "on"):
        if uses_mac_filter(row, idx):
            return (f"port {idx} lets in only the devices on its MAC address list, and "
                    f"turning it off or on here would change that list's setting. Change it "
                    f"in UniFi Network instead")
    else:
        return "that is not a change the plugin makes"
    if device_control.is_router(row, controller_host):
        return ("it is the router (or the controller) itself, and the plugin does not "
                "change any of its ports")
    if is_restoring(op, mode, row, idx):
        return ""
    if port.get("is_uplink") is True:
        return f"port {idx} is this device's own link to the rest of the network"
    behind = devices_behind(row, idx, devices_by_mac)
    if behind:
        return (f"port {idx} has {poe_ports.join_words(behind)} behind it, and cutting it would "
                f"take down everything that hangs from it")
    mac = str(row.get("mac") or "").lower()
    mine, known = ports_on_path(devices_by_mac, clients_by_mac, my_macs, my_addresses)
    if not known:
        return ("the controller does not say which port the computer running Indigo is "
                "plugged into, so the plugin cannot rule out cutting itself off")
    if _on_path(mine, mac, idx):
        return (f"the computer running Indigo reaches the network through port {idx}, so "
                f"the plugin would cut itself off")
    host = str(controller_host or "").strip()
    if host:
        ctrl, ctrl_known = ports_on_path(devices_by_mac, clients_by_mac, (), (host,))
        if not ctrl_known and not any(device_control.is_router(r) for r in
                                      (devices_by_mac or {}).values() if isinstance(r, dict)):
            return ("the plugin cannot tell which port the controller is plugged into, so "
                    "it cannot rule out cutting the controller off")
        if _on_path(ctrl, mac, idx):
            return (f"the controller reaches the network through port {idx}, so the plugin "
                    f"would lose it")
    return ""


# -- what the controller shows afterwards ------------------------------------

def _what(op, mode, idx):
    if op == "poe":
        return f"PoE on port {idx} set to {poe_mode_words(mode)}"
    return f"port {idx} turned {op}"


def read_back(row, port_idx, op, mode=None):
    """(stored, words) for the controller's record after the change. stored is
    True when the switch's settings hold the change; the words also say
    whether the port itself reads that way yet (a switch can take a minute
    to apply a new setting)."""
    idx = _as_int(port_idx)
    if not isinstance(row, dict) or poe_ports.find_port(row, idx) is None:
        return False, f"the controller no longer lists port {idx} to check"
    port = poe_ports.find_port(row, idx)
    entry = override_for(row, idx) or {}
    if op == "poe":
        held = str(entry.get("poe_mode") or "").lower()
        reads = str(port.get("poe_mode") or "").lower()
        if held != mode and reads != mode:
            return False, (f"the controller answered OK, but still holds PoE on port {idx} as "
                           f"{poe_mode_words(held or reads) or 'unknown'}")
        if reads == mode:
            return True, f"the controller now shows {_what(op, mode, idx)}"
        return True, (f"the controller has stored {_what(op, mode, idx)}, but the port still "
                      f"read {poe_mode_words(reads) or 'unknown'} when checked, which usually "
                      f"means the switch has not applied it yet")
    want = op == "on"
    held_off = _off_in(entry)
    reads_on = port.get("enable") is not False and str(port.get("forward") or "").lower() != "disabled"
    if held_off == want:
        return False, (f"the controller answered OK, but still holds port {idx} "
                       f"{'off' if held_off else 'on'}")
    if reads_on == want:
        return True, f"the controller now shows {_what(op, mode, idx)}"
    return True, (f"the controller has stored {_what(op, mode, idx)}, but the port still read "
                  f"{'on' if reads_on else 'off'} when checked, which usually means the switch "
                  f"has not applied it yet")
