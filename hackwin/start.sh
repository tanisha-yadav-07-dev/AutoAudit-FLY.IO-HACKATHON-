#!/bin/sh
set -eu
# Public landing only. Workspace APIs and the legacy owner console are not started.
# Run as the unprivileged application account; no Fly secrets are needed to render the page.
exec setpriv --reuid=pwuser --regid=pwuser --init-groups env HOME=/home/pwuser \
  python /app/public.py
