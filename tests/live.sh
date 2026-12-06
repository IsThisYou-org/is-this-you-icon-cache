#!/bin/sh
# Exercise a running icon-cache container. BASE_URL and DATA_DIR are required.
set -eu

BASE_URL=${BASE_URL:?}
DATA_DIR=${DATA_DIR:?}
CHROME=${CHROME_EXTENSION_ORIGIN:-chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa}
DOMAIN=wikipedia.org
MISSING=icon-cache-no-such-name.invalid

fail() {
    echo "FAILED: $1" >&2
    if [ -f /tmp/icon-hdr ]; then
        echo "--- headers ---" >&2
        cat /tmp/icon-hdr >&2
    fi
    exit 1
}

http() {
    # $1 = output file, rest = curl args. Prints the status code.
    out=$1
    shift
    curl -sS -D /tmp/icon-hdr -o "$out" -w "%{http_code}" --max-time 45 "$@" || echo "000"
}

echo "waiting for the server"
i=0
ready=""
while [ "$i" -lt 40 ]; do
    i=$((i + 1))
    code=$(curl -sS -m 3 -o /dev/null -w "%{http_code}" "$BASE_URL/Example.COM" || true)
    if [ "$code" = "400" ]; then
        ready=yes
        break
    fi
    sleep 1
done
[ "$ready" = "yes" ] || fail "server did not return 400 for a bad name (last ${code:-none})"

expect() {
    want=$1
    got=$2
    label=$3
    [ "$got" = "$want" ] || fail "$label: wanted $want got $got"
}

code=$(http /tmp/icon-body -H "Referer: https://evil.example/page" "$BASE_URL/Example.COM")
expect 403 "$code" "foreign referer"

code=$(http /tmp/icon-body -H "Referer: https://notisthisyou.org/" "$BASE_URL/Example.COM")
expect 403 "$code" "lookalike referer"

code=$(http /tmp/icon-body -H "Referer: chrome-extension://bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/popup.html" "$BASE_URL/Example.COM")
expect 403 "$code" "unknown chrome extension"

for referer in \
    "https://isthisyou.org/" \
    "https://www.isthisyou.org/search?q=1" \
    "http://isthisyou.org/page" \
    "moz-extension://abc/popup.html" \
    "$CHROME/popup.html"
do
    code=$(http /tmp/icon-body -H "Referer: $referer" "$BASE_URL/Example.COM")
    expect 400 "$code" "allowed referer $referer"
done

echo "fetching $DOMAIN"
code=$(http /tmp/icon.png "$BASE_URL/$DOMAIN")
expect 200 "$code" "first fetch"
grep -qi '^content-type: image/png' /tmp/icon-hdr || fail "content type"
grep -qi '^cache-control: max-age=86400' /tmp/icon-hdr || fail "cache-control on 200"
grep -qi '^x-cache: MISS' /tmp/icon-hdr || fail "expected a cache miss"
python3 - << 'PY'
import struct
import sys
data = open("/tmp/icon.png", "rb").read()
if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
    sys.exit("not a png")
width, height = struct.unpack(">II", data[16:24])
if (width, height) != (128, 128):
    sys.exit(f"size {width}x{height}")
PY
test -s "$DATA_DIR/icons/$DOMAIN.png" || fail "icon file missing"
mtime=$(stat -c %Y "$DATA_DIR/icons/$DOMAIN.png")
cp /tmp/icon.png /tmp/icon-first.png

echo "second fetch should be the file on disk"
code=$(http /tmp/icon.png "$BASE_URL/$DOMAIN")
expect 200 "$code" "second fetch"
grep -qi '^x-cache: HIT' /tmp/icon-hdr || fail "expected a cache hit"
cmp /tmp/icon-first.png /tmp/icon.png || fail "cached body differs"
test "$(stat -c %Y "$DATA_DIR/icons/$DOMAIN.png")" = "$mtime" || fail "icon file was rewritten"

code=$(http /tmp/icon-body -H "Referer: https://evil.example/" "$BASE_URL/$DOMAIN")
expect 403 "$code" "foreign referer on a cached icon"
code=$(http /tmp/icon.png -H "Referer: https://isthisyou.org/profile" "$BASE_URL/$DOMAIN")
expect 200 "$code" "isthisyou referer on a cached icon"

echo "missing name"
code=$(http /tmp/icon-body "$BASE_URL/$MISSING")
expect 404 "$code" "missing domain"
grep -qi '^cache-control: max-age=3600' /tmp/icon-hdr || fail "cache-control on 404"
test -f "$DATA_DIR/miss/$MISSING" || fail "miss marker missing"
test ! -s "$DATA_DIR/miss/$MISSING" || fail "miss marker is not empty"
code=$(http /tmp/icon-body "$BASE_URL/$MISSING")
expect 404 "$code" "cached miss"
grep -qi '^x-cache: HIT' /tmp/icon-hdr || fail "expected a cached 404"

echo "live checks passed"
