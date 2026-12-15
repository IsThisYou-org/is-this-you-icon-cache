# is-this-you-icon-cache

Serves a site's icon as a 128×128 PNG.

```
https://icons.isthisyou.org/<domain>
```

The phone app, the Internet Profile pages, Internet Profile Search (`<img src="https://icons.isthisyou.org/example.com">`) and the browser extension all use that URL. The container speaks HTTP. TLS ends at the shedder in front.

Image: `jamesstevens/is-this-you-icon-cache`.

## Request

The path is one DNS name. The caller has already normalised it: lowercase, punycode (A-labels), a valid LDH name, no trailing dot. A trailing dot is a 400. It is not looked up. A request for `/` has no name. That response is 400 and the body is an HTML page: "This service is for use with isthisyou.org Internet Profile services only." Any other path that is not a normalised name is 400 with the text `bad name`.

| Status | Body | `Cache-Control` |
| --- | --- | --- |
| 200 | 128×128 `image/png` | `max-age=86400` |
| 404 | generic 128×128 `image/png` | `max-age=3600` |
| 503 | temporary failure | `no-store` (not stored here either) |
| 400 | HTML page for `/`; otherwise the text `bad name` | `no-store` |
| 403 | Referer not allowed | |
| 429 | more than about 10 requests/second from one IP | `no-store` |

`GET` and `HEAD` are the same, apart from the body.

## Referer and rate limit

nginx allows a request when the Referer is any of:

- missing
- an `http` or `https` page on `REFERER_DOMAIN` or a subdomain (default `isthisyou.org`)
- any `moz-extension://` origin
- the Chrome extension origin in `CHROME_EXTENSION_ORIGIN` (`chrome-extension://` plus 32 characters `a`–`p`)

Anything else is 403, including a cache hit.

Each client IP is limited to 10 requests per second with a burst of 10.

Lookups are not logged. nginx `access_log` is off. The application does not log the name it was asked for. Errors go to syslog.

## Where the icon comes from

Stop at the first icon.

