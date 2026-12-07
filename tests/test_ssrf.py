"""SSRF guard: non-public addresses are refused, including after a redirect."""

import socket

from fetch import FetchKind, fetch_http, fetch_site
from publicip import is_public_address

_PUBLIC = ["8.8.8.8", "1.1.1.1", "2606:4700:4700::1111"]
_REFUSED = [
    "127.0.0.1",
    "10.1.2.3",
    "192.168.1.1",
    "172.16.0.1",
    "169.254.1.1",
    "0.0.0.0",
    "100.64.0.1",
    "192.0.2.1",
    "255.255.255.255",
    "224.0.0.1",
    "240.0.0.1",
    "::1",
    "fe80::1",
    "fc00::1",
    "fd12::1",
    "2001:db8::1",
    "::ffff:127.0.0.1",
    "::",
    "not-an-ip",
]


def test_public_and_non_public_addresses():
    for ip in _PUBLIC:
        assert is_public_address(ip), ip
    for ip in _REFUSED:
        assert not is_public_address(ip), ip
    assert is_public_address("::ffff:8.8.8.8")


def _resolver(mapping):

    def resolver(host):
        ips = mapping[host]
        rows = []
        for ip in ips:
            family = socket.AF_INET6 if ":" in ip else socket.AF_INET
            rows.append((family, socket.SOCK_STREAM, 6, "", (ip, 443)))
        if isinstance(ips, Exception):
            raise ips
        return rows

    return resolver


def test_http_is_not_contacted():

    def resolver(_host):
        raise AssertionError("resolved")

    result = fetch_site("http://example.com/icon.png", resolver=resolver)
    assert result.kind == FetchKind.ABSENT


def test_loopback_literal_is_not_contacted():
    seen = []

    def transport(*args):
        seen.append(args)
        raise AssertionError("connected")

    result = fetch_site("https://127.0.0.1/secret", resolver=_resolver({}), transport=transport)
    assert result.kind == FetchKind.ABSENT
    assert seen == []


def test_mixed_public_and_private_answers_are_refused():
    seen = []

    def transport(*args):
        seen.append(args)
        return 200, (), b"nope"

    mapping = {"example.com": ["8.8.8.8", "127.0.0.1"]}
    result = fetch_site("https://example.com/a.png", resolver=_resolver(mapping), transport=transport)
    assert result.kind == FetchKind.ABSENT
    assert seen == []


def test_connection_uses_the_checked_address():
    seen = []

    def transport(hostname, ip, port, target, timeout):
        seen.append((hostname, ip, port, target))
        return 200, (("content-type", "image/png"), ), b"png-bytes"

    result = fetch_site("https://cdn.example/a.png",
                        resolver=_resolver({"cdn.example": ["1.1.1.1"]}),
                        transport=transport)
    assert result.kind == FetchKind.OK
    assert result.body == b"png-bytes"
    assert seen == [("cdn.example", "1.1.1.1", 443, "/a.png")]


def test_redirect_to_a_private_address_is_refused():
    seen = []

    def transport(hostname, ip, port, target, timeout):
        seen.append(hostname)
        return 302, (("location", "https://loop.test/icon"), ), b""

    mapping = {"cdn.example": ["1.1.1.1"], "loop.test": ["127.0.0.1"]}
    result = fetch_site("https://cdn.example/go", resolver=_resolver(mapping), transport=transport)
    assert result.kind == FetchKind.ABSENT
    assert seen == ["cdn.example"]


def test_redirect_to_http_is_refused():

    def transport(hostname, ip, port, target, timeout):
        return 302, (("location", "http://cdn.example/plain"), ), b""

    result = fetch_site("https://cdn.example/go",
                        resolver=_resolver({"cdn.example": ["1.1.1.1"]}),
                        transport=transport)
    assert result.kind == FetchKind.ABSENT


def test_fourth_redirect_stops():
    calls = []

    def transport(hostname, ip, port, target, timeout):
        calls.append(target)
        return 302, (("location", "https://cdn.example/next"), ), b""

    result = fetch_site("https://cdn.example/start",
                        resolver=_resolver({"cdn.example": ["1.1.1.1"]}),
                        transport=transport)
    assert result.kind == FetchKind.ABSENT
    assert len(calls) == 4


def test_second_address_is_used_when_the_first_fails():

    def transport(hostname, ip, port, target, timeout):
        if ip == "1.0.0.1":
            raise TimeoutError("slow")
        return 200, (), b"ok"

    mapping = {"cdn.example": ["1.0.0.1", "8.8.8.8"]}
    result = fetch_site("https://cdn.example/a", resolver=_resolver(mapping), transport=transport)
    assert result.kind == FetchKind.OK
    assert result.body == b"ok"


def test_challenge_body_is_discarded():
    html = b"<html><link rel='icon' href='https://cdn.example/a.png'></html>"

    def transport(hostname, ip, port, target, timeout):
        return 200, (("cf-mitigated", "challenge"), ), html

    result = fetch_site("https://example.com/", resolver=_resolver({"example.com": ["1.1.1.1"]}), transport=transport)
    assert result.kind == FetchKind.BLOCKED
    assert result.body == b""


def test_nxdomain_is_absent_and_servfail_is_temporary():

    def resolver(host):
        if host == "missing.test":
            raise socket.gaierror(socket.EAI_NONAME, "no such")
        raise socket.gaierror(socket.EAI_AGAIN, "try again")

    missing = fetch_site("https://missing.test/",
                         resolver=resolver,
                         transport=lambda *a: (_ for _ in ()).throw(AssertionError))
    again = fetch_site("https://flaky.test/",
                       resolver=resolver,
                       transport=lambda *a: (_ for _ in ()).throw(AssertionError))
    assert missing.kind == FetchKind.ABSENT
    assert again.kind == FetchKind.TEMPORARY


def test_api_http_status_is_preserved():

    def transport(hostname, ip, port, target, timeout):
        return 404, (("content-type", "text/html"), ), b"missing"

    result = fetch_http("https://api.example/resolv?name=_icon.example.com&type=URI",
                        resolver=_resolver({"api.example": ["1.1.1.1"]}),
                        transport=transport)
    assert result.kind == FetchKind.HTTP
    assert result.status == 404
    assert result.body == b"missing"
