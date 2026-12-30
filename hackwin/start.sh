#!/bin/sh
set -eu
mkdir -p /data/private /data/workspace /run
chown -R pwuser:pwuser /data/private /data/workspace
chmod 700 /data/private
chmod 755 /data /data/workspace
find /data/workspace -mindepth 1 -maxdepth 1 -type d -exec chmod 700 {} +
rm -f /run/hw-runner.sock
# The narrow root supervisor receives no Fly secrets; it can only start/stop fixed app.py jobs.
/usr/bin/env -i PATH="$PATH" HOME=/root WORKSPACE=/data/workspace RUNNER_SOCKET=/run/hw-runner.sock \
  python /app/runner.py &
RUNNER_PID=$!
for _ in $(seq 1 50); do
  if [ -S /run/hw-runner.sock ] && kill -0 "$RUNNER_PID" 2>/dev/null; then break; fi
  sleep 0.1
done
if [ ! -S /run/hw-runner.sock ] || ! kill -0 "$RUNNER_PID" 2>/dev/null; then
  kill "$RUNNER_PID" 2>/dev/null || true
  echo "isolated runner failed to start" >&2
  exit 1
fi
cd /data/private
exec setpriv --reuid=pwuser --regid=pwuser --init-groups env HOME=/home/pwuser \
  VAULT_PATH=/data/private/vault.enc BRAIN_PATH=/data/private/brain.db \
  WORKSPACE=/data/workspace RUNNER_SOCKET=/run/hw-runner.sock python /app/web.py