1. **URI record** (RFC 7553) at `_icon.<domain>`. The service calls the Is this you JSON DNS API:

   `GET {JSON_DNS_API}resolv?name=_icon.<domain>&type=URI&raw=1`

   That path and those parameters are the lookup in the [json-doh-proxy OpenAPI spec](https://github.com/james-stevens/json-doh-proxy/blob/master/openapi.yaml). `raw=1` asks for base64 wire RDATA (priority, weight, target). DNSSEC is not checked here; the answer is accepted.

   HTTPS targets are tried lowest priority first, then highest weight. The site is not scraped when a URI target was present. `http` targets are ignored. If every HTTPS target is a definite miss or a block, the record did not supply an icon.

2. **The site itself**, when there is no HTTPS URI target. Fetch `https://<domain>/` and stop at `</head>`. Read `<link rel="icon">`, `shortcut icon`, `apple-touch-icon`, `<meta itemprop="image">`, and `<link rel="manifest">` from that prefix. A manifest contributes each `src` in its `icons` array. `purpose` is a space-separated list; a missing purpose means `any`. Icons that include `any` are used. An icon that is only `monochrome` is not. An icon that is only `maskable` is used when the manifest has no usable `any` icon. `sizes` then decides which of the chosen icons are fetched when there are more than will be requested; it is not treated as the real image size. Relative URLs in the page are resolved against the page. Relative icon URLs in the manifest are resolved against the manifest. Then try `https://<domain>/apple-touch-icon.png` and `https://<domain>/favicon.ico`.

   `www.example.com` and `example.com` are the same host. A redirect between them is followed as a same-host redirect. The page's icons are used at once, and `/apple-touch-icon.png` and `/favicon.ico` are tried on the host the page landed on.

   If the homepage's first response redirects to some other host, that host is a fallback. Its page, when the fetch lands on a page there, its manifest, and its `/apple-touch-icon.png` and `/favicon.ico` are tried only when this host produced no icon. An icon from this host is kept even when it is smaller. This is one hop. The homepage fetch does not follow a second redirect to yet another host, and it does not repeat the search from the second host. The icon is stored under the name that was asked for.

   Within one host, keep the largest image Pillow can open.

3. **A carried icon**, when the steps above were a definite miss or a block and this image carries an icon for the name. The list is `etc/carried.txt`. The image build downloads each file, checks its sha256, and scales it to fit 128×128, keeping the aspect ratio. Any leftover margin is transparent. The source files are not in this repository. A carried icon is a normal icon: HTTP 200, `image/png`, cached under `/opt/data/icons` for 30 days. `www.<domain>` uses the same carried file as `<domain>`.

   A timeout or other network error stays 503 and does not use a carried icon.

   | Domain | Artwork |
   | --- | --- |
   | `linkedin.com` | LinkedIn's blue In logo, `in-logo/LI-In-Bug.png` from LinkedIn's published `in-logo.zip`, including the registered-trademark mark. The build downloads `https://content.linkedin.com/content/dam/me/business/en-us/amp/xbu/linkedin-revised-brand-guidelines/logos/in-logo.zip`. |

   That logo is LinkedIn's artwork. The MIT licence covers the code in this repository and does not cover the logo.

   To carry another site, add one line to `etc/carried.txt`: the bare domain, the sha256 of the downloaded bytes, the `https` URL, and the path of the image inside the zip, or `-` when the URL is the image itself. Rebuild the image.

There is no Google or DuckDuckGo favicon fetch.

Fetches are HTTPS only, with a 5 second budget, at most 3 redirects, and at most 1 MB. A homepage is not a failure when the prefix reaches 1 MB: the bytes already read are parsed. An icon or a manifest over 1 MB is discarded. The manifest fetch and the extra host use those same limits. Before each connection, including after a redirect, the resolved addresses are checked. A private, loopback, link-local or other non-public address is refused. The connection goes to an address that passed that check. An icon URL itself may still follow redirects, up to 3, including more than one change of host. Only the homepage search is limited to one cross-host hop.

SVG is skipped. An ICO contributes its largest frame. The output is always 128×128. The chosen icon is scaled to fill the canvas, keeping its aspect ratio, with LANCZOS: larger than the canvas is scaled down, smaller is scaled up. Any leftover margin is transparent.

A `cf-mitigated: challenge` header, or an HTTP 403, 429 or 503 from the origin, is a block. That body is not parsed. A block is a miss unless a carried icon applies, in which case the carried icon is cached as a normal icon. Timeouts and other network errors are 503 and are not cached. 404 is returned when every step was a definite miss or a block and the image carries no icon for that name.

These fetches use the system resolver. Handshake names resolve only when `--dns` points at a resolver with Handshake support (for example the Is this you resolvers). With an ordinary ICANN-only resolver, Handshake domains do not resolve. The URI lookup does not use that resolver; it uses the JSON DNS API, which answers for both ICANN and Handshake names.

The public API at `https://api.isthisyou.org/` currently answers the same query parameters on `GET /` and returns 404 for `/resolv`. It also rejects a name that contains an underscore, so `_icon.<domain>` is not a valid query there yet. A 4xx from the API counts as no URI record, and the service uses the site's own icons.

## Cache

| Path | What | Kept |
| --- | --- | --- |
| `/opt/data/icons/<domain>.png` | the PNG | 30 days |
| `/opt/data/miss/<domain>` | empty miss marker | 1 day |

nginx serves a stored PNG with `try_files`. A miss marker becomes a 404, so the application is not called again. The 404 body is not the empty marker. nginx `error_page 404` serves a built-in 128×128 PNG (a neutral globe drawn for this service) with `Content-Type: image/png`. That applies both when the marker is already on disk and when the application returns 404. `Cache-Control` stays `max-age=3600`. 400 and 503 are unchanged and are not images. A daily cron deletes expired files:

```
find /opt/data/icons -type f -mtime +30 -delete
find /opt/data/miss -type f -mtime +1 -delete
```

## Run

The root filesystem is read-only. `/tmp` and `/run` are symlinks to `/dev/shm`. The process writes only to `/opt/data` and that tmpfs.

```bash
mkdir -p data
docker run --rm --read-only \
  --name is-this-you-icon-cache \
  --tmpfs /dev/shm:rw,noexec,nosuid,size=64m \
  -v "$(pwd)/data:/opt/data" \
  --dns <is-this-you-resolver> \
  -p 80:80 \
  -e CHROME_EXTENSION_ORIGIN=chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa \
  jamesstevens/is-this-you-icon-cache
```

`--dns` has to be a resolver with Handshake support, such as the Is this you resolvers. An ordinary ICANN-only resolver will not resolve Handshake names.

To watch syslog on the console instead of `/opt/data/logs/messages`:

```bash
docker run --rm --read-only \
  --name is-this-you-icon-cache \
  --tmpfs /dev/shm:rw,noexec,nosuid,size=64m \
  -v "$(pwd)/data:/opt/data" \
  --dns <is-this-you-resolver> \
  -e SYSLOG_STDOUT=Y \
  -p 80:80 \
  jamesstevens/is-this-you-icon-cache
```

## Environment

| Variable | Default | |
| --- | --- | --- |
| `JSON_DNS_API` | `https://api.isthisyou.org/` | Base URL of the JSON DNS API. The lookup path `/resolv` is appended. |
| `REFERER_DOMAIN` | `isthisyou.org` | One DNS name. Pages on that name and its subdomains may send a Referer. |
| `CHROME_EXTENSION_ORIGIN` | empty | One `chrome-extension://` origin allowed to embed icons. |
| `SYSLOG_SERVER` | empty | Forward syslog to this host. |
| `SYSLOG_STDOUT` | empty | `Y` writes syslog to stdout. Ignored when `SYSLOG_SERVER` is set. |

When neither syslog variable is set, logs go to `/opt/data/logs/messages`.

## Build

`./dkmk` writes `build.txt` from `date +%Y%m%d.%H%M` and builds the local image `is-this-you-icon-cache`. `build.txt` is not committed. The image is Alpine 3.24. Python comes from Alpine `py3-*` packages.

The HTTP API is described in `openapi.yaml`.
