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
- A **separate Mosquitto 2.x broker** on your LAN (Docker, Unraid, a Pi, any Linux box).
  The Home Assistant Mosquitto add-on **can't be used for the module**; see below.
- The ability to add a local DNS override on your router/firewall.
- Your panel **arm/disarm code**.

### Why not the Home Assistant Mosquitto add-on?

The module logs in with a fixed username (`00010000` + its device ID) but a **password
that changes on every connection**. Any broker that checks passwords refuses it
(`not authorised`), and the add-on always checks them. It can't be told to skip the
check for one client, and the module only ever dials port **1883**.

So the module needs a broker where port 1883 **doesn't check passwords**, locked down
instead with an access list (ACL): a client on 1883 can only touch topics if it uses the
module's username, and then only the module's own topics. Home Assistant uses a second
port, **1884**, with a normal login. That takes Mosquitto's per-listener settings, which
the add-on doesn't expose.

Your existing add-on can stay as it is for everything else. This integration makes its
own connection to the new broker and doesn't use Home Assistant's MQTT integration.

## Setup

### 1. Set up the MQTT broker

Pick **one** of the options below. Each produces the same result:

| Port | Who uses it | Login |
|------|-------------|-------|
| 1883 | the alarm module only | none checked; ACL limits it to its own topics |
| 1884 | Home Assistant (and anything else) | username + password |

You'll need the module's **device ID** for the ACL. If you don't know it yet, use
`<DEVICE_ID>` for now; step 3 shows how to read it from the broker log, then you fill
it in and restart the broker.

#### Option A: Docker (any Linux host)

```bash
mkdir -p ~/mosquitto/config ~/mosquitto/data
cd ~/mosquitto
curl -fsSLo config/mosquitto.conf https://raw.githubusercontent.com/toadee/ids_ha_local/main/tools/mosquitto/mosquitto.conf.example
curl -fsSLo config/module.acl https://raw.githubusercontent.com/toadee/ids_ha_local/main/tools/mosquitto/module.acl.example
touch config/passwordfile
```

Edit `config/module.acl` and replace both `<DEVICE_ID>`s with your device ID. Then hand
the files to the container's `mosquitto` user (ID 1883) and start it:

```bash
sudo chown -R 1883:1883 ~/mosquitto
sudo chmod 0700 ~/mosquitto/config/module.acl ~/mosquitto/config/passwordfile
docker run -d --name mosquitto-ids --restart unless-stopped \
  -p 1883:1883 -p 1884:1884 \
  -v ~/mosquitto/config:/mosquitto/config \
  -v ~/mosquitto/data:/mosquitto/data \
  eclipse-mosquitto:2
```

Add Home Assistant's login, then restart so Mosquitto reads it:

```bash
docker exec mosquitto-ids mosquitto_passwd -b /mosquitto/config/passwordfile ha_ids 'choose-a-password'
docker restart mosquitto-ids
```

#### Option B: Unraid

Same as Docker, from the Unraid terminal (`>_`), with the files in appdata:

```bash
mkdir -p /mnt/user/appdata/mosquitto-ids/config /mnt/user/appdata/mosquitto-ids/data
cd /mnt/user/appdata/mosquitto-ids
curl -fsSLo config/mosquitto.conf https://raw.githubusercontent.com/toadee/ids_ha_local/main/tools/mosquitto/mosquitto.conf.example
curl -fsSLo config/module.acl https://raw.githubusercontent.com/toadee/ids_ha_local/main/tools/mosquitto/module.acl.example
touch config/passwordfile
```

Fill in your device ID in `config/module.acl`, then:

```bash
chown -R 1883:1883 /mnt/user/appdata/mosquitto-ids
chmod 0700 config/module.acl config/passwordfile
docker run -d --name mosquitto-ids --restart unless-stopped -p 1883:1883 -p 1884:1884 -v /mnt/user/appdata/mosquitto-ids/config:/mosquitto/config -v /mnt/user/appdata/mosquitto-ids/data:/mosquitto/data eclipse-mosquitto:2
docker exec mosquitto-ids mosquitto_passwd -b /mosquitto/config/passwordfile ha_ids 'choose-a-password'
docker restart mosquitto-ids
```

