#!/usr/bin/env python3
"""
Stage-1 MQTT intercept proxy for the IDS IP module.

The module is pointed at this box by a LAN DNS override for mqtt.trintel.co.za.
We terminate its TLS, log the decrypted MQTT, and forward the raw bytes on to the
real Trintel broker (by IP, so there is no DNS loop back to ourselves). The alarm
keeps working normally; we just get to read everything in the clear.

Stdlib only (asyncio + ssl). No dependencies.

Env vars:
  LISTEN_PORT    default 8883
  UPSTREAM_HOST  default 105.28.123.126   (the real broker, by IP)
  UPSTREAM_PORT  default 8883
  UPSTREAM_SNI   default mqtt.trintel.co.za
  NO_UPSTREAM    if set to 1, do NOT forward upstream (pure endpoint / offline test)
  CERT / KEY     default /certs/server.crt and /certs/server.key
  LOGFILE        default /logs/mqtt.log
"""
import asyncio
import os
import ssl
import sys
import datetime

LISTEN_PORT   = int(os.environ.get("LISTEN_PORT", "8883"))
# LISTEN_TLS=0 listens in plaintext (for the module's plain-MQTT port 1883).
# Upstream to the real broker is always TLS regardless.
LISTEN_TLS    = os.environ.get("LISTEN_TLS", "1") == "1"
UPSTREAM_HOST = os.environ.get("UPSTREAM_HOST", "105.28.123.126")
UPSTREAM_PORT = int(os.environ.get("UPSTREAM_PORT", "8883"))
UPSTREAM_SNI  = os.environ.get("UPSTREAM_SNI", "mqtt.trintel.co.za")
NO_UPSTREAM   = os.environ.get("NO_UPSTREAM", "0") == "1"
# LOG_SECRETS=1 logs the full MQTT CONNECT password (needed once, to configure the
# local broker / cloud bridge). Off by default - the password is otherwise masked.
LOG_SECRETS   = os.environ.get("LOG_SECRETS", "0") == "1"
CERT          = os.environ.get("CERT", "/certs/server.crt")
KEY           = os.environ.get("KEY", "/certs/server.key")
LOGFILE       = os.environ.get("LOGFILE", "/logs/mqtt.log")

MQTT_TYPES = {
    1: "CONNECT", 2: "CONNACK", 3: "PUBLISH", 4: "PUBACK", 5: "PUBREC",
    6: "PUBREL", 7: "PUBCOMP", 8: "SUBSCRIBE", 9: "SUBACK", 10: "UNSUBSCRIBE",
    11: "UNSUBACK", 12: "PINGREQ", 13: "PINGRESP", 14: "DISCONNECT", 15: "AUTH",
}

_logf = None


def ts():
    return datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]


def log(line):
    global _logf
    out = f"{ts()} {line}"
    print(out, flush=True)
    if _logf:
        _logf.write(out + "\n")
        _logf.flush()


def hexdump(b, limit=512):
    b = b[:limit]
    hx = b.hex()
    hx = " ".join(hx[i:i + 2] for i in range(0, len(hx), 2))
    txt = "".join(chr(c) if 32 <= c < 127 else "." for c in b)
    return hx, txt


def decode_rl(buf, i):
    """Decode an MQTT remaining-length varint. Returns (value, new_index) or (None, i)."""
    mult = 1
    val = 0
    for _ in range(4):
        if i >= len(buf):
            return None, i
        byte = buf[i]
        i += 1
        val += (byte & 0x7F) * mult
        if not (byte & 0x80):
            return val, i
        mult *= 128
    return None, i


def _str(buf, i):
    n = int.from_bytes(buf[i:i + 2], "big")
    i += 2
    return buf[i:i + n], i + n


