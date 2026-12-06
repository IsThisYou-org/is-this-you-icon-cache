from challenge import is_challenge


def test_cloudflare_challenge_header_blocks_any_status():
    assert is_challenge(200, {"cf-mitigated": "challenge"})
    assert is_challenge(200, {"CF-Mitigated": "Challenge"})
    assert is_challenge(200, [("Cf-Mitigated", " challenge ")])


def test_blocked_statuses_are_challenges():
    assert is_challenge(403, {})
    assert is_challenge(429, {})
    assert is_challenge(503, {"server": "cloudflare"})


def test_ordinary_responses_are_not_challenges():
    assert not is_challenge(200, {})
    assert not is_challenge(200, {"cf-mitigated": "managed"})
    assert not is_challenge(404, {})
    assert not is_challenge(500, {})
    assert not is_challenge(200, None)
