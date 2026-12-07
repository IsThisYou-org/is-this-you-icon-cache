"""URI record parsing and the JSON DNS API query."""

import base64
import json

from dnsuri import ApiKind, https_targets, interpret_api, parse_uri_rdata, parse_uri_text, resolv_url


def _rdata(priority, weight, target):
    raw = priority.to_bytes(2, "big") + weight.to_bytes(2, "big") + target.encode("utf-8")
    return base64.b64encode(raw).decode("ascii")


def test_resolv_url_matches_the_json_dns_api():
    assert resolv_url("https://api.isthisyou.org/",
                      "example.com") == ("https://api.isthisyou.org/resolv?name=_icon.example.com&type=URI&raw=1")
    assert resolv_url("https://api.example/dns", "a.b").startswith("https://api.example/dns/resolv?")


def test_wire_rdata_and_presentation_text():
    encoded = _rdata(10, 1, "https://cdn.example/a.png")
    assert parse_uri_rdata(encoded) == (10, 1, "https://cdn.example/a.png")
    assert parse_uri_text('10 1 "https://cdn.example/a.png"') == (10, 1, "https://cdn.example/a.png")
    assert parse_uri_rdata("!!!!") is None
    assert parse_uri_text('1 2 "https://cdn.example/a.png\\n"') is None


def test_priority_then_weight_and_https_only():
    answer = [
        {
            "typename": "URI",
            "type": 256,
            "rdata": _rdata(10, 5, "https://low.example/a.png")
        },
        {
            "typename": "URI",
            "type": 256,
            "data": '5 1 "https://mid.example/a.png"'
        },
        {
            "typename": "URI",
            "type": 256,
            "rdata": _rdata(5, 50, "https://best.example/a.png")
        },
        {
            "typename": "URI",
            "type": 256,
            "rdata": _rdata(1, 1, "http://plain.example/a.png")
        },
        {
            "typename": "A",
            "type": 1,
            "data": "192.0.2.10"
        },
    ]
    assert https_targets(answer) == (
        "https://best.example/a.png",
        "https://mid.example/a.png",
        "https://low.example/a.png",
    )


def test_interpret_api_outcomes():
    found = {
        "Status": 0,
        "Answer": [{
            "typename": "URI",
            "type": 256,
            "rdata": _rdata(1, 1, "https://cdn.example/a.png"),
        }],
    }
    kind, urls = interpret_api(200, json.dumps(found).encode())
    assert kind == ApiKind.FOUND
    assert urls == ("https://cdn.example/a.png", )

    kind, urls = interpret_api(200, json.dumps({"Status": 0, "Answer": []}).encode())
    assert kind == ApiKind.NONE and urls == ()

    kind, _urls = interpret_api(200, json.dumps({"Status": 3, "Answer": []}).encode())
    assert kind == ApiKind.NONE

    kind, _urls = interpret_api(200, json.dumps({"Status": 2, "Answer": []}).encode())
    assert kind == ApiKind.TEMPORARY

    kind, _urls = interpret_api(400, b'{"error":"name"}')
    assert kind == ApiKind.NONE

    kind, _urls = interpret_api(404, b"missing")
    assert kind == ApiKind.NONE

    kind, _urls = interpret_api(503, b"down")
    assert kind == ApiKind.TEMPORARY

    kind, _urls = interpret_api(200, b"not-json")
    assert kind == ApiKind.TEMPORARY
