"""HTTPS fetch with a 5 second budget, at most 3 redirects, and a 1 MB cap.

Every connection goes to an address that was checked first. A redirect is resolved and checked
again. Names that are not HTTPS, or that resolve to a non-public address, are a definite miss
for that URL. Timeouts and connection failures are temporary.
"""

import http.client
import ipaddress
import socket
import ssl
import time
import urllib.parse
from dataclasses import dataclass
from enum import Enum

from challenge import classify_response
from publicip import is_public_address

TIMEOUT_SECONDS = 5
MAX_BYTES = 1024 * 1024
MAX_REDIRECTS = 3
MAX_ATTEMPTS = 2
_REDIRECTS = {301, 302, 303, 307, 308}
_SSL = ssl.create_default_context()
_ABSENT_ERRNOS = {
    getattr(socket, name)
    for name in ("EAI_NONAME", "EAI_NODATA", "EAI_ADDRFAMILY") if hasattr(socket, name)
}


class FetchKind(Enum):
    OK = "ok"
    ABSENT = "absent"
    BLOCKED = "blocked"
    TEMPORARY = "temporary"
    HTTP = "http"


@dataclass(frozen=True)
class FetchResult:
    kind: FetchKind
    body: bytes = b""
    final_url: str = ""
    status: int = 0
    headers: tuple[tuple[str, str], ...] = ()


def _ip_literal(host: str):
    try:
        return ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return None


def _split_https(url: str) -> tuple[str, int, str, str] | None:
    """Return hostname, port, request target, and a normalised URL."""
    parts = urllib.parse.urlsplit(url.strip())
    if parts.scheme != "https" or parts.username or parts.password or not parts.hostname:
        return None
    try:
        port = parts.port or 443
    except ValueError:
        return None
    if port < 1 or port > 65535:
        return None
    path = parts.path or "/"
    host = parts.hostname
    bracket = "[" + host + "]" if ":" in host else host
    netloc = bracket if port == 443 else bracket + ":" + str(port)
    normalised = urllib.parse.urlunsplit(("https", netloc, path, parts.query, ""))
    target = path if not parts.query else path + "?" + parts.query
    return host, port, target, normalised


def _header(headers, name: str) -> str:
    key = name.lower()
    for item, value in headers:
        if item.lower() == key:
            return value
    return ""


def _next_url(current: str, location: str) -> str | None:
    if not location or not location.strip():
        return None
    joined = urllib.parse.urljoin(current, location.strip())
    if _split_https(joined) is None:
        return None
    return joined


def _resolve(host: str):
    return socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)


def _addresses(host: str, resolver, deadline: float) -> tuple[str, ...] | None:
    """Public addresses, an empty tuple when the name is refused, or None when DNS is temporary."""
    literal = _ip_literal(host)
    if literal is not None:
        if is_public_address(host):
            return (host.split("%", 1)[0], )
        return ()
    left = deadline - time.monotonic()
    if left <= 0:
        return None
    previous = socket.getdefaulttimeout()
    socket.setdefaulttimeout(left)
    try:
        try:
            infos = resolver(host)
        except socket.gaierror as exc:
            if exc.errno in _ABSENT_ERRNOS:
                return ()
            return None
        except OSError:
            return None
    finally:
        socket.setdefaulttimeout(previous)

    found: list[str] = []
    for info in infos:
        found.append(info[4][0].split("%", 1)[0])
    unique = list(dict.fromkeys(found))
    if not unique or any(not is_public_address(ip) for ip in unique):
        return ()
    v4 = [ip for ip in unique if ipaddress.ip_address(ip).version == 4]
    v6 = [ip for ip in unique if ipaddress.ip_address(ip).version == 6]
    return tuple(v4 + v6)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect to a chosen address while the TLS name stays the URL host."""

    def connect(self) -> None:
        raw = socket.create_connection((self._pin, self.port), self.timeout)
        raw.settimeout(self.timeout)
        server_hostname = None if _ip_literal(self.host) is not None else self.host
        self.sock = self._context.wrap_socket(raw, server_hostname=server_hostname)


def _default_transport(hostname: str, ip: str, port: int, target: str, timeout: float):
    conn = _PinnedHTTPSConnection(hostname, port, timeout=timeout, context=_SSL)
    conn._pin = ip
    try:
        conn.request(
            "GET",
            target,
            headers={
                "User-Agent": "is-this-you-icon-cache",
                "Accept": "image/png,image/*,*/*;q=0.8",
                "Accept-Encoding": "identity",
                "Connection": "close",
            },
        )
        response = conn.getresponse()
        status = response.status
        headers = tuple((key.lower(), value) for key, value in response.getheaders())
        body = response.read(MAX_BYTES + 1)
        return status, headers, body
    finally:
        conn.close()


def _connect(host, port, target, ips, transport, deadline):
    for ip in ips[:MAX_ATTEMPTS]:
        left = deadline - time.monotonic()
        if left <= 0:
            return None
        try:
            return transport(host, ip, port, target, left)
        except (OSError, http.client.HTTPException, TimeoutError, UnicodeError):
            continue
    return None


def _exchange(url: str, resolver, transport, raw: bool) -> FetchResult:
    deadline = time.monotonic() + TIMEOUT_SECONDS
    current = url
    redirects = 0
    while True:
        if deadline - time.monotonic() <= 0:
            return FetchResult(FetchKind.TEMPORARY, final_url=current)
        split = _split_https(current)
        if split is None:
            return FetchResult(FetchKind.ABSENT, final_url=current)
        host, port, target, normalised = split
        current = normalised
        found = _addresses(host, resolver, deadline)
        if found is None:
            return FetchResult(FetchKind.TEMPORARY, final_url=current)
        if len(found) == 0:
            return FetchResult(FetchKind.ABSENT, final_url=current)
        outcome = _connect(host, port, target, found, transport, deadline)
        if outcome is None:
            return FetchResult(FetchKind.TEMPORARY, final_url=current)
        status, headers, body = outcome
        if not raw and classify_response(status, headers) == "blocked":
            return FetchResult(FetchKind.BLOCKED, final_url=current, status=status)
        if status in _REDIRECTS:
            if redirects >= MAX_REDIRECTS:
                return FetchResult(FetchKind.ABSENT, final_url=current, status=status)
            nxt = _next_url(current, _header(headers, "location"))
            if nxt is None:
                return FetchResult(FetchKind.ABSENT, final_url=current, status=status)
            redirects += 1
            current = nxt
            continue
        if len(body) > MAX_BYTES:
            kind = FetchKind.TEMPORARY if raw else FetchKind.ABSENT
            return FetchResult(kind, final_url=current, status=status)
        if raw:
            return FetchResult(FetchKind.HTTP, body=body, final_url=current, status=status, headers=headers)
        label = classify_response(status, headers)
        if label == "ok":
            return FetchResult(FetchKind.OK, body=body, final_url=current, status=status, headers=headers)
        if label == "temporary":
            return FetchResult(FetchKind.TEMPORARY, final_url=current, status=status)
        return FetchResult(FetchKind.ABSENT, final_url=current, status=status)


def fetch_site(url: str, resolver=None, transport=None) -> FetchResult:
    """Fetch one site or icon URL. Blocks are returned with an empty body."""
    return _exchange(url, resolver or _resolve, transport or _default_transport, raw=False)


def fetch_http(url: str, resolver=None, transport=None) -> FetchResult:
    """Fetch the JSON DNS API. The caller interprets the HTTP status."""
    return _exchange(url, resolver or _resolve, transport or _default_transport, raw=True)
