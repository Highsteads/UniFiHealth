#! /usr/bin/env python3
# -*- coding: utf-8 -*-
# Filename:    test_client_control.py
# Description: v0.12.0. client_control.py: when a client may be blocked or
#              reconnected, and how the blocked flag is read.
#              Command bodies (block-sta, unblock-sta, kick-sta with a mac)
#              come from the aiounifi and Durosity projects (both MIT); not
#              yet seen on a controller here.
# Author:      CliveS & Claude Sonnet 5.5
# Date:        10-12-2026
# Version:     1.0

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "UniFiHealth.indigoPlugin", "Contents", "Server Plugin"))

import client_control as CC   # noqa: E402

MAC = "aa:bb:cc:00:00:09"


def test_valid_mac_cleans_case_and_dashes_and_refuses_junk():
    assert CC.valid_mac("AA:BB:CC:00:00:09") == MAC
    assert CC.valid_mac(" aa:bb:cc:00:00:09 ") == MAC
    for bad in ("", None, "aa:bb", "zz:bb:cc:00:00:09", "aa:bb:cc:00:00:09:10"):
        assert CC.valid_mac(bad) == ""


def test_a_plain_client_may_be_blocked():
    assert CC.block_refusal(MAC, {"ip": "192.0.2.50"}, {"aa:bb:cc:00:00:01"}, {"192.0.2.9"}) == ""


def test_a_unifi_device_is_never_blocked():
    why = CC.block_refusal("AA:BB:CC:00:00:01", {}, {"aa:bb:cc:00:00:01"}, set())
    assert "UniFi" in why


def test_the_computer_running_indigo_is_never_blocked():
    why = CC.block_refusal(MAC, {"ip": "192.0.2.9"}, set(), {"192.0.2.9"})
    assert "Indigo" in why
    assert CC.block_refusal(MAC, {"last_ip": "192.0.2.9"}, set(), {"192.0.2.9"})


def test_a_bad_mac_is_refused_before_anything_else():
    assert CC.block_refusal("nonsense", {}, set(), set())


def test_reconnect_needs_a_connected_wifi_client():
    assert CC.reconnect_refusal(None)
    assert CC.reconnect_refusal({})
    assert "cable" in CC.reconnect_refusal({"is_wired": True, "mac": MAC})
    assert CC.reconnect_refusal({"is_wired": False, "mac": MAC}) == ""


def test_the_blocked_flag_prefers_the_known_record():
    assert CC.blocked_flag({"blocked": True}, {"blocked": False}) is True
    assert CC.blocked_flag(None, {"blocked": True}) is True
    assert CC.blocked_flag({}, {}) is None
    assert CC.blocked_flag({"blocked": "yes"}, None) is None


def test_command_words():
    assert CC.command_words("block") == "block-sta"
    assert CC.command_words("unblock") == "unblock-sta"
    assert CC.command_words("reconnect") == "kick-sta"
    assert CC.command_words("other") == ""


def test_local_addresses_never_raises_and_never_includes_the_wildcard():
    found = CC.local_addresses("")
    assert isinstance(found, set) and "0.0.0.0" not in found


def test_this_macs_own_mac_is_never_blocked_even_with_another_ip():
    why = CC.block_refusal(MAC, {"ip": "192.0.2.77"}, set(), {"192.0.2.9"}, {MAC.upper()})
    assert "Indigo" in why
    assert CC.block_refusal(MAC, {"ip": "192.0.2.77"}, set(), {"192.0.2.9"}, {"aa:bb:cc:00:00:99"}) == ""


def test_ifconfig_macs_are_read_and_padded_and_the_zero_one_dropped():
    text = "en0: flags=8863\n\tether 0:1a:2B:3c:4d:5e \n\tether 00:00:00:00:00:00\n\tinet 192.0.2.9\n"
    assert CC.parse_ifconfig_macs(text) == {"00:1a:2b:3c:4d:5e"}
    assert CC.parse_ifconfig_macs(None) == set()


def test_local_macs_never_raises(monkeypatch):
    def boom(*a, **k):
        raise OSError("no")
    monkeypatch.setattr(CC.subprocess, "run", boom)
    assert CC.local_macs() == set()
