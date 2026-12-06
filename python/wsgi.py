"""WSGI entry point. Gunicorn loads ``wsgi:app``."""

import syslog

from errors import TemporaryFailure
from lookup import lookup_domain
from names import is_valid_name

syslog.openlog("icon-cache", syslog.LOG_PID, syslog.LOG_DAEMON)

_TEXT = "text/plain; charset=utf-8"


def app(environ, start_response):
    method = environ.get("REQUEST_METHOD", "GET").upper()
    if method not in ("GET", "HEAD"):
        return _text(
            start_response,
            method,
            "405 Method Not Allowed",
            "method not allowed\n",
            "no-store",
            [("Allow", "GET, HEAD")],
        )
    name = _name(environ.get("PATH_INFO", ""))
    if name is None:
        return _text(start_response, method, "400 Bad Request", "bad name\n", "no-store")
    try:
        png = lookup_domain(name)
    except TemporaryFailure:
        syslog.syslog(syslog.LOG_WARNING, "icon lookup unavailable")
        return _text(start_response, method, "503 Service Unavailable", "unavailable\n", "no-store")
    except Exception:  # noqa: BLE001 - a bug is a 503, and the message must not include the name
        syslog.syslog(syslog.LOG_ERR, "icon lookup failed")
        return _text(start_response, method, "503 Service Unavailable", "unavailable\n", "no-store")
    if png is None:
        return _body(
            start_response,
            method,
            "404 Not Found",
            b"no icon\n",
            [
                ("Content-Type", _TEXT),
                ("Cache-Control", "max-age=3600"),
                ("X-Cache", "MISS"),
                ("X-Content-Type-Options", "nosniff"),
            ],
        )
    return _body(
        start_response,
        method,
        "200 OK",
        png,
        [
            ("Content-Type", "image/png"),
            ("Cache-Control", "max-age=86400"),
            ("X-Cache", "MISS"),
            ("X-Content-Type-Options", "nosniff"),
        ],
    )


def _name(path: str) -> str | None:
    if not path.startswith("/"):
        return None
    name = path[1:]
    if not name or "/" in name or not is_valid_name(name):
        return None
    return name


def _text(start_response, method: str, status: str, message: str, cache_control: str, extra=None):
    headers = [
        ("Content-Type", _TEXT),
        ("Cache-Control", cache_control),
        ("X-Content-Type-Options", "nosniff"),
    ]
    if extra:
        headers.extend(extra)
    return _body(start_response, method, status, message.encode("ascii"), headers)


def _body(start_response, method: str, status: str, payload: bytes, headers):
    start_response(status, [*headers, ("Content-Length", str(len(payload)))])
    if method == "HEAD":
        return [b""]
    return [payload]
