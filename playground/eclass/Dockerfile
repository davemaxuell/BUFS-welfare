FROM python:3.12-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium xvfb x11vnc socat fonts-noto-cjk ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --user-group --no-create-home --home-dir /tmp/profile portal
WORKDIR /app
COPY requirements.txt .
RUN pip install --disable-pip-version-check --no-cache-dir -r requirements.txt
COPY policy.json /etc/chromium/policies/managed/eclass.json
COPY __init__.py shapes.py markup.py own.py site.py inside.py window.py worker.py /app/eclass/
USER portal
ENV DISPLAY=:71 HOME=/tmp/profile PYTHONDONTWRITEBYTECODE=1
# Expire the container independently if the web worker ever disappears.
CMD ["timeout", "--kill-after=8s", "3600s", "python", "-u", "-m", "eclass.worker"]
