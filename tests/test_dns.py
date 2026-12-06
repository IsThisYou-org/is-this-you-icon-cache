import json
import urllib.parse

from dnsapi import api_url, classify_api_response


def _body(document) -> bytes:
    return (json.dumps(document) + "\n").encode()


def test_api_url_uses_the_documented_query_parameters(monkeypatch):
    monkeypatch.setenv("DNS_API_BASE", "https://api.isthisyou.org/")
    parts = urllib.parse.urlsplit(api_url("example.com"))
    query = urllib.parse.parse_qs(parts.query)
    assert parts.scheme == "https"
    assert parts.netloc == "api.isthisyou.org"
    assert parts.path in ("", "/")
    assert query["name"] == ["_icon.example.com"]
    assert query["type"] == ["URI"]


def test_api_url_keeps_a_resolv_path(monkeypatch):
    monkeypatch.setenv("DNS_API_BASE", "http://127.0.0.1/resolv")
    parts = urllib.parse.urlsplit(api_url("example.com"))
    assert parts.path == "/resolv"
    assert urllib.parse.parse_qs(parts.query)["type"] == ["URI"]


def test_uri_records_are_ordered_and_http_is_dropped():
    document = {
        "Status":
        0,
        "Answer": [
            {
                "type": 256,
                "typename": "URI",
                "data": '20 1 "https://cdn.example/later.png"',
            },
            {
                "type": 256,
                "typename": "URI",
                "data": '10 5 "https://cdn.example/first.png"',
            },
            {
                "type": 256,
                "typename": "URI",
                "data": '10 1 "https://cdn.example/second.png"',
            },
            {
                "type": 256,
                "typename": "URI",
                "data": '1 1 "http://cdn.example/plain.png"',
            },
            {
                "type": 1,
                "typename": "A",
                "data": "192.0.2.10",
            },
        ],
    }
    kind, urls = classify_api_response(200, _body(document))
    assert kind == "urls"
    assert urls == [
        "https://cdn.example/first.png",
        "https://cdn.example/second.png",
        "https://cdn.example/later.png",
    ]


def test_nxdomain_and_empty_answers_are_definite():
    assert classify_api_response(200, _body({"Status": 3, "Answer": []})) == ("empty", [])
    assert classify_api_response(200, _body({"Status": 0, "Answer": []})) == ("empty", [])


def test_servfail_is_temporary():
    assert classify_api_response(200, _body({"Status": 2, "Answer": []}))[0] == "temporary"


def test_underscore_rejection_falls_back_to_the_system_resolver():
    body = b'{"error":"\'name\' parameter is not a valid FQDN"}\n'
    assert classify_api_response(400, body) == ("fallback", [])


def test_other_api_errors_are_temporary():
    body = b'{"error":"No valid answer received"}\n'
    assert classify_api_response(400, body)[0] == "temporary"
    assert classify_api_response(500, b"")[0] == "temporary"
