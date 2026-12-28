# docker build --tag bufs-portal:12 --file infrastructure/docker/student_portal/Dockerfile app
FROM python:3.12-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium chromium-l10n xvfb x11vnc socat fonts-noto-cjk ca-certificates \
    && find /usr/lib/chromium/locales -type f ! -name ko.pak ! -name en-US.pak -delete \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --user-group --no-create-home --home-dir /tmp/profile portal
WORKDIR /srv
COPY features/student_portal/container/requirements.txt .
# pypdf joins the sheets of a printed document. Only the container needs it.
RUN pip install --disable-pip-version-check --no-cache-dir -r requirements.txt pypdf==6.9.2
COPY features/student_portal/container/policy.json /etc/chromium/policies/managed/portal.json
COPY features/student_portal/container/ /srv/app/features/student_portal/container/
COPY core/sessions/failures.py /srv/app/core/sessions/
COPY core/personal_data.py /srv/app/core/
USER portal
ENV DISPLAY=:71 HOME=/tmp/profile PYTHONDONTWRITEBYTECODE=1
# Expire the container independently if the web worker ever disappears.
CMD ["timeout", "--kill-after=8s", "3600s", "python", "-u", "-m", "app.features.student_portal.container.worker", "--live"]
