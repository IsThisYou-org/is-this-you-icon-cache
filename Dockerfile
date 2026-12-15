FROM alpine:3.24 AS carried

RUN apk update
RUN apk upgrade
RUN apk add python3 py3-pillow ca-certificates
RUN rm -rf /var/cache/apk/*

# Carried fallback icons. A failed download fails this stage.
# LinkedIn's logo is LinkedIn's artwork and is not covered by the MIT licence.
COPY python/images.py python/names.py python/prepare_carried.py /usr/local/python/
COPY etc/carried.txt /usr/local/etc/carried.txt
RUN mkdir -p /usr/local/share/icon-cache/carried \
	&& PYTHONPATH=/usr/local/python python3 -m prepare_carried \
		/usr/local/etc/carried.txt /usr/local/share/icon-cache/carried \
	&& chmod 755 /usr/local/share/icon-cache/carried \
	&& chmod 644 /usr/local/share/icon-cache/carried/*.png

FROM alpine:3.24

RUN apk update
RUN apk upgrade

RUN rm -rf /tmp /run
RUN ln -s /dev/shm /tmp
RUN ln -s /dev/shm /run

RUN apk add nginx ca-certificates su-exec
RUN rm -rf /var/lib/nginx/logs /var/lib/nginx/tmp /var/log/nginx
RUN mkdir -p /var/lib/nginx /var/log
RUN ln -s /dev/shm /var/lib/nginx/logs
RUN ln -s /dev/shm /var/lib/nginx/tmp
RUN ln -s /dev/shm /var/log/nginx
RUN apk add python3 py3-gunicorn py3-pillow

RUN rm -f /var/cache/apk/*
RUN mkdir -p /etc/crontabs /usr/local/etc

ENV PYTHONDONTWRITEBYTECODE=1

COPY etc/nginx.conf /etc/nginx/nginx.conf
COPY etc/crontab /etc/crontabs/root
COPY etc/inittab /etc/inittab
COPY bin/ /usr/local/bin/
RUN chmod 755 /usr/local/bin/start_up /usr/local/bin/start_syslog \
	/usr/local/bin/start_nginx /usr/local/bin/start_gunicorn /usr/local/bin/start_cron

COPY python/ /usr/local/python/
RUN python3 -m compileall -q /usr/local/python
RUN mkdir -p /usr/local/share/icon-cache \
	&& PYTHONPATH=/usr/local/python python3 -c 'from defaulticon import write_default_icon; write_default_icon("/usr/local/share/icon-cache/default-icon.png")' \
	&& chmod 644 /usr/local/share/icon-cache/default-icon.png

COPY --from=carried /usr/local/share/icon-cache/carried /usr/local/share/icon-cache/carried
RUN chmod 755 /usr/local/share/icon-cache/carried \
	&& chmod 644 /usr/local/share/icon-cache/carried/*.png

COPY build.txt /usr/local/etc/build.txt
CMD ["/usr/local/bin/start_up"]
