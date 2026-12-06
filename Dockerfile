FROM alpine:3.24

RUN apk update \
    && apk upgrade \
    && rm -rf /tmp /run \
    && ln -s /dev/shm /tmp \
    && ln -s /dev/shm /run

RUN apk add --no-cache \
        ca-certificates \
        nginx \
        python3 \
        py3-dnspython \
        py3-gunicorn \
        py3-pillow \
        su-exec \
    && rm -rf /var/lib/nginx/tmp /var/log/nginx \
    && mkdir -p /var/lib/nginx /usr/local/etc /opt/data \
    && ln -s /dev/shm /var/lib/nginx/tmp \
    && ln -s /dev/shm /var/log/nginx

COPY etc/nginx.conf.template /usr/local/etc/nginx.conf.template
COPY etc/crontab /etc/crontabs/root
COPY etc/inittab /etc/inittab

COPY bin/ /usr/local/bin/
RUN chmod 755 /usr/local/bin/*

COPY python/ /usr/local/python/
RUN python3 -m compileall /usr/local/python

COPY build.txt /usr/local/etc/build.txt

ENV DNS_API_BASE=https://api.isthisyou.org/ \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

CMD ["/usr/local/bin/start_up"]
