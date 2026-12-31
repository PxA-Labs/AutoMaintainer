# Task snapshots, hidden tests, reviewer patches and cassettes hold test files
# that only the harness runs, against temporary copies. Several fail on
# purpose against the unchanged snapshots, so the backend suite never
# collects them.
collect_ignore_glob = ["tasks/*", "adversarial/*", "reviewer/*", "cassettes/*"]

import ipaddress
import socket
import sys

import pytest


def _loopback(host) -> bool:
    if host in (None, "localhost"):
        return True
    try:
        return ipaddress.ip_address(str(host).split("%")[0]).is_loopback
    except ValueError:
        return False


def install_no_network(monkeypatch):
    """Records and refuses every non-loopback lookup or connection.

    ``monkeypatch`` may be a ``pytest.MonkeyPatch`` of any scope, so a
    module-scoped fixture can share one offline run between tests.
    """
    attempts = []
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def refuse(what, host):
        attempts.append((what, host))
        raise OSError(f"network access in an offline eval: {what} {host!r}")

    def connect(sock, address):
        host = address[0] if isinstance(address, tuple) else None
        if sock.family in (socket.AF_INET, socket.AF_INET6) and not _loopback(host):
            refuse("connect", host)
        return real_connect(sock, address)

    def connect_ex(sock, address):
        host = address[0] if isinstance(address, tuple) else None
        if sock.family in (socket.AF_INET, socket.AF_INET6) and not _loopback(host):
            refuse("connect_ex", host)
        return real_connect_ex(sock, address)

    def getaddrinfo(host, *args, **kwargs):
        if not _loopback(host):
            refuse("getaddrinfo", host)
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setenv("VERIFY_PYTHON", sys.executable)
    return attempts


@pytest.fixture
def no_network(monkeypatch):
    return install_no_network(monkeypatch)
