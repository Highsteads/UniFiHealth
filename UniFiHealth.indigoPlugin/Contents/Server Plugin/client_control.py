#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    client_control.py
# Description: Pure logic for the client actions (v0.12.0): Block Client,
#              Unblock Client and Reconnect Client. Which client may be blocked,
#              which may be reconnected, and what the controller's answers mean.
#              No Indigo and no network apart from asking this Mac for its own
#              addresses.
# Author:      CliveS & Claude Sonnet 5.5; Claude Opus 5.5 (1.1)
# Date:        16-12-2026
# Version:     1.1
#
# v1.1 (16-12-2026, deep review): a block is refused when this Mac's own
#   addresses and MACs could not be read at all (the guard used to lapse
#   without a word), and for the client at the controller's own address.
#
# The commands are POST cmd/stamgr with {"cmd": "block-sta" | "unblock-sta" |
# "kick-sta", "mac": <client mac>}. Three sources agree: aiounifi's
# ClientBlockRequest and ClientReconnectRequest (MIT licence), Durosity's UniFi
# Indigo plugin (MIT, block_client / unblock_client / reconnect_client) and
# the classic UniFi Network API. They have not been sent from this plugin to
# the house's controller, so the README marks the actions as built from the
# documents, not yet proven.
#
# Blocked is read from rest/user (a record for every client the controller has
# seen, with a "blocked" flag), because a blocked client is not connected and
# so never appears in stat/sta.

import re
import socket
import subprocess

MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")

COMMANDS = {"block": "block-sta", "unblock": "unblock-sta", "reconnect": "kick-sta"}


def valid_mac(mac):
    """The MAC in lower case with colons, or '' when it is not one."""
    text = str(mac or "").strip().lower().replace("-", ":")
    return text if MAC_RE.match(text) else ""


def local_addresses(controller_host=""):
    """This computer's own IPv4 addresses, as far as it can tell.

    The address that reaches the controller is found by 'connecting' a UDP
    socket, which sends nothing. Failures leave that address out, and nothing
    here raises."""
    found = set()
    try:
        found.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    for target in (str(controller_host or ""), "192.0.2.1"):
        if not target:
            continue
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(1.0)
            sock.connect((target, 9))
            found.add(sock.getsockname()[0])
        except OSError:
            pass
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
    found.discard("0.0.0.0")
    return found


MAC_FIND_RE = re.compile(r"\bether\s+((?:[0-9a-fA-F]{1,2}:){5}[0-9a-fA-F]{1,2})\b")


def parse_ifconfig_macs(text):
    """Every 'ether' MAC in the text of ifconfig, as lower case with colons."""
    found = set()
    for raw in MAC_FIND_RE.findall(str(text or "")):
        mac = valid_mac(":".join(part.zfill(2) for part in raw.split(":")))
        if mac and mac != "00:00:00:00:00:00":
            found.add(mac)
    return found


def local_macs():
    """The MACs of this computer's own network interfaces, read from the local
    ifconfig. Nothing goes over the network, and nothing here raises."""
    try:
        out = subprocess.run(["/sbin/ifconfig"], capture_output=True, timeout=5,
                             encoding="utf-8", errors="replace",
                             env={"PATH": "/usr/sbin:/sbin:/usr/bin:/bin"}).stdout
    except Exception:
        return set()
    return parse_ifconfig_macs(out)


def block_refusal(mac, client_row=None, unifi_macs=None, my_addresses=None, my_macs=None,
                  controller_host=""):
    """Why this client must not be blocked, or '' when it may be.

    Refused: a MAC that is not one; one of the network's own UniFi devices
    (blocking an access point or switch cuts the network); the computer
    running Indigo, found by its MAC or by its IP address on the controller's
    row for it, because blocking that cuts the plugin's own link to the
    controller; the client at the controller's own address (v1.1); and, v1.1,
    any client at all when neither this Mac's addresses nor its MACs could be
    read, because then the plugin cannot tell whether the client is this Mac."""
    clean = valid_mac(mac)
    if not clean:
        return "that is not a valid MAC address"
    if clean in {str(m).lower() for m in (unifi_macs or ())}:
        return ("it is one of the network's own UniFi devices, and blocking it would "
                "cut the network")
    own_macs = {valid_mac(m) for m in (my_macs or ()) if valid_mac(m)}
    if clean in own_macs:
        return ("it is the computer running Indigo, and blocking it would cut the "
                "plugin's own link to the controller")
    mine = {str(a) for a in (my_addresses or ()) if a}
    row = client_row or {}
    addresses = {str(row.get(key) or "") for key in ("ip", "last_ip", "fixed_ip")} - {""}
    if mine & addresses:
        return ("it is the computer running Indigo, and blocking it would cut the "
                "plugin's own link to the controller")
    host = str(controller_host or "").strip()
    if host and host in addresses:
        return ("it is at the controller's own address, and blocking it could cut the "
                "plugin's link to the controller")
    if not mine and not own_macs:
        return ("this Mac's own network addresses could not be read, so the plugin cannot "
                "tell whether this client is the computer running Indigo")
    return ""


def reconnect_refusal(client_row):
    """Why this client cannot be reconnected, or '' when it can. Only a Wi-Fi
    client that is connected now can be made to reconnect."""
    if not isinstance(client_row, dict) or not client_row:
        return "it is not connected, so there is nothing to reconnect"
    if client_row.get("is_wired") is True:
        return "it is on a cable, and only a Wi-Fi client can be made to reconnect"
    return ""


def blocked_flag(known_row=None, station_row=None):
    """True or False from the controller's records, or None when neither says.
    The record of every known client (rest/user) wins over the live row."""
    for row in (known_row, station_row):
        if isinstance(row, dict) and isinstance(row.get("blocked"), bool):
            return row["blocked"]
    return None


def command_words(kind):
    """The cmd/stamgr word for 'block', 'unblock' or 'reconnect', or ''."""
    return COMMANDS.get(kind, "")
