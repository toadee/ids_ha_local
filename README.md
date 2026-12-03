# IDS Hyyp Local (MQTT) for Home Assistant

[![hacs](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![release](https://img.shields.io/github/v/release/toadee/ids_ha_local)](https://github.com/toadee/ids_ha_local/releases)

A **local** Home Assistant integration for **IDS X-series** alarm panels fitted with the
Hyyp IP module. It talks straight to the module over MQTT on your own LAN — arm, disarm,
arm-stay, bypass, and live zone/event state — with **no cloud polling** and no lag.

An optional **bridge** keeps the Hyyp phone app working at the same time, by relaying the
module's traffic to the Trintel cloud while Home Assistant controls it locally.

> This is a **ground-up local build**, not a fork of the earlier cloud integration. It
> speaks the module's MQTT protocol directly instead of polling the Hyyp REST API.

## Features

- 🏠 **Local control** — arm away, arm home (stay), disarm.
- 🟢 **Live zones** — a sensor per zone (open/closed), polled locally every second by default (polls never reach the cloud).
- 🚫 **Per-zone bypass** — a switch per zone (bypass / unbypass).
- 🏷️ **Custom zone names** — name the Slider, Garage, etc. in the integration options.
- 🙈 **Unused zones hidden** — only zones the panel assigns to a partition are shown.
- 🛡️ **Arming profiles** — named profiles (e.g. *Night*, *Pets out*) that bypass chosen
  zones and then arm Away or Stay. Each gets a button and works from the card.
- 📱 **Dashboard card** — a built-in card with arm/stay/disarm, stay profiles, your arming
  profiles, zones with bypass, an event list, and a debug view.
- 🩺 **Status sensors** — module online, last seen, broker connection, cloud bridge.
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
- A **Mosquitto 2.x** broker on your LAN that you can configure per listener (e.g. the
  official `eclipse-mosquitto:2` Docker image). The Home Assistant Mosquitto add-on
  **won't work** for the module: see step 3.
- The ability to add a local DNS override on your router/firewall.
- Your panel **arm/disarm code**, and your module's **device ID** (see below).

## Setup

### 1. Run a broker
Run Mosquitto 2.x on a LAN host with
[`tools/mosquitto/mosquitto.conf.example`](tools/mosquitto/mosquitto.conf.example) and
[`tools/mosquitto/module.acl.example`](tools/mosquitto/module.acl.example). It uses two
ports: **1883** for the module (the only port it dials) and **1884** for Home Assistant.

### 2. Point the module at your broker
Add a **DNS host override** on your router/firewall for `mqtt.trintel.co.za` only, so
the module resolves it to your broker's IP (e.g. your Home Assistant box). The module then connects to
your broker on its next reconnect (power-cycle it, or drop its connection, to force one).

### 3. Find your device ID and let the module log in
The module's **client ID** is its device ID and its **username** is `00010000` + the
device ID. Its **password changes on every connection**, so a broker that checks
passwords will always refuse it (`not authorised`), however you set up the login.
That's why port 1883 in the example config doesn't check passwords; instead, the ACL
only lets the module's username touch the module's own topics.

Your broker's log shows the device ID when the module connects
(`New client connected from <module IP> as <DEVICE_ID> (p3, c1, k60, u'00010000<DEVICE_ID>')`).
Put it in `module.acl`, then add a login for Home Assistant on port 1884:

```bash
mosquitto_passwd -b /mosquitto/config/passwordfile ha_ids '<password>'
```

Restart Mosquitto afterwards. Once connected, the module subscribes to
`00010000/<DEVICE_ID>/+/</+` and publishes status on `00010000/<DEVICE_ID>/0/>`.

### 4. Install the integration
**HACS** → ⋮ → *Custom repositories* → add `https://github.com/toadee/ids_ha_local`
(category: *Integration*) → install → restart Home Assistant.
(Or copy `custom_components/ids_hyyp_local/` into your HA `config/custom_components/`.)

### 5. Add it
*Settings → Devices & Services → Add Integration → "IDS Hyyp Local (MQTT)"*, then enter:

| Field | Value |
|-------|-------|
| MQTT broker host / port | your broker, port **1884** with the example config |
| MQTT username / password | the Home Assistant login from step 3 |
| Device ID | from step 3 |
| Panel code | your arm/disarm code |
| Partition | the partition to control (usually 1) |
| Number of zones | how many zone entities to create |
| Keep Hyyp app active | leave off for fully-local; see below to enable |

### 6. (Optional) Keep the Hyyp app working
In the integration's **Configure → Cloud bridge**, enable *Keep Hyyp app active* and set
the module's **cloud MQTT password**. The integration then bridges to the Trintel cloud as
the module. Leave it off to stay fully local.

> Only override **`mqtt.trintel.co.za`** (the name the module looks up). Don't override
> `mqtt-ha.trintel.co.za` or the whole `trintel.co.za` domain: the bridge dials
> `mqtt-ha.trintel.co.za` and needs to reach the real cloud. If your DNS does redirect it
> anyway, the bridge notices and looks the address up through public DNS instead. The
> *Cloud bridge* sensor and the card's debug view show what it connected to.

### 7. Zones and stay profiles
In **Configure → Zones**, give each zone (and each of the panel's stay profiles) a
friendly name. With *Hide zones not assigned to a partition* on (the default), zones the
panel doesn't use are removed automatically once it reports its layout.

### 8. Arming profiles
**Configure → Add an arming profile**: give it a name, choose *Away* or *Stay* (with the
panel stay-profile number), and pick zones to bypass first. Each profile appears as an
**Arm &lt;name&gt;** button, on the card, and via the `ids_hyyp_local.arm_profile` action:

```yaml
action: ids_hyyp_local.arm_profile
data:
  profile: Night
```

### 9. Add the card
The card is bundled and loads automatically. Edit a dashboard → *Add card* → search
**IDS Hyyp Local**, or add it in YAML:

```yaml
type: custom:ids-hyyp-card
title: Alarm
# entry_id: ...   # only needed with more than one panel
# debug: false    # hide the Debug tab (it only shows for admins anyway)
```

If it doesn't show up right after updating, hard-refresh the browser (or clear the app's
frontend cache).

## Entities

- `alarm_control_panel` — arm away / arm home (stay) / disarm.
- `binary_sensor` per zone — open / closed.
- `switch` per zone — bypass / unbypass.
- `button` per arming profile, plus *Refresh state*.
- `sensor` — last event; diagnostic *Last seen* and *Connected since*.
- `binary_sensor` (diagnostic) — *Module online*, *Broker connection*, *Cloud bridge*.

## Debugging

- An admin-only **IDS Alarm** sidebar panel opens the card full-page.
- Turning on **debug logging** for the integration writes every MQTT message to the Home
  Assistant log, with codes masked.
- **Module never answers?** Check your broker's log for its connect line. `not authorised`
  means the broker is checking its password (see setup step 3). Once connected, the log
  should show it subscribing to `00010000/<DEVICE_ID>/+/</+`.
- The card's **Debug** tab (admins only) shows connection and bridge status, a live
  log of all MQTT traffic (panel codes masked as `****`), and a box to send a raw
  `rep state|settings <key>` request to probe the module.
- *Settings → Devices & Services → IDS Hyyp Local → ⋮ → Download diagnostics* produces a
  file with codes, passwords and the device ID redacted, safe to attach to an issue.

## What the module reports

Over MQTT the module reports panel state (armed state per partition), zone state
(open/bypassed), which zones belong to each partition and stay profile, and events.
It doesn't send firmware, signal or uptime data in normal traffic. *Module online* and
*Last seen* are based on the module answering polls. Use the debug probe to try other
report keys.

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
