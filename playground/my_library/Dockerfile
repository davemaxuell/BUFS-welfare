# The browser, its display and the sign-in window are e-Class's, so build that image first.
FROM bufs-eclass:2
USER root
# The same name, so the library's rules replace e-Class's.
COPY policy.json /etc/chromium/policies/managed/eclass.json
COPY __init__.py shapes.py site.py window.py worker.py /app/my_library/
USER portal
CMD ["timeout", "--kill-after=8s", "3600s", "python", "-u", "-m", "my_library.worker"]
