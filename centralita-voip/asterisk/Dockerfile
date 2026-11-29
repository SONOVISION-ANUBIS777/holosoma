FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        asterisk \
        asterisk-core-sounds-es-wav \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

COPY conf/pjsip.conf conf/extensions.conf conf/rtp.conf conf/modules.conf conf/manager.conf /etc/asterisk/

EXPOSE 5060/udp 5038/tcp 10000-20000/udp

CMD ["asterisk", "-f", "-vv"]
