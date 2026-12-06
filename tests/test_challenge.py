"""Bot challenges and error statuses."""

from challenge import classify_response


def test_cloudflare_challenge_header_is_a_block():
    assert classify_response(200, [("cf-mitigated", "challenge")]) == "blocked"
    assert classify_response(200, [("CF-Mitigated", " Challenge ")]) == "blocked"
    assert classify_response(404, [("cf-mitigated", "challenge")]) == "blocked"


def test_block_statuses():
    assert classify_response(403, []) == "blocked"
    assert classify_response(429, []) == "blocked"
    assert classify_response(503, []) == "blocked"


def test_ordinary_statuses():
    assert classify_response(200, [("content-type", "image/png")]) == "ok"
    assert classify_response(404, []) == "absent"
    assert classify_response(410, []) == "absent"
    assert classify_response(401, []) == "absent"
    assert classify_response(301, [("location", "https://example.com/a")]) == "redirect"
    assert classify_response(408, []) == "temporary"
    assert classify_response(502, []) == "temporary"
    assert classify_response(500, []) == "temporary"
