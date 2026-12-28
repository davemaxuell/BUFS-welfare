# docker build --tag bufs-library:3 --file infrastructure/docker/library/Dockerfile app
FROM bufs-browser:1
USER root
COPY features/library/container/policy.json /etc/chromium/policies/managed/library.json
COPY features/library/container/ /srv/app/features/library/container/
USER portal
# Expire the container independently if the web worker ever disappears.
CMD ["timeout", "--kill-after=8s", "3600s", "python", "-u", "-m", "app.features.library.container.worker"]
