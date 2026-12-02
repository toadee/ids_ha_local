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
CONF_ZONE_COUNT = "zone_count"          # how many zone entities to expose
CONF_POLL_INTERVAL = "poll_interval"    # seconds; 0 = event-driven only
CONF_PARTITION = "partition"            # partition the alarm panel controls

# Proxy / upstream (only used when CONF_ENABLE_PROXY is on)
CONF_UPSTREAM_HOST = "upstream_host"
CONF_UPSTREAM_PORT = "upstream_port"
CONF_UPSTREAM_SNI = "upstream_sni"
CONF_UPSTREAM_USERNAME = "upstream_username"   # default: "00010000" + device_id
CONF_UPSTREAM_PASSWORD = "upstream_password"   # the module's cloud MQTT password
CONF_UPSTREAM_CLIENTID = "upstream_clientid"   # default: device_id
DEFAULT_UPSTREAM_HOST = "mqtt.trintel.co.za"
DEFAULT_UPSTREAM_PORT = 8883
UPSTREAM_USERNAME_PREFIX = "00010000"

# Defaults
DEFAULT_PORT = 1883
DEFAULT_ZONE_COUNT = 16
DEFAULT_POLL_INTERVAL = 60
DEFAULT_PARTITION = 1
MAX_ZONES = 64

DATA_CLIENT = "client"

# Dispatcher signal (per entry) fired when new state arrives
SIGNAL_UPDATE = "ids_hyyp_local_update_{}"