> If another container (e.g. an older Mosquitto from Community Applications) already uses
> port 1883, stop it and switch off its autostart first. Older Mosquitto 1.x images
> **won't work**: they don't support `per_listener_settings` and fail with
> `Error found at …mosquitto.conf:…`.

#### Option C: Debian / Ubuntu / Raspberry Pi OS (no Docker)

```bash
sudo apt install -y mosquitto mosquitto-clients
mosquitto -h | head -1    # must say version 2.x
```

Copy [`mosquitto.conf.example`](tools/mosquitto/mosquitto.conf.example) to
`/etc/mosquitto/conf.d/ids.conf` and change its paths from `/mosquitto/config/…` and
`/mosquitto/data/` to `/etc/mosquitto/…` and `/var/lib/mosquitto/`. Then remove the
`persistence`, `persistence_location` and `log_dest` lines from it, since Debian's main
`/etc/mosquitto/mosquitto.conf` already sets those. Make sure nothing else in
`/etc/mosquitto/` defines a `listener`.

Copy [`module.acl.example`](tools/mosquitto/module.acl.example) to
`/etc/mosquitto/module.acl`, fill in your device ID, then:

```bash
sudo touch /etc/mosquitto/passwordfile
sudo mosquitto_passwd -b /etc/mosquitto/passwordfile ha_ids 'choose-a-password'
sudo chown mosquitto:mosquitto /etc/mosquitto/module.acl /etc/mosquitto/passwordfile
sudo chmod 0700 /etc/mosquitto/module.acl /etc/mosquitto/passwordfile
sudo systemctl restart mosquitto
```

#### Check the broker

From any machine with `mosquitto-clients` (or with `docker exec <container>` in front):

```bash
mosquitto_sub -h <broker IP> -p 1884 -u ha_ids -P 'choose-a-password' -t test -W 3
```

`Timed out` means the Home Assistant login works. `not authorised` means the password
file wasn't read: re-run the `mosquitto_passwd` line and restart the broker.

### 2. Point the module at your broker
Add a **DNS host override** on your router/firewall for `mqtt.trintel.co.za` only,
pointing at your **broker's** IP. The module connects to your broker on its next
reconnect (power-cycle it, or drop its connection, to force one).

### 3. Find your device ID and confirm the module is in
Watch the broker log (`docker logs -f mosquitto-ids`, or
`journalctl -u mosquitto -f` without Docker). When the module connects you'll see:

```
New client connected from <module IP> as <DEVICE_ID> (p3, c1, k60, u'00010000<DEVICE_ID>')
Received SUBSCRIBE from <DEVICE_ID>
    00010000/<DEVICE_ID>/+/</+ (QoS 1)
```

The client ID (after `as`) is your **device ID**. If `module.acl` still has the
placeholder, fill it in now and restart the broker. Until it matches, the module can
connect but can't send or receive anything.

- `not authorised` for the module: the broker is checking passwords on 1883. Check
  that the config starts with `per_listener_settings true` and that the 1883 listener
  has `allow_anonymous true` and **no** `password_file`.
- `Denied PUBLISH` / `Denied SUBSCRIBE`: the device ID in `module.acl` is wrong.

### 4. Install the integration
**HACS** → ⋮ → *Custom repositories* → add `https://github.com/toadee/ids_ha_local`
(category: *Integration*) → install → restart Home Assistant.
(Or copy `custom_components/ids_hyyp_local/` into your HA `config/custom_components/`.)

### 5. Add it
*Settings → Devices & Services → Add Integration → "IDS Hyyp Local (MQTT)"*, then enter:

| Field | Value |
|-------|-------|
| MQTT broker host / port | your broker's IP, port **1884** |
| MQTT username / password | the Home Assistant login from step 1 (e.g. `ha_ids`) |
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
