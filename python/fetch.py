"""HTTPS fetch with a 5 second budget, at most 3 redirects, and a 1 MB cap.

Every connection goes to an address that was checked first. A redirect is resolved and checked
again. Names that are not HTTPS, or that resolve to a non-public address, are a definite miss
for that URL. Timeouts and connection failures are temporary.

Icon fetches follow every redirect up to that limit. A homepage fetch (`cross_host="once"`)
follows at most one redirect whose host differs from the URL it is leaving, so a second
cross-host redirect is not followed. Homepage HTML is read only until `</head>`, and the
bytes received are kept even when they reach the 1 MB cap. An icon or a manifest over the cap
is still discarded.
"""

import http.client
import inspect
import ipaddress
import re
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
_HEAD_CLOSE = re.compile(br"</head\s*>", re.IGNORECASE)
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
    # Homepage fetches only. `first_redirect` is the first response's HTTPS Location.
    # `redirect_host` is the one different host a `cross_host="once"` fetch followed.
    first_redirect: str = ""
    redirect_host: str = ""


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


def callable_accepts(func, name: str) -> bool:
    """True when `func` can be called with keyword `name`."""
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False
    if name in params:
        return True
    return any(item.kind == inspect.Parameter.VAR_KEYWORD for item in params.values())


def read_html_head(read, limit: int = MAX_BYTES) -> bytes:
    """Read until `</head>` or `limit` bytes, whichever comes first.

    `read` is called like `response.read(n)` and must return bytes. Reading stops
    once the closing tag has arrived, so the rest of a long page is not downloaded.
    """
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError("limit must be a positive number of bytes")
    parts: list[bytes] = []
    total = 0
    carry = b""
    while total < limit:
        want = min(8192, limit - total)
        chunk = read(want)
        if not chunk:
            break
        if not isinstance(chunk, (bytes, bytearray)):
            raise TypeError("read must return bytes")
        chunk = chunk[:want] if len(chunk) > want else bytes(chunk)
        parts.append(chunk)
        total += len(chunk)
        window = carry + chunk
        if _HEAD_CLOSE.search(window) is not None:
            body = b"".join(parts)
            found = _HEAD_CLOSE.search(body)
            if found is not None:
                return body[:found.end()]
            return body[:limit]
        carry = window[-32:]
    return b"".join(parts)[:limit]


def hostname_of(url: str) -> str:
    """Lowercase hostname of `url`, without a trailing dot or brackets."""
    return (urllib.parse.urlsplit(url).hostname or "").rstrip(".").lower()


def same_site(left: str, right: str) -> bool:
    """True when `left` and `right` are the same host, ignoring one leading `www.`."""

    def bare(host: str) -> str:
        return host.lower().rstrip(".").removeprefix("www.")

    return bool(bare(left)) and bare(left) == bare(right)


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


def _default_transport(hostname: str, ip: str, port: int, target: str, timeout: float, head_only: bool = False):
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
        body = read_html_head(response.read) if head_only else response.read(MAX_BYTES + 1)
        return status, headers, body
    finally:
        conn.close()


def _connect(host, port, target, ips, transport, deadline, head_only: bool):
    for ip in ips[:MAX_ATTEMPTS]:
        left = deadline - time.monotonic()
        if left <= 0:
            return None
        try:
            if head_only and callable_accepts(transport, "head_only"):
                outcome = transport(host, ip, port, target, left, head_only=True)
            else:
                outcome = transport(host, ip, port, target, left)
            return outcome
        except (OSError, http.client.HTTPException, TimeoutError, UnicodeError):
            continue
    return None


def _exchange(url: str, resolver, transport, raw: bool, cross_host: str, head_only: bool) -> FetchResult:
    deadline = time.monotonic() + TIMEOUT_SECONDS
    current = url
    redirects = 0
    first_redirect = ""
    redirect_host = ""

    def finish(kind, **kwargs) -> FetchResult:
        kwargs.setdefault("final_url", current)
        kwargs.setdefault("first_redirect", first_redirect)
        kwargs.setdefault("redirect_host", redirect_host)
        return FetchResult(kind, **kwargs)

    while True:
        if deadline - time.monotonic() <= 0:
            return finish(FetchKind.TEMPORARY)
        split = _split_https(current)
        if split is None:
            return finish(FetchKind.ABSENT)
        host, port, target, normalised = split
        current = normalised
        found = _addresses(host, resolver, deadline)
        if found is None:
            return finish(FetchKind.TEMPORARY)
        if len(found) == 0:
            return finish(FetchKind.ABSENT)
        outcome = _connect(host, port, target, found, transport, deadline, head_only)
        if outcome is None:
            return finish(FetchKind.TEMPORARY)
        status, headers, body = outcome
        if not raw and classify_response(status, headers) == "blocked":
            return finish(FetchKind.BLOCKED, status=status)
        if status in _REDIRECTS:
            if redirects >= MAX_REDIRECTS:
                return finish(FetchKind.ABSENT, status=status)
            nxt = _next_url(current, _header(headers, "location"))
            if nxt is None:
                return finish(FetchKind.ABSENT, status=status)
            if cross_host == "once" and redirects == 0:
                first_redirect = nxt
            different = not same_site(hostname_of(nxt), hostname_of(current))
            if different and cross_host == "once":
                if redirect_host:
                    return finish(FetchKind.ABSENT, status=status)
                redirect_host = hostname_of(nxt)
            redirects += 1
            current = nxt
            continue
        if len(body) > MAX_BYTES:
            # Homepage HTML is parsed from the prefix. Icons and manifests are not.
            if head_only:
                body = body[:MAX_BYTES]
            else:
                kind = FetchKind.TEMPORARY if raw else FetchKind.ABSENT
                return finish(kind, status=status)
        if raw:
            return finish(FetchKind.HTTP, body=body, final_url=current, status=status, headers=headers)
        label = classify_response(status, headers)
        if label == "ok":
            return finish(FetchKind.OK, body=body, final_url=current, status=status, headers=headers)
        if label == "temporary":
            return finish(FetchKind.TEMPORARY, status=status)
        return finish(FetchKind.ABSENT, status=status)


def fetch_site(url: str,
               resolver=None,
               transport=None,
               *,
               cross_host: str = "follow",
               head_only: bool = False) -> FetchResult:
    """Fetch one site or icon URL. Blocks are returned with an empty body.

    `cross_host` is `follow` (every redirect up to the limit) or `once` (at most one
    redirect to a different host). `head_only` reads homepage HTML until `</head>` and
    keeps that prefix when it reaches the size cap. Any other value is rejected.
    """
    if cross_host not in ("follow", "once"):
        raise ValueError("cross_host must be follow or once")
    if not isinstance(head_only, bool):
        raise TypeError("head_only must be true or false")
    return _exchange(
        url,
        resolver or _resolve,
        transport or _default_transport,
        raw=False,
        cross_host=cross_host,
        head_only=head_only,
    )


def fetch_http(url: str, resolver=None, transport=None) -> FetchResult:
    """Fetch the JSON DNS API. The caller interprets the HTTP status."""
    return _exchange(
        url,
        resolver or _resolve,
        transport or _default_transport,
        raw=True,
        cross_host="follow",
        head_only=False,
    )
