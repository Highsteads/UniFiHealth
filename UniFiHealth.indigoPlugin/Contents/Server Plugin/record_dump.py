#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    record_dump.py
# Description: UniFi Health 0.14.0: a controller record made safe to post. The
#              "Show this device's record in the log" menu item and action write
#              an access point's, switch's, gateway's or client's raw record so a
#              user with a model we have not proven can send it to us. Before it
#              is written: every secret is removed, every MAC keeps only its
#              first half (the maker's part), every IPv4 address keeps only its
#              first two numbers and every IPv6 address only its first group,
#              and map positions are removed. Names are kept. No Indigo.
# Author:      CliveS & Claude Opus 5.5
# Date:        16-12-2026
# Version:     1.0

import json
import re

REMOVED = "(removed)"

# A key is a secret when it starts "x_" (UniFi's own prefix for passphrases,
# keys and fingerprints: x_passphrase, x_authkey, x_ssh_hostkey_fingerprint)
# or when any of these words is in it.
SECRET_WORDS = ("password", "passphrase", "passwd", "secret", "token", "psk",
                "authkey", "api_key", "apikey", "private", "cookie", "csrf",
                "sshkey", "ssh_key", "serial", "license", "syslog_key", "anon_id")

# Where a device or line is: removed whole.
PLACE_KEYS = ("latitude", "longitude", "lat", "lon", "lng", "gps", "geo",
              "address_line", "postal", "zip", "city", "country_code")

MAC_RE = re.compile(r"\b([0-9A-Fa-f]{2}[:-]){2}[0-9A-Fa-f]{2}([:-][0-9A-Fa-f]{2}){3}\b")
IPV4_RE = re.compile(r"\b(\d{1,3})\.(\d{1,3})\.\d{1,3}\.\d{1,3}\b")
# A MAC written as twelve hex digits with no separators (some UniFi fields).
BARE_MAC_RE = re.compile(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{12}(?![0-9A-Fa-f])")
# A run of hex groups and colons; it is an IPv6 address when it has "::" or
# at least four colons, so a clock time such as 12:34:56 is left alone.
# Audit 16-12-2026: nothing before it stops a match, so an address joined to a
# word ("wan:2001:db8::1", "via2001:db8::1") is still found; the first group
# is at most four hex digits, so it starts where the address does.
HEX_COLON_RE = re.compile(r"(?:[0-9A-Fa-f]{1,4}|(?<![0-9A-Fa-f:])(?=::))(?::[0-9A-Fa-f]{0,4}){2,7}"
                          r"(?![0-9A-Fa-f])")

MAX_CHARS = 60000


# Audit 16-12-2026: a key named "key" (or ending "_key"/"-key", or "keys"),
# and short password names, are secrets too.
SECRET_NAME_RE = re.compile(r"(^|[_-])keys?$|^(pass|pwd|pin|wpa)$")


def _secret_key(key):
    low = str(key).lower()
    return (low.startswith("x_") or any(word in low for word in SECRET_WORDS)
            or bool(SECRET_NAME_RE.search(low)))


def _place_key(key):
    low = str(key).lower()
    return low in PLACE_KEYS or low.endswith("_geo_info") or low == "geo_info"


def _mask_mac(match):
    text = match.group(0)
    sep = ":" if ":" in text else "-"
    parts = re.split(r"[:-]", text)
    return sep.join(parts[:3] + ["xx", "xx", "xx"])


def mask_text(text):
    """MACs, IPv4 and IPv6 addresses in a string, partly masked."""
    text = MAC_RE.sub(_mask_mac, text)
    text = BARE_MAC_RE.sub(lambda m: m.group(0)[:6] + "xxxxxx", text)
    text = IPV4_RE.sub(lambda m: f"{m.group(1)}.{m.group(2)}.x.x", text)
    text = HEX_COLON_RE.sub(_mask_ipv6, text)
    return text


def _mask_ipv6(match):
    token = match.group(0)
    if "::" not in token and token.count(":") < 4:
        return token
    first = token.split(":", 1)[0]
    return f"{first}:x:x:x" if first else "::x"


def mask(value):
    """A copy of a controller record with secrets and places removed and
    addresses partly masked, at every depth."""
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if _secret_key(key) or _place_key(key):
                out[key] = REMOVED
            else:
                out[key] = mask(item)
        return out
    if isinstance(value, (list, tuple)):
        return [mask(item) for item in value]
    if isinstance(value, str):
        return mask_text(value)
    return value


def record_text(row):
    """The masked record as indented JSON, cut at MAX_CHARS with a note."""
    text = json.dumps(mask(row), indent=1, sort_keys=True, default=str)
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + "\n... (cut here: the record is longer than the log takes)"
    return text


HOW_MASKED = ("Passwords, passphrases, keys, tokens, serial numbers and every field "
              "starting x_ are removed, as are map positions. Each MAC keeps only its "
              "first half (the maker's part), each IPv4 address only its first two "
              "numbers and each IPv6 address only its first group. Names are kept, so "
              "read it through before you post it.")
