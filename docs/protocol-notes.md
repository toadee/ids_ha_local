# IDS IP module: protocol reverse-engineering notes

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
