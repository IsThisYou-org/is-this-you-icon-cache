# is-this-you-icon-cache

HTTP cache of a site icon as a 128×128 PNG. `GET /example.com` returns `image/png`.

The container is HTTP only. Mount a data directory, keep the root filesystem read-only, and point DNS at the Is this you resolvers so Handshake names resolve.

```bash
docker run --read-only \
  --tmpfs /dev/shm:rw,nosuid,nodev,size=64m \
  -v /srv/icon-cache:/opt/data \
  --dns 192.0.2.53 \
  -p 80:80 \
  jamesstevens/is-this-you-icon-cache
```

Icons are stored in `/opt/data/icons` for 30 days. Misses are empty files in `/opt/data/miss` for 1 day. Optional environment: `DNS_API_BASE`, `CHROME_EXTENSION_ORIGIN`, `SYSLOG_SERVER`, `SYSLOG_STDOUT=Y`.
