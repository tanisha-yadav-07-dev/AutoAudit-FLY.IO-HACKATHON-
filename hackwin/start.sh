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
# The web process receives only an explicit allowlist. Unused Fly secrets (including
# legacy passwords and infrastructure credentials) are not inherited by Python.
exec setpriv --reuid=pwuser --regid=pwuser --init-groups env -i \
  PATH="$PATH" HOME=/home/pwuser \
  HW_BIND="${HW_BIND:-0.0.0.0}" PORT="${PORT:-8080}" \
  HW_ALLOWED_HOSTS="${HW_ALLOWED_HOSTS:-}" HW_SESSION_KEY="${HW_SESSION_KEY:-}" \
  HW_TURNSTILE_SITE_KEY="${HW_TURNSTILE_SITE_KEY:-}" \
  HW_TURNSTILE_SECRET_KEY="${HW_TURNSTILE_SECRET_KEY:-}" \
  GOOGLE_CLIENT_ID="${GOOGLE_CLIENT_ID:-}" GOOGLE_CLIENT_SECRET="${GOOGLE_CLIENT_SECRET:-}" \
  GOOGLE_REDIRECT_URI="${GOOGLE_REDIRECT_URI:-}" HW_GOOGLE_OWNER_EMAIL="${HW_GOOGLE_OWNER_EMAIL:-}" \
  VAULT_KEY="${VAULT_KEY:-}" VAULT_PATH=/data/private/vault.enc \
  LLM="${LLM:-}" MODEL="${MODEL:-}" \
  SPRITES_API_TOKEN="${SPRITES_API_TOKEN:-}" \
  SPRITES_TESTER_TEMPLATE="${SPRITES_TESTER_TEMPLATE:-}" \
  SPRITES_TESTER_CHECKPOINT="${SPRITES_TESTER_CHECKPOINT:-}" \
  SPRITES_BUILDER_SPRITE="${SPRITES_BUILDER_SPRITE:-}" \
  SPRITES_WORKER_SHARED_TOKEN="${SPRITES_WORKER_SHARED_TOKEN:-}" \
  BRAIN_PATH=/data/private/brain.db WORKSPACE=/data/workspace \
  RUNNER_SOCKET=/run/hw-runner.sock python /app/web.py
