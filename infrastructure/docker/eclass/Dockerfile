# docker build --tag bufs-eclass:4 --file infrastructure/docker/eclass/Dockerfile app
FROM bufs-browser:1
USER root
COPY features/eclass/container/policy.json /etc/chromium/policies/managed/eclass.json
COPY features/eclass/container/ /srv/app/features/eclass/container/
USER portal
# Expire the container independently if the web worker ever disappears.
CMD ["timeout", "--kill-after=8s", "3600s", "python", "-u", "-m", "app.features.eclass.container.worker"]
