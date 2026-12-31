#!/bin/sh
set -eu
mkdir -p /data/private /data/workspace
chown -R pwuser:pwuser /data/private /data/workspace
chmod 700 /data/private
chmod 755 /data /data/workspace
find /data/workspace -mindepth 1 -maxdepth 1 -type d -exec chmod 700 {} +
cd /data/private
exec setpriv --reuid=pwuser --regid=pwuser --init-groups env HOME=/home/pwuser \
  VAULT_PATH=/data/private/vault.enc BRAIN_PATH=/data/private/brain.db \
  WORKSPACE=/data/workspace python /app/web.py
