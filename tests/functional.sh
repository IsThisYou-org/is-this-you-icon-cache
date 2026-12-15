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
grep -qi '^content-type: image/png' "$hdr" || fail "miss content-type: $(cat "$hdr")"
grep -qi '^cache-control: max-age=3600' "$hdr" || fail "miss cache-control: $(cat "$hdr")"
docker exec "$name" cat /usr/local/share/icon-cache/default-icon.png > "$data/default-icon.png"
cmp -s "$body" "$data/default-icon.png" || fail "miss body was not the built-in icon"
python3 - "$body" <<'PY'
import sys
from PIL import Image
image = Image.open(sys.argv[1])
image.load()
if image.format != "PNG" or image.size != (128, 128):
    raise SystemExit(f"miss image is {image.format} {image.size}")
if image.getpixel((64, 64))[3] == 0:
    raise SystemExit("miss image centre is transparent")
PY
docker exec "$name" test -f "/opt/data/miss/$miss"
docker exec "$name" test ! -s "/opt/data/miss/$miss"
docker exec "$name" test ! -e "/opt/data/icons/$miss.png"
code=$(curl -sS --max-time 10 -D "$hdr" -o "$body" -w '%{http_code}' "$base/$miss")
test "$code" = "404" || fail "cached miss status $code"
grep -qi '^content-type: image/png' "$hdr" || fail "cached miss content-type: $(cat "$hdr")"
cmp -s "$body" "$data/default-icon.png" || fail "cached miss body was not the built-in icon"

code=$(curl -sS --max-time 10 -D "$hdr" -o "$body" -w '%{http_code}' "$base/Example.COM")
test "$code" = "400" || fail "uppercase status $code"
grep -qi '^content-type: text/plain' "$hdr" || fail "bad name content-type: $(cat "$hdr")"
printf 'bad name\n' | cmp -s - "$body" || fail "bad name body was $(cat "$body")"
docker exec "$name" test ! -e /opt/data/icons/Example.COM.png
docker exec "$name" test ! -e /opt/data/miss/Example.COM
code=$(curl -sS --max-time 10 --path-as-is -o /dev/null -w '%{http_code}' "$base/example.com.")
test "$code" = "400" || fail "trailing dot status $code"

code=$(curl -sS --max-time 10 -D "$hdr" -o "$body" -w '%{http_code}' "$base/")
test "$code" = "400" || fail "root status $code $(cat "$hdr")"
grep -qi '^content-type: text/html; charset=utf-8' "$hdr" || fail "root content-type: $(cat "$hdr")"
grep -qi '^cache-control: no-store' "$hdr" || fail "root cache-control: $(cat "$hdr")"
grep -F 'This service is for use with isthisyou.org Internet Profile services only.' "$body" >/dev/null \
	|| fail "root body was $(head -c 400 "$body")"
# curl -X HEAD still waits for Content-Length bytes. -I sends HEAD and does not.
curl -sS -I --max-time 10 -D "$hdr" -o /dev/null "$base/" || fail "root head request failed"
grep -qi '^HTTP/.* 400' "$hdr" || fail "root head status: $(cat "$hdr")"
grep -qi '^content-type: text/html; charset=utf-8' "$hdr" || fail "root head content-type: $(cat "$hdr")"
grep -qi '^cache-control: no-store' "$hdr" || fail "root head cache-control: $(cat "$hdr")"
code=$(curl -sS --max-time 10 -D "$hdr" -o "$body" -w '%{http_code}' "$base/linkedin.com/")
test "$code" = "400" || fail "slash name status $code"
printf 'bad name\n' | cmp -s - "$body" || fail "slash name body was $(cat "$body")"
code=$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' -H 'Referer: https://evil.example/page' "$base/")
test "$code" = "403" || fail "root foreign referer status $code"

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

code=$(curl -sS --max-time 90 -D "$hdr" -o "$body" -w '%{http_code}' "$base/google.com")
test "$code" = "200" || fail "google.com status $code"
grep -qi '^content-type: image/png' "$hdr" || fail "google.com content-type: $(cat "$hdr")"
python3 - "$body" <<'PY'
import sys
from PIL import Image
image = Image.open(sys.argv[1])
image.load()
box = image.getchannel("A").getbbox()
if image.format != "PNG" or image.size != (128, 128) or box is None:
    raise SystemExit(f"google.com image is {image.format} {image.size} bbox {box}")
width, height = box[2] - box[0], box[3] - box[1]
if width < 96 or height < 96:
    raise SystemExit(f"google.com visible area is {width}x{height}, which does not fill the canvas")
PY
docker exec "$name" test -s /opt/data/icons/google.com.png

code=$(curl -sS --max-time 90 -D "$hdr" -o "$body" -w '%{http_code}' "$base/gmail.com")
test "$code" = "200" || fail "gmail.com status $code"
grep -qi '^content-type: image/png' "$hdr" || fail "gmail.com content-type: $(cat "$hdr")"
python3 - "$body" <<'PY'
import sys
from PIL import Image
image = Image.open(sys.argv[1])
image.load()
if image.format != "PNG" or image.size != (128, 128):
    raise SystemExit(f"gmail.com image is {image.format} {image.size}")
PY
docker exec "$name" test -s /opt/data/icons/gmail.com.png
docker exec "$name" test ! -e /opt/data/icons/mail.google.com.png

docker exec -i -e PYTHONPATH=/usr/local/python "$name" python3 - < tests/check_carried.py \
	|| fail "carried icon check failed"

code=$(curl -sS --max-time 90 -D "$hdr" -o "$body" -w '%{http_code}' "$base/linkedin.com")
test "$code" = "200" || fail "linkedin.com status $code $(cat "$hdr")"
grep -qi '^content-type: image/png' "$hdr" || fail "linkedin.com content-type: $(cat "$hdr")"
grep -qi '^cache-control: max-age=86400' "$hdr" || fail "linkedin.com cache-control: $(cat "$hdr")"
cmp -s "$body" "$data/default-icon.png" && fail "linkedin.com returned the globe"
docker exec "$name" test -s /opt/data/icons/linkedin.com.png
docker exec "$name" test ! -e /opt/data/miss/linkedin.com
python3 - "$body" <<'PY'
import sys
from PIL import Image
image = Image.open(sys.argv[1])
image.load()
if image.format != "PNG" or image.size != (128, 128):
    raise SystemExit(f"linkedin.com image is {image.format} {image.size}")
PY

code=$(curl -sS --max-time 90 -D "$hdr" -o "$body" -w '%{http_code}' "$base/www.linkedin.com")
test "$code" = "200" || fail "www.linkedin.com status $code $(cat "$hdr")"
grep -qi '^content-type: image/png' "$hdr" || fail "www.linkedin.com content-type: $(cat "$hdr")"
cmp -s "$body" "$data/default-icon.png" && fail "www.linkedin.com returned the globe"
docker exec "$name" test -s /opt/data/icons/www.linkedin.com.png
docker exec "$name" test ! -e /opt/data/miss/www.linkedin.com

echo "functional tests passed"