def describe(direction, ptype, flags, body):
    name = MQTT_TYPES.get(ptype, f"?{ptype}")
    head = f"[{direction}] {name}"
    try:
        if name == "CONNECT":
            pname, i = _str(body, 0)
            level = body[i]
            cflags = body[i + 1]
            keepalive = int.from_bytes(body[i + 2:i + 4], "big")
            i += 4
            cid, i = _str(body, i)
            extra = f" proto={pname.decode(errors='replace')} v{level} keepalive={keepalive} clientid={cid.decode(errors='replace')}"
            if cflags & 0x04:  # will
                wt, i = _str(body, i)
                wm, i = _str(body, i)
                extra += f" will_topic={wt.decode(errors='replace')}"
            if cflags & 0x80:  # username
                un, i = _str(body, i)
                extra += f" user={un.decode(errors='replace')}"
            if cflags & 0x40:  # password
                pw, i = _str(body, i)
                if LOG_SECRETS:
                    extra += f" pass={pw.decode(errors='replace')}"
                else:
                    extra += f" pass=<{len(pw)}B>"
            return head + extra
        if name == "PUBLISH":
            topic, i = _str(body, 0)
            qos = (flags >> 1) & 0x03
            if qos > 0:
                pid = int.from_bytes(body[i:i + 2], "big")
                i += 2
            else:
                pid = None
            payload = body[i:]
            hx, txt = hexdump(payload)
            extra = f" topic={topic.decode(errors='replace')} qos{qos}"
            if pid is not None:
                extra += f" id={pid}"
            extra += f" len={len(payload)}\n        hex: {hx}\n        txt: {txt}"
            return head + extra
        if name in ("SUBSCRIBE", "UNSUBSCRIBE"):
            pid = int.from_bytes(body[0:2], "big")
            i = 2
            topics = []
            while i < len(body):
                t, i = _str(body, i)
                topics.append(t.decode(errors="replace"))
                if name == "SUBSCRIBE":
                    i += 1  # qos byte
            return head + f" id={pid} topics={topics}"
        if name == "CONNACK":
            return head + f" session_present={body[0] & 1} rc={body[1] if len(body) > 1 else '?'}"
        if name in ("PUBACK", "PUBREC", "PUBREL", "PUBCOMP", "SUBACK", "UNSUBACK"):
            pid = int.from_bytes(body[0:2], "big")
            return head + f" id={pid}"
        if name in ("PINGREQ", "PINGRESP", "DISCONNECT"):
            return head
    except Exception as e:
        return head + f" (parse error {e}) raw={body[:40].hex()}"
    return head + f" len={len(body)} raw={body[:40].hex()}"


async def pump(reader, writer, direction):
    """Forward bytes, parsing out complete MQTT packets for logging."""
    buf = bytearray()
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            if writer is not None:
                writer.write(data)
                await writer.drain()
            buf += data
            # extract complete MQTT packets
            while len(buf) >= 2:
                ptype = buf[0] >> 4
                flags = buf[0] & 0x0F
                rl, hdr_end = decode_rl(buf, 1)
                if rl is None:
                    break  # need more bytes for the length field
                total = hdr_end + rl
                if len(buf) < total:
                    break  # packet not fully arrived yet
                body = bytes(buf[hdr_end:total])
                log(describe(direction, ptype, flags, body))
                del buf[:total]
    except asyncio.CancelledError:
        pass
    except Exception as e:
        log(f"[{direction}] pump error: {e}")
    finally:
        try:
            if writer is not None:
                writer.close()
        except Exception:
            pass


async def handle(mod_reader, mod_writer):
    peer = mod_writer.get_extra_info("peername")
    log(f"=== module connected from {peer} ===")

    up_reader = up_writer = None
    if not NO_UPSTREAM:
        try:
            up_ctx = ssl.create_default_context()
            up_ctx.check_hostname = False
            up_ctx.verify_mode = ssl.CERT_NONE
            up_reader, up_writer = await asyncio.open_connection(
                UPSTREAM_HOST, UPSTREAM_PORT, ssl=up_ctx, server_hostname=UPSTREAM_SNI
            )
            log(f"--- upstream TLS up to {UPSTREAM_HOST}:{UPSTREAM_PORT} (sni={UPSTREAM_SNI}) ---")
        except Exception as e:
            log(f"!!! upstream connect FAILED: {e} (continuing without forwarding)")
            up_reader = up_writer = None

    tasks = [asyncio.create_task(pump(mod_reader, up_writer, "MOD->CLD"))]
    if up_reader is not None:
        tasks.append(asyncio.create_task(pump(up_reader, mod_writer, "CLD->MOD")))

    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for t in tasks:
        t.cancel()
    for w in (mod_writer, up_writer):
        try:
            if w:
                w.close()
        except Exception:
            pass
    log(f"=== module {peer} disconnected ===")


async def main():
    global _logf
    try:
        _logf = open(LOGFILE, "a", buffering=1)
    except Exception as e:
        print(f"(could not open {LOGFILE}: {e})", flush=True)

    srv_ctx = None
    if LISTEN_TLS:
        srv_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        # The module speaks TLS 1.2 and offers only TLS_RSA_WITH_AES_128_GCM_SHA256.
        srv_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        srv_ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        try:
            srv_ctx.set_ciphers("AES128-GCM-SHA256:AES256-GCM-SHA384:@SECLEVEL=0")
        except ssl.SSLError as e:
            log(f"cipher set warning: {e}")
        srv_ctx.load_cert_chain(CERT, KEY)

    server = await asyncio.start_server(handle, "0.0.0.0", LISTEN_PORT, ssl=srv_ctx)
    listen_kind = "TLS" if LISTEN_TLS else "PLAINTEXT"
    mode = "NO-UPSTREAM (offline endpoint)" if NO_UPSTREAM else f"forwarding to {UPSTREAM_HOST}:{UPSTREAM_PORT}"
    log(f"listening on 0.0.0.0:{LISTEN_PORT} {listen_kind}, {mode}")
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
