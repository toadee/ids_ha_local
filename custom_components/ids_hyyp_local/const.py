"""Constants for the ids_hyyp_local integration."""

DOMAIN = "ids_hyyp_local"
MANUFACTURER = "IDS"
MODEL = "X-Series (local MQTT)"

# Config entry keys
CONF_BROKER = "broker"
CONF_PORT = "port"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_DEVICE_ID = "device_id"
CONF_CODE = "code"
CONF_ENABLE_PROXY = "enable_proxy"

# Options keys
CONF_ZONE_NAMES = "zone_names"          # {zone_number(str): "Friendly name"}
CONF_ZONE_COUNT = "zone_count"          # max zones to expose when not auto-detected
CONF_HIDE_UNUSED = "hide_unused_zones"  # only expose zones assigned to a partition
CONF_POLL_INTERVAL = "poll_interval"    # seconds; 0 = event-driven only
CONF_PARTITION = "partition"            # partition the alarm panel controls
CONF_PROFILES = "profiles"              # list of custom arming profiles
CONF_STAY_NAMES = "stay_profile_names"  # {profile_number(str): "Friendly name"}

# Stored in entry.data (not user-facing): zones the panel reports as in use.
DATA_DETECTED_ZONES = "detected_zones"

# Proxy / upstream (only used when CONF_ENABLE_PROXY is on)
CONF_UPSTREAM_HOST = "upstream_host"
CONF_UPSTREAM_PORT = "upstream_port"
CONF_UPSTREAM_SNI = "upstream_sni"
CONF_UPSTREAM_USERNAME = "upstream_username"   # default: "00010000" + device_id
CONF_UPSTREAM_PASSWORD = "upstream_password"   # the module's cloud MQTT password
CONF_UPSTREAM_CLIENTID = "upstream_clientid"   # default: device_id
# The module's hostname is DNS-overridden to point at the local broker, so the
# bridge must dial the name it CNAMEs to, which the override does not touch.
DEFAULT_UPSTREAM_HOST = "mqtt-ha.trintel.co.za"
OVERRIDDEN_UPSTREAM_HOST = "mqtt.trintel.co.za"
DEFAULT_UPSTREAM_PORT = 8883
UPSTREAM_USERNAME_PREFIX = "00010000"

# Defaults
DEFAULT_PORT = 1883
DEFAULT_ZONE_COUNT = 16
DEFAULT_POLL_INTERVAL = 60
DEFAULT_PARTITION = 1
MAX_ZONES = 64
MAX_STAY_PROFILES = 4

# Arming profile modes
PROFILE_MODE_AWAY = "away"
PROFILE_MODE_STAY = "stay"

DATA_CLIENT = "client"

# Dispatcher signal (per entry) fired when new state arrives
SIGNAL_UPDATE = "ids_hyyp_local_update_{}"

# Frontend card
CARD_URL = "/ids_hyyp_local/ids-hyyp-card.js"
CARD_FILENAME = "ids-hyyp-card.js"
PANEL_URL_PATH = "ids-hyyp"
