"""HTTP responses for a bad name, the root page, and lookup outcomes. No network."""

import os

import wsgi
from lookup import LookupResult, ResultKind

_ROOT_SENTENCE = b"This service is for use with isthisyou.org Internet Profile services only."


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
    for path in ("/Example.COM", "/example.com.", "/..", "/a/b", "/ex_ample.com", "/linkedin.com/"):
        status, headers, body = _call("GET", path)
        assert status.startswith("400"), path
        assert body == b"bad name\n"
        assert _header(headers, "content-type") == "text/plain; charset=utf-8"
        assert _header(headers, "cache-control") == "no-store"


def test_root_is_a_static_html_page(monkeypatch):

    def boom(_name):
        raise AssertionError("lookup")

    monkeypatch.setattr(wsgi, "lookup_icon", boom)
    page = os.path.join(os.path.dirname(wsgi.__file__), "root.html")
    with open(page, "rb") as handle:
        expected = handle.read()
    assert _ROOT_SENTENCE in expected
    assert expected.count(_ROOT_SENTENCE) == 2
    for path in ("/", ""):
        status, headers, body = _call("GET", path)
        assert status.startswith("400"), path
        assert body == expected
        assert _header(headers, "content-type") == "text/html; charset=utf-8"
        assert _header(headers, "cache-control") == "no-store"
        assert _header(headers, "content-length") == str(len(expected))
    status, headers, body = _call("HEAD", "/")
    assert status.startswith("400")
    assert body == b""
    assert _header(headers, "content-type") == "text/html; charset=utf-8"
    assert _header(headers, "content-length") == str(len(expected))
    status, headers, body = _call("POST", "/")
    assert status.startswith("405")
    assert body == b"method\n"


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
