#!/usr/bin/env bash
# Run the proxy directly with Python 3 (no Docker). Stdlib only, no pip installs.
# Needs: python3 and openssl on the box, and a free TCP port 8883 (>1024, no root).
set -euo pipefail
cd "$(dirname "$0")"

# Generate the self-signed test cert once.
if [ ! -f certs/server.crt ]; then
  mkdir -p certs
  ./gen-cert.sh
fi
mkdir -p logs

export CERT="${CERT:-./certs/server.crt}"
export KEY="${KEY:-./certs/server.key}"
export LOGFILE="${LOGFILE:-./logs/mqtt.log}"
export LISTEN_PORT="${LISTEN_PORT:-8883}"
export UPSTREAM_HOST="${UPSTREAM_HOST:-105.28.123.126}"
export UPSTREAM_PORT="${UPSTREAM_PORT:-8883}"
export UPSTREAM_SNI="${UPSTREAM_SNI:-mqtt.trintel.co.za}"
export NO_UPSTREAM="${NO_UPSTREAM:-0}"

echo "Running proxy on :$LISTEN_PORT  ->  $UPSTREAM_HOST:$UPSTREAM_PORT (forward=$([ "$NO_UPSTREAM" = 1 ] && echo off || echo on))"
echo "Logging to $LOGFILE   (Ctrl-C to stop)"
exec python3 -u proxy.py
