#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_gateway_link_speed.py
# Description: The gateway's link speed is the cable's, not a PPPoE session's.
#              The row is this house's UniFi Dream Router 7 as the controller
#              gave it on 17-12-2026 (Show This Device's Record in the Log),
#              cut to the fields that matter, with the address made up.
# Author:      CliveS & Claude Opus 5.5
# Date:        17-12-2026
# Version:     1.0

import copy
import importlib.util
import pathlib

_SP = next(pathlib.Path(__file__).resolve().parents[1].glob("*.indigoPlugin")) / "Contents" / "Server Plugin"
_spec = importlib.util.spec_from_file_location("gateway_ls", _SP / "gateway.py")
gateway = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gateway)

UDR7 = {
    "type": "udm", "model": "UDMA67A", "version": "6.0.19.36569", "uptime": 1582981,
    "wan1": {"ifname": "ppp0", "name": "wan", "ip": "198.51.100.7", "up": True, "enable": True,
             "speed": 1000, "max_speed": 2500},
    "wan2": {"ifname": "eth4", "name": "wan2", "ip": "", "up": False, "enable": True,
             "speed": 10, "max_speed": 10000},
    "uplink": {"name": "ppp0", "comment": "WAN", "type": "wire", "up": True, "speed": 10000,
               "max_speed": 10000, "physical_ports": [4], "ip": "198.51.100.7", "uptime": 1582830},
    "port_table": [
        {"port_idx": 1, "name": "Port 1", "media": "2.5GE", "up": True, "speed": 2500, "ifname": "eth0"},
        {"port_idx": 2, "name": "Port 2", "media": "2.5GE", "up": True, "speed": 2500, "ifname": "eth1"},
        {"port_idx": 3, "name": "Port 3", "media": "2.5GE", "up": True, "speed": 100, "ifname": "eth2"},
        {"port_idx": 4, "name": "Port 4", "media": "2.5GE", "up": True, "speed": 1000, "ifname": "eth3"},
        {"port_idx": 5, "name": "SFP+ 1", "media": "SFP+", "up": False, "speed": 10, "ifname": "eth4"},
    ],
}


def _states(row):
    return {s["key"]: s["value"] for s in gateway.gateway_states(row)}


def test_a_pppoe_line_reads_the_cable_under_it():
    s = _states(UDR7)
    assert s["linkSpeedMbps"] == 1000
    assert s["activeWan"] == "WAN 1"


def test_a_pppoe_line_with_no_port_table_falls_back_to_the_wan_port():
    row = copy.deepcopy(UDR7)
    del row["port_table"]
    assert _states(row)["linkSpeedMbps"] == 1000


def test_a_pppoe_line_with_nothing_to_go_on_leaves_the_state_alone():
    row = copy.deepcopy(UDR7)
    del row["port_table"]
    row["wan1"]["speed"] = 0
    assert "linkSpeedMbps" not in _states(row)


def test_a_line_straight_over_a_port_keeps_the_uplink_figure():
    row = copy.deepcopy(UDR7)
    row["uplink"] = {"name": "eth3", "up": True, "speed": 2500, "uptime": 5}
    assert _states(row)["linkSpeedMbps"] == 2500


def test_the_physical_port_is_used_even_without_a_ppp_name():
    row = copy.deepcopy(UDR7)
    row["uplink"]["name"] = "wan"
    row["port_table"][3]["speed"] = 2500
    assert _states(row)["linkSpeedMbps"] == 2500


def test_a_port_that_is_down_reads_no_speed():
    s = _states(UDR7)
    assert s["wan2SpeedMbps"] == 0 and s["wan2Up"] is False
    assert s["wan1SpeedMbps"] == 1000
