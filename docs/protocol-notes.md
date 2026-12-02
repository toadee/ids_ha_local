# IDS X-series — local MQTT protocol reference

The reference for the MQTT application protocol that `ids_hyyp_local` speaks to an
IDS X-series IP module over a local broker. Device identifiers below are placeholders;
substitute your own module's values.

## Connection

- MQTT 3.1 (protocol name `MQIsdp`), keepalive 60s.
- Client ID: the module's device ID, e.g. `<DEVICE_ID>`.
- Username: `00010000` + device ID.
- The module publishes/subscribes under a per-device topic tree (below).

## Topics

Base: `00010000/<DEVICE_ID>/xseries01`

| Topic | Direction | Purpose |
|-------|-----------|---------|
| `<base>/<`  | to module   | commands (QoS 0) |
| `<base>/>/<correlation>` | from module | responses (QoS 1), correlated to a request |
| `<base>/>`  | from module | unsolicited events (QoS 1) |

Request/response are matched by a correlation token carried in the command and echoed
onto the response topic.

## Command envelope (to module)

`{"c":[<unixtime>, "<correlation>", [<verb>, <code>, <args...>]]}`

| Verb       | Args after code        | Meaning                               |
|------------|------------------------|---------------------------------------|
| `arm`      | partition              | arm AWAY on that partition            |
| `stay`     | partition, stayProfile | arm STAY on partition, profile N      |
| `disarm`   | partition              | disarm that partition                 |
| `bypass`   | zone                   | bypass a zone (1-based)               |
| `unbypass` | zone                   | clear bypass on a zone                |
| `rep`      | "state"/"settings", key| request a report                      |

`<code>` is the user arm/disarm code. Partitions and zones are 1-based.

## Response envelope (from module)

`{"x":[<unixtime>, <code>, <data>]}` (code 0 = OK). `data` shape depends on the request:

- `rep state zones` → a 64-element per-zone **bitfield**: bit0 (1) = open/violated,
  bit2 (4) = bypassed (e.g. 5 = open + bypassed).
- `rep settings zones_in_partitions` → `{ "<partition>": [8-byte bitmap], ... }`
- `rep settings zones_in_stayprofiles` → `{ "<profile>": [8-byte bitmap], ... }`

## Event envelope (from module, unsolicited)

`{"e":[<ts>, [[<event_ts>, 2000, {"event_num":N, "partition":P, "data":D}]]]}`

| event_num | meaning          | notes              |
|-----------|------------------|--------------------|
| 65        | zone bypassed    | data = zone number |
| 87        | zone unbypassed  | data = zone number |
| 2         | disarmed         |                    |
| 1         | armed stay       | tentative          |
| 7         | armed away       | tentative          |

Some event codes are still being confirmed.

## Implementation

All of the above is implemented in
[`custom_components/ids_hyyp_local/protocol.py`](../custom_components/ids_hyyp_local/protocol.py),
which has no Home Assistant dependencies and can be exercised standalone.
