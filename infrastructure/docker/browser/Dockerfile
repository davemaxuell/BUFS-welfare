# The browser, its display and the unprivileged user that e-Class and the library share. Build it before their images.
# docker build --tag bufs-browser:1 --file infrastructure/docker/browser/Dockerfile app
FROM python:3.12-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium xvfb x11vnc socat fonts-noto-cjk ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --user-group --no-create-home --home-dir /tmp/profile portal
WORKDIR /srv
COPY core/browser/container/requirements.txt .
RUN pip install --disable-pip-version-check --no-cache-dir -r requirements.txt
COPY core/browser/container/ /srv/app/core/browser/container/
USER portal
ENV DISPLAY=:71 HOME=/tmp/profile PYTHONDONTWRITEBYTECODE=1
