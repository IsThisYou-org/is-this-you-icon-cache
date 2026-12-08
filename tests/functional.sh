#! /bin/bash
# Build the image the way dkmk does, then check a running container.
set -euo pipefail

cd "$(dirname "$0")/.."

name=icon-cache-ci
name2=icon-cache-referer
port=8080
port2=8081
data=$(mktemp -d)
data2=$(mktemp -d)
body=$(mktemp)
hdr=$(mktemp)

cleanup() {
	docker exec "$name" chmod -R a+rwx /opt/data >/dev/null 2>&1 || true
	docker exec "$name2" chmod -R a+rwx /opt/data >/dev/null 2>&1 || true
	docker rm -f "$name" "$name2" >/dev/null 2>&1 || true
	rm -rf "$data" "$data2" "$body" "$hdr" || true
}
trap cleanup EXIT

fail() {
	echo "functional test failed: $*" >&2
	docker logs "$name" >&2 || true
	exit 1
}

date +%Y%m%d.%H%M > build.txt
docker build -t is-this-you-icon-cache:ci .
docker run -d --name "$name" --read-only \
	--tmpfs /dev/shm:rw,noexec,nosuid,size=64m \
	-v "$data:/opt/data" \
	--dns 1.1.1.1 --dns 8.8.8.8 \
	-e SYSLOG_STDOUT=Y \
	-p "127.0.0.1:${port}:80" \
	is-this-you-icon-cache:ci

base="http://127.0.0.1:${port}"

ok=0
for _ in $(seq 1 20); do
	if curl -fsS --max-time 40 -D "$hdr" -o "$body" "$base/www.debian.org"; then
		ok=1
		break
	fi
	sleep 1
done
test "$ok" = 1 || fail "www.debian.org did not return an icon"

grep -qi '^content-type: image/png' "$hdr" || fail "content-type: $(cat "$hdr")"
grep -qi '^cache-control: max-age=86400' "$hdr" || fail "cache-control: $(cat "$hdr")"
python3 - "$body" <<'PY'
import sys
from PIL import Image
image = Image.open(sys.argv[1])
image.load()
if image.format != "PNG" or image.size != (128, 128):
    raise SystemExit(f"got {image.format} {image.size}")
PY
docker exec "$name" test -s /usr/local/etc/build.txt
docker exec "$name" test -f /opt/data/icons/www.debian.org.png

# A second request must be the file nginx already has, not another fetch.
docker exec "$name" python3 -c 'from PIL import Image; Image.new("RGBA",(128,128),(255,0,0,255)).save("/opt/data/icons/www.debian.org.png")'
before=$(docker exec "$name" stat -c %Y /opt/data/icons/www.debian.org.png)
curl -fsS --max-time 10 -D "$hdr" -o "$body" "$base/www.debian.org" || fail "cached icon request"
after=$(docker exec "$name" stat -c %Y /opt/data/icons/www.debian.org.png)
test "$before" = "$after" || fail "cached icon was regenerated"
python3 - "$body" <<'PY'
import sys
from PIL import Image
image = Image.open(sys.argv[1])
image.load()
if image.getpixel((0, 0))[:3] != (255, 0, 0):
    raise SystemExit("second response was not the file on disk")
PY

miss=no-such-icon-cache-858e.invalid
code=$(curl -sS --max-time 30 -D "$hdr" -o "$body" -w '%{http_code}' "$base/$miss")
test "$code" = "404" || fail "miss status $code $(cat "$hdr")"
grep -qi '^cache-control: max-age=3600' "$hdr" || fail "miss cache-control: $(cat "$hdr")"
docker exec "$name" test -f "/opt/data/miss/$miss"
docker exec "$name" test ! -s "/opt/data/miss/$miss"

code=$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' "$base/Example.COM")
test "$code" = "400" || fail "uppercase status $code"
docker exec "$name" test ! -e /opt/data/icons/Example.COM.png
docker exec "$name" test ! -e /opt/data/miss/Example.COM
code=$(curl -sS --max-time 10 --path-as-is -o /dev/null -w '%{http_code}' "$base/example.com.")
test "$code" = "400" || fail "trailing dot status $code"

code=$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' -H 'Referer: https://evil.example/page' "$base/www.debian.org")
test "$code" = "403" || fail "foreign referer status $code"
code=$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' -H 'Referer: https://notisthisyou.org/' "$base/www.debian.org")
test "$code" = "403" || fail "lookalike referer status $code"
code=$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' -H 'Referer: https://isthisyou.org.evil.com/' "$base/www.debian.org")
test "$code" = "403" || fail "suffix referer status $code"
code=$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' -H 'Referer: https://www.isthisyou.org/search' "$base/www.debian.org")
test "$code" = "200" || fail "site referer status $code"
code=$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' -H 'Referer: https://WWW.IsThisYou.ORG/a' "$base/www.debian.org")
test "$code" = "200" || fail "case-insensitive referer status $code"
code=$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' \
	-H 'Referer: moz-extension://8f4e2c1a-aaaa-bbbb-cccc-ddddeeeeffff/popup.html' \
	"$base/www.debian.org")
test "$code" = "200" || fail "moz-extension referer status $code"

# A container started with a different REFERER_DOMAIN allows that name only.
docker run -d --name "$name2" --read-only \
	--tmpfs /dev/shm:rw,noexec,nosuid,size=64m \
	-v "$data2:/opt/data" \
	--dns 1.1.1.1 --dns 8.8.8.8 \
	-e SYSLOG_STDOUT=Y \
	-e REFERER_DOMAIN=example.org \
	-p "127.0.0.1:${port2}:80" \
	is-this-you-icon-cache:ci

base2="http://127.0.0.1:${port2}"
ok=0
for _ in $(seq 1 20); do
	code=$(curl -sS --max-time 5 -o /dev/null -w '%{http_code}' "$base2/Example.COM" || true)
	if test "$code" = "400"; then
		ok=1
		break
	fi
	sleep 1
done
test "$ok" = 1 || fail "example.org container did not start (last ${code:-none})"

if docker exec "$name2" grep -q isthisyou /dev/shm/referer-map.conf; then
	fail "default domain is still in the referer map"
fi
docker exec "$name2" grep -qF 'example\.org' /dev/shm/referer-map.conf \
	|| fail "example.org was not escaped into the referer map"

referer_code() {
	curl -sS --max-time 10 -o /dev/null -w '%{http_code}' -H "Referer: $1" "$base2/Example.COM"
}
code=$(referer_code "https://example.org/")
test "$code" = "400" || fail "example.org referer status $code"
code=$(referer_code "https://www.example.org/search")
test "$code" = "400" || fail "example.org subdomain referer status $code"
code=$(referer_code "http://EXAMPLE.ORG/page")
test "$code" = "400" || fail "example.org case referer status $code"
code=$(referer_code "https://isthisyou.org/")
test "$code" = "403" || fail "old default referer status $code"
code=$(referer_code "https://notexample.org/")
test "$code" = "403" || fail "example.org lookalike referer status $code"
code=$(referer_code "https://example.org.evil.com/")
test "$code" = "403" || fail "example.org suffix referer status $code"

echo "functional tests passed"
