"""HTTP responses for a bad name and for lookup outcomes. No network."""

import wsgi
from lookup import LookupResult, ResultKind


def _call(method, path):
    captured = {}

    def start_response(status, headers):
        captured["status"] = status
        captured["headers"] = headers

    body = b"".join(wsgi.application({"REQUEST_METHOD": method, "PATH_INFO": path}, start_response))
    return captured["status"], captured["headers"], body


def _header(headers, name):
    for key, value in headers:
        if key.lower() == name:
            return value
    return ""


def test_bad_names_are_400(monkeypatch):

    def boom(_name):
        raise AssertionError("lookup")

    monkeypatch.setattr(wsgi, "lookup_icon", boom)
    for path in ("/Example.COM", "/example.com.", "/..", "/", "/a/b", "/ex_ample.com"):
        status, headers, body = _call("GET", path)
        assert status.startswith("400"), path
        assert body == b"bad name\n"
        assert _header(headers, "cache-control") == "no-store"


def test_head_bad_name_has_no_body():
    status, headers, body = _call("HEAD", "/Example.COM")
    assert status.startswith("400")
    assert body == b""
    assert _header(headers, "content-length") == str(len(b"bad name\n"))


def test_other_methods_are_405():
    status, headers, body = _call("POST", "/example.com")
    assert status.startswith("405")
    assert _header(headers, "allow") == "GET, HEAD"
    assert body == b"method\n"


def test_outcomes(monkeypatch):
    stored = []
    monkeypatch.setattr(wsgi, "store", lambda name, result: stored.append((name, result.kind)))

    monkeypatch.setattr(wsgi, "lookup_icon", lambda _name: LookupResult(ResultKind.ICON, b"png"))
    status, headers, body = _call("GET", "/example.com")
    assert status.startswith("200")
    assert body == b"png"
    assert _header(headers, "content-type") == "image/png"
    assert _header(headers, "cache-control") == "max-age=86400"

    monkeypatch.setattr(wsgi, "lookup_icon", lambda _name: LookupResult(ResultKind.MISS))
    status, headers, body = _call("GET", "/example.com")
    assert status.startswith("404")
    assert body == b"no icon\n"
    assert _header(headers, "cache-control") == "max-age=3600"

    monkeypatch.setattr(wsgi, "lookup_icon", lambda _name: LookupResult(ResultKind.TEMPORARY))
    status, headers, body = _call("GET", "/example.com")
    assert status.startswith("503")
    assert _header(headers, "cache-control") == "no-store"
    assert [kind for _name, kind in stored] == [ResultKind.ICON, ResultKind.MISS]
