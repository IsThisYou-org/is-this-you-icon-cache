# is-this-you-icon-cache

A site's icon as a 128×128 PNG, from `http://<this-container>/<domain>`.

Public name: `https://icons.isthisyou.org/<domain>`. TLS ends at the shedder in front. This image is HTTP only.

Used by the Is this you phone app, Internet Profile pages, Internet Profile Search and the browser extension.

An icon is cached under `/opt/data/icons` for 30 days. A miss is an empty file under `/opt/data/miss` for 1 day. nginx serves a hit from disk. A miss stays 404, and the body is a built-in 128×128 PNG. The application runs only when neither file is present.

The name must already be lowercase punycode, a valid LDH name, with no trailing dot. `/` is 400 with an HTML page: "This service is for use with isthisyou.org Internet Profile services only." Any other path that is not a normalised name is 400 with the text `bad name`.

The Referer must be missing, a page on `REFERER_DOMAIN` or a subdomain (default `isthisyou.org`), any `moz-extension://` origin, or `CHROME_EXTENSION_ORIGIN`. Each client IP is limited to about 10 requests per second.

Lookup order: an HTTPS URI record at `_icon.<domain>` from the JSON DNS API (`JSON_DNS_API`, default `https://api.isthisyou.org/`), then the site's own icons, then an icon carried in the image. `www.<domain>` uses the same carried icon as `<domain>`. The carried LinkedIn icon is LinkedIn's blue In logo, including the registered-trademark mark. That logo is LinkedIn's artwork and is not covered by the MIT licence. Point `--dns` at the Is this you resolver so Handshake names resolve.

Logs go to syslog. Set `SYSLOG_STDOUT=Y` to see them on the console, or `SYSLOG_SERVER` to forward them. Lookups are not logged.

```bash
mkdir -p data
docker run --rm --read-only \
  --name is-this-you-icon-cache \
  --tmpfs /dev/shm:rw,noexec,nosuid,size=64m \
  -v "$(pwd)/data:/opt/data" \
  --dns <is-this-you-resolver> \
  -p 80:80 \
  jamesstevens/is-this-you-icon-cache
```

Source: [IsThisYou-org/is-this-you-icon-cache](https://github.com/IsThisYou-org/is-this-you-icon-cache).
