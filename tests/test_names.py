from names import is_valid_name
from wsgi import app

_GOOD = [
    "example.com",
    "a",
    "a.b",
    "xn--bcher-kva.example",
    "a--b.example",
    "d1.example",
    "a" * 63 + ".com",
    "www.example.co.uk",
]

_BAD = [
    "",
    "Example.COM",
    "EXAMPLE.com",
    "example.com.",
    ".example.com",
    "example..com",
    "..",
    ".",
    "foo..bar",
    "ex_ample.com",
    "-example.com",
    "example-.com",
    "example.com/path",
    "example.com:443",
    "bücher.example",
    "example .com",
    "example.com ",
    "a" * 64 + ".com",
    "a" * 250 + ".example.com",
    "*",
    "*.example.com",
]


def test_accepts_normalised_names():
    for name in _GOOD:
        assert is_valid_name(name), name


def test_rejects_names_that_are_not_normalised():
    for name in _BAD:
        assert not is_valid_name(name), name


def test_single_label_is_a_dns_name():
    assert is_valid_name("handshake")


def test_wsgi_rejects_a_bad_name_without_lookup():
    status = {}

    def start(code, headers):
        status["code"] = code
        status["headers"] = dict(headers)

    body = b"".join(app({"REQUEST_METHOD": "GET", "PATH_INFO": "/Example.COM"}, start))
    assert status["code"] == "400 Bad Request"
    assert body == b"bad name\n"
    assert status["headers"]["Cache-Control"] == "no-store"


def test_wsgi_rejects_a_trailing_dot():
    status = {}

    def start(code, headers):
        status["code"] = code

    app({"REQUEST_METHOD": "GET", "PATH_INFO": "/example.com."}, start)
    assert status["code"] == "400 Bad Request"


def test_wsgi_head_bad_name_has_no_body():
    status = {}

    def start(code, headers):
        status["code"] = code
        status["length"] = dict(headers)["Content-Length"]

    body = b"".join(app({"REQUEST_METHOD": "HEAD", "PATH_INFO": "/.."}, start))
    assert status["code"] == "400 Bad Request"
    assert body == b""
    assert status["length"] == str(len(b"bad name\n"))
