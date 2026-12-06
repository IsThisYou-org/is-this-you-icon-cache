# is-this-you-icon-cache

Serves `https://icons.isthisyou.org/<domain>`: one site's icon as a 128×128 PNG, cached on disk.

Callers are the Is this you phone app, the isthisyou.org Internet Profile pages, Internet Profile Search (`<img src="https://icons.isthisyou.org/example.com">`), and the browser extension. The container speaks HTTP only. TLS stops at the shedder in front.

## Request

The path is a single DNS name the caller has already normalised:

- lowercase
- punycode (A-labels), not Unicode
- valid LDH (letters, digits, hyphens)
- no trailing dot

`Example.COM`, Unicode, a trailing dot, and `..` are **400**. The trailing dot is not treated as optional.

| Status | Body | `Cache-Control` |
| --- | --- | --- |
| 200 | `image/png`, 128×128 | `max-age=86400` |
| 404 | no icon | `max-age=3600` |
| 503 | temporary failure | `no-store` |
| 400 | bad name | `no-store` |
| 403 | Referer not allowed | `no-store` |
| 429 | more than about 10 requests/second from this IP | `no-store` |

`X-Cache` is `HIT` when nginx served a file already on disk, and `MISS` when the app did the lookup.

## Referer and rate limit

nginx allows a request when the Referer is any of:

- absent
- an `http` or `https` page on `isthisyou.org` or a subdomain
- any `moz-extension://` origin
- a Chrome extension origin listed in `CHROME_EXTENSION_ORIGIN`

Anything else is **403**, including a cache hit. The rate limit is the real abuse control: **10 requests/second per TCP peer, burst 20**.

## How an icon is chosen

Stop at the first success.

1. **URI record** (RFC 7553) at `_icon.<domain>`, via the Is this you JSON DNS API. Query string `name` and `type`, as in the [json-doh-proxy OpenAPI spec](https://github.com/james-stevens/json-doh-proxy/blob/master/openapi.yaml). Default endpoint `https://api.isthisyou.org/?name=_icon.example.com&type=URI`. Set `DNS_API_BASE` to that endpoint; for a stock proxy use `http://<host>/resolv`. The answer is used as returned (no local DNSSEC check). An HTTPS target wins over the site itself, lowest priority first, then highest weight. The API currently rejects underscores in names, so a 400 `'name' parameter is not a valid FQDN` is resolved again with the system resolver. Point the container at the Is this you resolvers with `--dns` so Handshake names work there too.
2. **The site itself**, over HTTPS: `https://<domain>/`, then `<link rel="icon">` and `apple-touch-icon`, then `https://<domain>/apple-touch-icon.png`, then `https://<domain>/favicon.ico`. The largest image Pillow can open is kept. SVG is skipped. An ICO contributes its largest frame. No Google or DuckDuckGo favicon service.

Fetches wait at most 5 seconds, follow at most 3 redirects, and stop at 1 MiB. Only public addresses are connected to, including after redirects. A `cf-mitigated: challenge` header, or an HTTP 403, 429, or 503, is a block: the body is not parsed, and the lookup is a miss. A timeout or other network error is **503** and is not stored. **404** is only when every step was a definite miss or a block.

The PNG keeps the icon's aspect ratio and pads the rest with transparency.

## Cache

Both directories live under `/opt/data` (bind-mount this).

| Path | Meaning | Kept |
| --- | --- | --- |
| `/opt/data/icons/<domain>.png` | icon | 30 days |
| `/opt/data/miss/<domain>` | empty miss marker | 1 day |

nginx serves either file itself. A miss marker is returned as 404. A daily cron job deletes expired files:

```
find /opt/data/icons -type f -mtime +29 -delete
find /opt/data/miss -type f -mtime +0 -delete
```

`+29` and `+0` are whole days rounded down, so those are 30 days and 1 day.

## Run

```bash
docker run --read-only \
  --tmpfs /dev/shm:rw,nosuid,nodev,size=64m \
  -v /srv/icon-cache:/opt/data \
  --dns 192.0.2.53 \
  -p 80:80 \
  -e CHROME_EXTENSION_ORIGIN=chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa \
  jamesstevens/is-this-you-icon-cache
```

Replace `192.0.2.53` with the Is this you resolver. The image listens on port 80. The root filesystem is read-only; the process writes only to `/opt/data` and the `/dev/shm` tmpfs (`/tmp` and `/run` point there).

`CHROME_EXTENSION_ORIGIN` is optional. One or more `chrome-extension://` origins (32 characters, `a`–`p`), separated by commas. An empty value allows no Chrome extension.

| Variable | Default | Effect |
| --- | --- | --- |
| `DNS_API_BASE` | `https://api.isthisyou.org/` | JSON DNS API endpoint. The `name` and `type` query parameters are added to this URL. |
| `CHROME_EXTENSION_ORIGIN` | empty | Chrome extension origins allowed by the Referer check. |
| `SYSLOG_SERVER` | empty | Send syslog to this host. |
| `SYSLOG_STDOUT` | empty | When `Y`, and `SYSLOG_SERVER` is unset, write syslog to stdout. |

Otherwise syslog is `/opt/data/log/syslog`. Lookups are not logged. nginx access logging is off. Errors go to syslog.

The build id is `/usr/local/etc/build.txt`.

## Build

`build.txt` is generated at build time and is not in git.

```bash
./dkmk
```

That writes `build.txt` from `date +%Y%m%d.%H%M` and builds `jamesstevens/is-this-you-icon-cache`.

## Tests

```bash
python3 -m pip install -r requirements-dev.txt
ruff check
python3 -m yapf --diff --recursive python tests
python3 -m pytest
python3 -m openapi_spec_validator openapi.yaml
```

GitHub Actions also builds the image and checks a running container: a real domain returns a 128×128 PNG, a name that does not exist returns 404 and a miss marker, a bad name returns 400, a foreign Referer returns 403, and the second request is served from disk.
