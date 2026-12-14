"""Homepage fetches follow one cross-host redirect. Icon fetches still follow up to three."""

import socket

import pytest
from fetch import FetchKind, fetch_site


def _resolver(mapping):

    def resolver(host):
        rows = []
        for ip in mapping[host]:
            family = socket.AF_INET6 if ":" in ip else socket.AF_INET
            rows.append((family, socket.SOCK_STREAM, 6, "", (ip, 443)))
        return rows

    return resolver


def _public(hosts):
    return _resolver({host: ["1.1.1.1"] for host in hosts})


def test_homepage_follows_one_cross_host_redirect_and_stops_at_the_second():
    calls = []

    def transport(hostname, ip, port, target, timeout):
        calls.append((hostname, target))
        if hostname == "gmail.com":
            return 301, (("location", "https://mail.google.com/mail/u/0/"), ), b""
        if hostname == "mail.google.com":
            return 302, (("location", "https://accounts.google.com/ServiceLogin"), ), b""
        raise AssertionError("host " + hostname + " was contacted")

    result = fetch_site(
        "https://gmail.com/",
        resolver=_public(["gmail.com", "mail.google.com", "accounts.google.com"]),
        transport=transport,
        cross_host="once",
    )
    assert result.kind == FetchKind.ABSENT
    assert result.first_redirect == "https://mail.google.com/mail/u/0/"
    assert result.redirect_host == "mail.google.com"
    assert calls == [("gmail.com", "/"), ("mail.google.com", "/mail/u/0/")]


def test_homepage_still_follows_a_same_host_redirect_after_the_one_hop():
    calls = []

    def transport(hostname, ip, port, target, timeout):
        calls.append((hostname, target))
        if target == "/":
            return 301, (("location", "https://www.example.com/home"), ), b""
        if target == "/home":
            return 302, (("location", "https://www.example.com/index"), ), b""
        return 200, (("content-type", "text/html"), ), b"<html></html>"

    result = fetch_site(
        "https://example.com/",
        resolver=_public(["example.com", "www.example.com"]),
        transport=transport,
        cross_host="once",
    )
    assert result.kind == FetchKind.OK
    assert result.body == b"<html></html>"
    assert result.redirect_host == "www.example.com"
    assert result.first_redirect == "https://www.example.com/home"
    assert calls == [
        ("example.com", "/"),
        ("www.example.com", "/home"),
        ("www.example.com", "/index"),
    ]


def test_icon_fetch_still_follows_a_second_cross_host_redirect():
    calls = []

    def transport(hostname, ip, port, target, timeout):
        calls.append(hostname)
        if hostname == "gmail.com":
            return 302, (("location", "https://mail.google.com/favicon.ico"), ), b""
        if hostname == "mail.google.com":
            return 302, (("location", "https://ssl.gstatic.com/favicon.ico"), ), b""
        return 200, (("content-type", "image/x-icon"), ), b"ico"

    result = fetch_site(
        "https://gmail.com/favicon.ico",
        resolver=_public(["gmail.com", "mail.google.com", "ssl.gstatic.com"]),
        transport=transport,
    )
    assert result.kind == FetchKind.OK
    assert result.body == b"ico"
    assert calls == ["gmail.com", "mail.google.com", "ssl.gstatic.com"]


def test_cross_host_must_be_follow_or_once():
    with pytest.raises(ValueError, match="cross_host"):
        fetch_site("https://example.com/", cross_host="twice")
