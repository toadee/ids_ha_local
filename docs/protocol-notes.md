# IDS IP module: protocol reverse-engineering notes

## DECODED APPLICATION PROTOCOL (2026-12-02, via local plaintext intercept)

The module normally uses MQTT over TLS 1.2 to the Trintel broker (mqtt.trintel.co.za,
port 8883). When its DNS is redirected to a local box, it tries TLS 8883, that does not
stick, and it **falls back to plaintext MQTT on port 1883**. The `tools/mqtt-intercept/`
proxy listens plaintext on 1883 and forwards upstream to the real broker over TLS, so the
alarm keeps working while every message is readable. This exposed the full app protocol.

### Topics
Base: `00010000/<DEVICE_ID>/xseries01/` where DEVICE_ID is derived from the MAC
(e.g. `EAC001EC0D21476` for MAC 00:1e:c0:d2:14:76).
- `.../xseries01/<`  — commands, cloud -> module (QoS 0)
- `.../xseries01/>/<correlation>` — responses, module -> cloud (QoS 1)
- `.../xseries01/>`  — unsolicited events, module -> cloud (QoS 1)

Request/response are correlated by a token of the form
`>cytrus>aws00N:<ms>:<uuid>>:<ms>` (aws00N = Trintel backend node, round-robined).

### Command envelope (cloud -> module)
`{"c":[<unixtime>, "<correlation>", [<verb>, <code>, <args...>]]}`

| Verb       | Args after code        | Meaning                              |
|------------|------------------------|--------------------------------------|
| `arm`      | partition              | arm AWAY on that partition           |
| `stay`     | partition, stayProfile | arm STAY on partition, profile N     |
| `disarm`   | partition              | disarm that partition                |
| `bypass`   | zone                   | bypass a zone (zone number, 1-based) |
| `unbypass` | zone                   | clear bypass on a zone               |
| `rep`      | "state"/"settings", key| report request (state/settings)      |

`<code>` is the user arm/disarm PIN, sent in every command (redacted here). Partitions
and zones are 1-based. Confirmed: zone 2 = "Slider".

### Response envelope (module -> cloud)
`{"x":[<unixtime>, <code>, <data>]}` where code 0 = OK; data shape depends on the request:
- `rep state zones`  -> `[v0..v63]`, a 64-element per-zone **bitfield**:
  bit0 (1) = open/violated, bit2 (4) = bypassed. (e.g. 5 = open + bypassed.)
- `rep settings zones_in_partitions` -> `{ "<partition>": [8-byte bitmap], ... }`
- `rep settings zones_in_stayprofiles` -> `{ "<profile>": [8-byte bitmap], ... }`

### Event envelope (module -> cloud, unsolicited)
`{"e":[<ts>, [[<event_ts>, 2000, {"event_num":N, "partition":P, "data":D}]]]}`

event_num mapping (from correlating commands to the events they produced):
| event_num | meaning                        | notes                         |
|-----------|--------------------------------|-------------------------------|
| 65        | zone bypassed                  | data = zone number            |
| 87        | zone unbypassed                | data = zone number            |
| 2         | disarmed                       |                               |
| 1         | armed stay                     | tentative                     |
| 7 (+0)    | armed away (0 = exit delay?)   | tentative                     |
| 54        | disarm from stay?              | unconfirmed, needs more data  |

### Notes for a local integration
- Run a local MQTT broker (plaintext 1883); HA publishes `["arm",code,partition]` etc. to
  the `/<` topic and reads zone state + events off `/>`. No cloud, no polling lag.
- Correlation token format may not need to be exact when we originate commands; to test.
- MQTT CONNECT (username/clientid) is visible in the plaintext log; capture it for the broker.

### Security note (vendor flaw)
The module silently downgrades from TLS to plaintext MQTT when its TLS session does not
succeed, sending arm/disarm PINs in cleartext. A DNS-hijack / MITM attacker in a forwarding
position could harvest codes and inject commands (disarm, suppress events). Worth a
responsible disclosure to Trintel (fix: refuse plaintext, pin the CA).

## Device
- IP module: 192.168.88.10, MAC 00:1e:c0:d2:14:76 (Microchip Technology). DHCP lease with no hostname.
- No listening TCP ports; a full 1-65535 scan found none open. It only connects outbound.
- Upstream: 105.29.144.156:8883/tcp (Trintel / Trinity Telecoms, the "SMART platform" behind Hyyp).

## Capture 1: `captures/2026-12-02_stay-arm-bypass.pcap` (13:48:19 to 13:50:42)
User actions in the Hyyp app, all at about 13:49: arm stay, disarm, bypass a zone, un-bypass it.

The capture started mid-session, so it has no TCP or TLS handshake.

### What we can see
- Every payload is a TLS record of type 23 (application data), version 0x0303.
  So the connection is encrypted, and we can't read any message contents yet.
- The cloud sends many 28-byte records. 28 = 4 + 8 + 16, which fits a 4-byte MQTT PUBACK inside
  TLS 1.2 AES-GCM (8-byte explicit nonce plus 16-byte tag).
  - This suggests **MQTT over TLS 1.2 with AES-GCM, and QoS 1 publishes** in both directions.
  - TLS 1.3 adds 17 bytes per record, which doesn't fit these sizes.
