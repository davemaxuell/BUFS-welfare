#!/bin/sh
# Keep all saved state on one persistent disk. Never start the paid jobs on a misconfigured service.
set -eu
umask 077

if ! mountpoint -q /app/data; then
    echo 'Mount a persistent volume at /app/data before starting the service.' >&2
    exit 1
fi
if [ -z "${BUFS_PUBLIC_ORIGIN:-}" ]; then
    : "${RAILWAY_PUBLIC_DOMAIN:?Generate a Railway domain or set BUFS_PUBLIC_ORIGIN}"
    export BUFS_PUBLIC_ORIGIN="https://${RAILWAY_PUBLIC_DOMAIN}"
fi
if [ -z "${GOOGLE_API_KEY:-}" ] && [ -z "${GEMINI_API_KEY:-}" ]; then
    echo 'Set GOOGLE_API_KEY in the service variables.' >&2
    exit 1
fi
# Without BUFS_STAGING_PASSWORD the site works as well. Then nobody can turn on developer mode.

# Railway mounts a fresh volume as root. Only its top directory needs a new owner.
unset NOTICES_HOME CALENDAR_HOME
chown staging:staging /app/data
exec setpriv --reuid=staging --regid=staging --init-groups --no-new-privs \
    python -m app.main --sample-records --own-chrome --workers 1
