#! /usr/bin/env python3
# -*- coding: utf-8 -*-
# Filename:    conftest.py
# Description: Review 16-12-2026 (finding 69). Before any test file loads the
#              plugin, put a blank IndigoSecrets module in sys.modules, so no
#              test ever reads the real settings file on this Mac (the live
#              router's address, password and API key), and results here match
#              CI. Also refuse any real network connection from a test: a test
#              that forgets to stub the controller fails loudly instead of
#              signing in to the live router.
# Author:      CliveS & Claude Opus 5.5
# Date:        16-12-2026
# Version:     1.0

import socket
import sys
import types

import pytest

_blank = types.ModuleType("IndigoSecrets")
for _name in ("UNIFI_HOST", "UNIFI_USERNAME", "UNIFI_PASSWORD", "UNIFI_API_KEY",
              "PUSHOVER_USER_TOKEN"):
    setattr(_blank, _name, "")
sys.modules["IndigoSecrets"] = _blank

_REAL_CONNECT = socket.socket.connect
_REAL_CONNECT_EX = socket.socket.connect_ex


def _local(sock, address):
    """Unix sockets, the loopback address and UDP are allowed. A UDP connect
    sends nothing; client_control uses one to learn this Mac's own address."""
    if not isinstance(address, tuple) or sock.type == socket.SOCK_DGRAM:
        return True
    return str(address[0]) in ("127.0.0.1", "::1", "localhost")


@pytest.fixture(autouse=True)
def _no_real_network(monkeypatch):
    def connect(self, address):
        if not _local(self, address):
            raise AssertionError(f"a test tried to open a network connection to {address}")
        return _REAL_CONNECT(self, address)

    def connect_ex(self, address):
        if not _local(self, address):
            raise AssertionError(f"a test tried to open a network connection to {address}")
        return _REAL_CONNECT_EX(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    yield