- A cycle repeats about every 32 s: the cloud sends 227 + 209 + 229 + 210 bytes and the module answers
  376 + 294 + 190 + 302 bytes. This matches the existing HA integration polling the cloud every 30 s:
  each cloud poll becomes a round trip to the panel. So every poll costs module bandwidth (the GSM
  data-cap issue in the README).
- User commands appear as a single cloud→module record of 206 bytes (about 177 bytes of plaintext), at
  13:49:02 (arm stay), 13:49:05 (disarm), 13:49:42 (bypass) and 13:49:56 (un-bypass). The module
  replies with 2 or 3 publishes (109 to 302 bytes), probably an ack, a state change and an event.
- At 13:50:20 the module sent one unsolicited publish (97 bytes) with no cloud request before it.
  It is probably a spontaneous event, such as a zone change from the open door.
- No MQTT PINGREQ was seen in 2.5 minutes, so the keep-alive is longer than that or the polls reset it.

## Capture 2: `igc1.pcap` (cable pulled for about 30 s, then reconnected)
- **No new handshake.** The same TCP connection (module port 49153 to :8883) simply carried on.
  The link was down for about 30 s, which isn't long enough for either end to drop the session.
- While the cable was out, the cloud resent its 436-byte poll with exponential backoff
  (0.5, 0.9, 1.8, 3.7, 7.2 and 14.3 s). The module ACKed it once it was back on the network.
- Afterwards the normal poll cycle (227/209/229/210 bytes in, 376/190/294/302 bytes out) continued,
  with a 33-byte record after each module publish. 33 = 5-byte TLS header + 8 + 4 + 16, which is
  an MQTT PUBACK and confirms QoS 1 over TLS 1.2 AES-GCM.
- The capture has no DHCP, DNS or ARP packets, so it was probably filtered to port 8883.
- To capture the handshake, the TCP session has to break:
  - power-cycle the module or panel, or
  - kill the module's firewall state in OPNsense (Firewall → Diagnostics → States, filter on 192.168.88.10),
  - and filter the capture on `host 192.168.88.10` only, with no port filter.

## Open questions, which need a capture of the connection being set up
1. Does the module look up a hostname (DNS), or is the IP hard-coded? Does it send SNI?
2. What certificate chain does the server present? With TLS 1.2 the certificates are visible in the
   handshake.
3. Does the module present a **client certificate** (mutual TLS)?
4. Which cipher suite is used? (We expect AES-GCM.)
5. Does the module actually validate the server certificate? Test by pointing it at a local broker with
   a self-signed cert, once (1) and (2) are known.

## X-Series serial architecture (from Installer Manual 700-398-02O, X16/X64)

The panel has effectively two attachment points. This decides the hardware.

### A. Dedicated serial port (TTL), selected by jumper J1
- **J1 open = "direct download"**: IDSwift 2 PC software connects here and can read/write ALL
  programming locations (full configuration: zone types, partitions, reporting, everything).
- **J1 closed = "serial reporting"**: a communicator/reporting device attaches and receives events.
  Location 40 picks the format (Ademco Express, Contact ID, SIA, etc. — these are report-only).
- Location 196 "Serial Security Code" (default 000000) ties the serial reporting device to the panel.
- **The existing IDS IP module (192.168.88.10) is almost certainly on THIS port** (J1 closed), and
  speaks a proprietary bidirectional IDS protocol (arm/disarm down + status/events up) — that is what
  the Hyyp app drives. It is a single port: a second device cannot share it without taking it over.

### B. Keypad bus (RS485)
- 4 wires: +12V, 0V, and an RS485 A/B data pair (manual references an "IDS RS485 isolator" 860-06-0557).
- Keypads, remote receivers (860-07-X02-DI) and expanders live here; multiple devices coexist by design.
- Protocol is undocumented (2020 mybroadband thread got as far as "it's RS485", not the framing).

## Hardware decision
- **Coexist with the Hyyp app + get local control → keypad bus + ESP32.** Leaves the IP module alone.
  Cost: reverse-engineer the keypad framing (logic analyser on the bus).
- **Replace the IP module (drop Hyyp app) → ESP32 on the serial TTL port** emulating the communicator.
  Less framing RE, but needs the Serial Security Code handshake and takes the single serial port.
- **Read-only events → passively tap the panel→module serial TX** (no control; keep cloud for arming).

## Candidate hardware (keypad-bus path)
- ESP32 dev board (ESP32-WROOM DevKitC or similar). 3.3V logic.
- 3.3V-capable RS485 transceiver — MAX3485, or auto-direction MAX13487E (no DE/RE GPIO needed).
  NOT a bare 5V MAX485 without level shifting (ESP32 is 3.3V).
- Buck converter to power the ESP32 from the bus 12V (or power it separately).
- Logic analyser (cheap 8-ch 24MHz) for the RE phase.
- Verify the actual bus voltage/levels on the PCB before wiring — the connection diagram is a figure,
  terminal names not yet confirmed from text.
