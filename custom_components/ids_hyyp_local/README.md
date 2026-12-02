# IDS Hyyp Local (MQTT) — `ids_hyyp_local`

A **local** Home Assistant integration for IDS X-series panels, talking straight to
the IP module over MQTT — no Trintel cloud polling, no lag. See the top-level
[README](../../README.md) for full setup; this file is the developer reference.

It speaks the module's own MQTT protocol (decoded in `docs/protocol-notes.md`):
arm / arm-stay / disarm / bypass / unbypass, plus live zone and event state.

## How it fits together

```
IDS module ──plaintext MQTT 1883──▶ your broker ◀── Home Assistant (this integration)
                                        └─ (optional) bridge to Trintel for the Hyyp app
```

1. Run an MQTT broker on your LAN (e.g. the Mosquitto add-on).
2. Point the module at it with a DNS override for `mqtt.trintel.co.za` → your broker's IP.
3. Add this integration and enter the broker + your panel details.

## Setup fields

| Field | Meaning |
|-------|---------|
| MQTT broker host / port | your local broker (default port 1883) |
| MQTT username / password | optional, if your broker requires auth |
| Device ID | from the topic, e.g. `EXAMPLE1234ABCD` (derived from the module's MAC) |
| Panel code | your arm/disarm code — stored in the config entry, sent with each command |
| Partition | which partition the alarm panel entity controls (usually 1) |
| Number of zones | how many zone entities to create |
| Keep Hyyp app active | enables the cloud bridge (see below) |

## Options (per entry)

- **Zone names** — a text box per zone; give the Slider, Garage, etc. friendly names.
- **State refresh interval** — how often to poll `rep state zones` (0 = events only).
- **Keep Hyyp app active** + upstream host/port — the cloud bridge toggle.

## Entities

- `alarm_control_panel` — arm away, arm home (stay), disarm.
- `binary_sensor` per zone — open/closed (from the zone bitfield).
- `switch` per zone — bypass / unbypass.

## Keeping the Hyyp app alive (cloud bridge)

Turn on **Keep Hyyp app active**, then in the options set the **cloud MQTT password**
(the `pass=` value from the module's plaintext `CONNECT`). The integration connects to
Trintel as the module (MQTT 3.1, your module's client-id/username/password) and relays:
cloud commands down to the local broker, and the module's responses/events up to the
cloud — so the phone app keeps working while HA controls the panel locally.

- Username defaults to `00010000<device_id>`; client-id defaults to `<device_id>`.
- Leave the toggle off for a fully-local setup (nothing ever reaches Trintel).

## Status

- ✅ Local control and state (arm/disarm/stay/bypass, zones, events).
- ✅ Cloud bridge for the Hyyp app (needs the module's cloud MQTT password in options).
- 🚧 Not yet hardware-tested against a live broker; event_num map has a couple of
  unconfirmed codes (see docs/protocol-notes.md).

## Security note

The module sends your code in cleartext on the local hop (see `docs/protocol-notes.md`).
Keep the broker on a trusted LAN/VLAN. Fully-local mode keeps your code off the internet
entirely.
