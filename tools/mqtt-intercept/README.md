# MQTT intercept proxy (Stage 1)

A disposable TLS-terminating MQTT proxy to read the IDS IP module's traffic in the
clear, **while the alarm keeps working** (it still forwards to the real Trintel broker).

This tests the one unknown from the packet captures: **does the module validate the
server certificate?** If it accepts our self-signed cert, a fully local broker is
viable (Stage 2). If it rejects it, we fall back to the keypad-bus / ESP32 route.

## How it works

```
IDS module ──TLS──▶ this proxy (terminates TLS, logs MQTT) ──TLS──▶ 105.28.123.126:8883 (Trintel)
   ▲                                                                         │
   └─────────────────────────── replies ◀───────────────────────────────────┘
```

The module finds us because of a **LAN DNS override**: `mqtt.trintel.co.za` →
the Docker host's LAN IP. The proxy reaches the real broker by **IP** (`105.28.123.126`),
so it never loops back through that override.

## Prerequisites

- Docker + docker compose on a box with a static LAN IP (e.g. the HA host).
- Confirmed from the captures: module does TLS 1.2, cipher `TLS_RSA_WITH_AES_128_GCM_SHA256`,
  no client certificate (no mutual TLS), SNI `mqtt.trintel.co.za`.

## Run

You can run it **without Docker** (pure Python 3 stdlib, no pip installs) or with Docker.

### Option A — no Docker (simplest)

Needs `python3` and `openssl` on the box. Port 8883 is >1024, so no root needed.

```bash
./run-local.sh
```

This generates the cert on first run, then logs to `logs/mqtt.log` in the foreground.
Ctrl-C to stop. Override any setting inline, e.g. `NO_UPSTREAM=1 ./run-local.sh`.

### Option B — Docker

1. **Generate the test cert** (mimics Trintel's leaf subject):
   ```bash
   ./gen-cert.sh
   ```

2. **Start the proxy:**
   ```bash
   docker compose up --build
   ```
   Leave it in the foreground so you can watch the log, or `-d` to detach and
   `docker compose logs -f`.

3. **Add the DNS override** on OPNsense:
   *Services → Unbound DNS → Overrides → Host Overrides*
   add `mqtt.trintel.co.za` → `<docker host LAN IP>`.
   (Do the same for `mqtt-ha.trintel.co.za`, the CNAME target seen in DNS.)

4. **Force the module to reconnect** so it re-resolves DNS:
   *OPNsense → Firewall → Diagnostics → States*, filter `192.168.88.10`,
   drop its `:8883` state. (Power-cycling the module also works.)

## Reading the result

- **Cert accepted** → you'll see `module connected`, then a `CONNECT` line with the
  client id and MQTT username, then `PUBLISH` lines with topic + payload hex. That's
  the win: the module does not validate the cert.
- **Cert rejected** → the TLS handshake fails and the module drops immediately after
  connecting; no `CONNECT` line appears. Note it and stop — this route is closed.

Decoded packets are printed and appended to `logs/mqtt.log`. Arm / disarm / bypass a
few times from the Hyyp app and you'll capture the topic names and payload format for
each action — that's the vocabulary Stage 2 needs.

## Offline endpoint mode

Set `NO_UPSTREAM=1` to stop forwarding and have the proxy answer the module itself
(you'd pair it with a real broker later). For Stage 1, keep forwarding **on** so the
alarm stays online.

## Safety / cleanup

- Only touches the owner's own module and alarm service.
- `certs/` and `logs/` are git-ignored — the key and any captured credentials stay local.
- To revert: remove the DNS overrides and `docker compose down`. The module goes back
  to the real broker on its next reconnect.
