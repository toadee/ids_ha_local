# IDS Hyyp Local (MQTT) for Home Assistant

[![hacs](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![release](https://img.shields.io/github/v/release/toadee/hass_ids_hyyp)](https://github.com/toadee/hass_ids_hyyp/releases)

A **local** Home Assistant integration for **IDS X-series** alarm panels fitted with the
Hyyp IP module. It talks straight to the module over MQTT on your own LAN — arm, disarm,
arm-stay, bypass, and live zone/event state — with **no cloud polling** and no lag.

An optional **bridge** keeps the Hyyp phone app working at the same time, by relaying the
module's traffic to the Trintel cloud while Home Assistant controls it locally.

> This is a **ground-up local build**, not a fork of the earlier cloud integration. It
> speaks the module's MQTT protocol directly instead of polling the Hyyp REST API.

## Features

- 🏠 **Local control** — arm away, arm home (stay), disarm.
- 🟢 **Live zones** — a sensor per zone (open/closed), updated from events, no polling lag.
- 🚫 **Per-zone bypass** — a switch per zone (bypass / unbypass).
- 🏷️ **Custom zone names** — name the Slider, Garage, etc. in the integration options.
- ☁️ **Optional cloud bridge** — a toggle to keep the Hyyp app alive, or run fully local
  so nothing ever leaves your network.

## How it works

```
IDS module ──MQTT──▶ your broker ◀── Home Assistant (this integration)
                         └─ (optional) bridge ──▶ Trintel cloud (Hyyp app)
```

The module connects to an MQTT broker on your LAN (you point it there with a DNS
override). Home Assistant is a client of that broker. With the bridge off, the cloud is
never contacted; with it on, the integration relays to Trintel so the app keeps working.

## Requirements

- An IDS X-series panel with the Hyyp IP module.
- An MQTT broker on your LAN — the **Mosquitto add-on** in Home Assistant is ideal.
- The ability to add a local DNS override on your router/firewall.
- Your panel **arm/disarm code**, and your module's **device ID** (see below).

## Setup

### 1. Run a broker
Install the **Mosquitto** MQTT broker (the Home Assistant add-on, or on any LAN host).
See [`tools/mosquitto/mosquitto.conf.example`](tools/mosquitto/mosquitto.conf.example)
for a starting config (anonymous for first bring-up; credentialed once it works).

### 2. Point the module at your broker
Add a **DNS override** on your router/firewall so the module resolves the Hyyp broker
hostname to your broker's IP (e.g. your Home Assistant box). The module then connects to
your broker on its next reconnect (power-cycle it, or drop its connection, to force one).

### 3. Find your device ID
Once the module connects, it publishes under a topic like
`00010000/<DEVICE_ID>/xseries01/...`. Read `<DEVICE_ID>` from your broker's logs or an
MQTT explorer. The MQTT **username** the module uses is `00010000` + that device ID.

### 4. Install the integration
**HACS** → ⋮ → *Custom repositories* → add `https://github.com/toadee/hass_ids_hyyp`
(category: *Integration*) → install → restart Home Assistant.
(Or copy `custom_components/ids_hyyp_local/` into your HA `config/custom_components/`.)

### 5. Add it
*Settings → Devices & Services → Add Integration → "IDS Hyyp Local (MQTT)"*, then enter:

| Field | Value |
|-------|-------|
| MQTT broker host / port | your broker (default port 1883) |
| MQTT username / password | optional, if your broker requires auth |
| Device ID | from step 3 |
| Panel code | your arm/disarm code |
| Partition | the partition to control (usually 1) |
| Number of zones | how many zone entities to create |
| Keep Hyyp app active | leave off for fully-local; see below to enable |

### 6. (Optional) Keep the Hyyp app working
In the integration's **options**, enable *Keep Hyyp app active* and set the module's
**cloud MQTT password**. The integration then bridges to the Trintel cloud as the module.
Leave it off to stay fully local.

### 7. Name your zones
In **options**, give each zone a friendly name (there's a box per zone).

## Entities

- `alarm_control_panel` — arm away / arm home (stay) / disarm.
- `binary_sensor` per zone — open / closed.
- `switch` per zone — bypass / unbypass.

## Protocol

The decoded MQTT protocol is documented in
[`docs/protocol-notes.md`](docs/protocol-notes.md) and implemented in
[`custom_components/ids_hyyp_local/protocol.py`](custom_components/ids_hyyp_local/protocol.py).

## A note on security

On the local hop the module uses unencrypted MQTT, so your panel code travels in
cleartext between the module and your broker. **Keep the broker on a trusted LAN or a
dedicated VLAN.** Running fully local (bridge off) keeps your code off the internet
entirely.

## License

See [LICENSE](LICENSE).
