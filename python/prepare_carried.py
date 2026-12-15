"""Download the carried icons listed in etc/carried.txt and scale them to 128x128.

Each line is `domain sha256 url member`. `sha256` is the hash of the downloaded
bytes. `member` is a path inside a zip, or `-` when the URL itself is the image.
The image is scaled to fit a 128x128 PNG. A failed download, hash, member or
image exits non-zero so the image build does not ship a missing icon.

LinkedIn's logo, and any later artwork fetched the same way, is not covered by
the MIT licence.
"""

import hashlib
import io
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from images import to_png128
from names import is_valid_dns_name

MAX_BYTES = 8 * 1024 * 1024
_USER_AGENT = "is-this-you-icon-cache"
_HEX = frozenset("0123456789abcdef")


class _HTTPSOnly(urllib.request.HTTPRedirectHandler):
    """Follow redirects only when the next URL is still HTTPS."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not str(newurl).startswith("https://"):
            raise urllib.error.HTTPError(req.full_url, code, "redirect is not https", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _member_ok(member: str) -> bool:
    if member == "-":
        return True
    parts = member.split("/")
    return bool(parts) and all(part not in ("", ".", "..") and "\\" not in part for part in parts)


def parse_lines(text: str) -> list[tuple[str, str, str, str]]:
    """Return `(domain, sha256, url, member)` for each carried icon."""
    rows: list[tuple[str, str, str, str]] = []
    seen: set[str] = set()
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) != 4:
            raise ValueError(f"line {lineno}: expected domain, sha256, url and member")
        domain, digest, url, member = parts
        if domain.startswith("www.") or not is_valid_dns_name(domain):
            raise ValueError(f"line {lineno}: domain must be a bare DNS name")
        if domain in seen:
            raise ValueError(f"line {lineno}: duplicate domain")
        seen.add(domain)
        folded = digest.lower()
        if len(folded) != 64 or any(char not in _HEX for char in folded):
            raise ValueError(f"line {lineno}: sha256 must be 64 hex characters")
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError(f"line {lineno}: url must be https")
        if not _member_ok(member):
            raise ValueError(f"line {lineno}: member must be a path inside the archive")
        rows.append((domain, folded, url, member))
    if not rows:
        raise ValueError("no carried icons")
    return rows


def download(url: str) -> bytes:
    """Download `url` over HTTPS. Redirects to another scheme fail."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("url must be https")
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, "Accept": "*/*"})
    opener = urllib.request.build_opener(_HTTPSOnly())
    try:
        with opener.open(request, timeout=60) as response:
            data = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise ValueError("download failed: HTTP " + str(exc.code)) from exc
    except OSError as exc:
        raise ValueError("download failed: " + type(exc).__name__) from exc
    if len(data) > MAX_BYTES:
        raise ValueError("download is too large")
    if not data:
        raise ValueError("download was empty")
    return data


def _image_bytes(blob: bytes, member: str) -> bytes:
    if member == "-":
        return blob
    try:
        archive = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile as exc:
        raise ValueError("not a zip") from exc
    with archive:
        try:
            info = archive.getinfo(member)
        except KeyError as exc:
            raise ValueError("archive has no " + member) from exc
        if info.is_dir() or info.file_size > MAX_BYTES:
            raise ValueError("member is not a usable file")
        data = archive.read(info)
    if len(data) > MAX_BYTES:
        raise ValueError("member is too large")
    return data


def prepare(text: str, output_dir: str, fetch=None) -> list[str]:
    """Write one scaled PNG per listed site into `output_dir`. Return the paths."""
    if not isinstance(output_dir, str) or not output_dir.strip():
        raise ValueError("output directory")
    fetch = download if fetch is None else fetch
    os.makedirs(output_dir, exist_ok=True)
    written: list[str] = []
    for domain, digest, url, member in parse_lines(text):
        blob = fetch(url)
        if not isinstance(blob, (bytes, bytearray)) or not blob:
            raise ValueError("empty download for " + domain)
        blob = bytes(blob)
        if hashlib.sha256(blob).hexdigest() != digest:
            raise ValueError("sha256 mismatch for " + domain)
        icon = to_png128(_image_bytes(blob, member))
        if icon is None:
            raise ValueError("not an icon: " + domain)
        path = os.path.join(output_dir, domain + ".png")
        with open(path, "wb") as handle:
            handle.write(icon.png)
        os.chmod(path, 0o644)
        written.append(path)
    return written


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: python3 -m prepare_carried LIST OUTPUT_DIR", file=sys.stderr)
        return 2
    list_path, output_dir = argv[1], argv[2]
    with open(list_path, encoding="utf-8") as handle:
        text = handle.read()
    prepare(text, output_dir)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except (OSError, ValueError) as exc:
        print("carried icon build failed: " + str(exc), file=sys.stderr)
        sys.exit(1)
