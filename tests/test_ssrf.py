import ipaddress
import socket

import pytest
from ssrf import NameNotFound, ResolveFailed, UnsafeAddress, is_public_ip, resolve_public

_REJECTED = [
    "127.0.0.1",
    "10.1.2.3",
    "192.168.1.1",
    "172.16.0.1",
    "169.254.169.254",
    "0.0.0.0",
    "0.1.2.3",
    "255.255.255.255",
    "100.64.0.1",
    "192.0.2.1",
    "198.51.100.1",
    "203.0.113.1",
    "198.18.0.1",
    "224.0.0.1",
    "240.0.0.1",
    "::1",
    "::",
    "fe80::1",
    "fc00::1",
    "2001:db8::1",
    "ff02::1",
    "::ffff:127.0.0.1",
    "::ffff:10.0.0.1",
    "::ffff:169.254.169.254",
    "2002:7f00:1::",
    "64:ff9b::7f00:1",
    "64:ff9b:1::a00:1",
]

_ALLOWED = [
    "8.8.8.8",
    "1.1.1.1",
    "172.32.0.1",
    "2001:4860:4860::8888",
    "::ffff:8.8.8.8",
    "64:ff9b::808:808",
]


def test_rejects_non_public_addresses():
    for text in _REJECTED:
        assert not is_public_ip(ipaddress.ip_address(text)), text


def test_allows_public_addresses():
    for text in _ALLOWED:
        assert is_public_ip(ipaddress.ip_address(text)), text


def test_resolve_rejects_a_private_address(monkeypatch):

    def fake(host, port, type):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", port))]

    monkeypatch.setattr(socket, "getaddrinfo", fake)
    with pytest.raises(UnsafeAddress):
        resolve_public("example.com", 443)


def test_resolve_rejects_a_mix_of_public_and_loopback(monkeypatch):

    def fake(host, port, type):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port)),
        ]

    monkeypatch.setattr(socket, "getaddrinfo", fake)
    with pytest.raises(UnsafeAddress):
        resolve_public("example.com", 443)


def test_resolve_returns_public_addresses(monkeypatch):

    def fake(host, port, type):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", port))]

    monkeypatch.setattr(socket, "getaddrinfo", fake)
    encoded, chosen = resolve_public("Example.COM.", 443)
    assert encoded == "example.com"
    assert chosen == [(socket.AF_INET, ("1.1.1.1", 443))]


def test_resolve_distinguishes_nxdomain_from_resolver_failure(monkeypatch):

    def missing(host, port, type):
        raise socket.gaierror(socket.EAI_NONAME, "name")

    monkeypatch.setattr(socket, "getaddrinfo", missing)
    with pytest.raises(NameNotFound):
        resolve_public("missing.example", 443)

    def again(host, port, type):
        raise socket.gaierror(socket.EAI_AGAIN, "again")

    monkeypatch.setattr(socket, "getaddrinfo", again)
    with pytest.raises(ResolveFailed):
        resolve_public("flaky.example", 443)
