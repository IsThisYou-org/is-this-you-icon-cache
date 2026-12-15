"""WSGI entry for cache misses. nginx serves a hit or a miss marker without calling this.

`/` is a static HTML page. Errors go to syslog and do not include the requested name.
"""

import os
import syslog

from cachestore import store
from lookup import ResultKind, lookup_icon
from names import is_valid_dns_name

_SYSLOG = False


def _load_root_page() -> bytes:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "root.html")
    with open(path, "rb") as handle:
        page = handle.read()
    if not page.startswith(b"<!DOCTYPE html>"):
        raise RuntimeError("root page")
    return page


_ROOT_PAGE = _load_root_page()


def log_error(message: str) -> None:
    global _SYSLOG
    try:
        if not _SYSLOG:
            syslog.openlog(ident="icon-cache", logoption=syslog.LOG_PID, facility=syslog.LOG_DAEMON)
            _SYSLOG = True
        syslog.syslog(syslog.LOG_ERR, message)
    except OSError:
        return


def _name(path: str) -> str | None:
    if not path.startswith("/"):
        return None
    name = path[1:]
    if not name or "/" in name or not is_valid_dns_name(name):
        return None
    return name


def _respond(start_response, status: str, body: bytes, content_type: str, cache: str, method: str, extra=()):
    headers = [
        ("Content-Type", content_type),
        ("Cache-Control", cache),
        ("Content-Length", str(len(body))),
    ]
    headers.extend(extra)
    start_response(status, headers)
    if method == "HEAD":
        return [b""]
    return [body]


def application(environ, start_response):
    method = environ.get("REQUEST_METHOD", "")
    if method not in ("GET", "HEAD"):
        return _respond(
            start_response,
            "405 Method Not Allowed",
            b"method\n",
            "text/plain; charset=utf-8",
            "no-store",
            method,
            extra=(("Allow", "GET, HEAD"), ),
        )
    path = environ.get("PATH_INFO", "")
    if path in ("", "/"):
        return _respond(start_response, "400 Bad Request", _ROOT_PAGE, "text/html; charset=utf-8", "no-store", method)
    name = _name(path)
    if name is None:
        return _respond(start_response, "400 Bad Request", b"bad name\n", "text/plain; charset=utf-8", "no-store",
                        method)
    try:
        result = lookup_icon(name)
    except Exception as exc:  # noqa: BLE001 - a traceback here would record the request path
        log_error("icon request failed: " + type(exc).__name__)
        return _respond(start_response, "503 Service Unavailable", b"unavailable\n", "text/plain; charset=utf-8",
                        "no-store", method)
    if result.kind == ResultKind.ICON:
        try:
            store(name, result)
        except OSError:
            log_error("cache write failed")
        return _respond(start_response, "200 OK", result.png, "image/png", "max-age=86400", method)
    if result.kind == ResultKind.MISS:
        try:
            store(name, result)
        except OSError:
            log_error("cache write failed")
        return _respond(start_response, "404 Not Found", b"no icon\n", "text/plain; charset=utf-8", "max-age=3600",
                        method)
    log_error("icon lookup failed")
    return _respond(start_response, "503 Service Unavailable", b"unavailable\n", "text/plain; charset=utf-8",
                    "no-store", method)
