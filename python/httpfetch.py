"""HTTPS fetches with a deadline, a size cap, and public-address checks."""

import gzip
import io
import ipaddress
import socket
import ssl
import time
import urllib.parse
import zlib
from http.client import HTTPException, HTTPSConnection

from challenge import is_challenge
from errors import TemporaryFailure
from ssrf import NameNotFound, ResolveFailed, UnsafeAddress, is_public_ip, resolve_public

FETCH_TIMEOUT_S = 5.0
MAX_REDIRECTS = 3
MAX_DOWNLOAD = 1024 * 1024
_USER_AGENT = "is-this-you-icon-cache"


class NotFound(Exception):
    """This URL does not exist."""


class Blocked(Exception):
    """This URL is a bot challenge or was refused."""


class Unusable(Exception):
    """This URL cannot be an icon. It is not a temporary failure."""


def fetch(url: str, deadline: float) -> tuple[int, dict, bytes, str]:
    """GET ``url``. Return status, headers, body, and the final URL.

    Raises NotFound, Blocked, Unusable, or TemporaryFailure.
    Only HTTPS is followed. Each redirect is checked again.
    """
    current = url
    redirects = 0
    while True:
        timeout = _timeout(deadline)
        hostname, port, path, query = _https_parts(current)
        try:
            ascii_host, sockaddrs = resolve_public(hostname, port)
        except NameNotFound:
            raise NotFound() from None
        except ResolveFailed:
            raise TemporaryFailure("dns") from None
        except UnsafeAddress:
            raise Blocked() from None

        path = urllib.parse.urlunsplit(("", "", path, query, ""))
        conn = _PinnedHTTPSConnection(ascii_host, port, sockaddrs, timeout)
        try:
            try:
                conn.request(
                    "GET",
                    path,
                    headers={
                        "Host": _host_header(ascii_host, port),
                        "User-Agent": _USER_AGENT,
                        "Accept": "*/*",
                        "Accept-Encoding": "gzip, deflate",
                        "Connection": "close",
                    },
                )
                response = conn.getresponse()
            except TemporaryFailure:
                raise
            except (NotFound, Blocked, Unusable):
                raise
            except TimeoutError:
                raise TemporaryFailure("timeout") from None
            except (HTTPException, OSError):
                raise TemporaryFailure("http") from None

            status = response.status
            headers = {key.lower(): value for key, value in response.getheaders()}
            if is_challenge(status, headers):
                response.close()
                raise Blocked()
            if status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                response.close()
                if not location:
                    raise Unusable()
                redirects += 1
                if redirects > MAX_REDIRECTS:
                    raise Unusable()
                current = urllib.parse.urljoin(current, location.strip())
                continue
            if status in (404, 410):
                response.close()
                raise NotFound()
            if status != 200:
                response.close()
                if status in (408, 500, 502, 504):
                    raise TemporaryFailure("status")
                raise Unusable()
            try:
                body = _read_limited(response, deadline)
                body = _decompress(body, headers.get("content-encoding", ""))
            except TimeoutError:
                raise TemporaryFailure("timeout") from None
            except (HTTPException, OSError):
                raise TemporaryFailure("http") from None
            return status, headers, body, current
        finally:
            conn.close()


def _timeout(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TemporaryFailure("deadline")
    return min(FETCH_TIMEOUT_S, remaining)


def _https_parts(url: str):
    if len(url) > 2048:
        raise Unusable()
    parts = urllib.parse.urlsplit(url.strip())
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise Unusable()
    port = 443 if parts.port is None else parts.port
    if port <= 0 or port > 65535:
        raise Unusable()
    return parts.hostname, port, parts.path or "/", parts.query


class _PinnedHTTPSConnection(HTTPSConnection):
    """Connect only to addresses that were already checked."""

    def __init__(self, host: str, port: int, sockaddrs, timeout: float) -> None:
        super().__init__(host, port, timeout=timeout)
        self._sockaddrs = sockaddrs

    def connect(self) -> None:
        last = "connect"
        for family, sockaddr in self._sockaddrs:
            sock = socket.socket(family, socket.SOCK_STREAM)
            sock.settimeout(self.timeout)
            try:
                sock.connect(sockaddr)
            except TimeoutError:
                last = "timeout"
                sock.close()
                continue
            except ConnectionRefusedError:
                last = "refused"
                sock.close()
                continue
            except OSError:
                last = "connect"
                sock.close()
                continue
            peer = str(sock.getpeername()[0]).split("%", 1)[0]
            try:
                peer_ip = ipaddress.ip_address(peer)
            except ValueError:
                sock.close()
                raise Blocked() from None
            if not is_public_ip(peer_ip):
                sock.close()
                raise Blocked()
            try:
                self.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=self.host)
            except (ssl.SSLError, OSError):
                sock.close()
                raise TemporaryFailure("tls") from None
            return
        if last == "refused":
            raise NotFound()
        raise TemporaryFailure(last)


def _host_header(host: str, port: int) -> str:
    shown = f"[{host}]" if ":" in host else host
    if port != 443:
        return f"{shown}:{port}"
    return shown


def _read_limited(response, deadline: float) -> bytes:
    declared = response.getheader("Content-Length")
    if declared:
        try:
            size = int(declared)
        except ValueError:
            size = None
        if size is not None and size > MAX_DOWNLOAD:
            raise Unusable()
    chunks = []
    total = 0
    while True:
        if time.monotonic() >= deadline:
            raise TemporaryFailure("deadline")
        chunk = response.read(16384)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_DOWNLOAD:
            raise Unusable()
        chunks.append(chunk)
    return b"".join(chunks)


def _decompress(body: bytes, encoding: str) -> bytes:
    encoding = encoding.lower().strip()
    if encoding in ("", "identity"):
        return body
    try:
        if encoding == "gzip":
            with gzip.GzipFile(fileobj=io.BytesIO(body)) as handle:
                data = handle.read(MAX_DOWNLOAD + 1)
        elif encoding == "deflate":
            data = _inflate(body)
        else:
            raise Unusable()
    except Unusable:
        raise
    except (OSError, EOFError, zlib.error, ValueError):
        raise Unusable() from None
    if len(data) > MAX_DOWNLOAD:
        raise Unusable()
    return data


def _inflate(body: bytes) -> bytes:
    try:
        data = zlib.decompress(body)
    except zlib.error:
        data = zlib.decompress(body, -zlib.MAX_WBITS)
    if len(data) > MAX_DOWNLOAD:
        raise Unusable()
    return data
