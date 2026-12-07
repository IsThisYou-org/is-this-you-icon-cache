"""URI lookup through the Is this you JSON DNS API.

The query shape is the json-doh-proxy OpenAPI document: GET `{base}resolv` with `name`, `type`
and `raw`. `raw=1` asks for base64 wire RDATA. A URI target (RFC 7553) is a 16-bit priority, a
16-bit weight, and the target string. This service does not validate DNSSEC; it accepts the answer.
"""

import base64
import json
import urllib.parse
from enum import Enum

from fetch import FetchKind

URI_TYPE = 256
MAX_URI_TARGETS = 5


class ApiKind(Enum):
    FOUND = "found"
    NONE = "none"
    TEMPORARY = "temporary"


def resolv_url(base: str, name: str) -> str:
    """URL for the URI record at `_icon.<name>`."""
    root = base if base.endswith("/") else base + "/"
    query = urllib.parse.urlencode({"name": "_icon." + name, "type": "URI", "raw": "1"})
    return root + "resolv?" + query


def parse_uri_rdata(rdata_b64: str) -> tuple[int, int, str] | None:
    try:
        raw = base64.b64decode(rdata_b64, validate=True)
    except (ValueError, TypeError):
        return None
    if len(raw) < 5:
        return None
    try:
        target = raw[4:].decode("utf-8")
    except UnicodeError:
        return None
    priority = int.from_bytes(raw[0:2], "big")
    weight = int.from_bytes(raw[2:4], "big")
    return priority, weight, target


def parse_uri_text(text: str) -> tuple[int, int, str] | None:
    """Presentation form `priority weight \"target\"` without backslash escapes."""
    parts = text.split(" ", 2)
    if len(parts) != 3 or not parts[0].isdigit() or not parts[1].isdigit():
        return None
    quoted = parts[2]
    if len(quoted) < 2 or not quoted.startswith('"') or not quoted.endswith('"') or "\\" in quoted:
        return None
    return int(parts[0]), int(parts[1]), quoted[1:-1]


def _https_target(target: str) -> str | None:
    parts = urllib.parse.urlsplit(target.strip())
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return None
    path = parts.path or "/"
    return urllib.parse.urlunsplit(("https", parts.netloc, path, parts.query, ""))


def https_targets(answer: list) -> tuple[str, ...]:
    """HTTPS URI targets, lowest priority first and then highest weight."""
    ranked: list[tuple[int, int, int, str]] = []
    for index, item in enumerate(answer):
        if not isinstance(item, dict):
            continue
        if item.get("typename") != "URI" and item.get("type") != URI_TYPE:
            continue
        parsed = None
        rdata = item.get("rdata")
        if isinstance(rdata, str) and rdata:
            parsed = parse_uri_rdata(rdata)
        if parsed is None and isinstance(item.get("data"), str):
            parsed = parse_uri_text(item["data"])
        if parsed is None:
            continue
        priority, weight, target = parsed
        url = _https_target(target)
        if url is None:
            continue
        ranked.append((priority, -weight, index, url))
    ranked.sort()
    urls: list[str] = []
    for _, _, _, url in ranked:
        if url not in urls:
            urls.append(url)
        if len(urls) >= MAX_URI_TARGETS:
            break
    return tuple(urls)


def interpret_api(status: int, body: bytes) -> tuple[ApiKind, tuple[str, ...]]:
    """Turn one JSON DNS API response into URI targets, a definite absence, or a temporary failure."""
    if status != 200:
        if 400 <= status < 500:
            return ApiKind.NONE, ()
        return ApiKind.TEMPORARY, ()
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return ApiKind.TEMPORARY, ()
    if not isinstance(payload, dict):
        return ApiKind.TEMPORARY, ()
    dns_status = payload.get("Status")
    if dns_status == 3:
        return ApiKind.NONE, ()
    if dns_status != 0:
        return ApiKind.TEMPORARY, ()
    answer = payload.get("Answer") or []
    if not isinstance(answer, list):
        return ApiKind.TEMPORARY, ()
    urls = https_targets(answer)
    if not urls:
        return ApiKind.NONE, ()
    return ApiKind.FOUND, urls


def query_icon_uri(name: str, base: str, fetch) -> tuple[ApiKind, tuple[str, ...]]:
    result = fetch(resolv_url(base, name))
    if result.kind != FetchKind.HTTP:
        return ApiKind.TEMPORARY, ()
    return interpret_api(result.status, result.body)
