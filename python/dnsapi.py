"""Look up ``_icon.<name>`` URI records (RFC 7553).

The query uses the JSON DNS API parameters from json-doh-proxy: ``name`` and
``type`` on ``DNS_API_BASE`` (default ``https://api.isthisyou.org/``, which
serves that operation at ``/``). A stock proxy is
``DNS_API_BASE=http://<host>/resolv``.

That API rejects underscores in ``name``, so ``_icon.<name>`` is HTTP 400
``'name' parameter is not a valid FQDN`` today. In that case the same name is
resolved with the system resolver. Container DNS is pointed at the Is this you
resolvers (``docker run --dns``), which is what makes Handshake names work on
this path. The answer is accepted as returned: there is no local DNSSEC check.
"""

import json
import os
import urllib.error
import urllib.parse
import urllib.request

import dns.exception
import dns.rdata
import dns.rdataclass
import dns.rdatatype
import dns.resolver
from errors import TemporaryFailure

_DEFAULT_API = "https://api.isthisyou.org/"
_API_TIMEOUT_S = 5.0
_MAX_BODY = 1024 * 1024
_MAX_URLS = 8
_URI = dns.rdatatype.URI


def lookup_uri_urls(name: str) -> list[str]:
    """HTTPS icon URLs from ``_icon.<name>``, lowest priority first.

    An empty list means there is definitely no usable URI record.
    """
    status, body = _api_get(name)
    kind, urls = classify_api_response(status, body)
    if kind == "urls":
        return urls
    if kind == "empty":
        return []
    if kind == "fallback":
        return _system_uri_urls(name)
    raise TemporaryFailure("dns-api")


def classify_api_response(status: int, body: bytes) -> tuple[str, list[str]]:
    """Classify a JSON API response as urls, empty, fallback, or temporary."""
    if status == 400 and _invalid_name(body):
        return "fallback", []
    if status != 200:
        return "temporary", []
    try:
        document = json.loads(body.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return "temporary", []
    if not isinstance(document, dict) or "error" in document:
        return "temporary", []
    code = document.get("Status")
    if code == 3:
        return "empty", []
    if code != 0:
        return "temporary", []
    urls = _urls_from_answers(document.get("Answer"))
    if not urls:
        return "empty", []
    return "urls", urls


def api_url(name: str) -> str:
    base = os.environ.get("DNS_API_BASE", _DEFAULT_API).strip() or _DEFAULT_API
    parts = urllib.parse.urlsplit(base)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise TemporaryFailure("dns-api")
    query = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
    query["name"] = f"_icon.{name}"
    query["type"] = "URI"
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(query), ""))


def _api_get(name: str) -> tuple[int, bytes]:
    request = urllib.request.Request(
        api_url(name),
        headers={
            "Accept": "application/json",
            "User-Agent": "is-this-you-icon-cache",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=_API_TIMEOUT_S) as response:
            return response.status, _read_cap(response)
    except urllib.error.HTTPError as exc:
        return exc.code, _read_cap(exc)
    except TemporaryFailure:
        raise
    except (urllib.error.URLError, TimeoutError, OSError):
        raise TemporaryFailure("dns-api") from None


def _read_cap(response) -> bytes:
    data = response.read(_MAX_BODY + 1)
    if len(data) > _MAX_BODY:
        raise TemporaryFailure("dns-api")
    return data


def _invalid_name(body: bytes) -> bool:
    try:
        document = json.loads(body.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return False
    if not isinstance(document, dict):
        return False
    message = document.get("error")
    return isinstance(message, str) and "not a valid FQDN" in message


def _urls_from_answers(answer) -> list[str]:
    if not isinstance(answer, list):
        return []
    records = []
    for item in answer:
        parsed = _record_from_json(item)
        if parsed is not None:
            records.append(parsed)
    records.sort()
    return _dedupe(url for _priority, _weight, url in records)[:_MAX_URLS]


def _record_from_json(item):
    if not isinstance(item, dict):
        return None
    if item.get("type") != 256 and item.get("typename") != "URI":
        return None
    data = item.get("data")
    if not isinstance(data, str):
        return None
    parsed = _parse_uri(data)
    if parsed is None:
        return None
    priority, weight, target = parsed
    url = _https_target(target)
    if url is None:
        return None
    return priority, -weight, url


def _parse_uri(text: str):
    try:
        record = dns.rdata.from_text(dns.rdataclass.IN, _URI, text)
    except dns.exception.DNSException:
        return None
    return int(record.priority), int(record.weight), _target_text(record.target)


def _target_text(target) -> str:
    return target.decode("utf-8", "replace") if isinstance(target, bytes) else str(target)


def _https_target(target: str) -> str | None:
    if len(target) > 2048:
        return None
    parts = urllib.parse.urlsplit(target.strip())
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return None
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))


def _system_uri_urls(name: str) -> list[str]:
    resolver = dns.resolver.Resolver(configure=True)
    resolver.lifetime = _API_TIMEOUT_S
    resolver.timeout = _API_TIMEOUT_S
    try:
        answer = resolver.resolve(f"_icon.{name}", "URI", search=False)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except dns.exception.DNSException:
        raise TemporaryFailure("dns") from None
    records = []
    for record in answer:
        url = _https_target(_target_text(record.target))
        if url is None:
            continue
        records.append((int(record.priority), -int(record.weight), url))
    records.sort()
    return _dedupe(url for _priority, _weight, url in records)[:_MAX_URLS]


def _dedupe(urls) -> list[str]:
    seen = set()
    ordered = []
    for url in urls:
        if url in seen:
            continue
        seen.add(url)
        ordered.append(url)
    return ordered
