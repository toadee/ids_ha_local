#!/usr/bin/env bash
# Plaintext MQTT intercept on port 1883 (the port the IDS module actually dials).
# Listens UNENCRYPTED, still forwards up to the real Trintel broker over TLS (8883).
# No cert needed. Run this alongside run-local.sh (which handles 8883/TLS).
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p logs

export LISTEN_TLS="0"
export LISTEN_PORT="${LISTEN_PORT:-1883}"
export LOGFILE="${LOGFILE:-./logs/mqtt-1883.log}"
export UPSTREAM_HOST="${UPSTREAM_HOST:-105.28.123.126}"
export UPSTREAM_PORT="${UPSTREAM_PORT:-8883}"
export UPSTREAM_SNI="${UPSTREAM_SNI:-mqtt.trintel.co.za}"
export NO_UPSTREAM="${NO_UPSTREAM:-0}"

echo "Plaintext proxy on :$LISTEN_PORT  ->  TLS $UPSTREAM_HOST:$UPSTREAM_PORT"
echo "Logging to $LOGFILE   (Ctrl-C to stop)"
exec python3 -u proxy.py
