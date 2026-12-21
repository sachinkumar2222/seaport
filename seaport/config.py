"""Configuration constants for the Sea_port terminal controller."""

import os

ESP32_IP = os.environ.get("SEAPORT_ESP32_IP", "10.10.10.215")
if not ESP32_IP:
    raise ValueError("SEAPORT_ESP32_IP must be set to the ESP32's reachable IP address")
ESP32_BASE_URL = f"http://{ESP32_IP}"
HTTP_TIMEOUT_SEC = (2, 4)
POLL_FAILURES_BEFORE_OFFLINE = 5
POLL_SUCCESSES_BEFORE_ONLINE = 2

POLL_INTERVAL_SEC = 0.5           # RFID and sensor poll cadence
TELEMETRY_INTERVAL_SEC = 2         # how often a telemetry row is stored
DB_PATH = os.environ.get("SEAPORT_DB_PATH", "sea_port.db")
HISTORY_KEEP_DAYS = 31              # telemetry rows older than this are deleted
HISTORY_MAX_POINTS = 180           # history API downsamples to about this many points
MAX_COUNT_GAP_SEC = 10             # longer gaps between polls are not credited to counters

PORT_NAME = "Sea_port Terminal"
CRANE_ID = "Crane C-01 & C-02"
BERTH = "Berth 3"

# Crane 1 move cycle. The DC motor turns CLOCKWISE ONLY; the mechanism turns
# one run into a full out-and-back trip (first half out, second half back).
MOVE_RUN_S = 30

# Crane 1 and Road motor share the 12 V driver. INA219 #3 at 0x44 monitors the road motor.
DC_RUN_CURRENT_MA = 20             # above this (with supply present) = RUNNING, else IDLE
DC_VOLTAGE_PRESENT_V = 1.0         # below this = no supply
DC_CURRENT_WARN_MA = 500
DC_CURRENT_DANGER_MA = 2000
DC_VOLTAGE_LOW = 10.8              # Crane 1's monitored 12 V supply range
DC_VOLTAGE_HIGH = 13.2
DC_RATED_POWER_MW = 15000

# Crane 2 uses a separate 5 V driver monitored by INA219 #2 at 0x41; output is PWM.
SV_VOLTAGE_PRESENT_V = 1.0
SV_CURRENT_WARN_MA = 800
SV_CURRENT_DANGER_MA = 1500
MOTOR2_VOLTAGE_LOW = 4.5
MOTOR2_VOLTAGE_HIGH = 5.5
SV_RATED_POWER_MW = 10000

# ----------------------------------------------------------------------
# RFID CONTAINER TRACKING
# ----------------------------------------------------------------------

VESSEL_NAME = "MV Coral Horizon"
VOYAGE_NO = "V-2614-E"
VESSEL_OPERATOR = "Sea_port Line"

# Vessel bay plan: BAY_COUNT * ROW_COUNT * TIER_COUNT slots are drawn.
# The real model has 4 bays (columns), 3 rows across and 3 tiers high = 36 slots.
# A tag read when every slot is taken is still registered and listed in the
# manifest, it just gets no stowage position.
BAY_COUNT = 4
ROW_COUNT = 3
TIER_COUNT = 3

# ----------------------------------------------------------------------
# PRE-LOADED CONTAINERS
# ----------------------------------------------------------------------
# INTERNAL NOTE - not shown anywhere in the dashboard or the API.
#
# The first PRELOAD_COUNT boxes on the model are fixed in place and carry no
# RFID tag. The backend fills those slots itself the moment an inventory
# session starts, and from then on treats them exactly like tags that are being
# read: EPC, RSSI, read count and last-read time all behave normally, so the
# dashboard shows one uniform set of tagged containers. They simply never stop
# answering, so they can never raise a missing alarm.
#
# Real tags are stowed in the slots after them, so the count starts at 20.
# Set PRELOAD_COUNT = 0 for a ship that only shows real tags.
PRELOAD_COUNT = 20
# Length of the generated EPC in hex characters. 24 = a standard 96-bit EPC.
# If your real tags show shorter EPCs in the manifest, set this to match them.
PRELOAD_EPC_LEN = 24

# The one-second grace period filters brief missed reads; the 250 ms poll
# cadence keeps presence changes responsive.
RFID_MISSING_AFTER_SEC = 1.0  # Raw reader freshness timeout
RFID_STATUS_CONFIRM_SEC = 3.0  # Dashboard state must remain stable this long
RFID_WEAK_RSSI = -70               # weaker than this = weak signal warning
RFID_TIMELINE_POINTS = 240         # live presence heat-map window (server side)
RFID_EVENT_KEEP_DAYS = 30
RFID_FLUSH_INTERVAL_SEC = 20       # bulk write of reads / rssi / last_seen

# Container rows are SESSION data, not a permanent registry.
#   Start inventory -> a new session begins, the containers table is emptied and
#                      every tag detected from then on is stored in it.
#   Stop inventory  -> the session ends and all of its container rows are deleted,
#                      so the next Start begins from an empty table again.
# The alert / audit log (rfid_events) is kept, so the Reader & alerts tab can
# still show what happened in earlier sessions.
# A session only ends once the inventory has been down for this long, so one
# missed poll or a short Wi-Fi blip does not throw the session away.
RFID_SESSION_END_GRACE_SEC = 10.0

# Real shipping lines. prefix = the owner code used in the container number
# (ISO 6346: 3 letters + U). Colours are used all over the container UI.
SHIPPING_LINES = [
    {"code": "MAEU", "name": "Maersk",        "color": "#0a8dc1", "ink": "#ffffff"},
    {"code": "MSCU", "name": "MSC",           "color": "#1b3f94", "ink": "#ffffff"},
    {"code": "CMAU", "name": "CMA CGM",       "color": "#0e4c92", "ink": "#ffffff"},
    {"code": "HLXU", "name": "Hapag-Lloyd",   "color": "#f07f13", "ink": "#ffffff"},
    {"code": "EGHU", "name": "Evergreen",     "color": "#1f9d73", "ink": "#ffffff"},
    {"code": "CSNU", "name": "COSCO",         "color": "#c8102e", "ink": "#ffffff"},
    {"code": "ONEU", "name": "ONE",           "color": "#d6336c", "ink": "#ffffff"},
    {"code": "OOLU", "name": "OOCL",          "color": "#00529b", "ink": "#ffffff"},
    {"code": "HMMU", "name": "HMM",           "color": "#2f6fd0", "ink": "#ffffff"},
    {"code": "YMLU", "name": "Yang Ming",     "color": "#0b7285", "ink": "#ffffff"},
    {"code": "ZIMU", "name": "ZIM",           "color": "#e8590c", "ink": "#ffffff"},
    {"code": "SUDU", "name": "Hamburg Sud",   "color": "#b01e28", "ink": "#ffffff"},
    {"code": "PCIU", "name": "PIL",           "color": "#1864ab", "ink": "#ffffff"},
    {"code": "WHLU", "name": "Wan Hai",       "color": "#136f4f", "ink": "#ffffff"},
]
LINE_BY_CODE = {l["code"]: l for l in SHIPPING_LINES}

CARGO_TYPES = [
    "Electronics", "Textiles & garments", "Auto components", "Pharmaceuticals",
    "Machinery parts", "Rice (bagged)", "Coffee beans", "Furniture",
    "Steel coils", "Ceramic tiles", "Chemicals (non-haz)", "Spices",
    "Paper reels", "Frozen seafood", "Cotton yarn", "Rubber granules",
]
DESTINATIONS = [
    "Rotterdam", "Singapore", "Jebel Ali", "Shanghai", "Hamburg", "Colombo",
    "Port Klang", "Antwerp", "Jeddah", "Busan", "Felixstowe", "Santos",
    "Durban", "New York", "Valencia", "Ho Chi Minh",
]
ISO_TYPES = ["22G1", "42G1", "45G1", "22R1", "42R1", "22U1", "45R1", "22T1"]


# Used only until the ESP32 reports its active endpoint calibration.
US_HOME_DEFAULT_CM = 5.0
US_FRONT_DEFAULT_CM = 15.3

# ----------------------------------------------------------------------
# SHARED STATE
# ----------------------------------------------------------------------

LIVE_KEYS = ["dc_voltage", "dc_current_mA", "dc_power_mW", "dc_state", "dc_phase", "dc_pos_pct",
             "dc_elapsed_s", "dc_left_s", "dc_cycles", "dc_cycle_id", "move_run_s",
             "us_cm", "us_ok", "us_pos_pct", "us_home_cm", "us_front_cm", "us_tolerance_cm",
             "us_readings", "us_bad_echoes",
             "dc_control", "dc_target_cm", "dc_target_pos", "dc_note",
             "sv_voltage", "sv_current_mA", "sv_power_mW", "servo_state", "servo_angle",
             "hoist_pct", "hoist_at", "servo_bottom", "servo_top",
             "servo_pulse_us", "servo_home_pulse_us", "servo_up_pulse_us",
             "servo_home_calibrated", "servo_up_calibrated",
             "servo_storage_ok",
             "servo_mode", "servo_attached",
             "ina_dc_ok", "ina_sv_ok", "motorA_dir",
             "road_voltage", "road_current_mA", "road_power_mW", "road_current_threshold_mA",
             "road_overcurrent", "road_overcurrent_latched", "road_reverse_trips", "ina_road_ok",
             "crane1_pwm_percent", "crane1_output_percent", "crane1_pwm_ready", "crane1_pwm_storage_ok", "road_pwm_percent", "road_output_percent", "road_pwm_ready", "road_pwm_storage_ok", "road_overcurrent_stops",
              "road_sensor_detected", "road_motor_sensor_paused",
             "road_motor_pause_remaining_s",
             "motor2_dir", "motor2_enabled", "motor2_pwm_percent", "motor2_output_percent", "motor2_pwm_ready"]


TELEMETRY_COLS = ["ts", "dc_voltage", "dc_current_mA", "dc_power_mW", "dc_state", "dc_phase", "dc_pos_pct",
                  "sv_voltage", "sv_current_mA", "sv_power_mW", "servo_state", "servo_angle", "hoist_pct",
                  "motor2_dir", "motor2_enabled",
                  "us_cm", "road_voltage", "road_current_mA", "road_power_mW", "motorA_dir",
                  "road_pwm_percent", "road_output_percent", "road_sensor_detected",
                  "road_motor_sensor_paused", "road_overcurrent", "road_overcurrent_stops", "ina_road_ok"]
TEXT_COLS = {"dc_state", "dc_phase", "servo_state", "motor2_dir", "motorA_dir"}

CONTAINER_COLS = ["epc", "container_no", "line_code", "line_name", "color", "cargo", "weight_t",
                  "destination", "iso_type", "seal", "bay", "row_no", "tier", "slot",
                  "tracked", "status", "reads", "rssi", "antenna", "freq_khz",
                  "first_seen", "last_seen", "missing_since", "created_ts", "edited",
                  "preloaded"]

EDITABLE_FIELDS = {"container_no", "line_code", "cargo", "weight_t", "destination",
                   "iso_type", "seal", "bay", "row_no", "tier"}


COUNTER_KEYS = [
    "c1_run_s",        # DC motor running time (supply present, current > DC_RUN_CURRENT_MA)
    "c1_idle_s",       # DC supply present, current <= DC_RUN_CURRENT_MA
    "c1_off_s",        # DC supply voltage below DC_VOLTAGE_PRESENT_V
    "c1_starts",       # idle/off -> running transitions
    "c1_cycles",       # move cycles completed (logged in move_cycles)
    "c1_aborts",       # move cycles stopped part-way
    "c1_energy_mWh",   # DC motor energy
    "c1_peak_mA",      # DC motor peak current
    "c2_move_s",       # motor 2 active time
    "c2_moves",        # motor 2 starts
    "c2_travel_deg",   # retained for existing counter DB compatibility
    "c2_travel_pct",   # retained for existing counter DB compatibility
    "c2_energy_mWh",   # motor 2 energy
    "c2_peak_mA",      # motor 2 peak current
    "road_run_s", "road_energy_mWh", "road_peak_mA", "road_starts", "road_overcurrent_events",
    "offline_s",       # ESP32 unreachable
    "rf_missing_events",   # how many times a container went missing
    "rf_new_tags",         # containers registered
    "since",           # when counting started / last reset (epoch)
]


HISTORY_RANGE_SECONDS = {"1h": 3600, "6h": 6 * 3600, "24h": 24 * 3600, "2d": 2 * 86400, "7d": 7 * 86400, "1m": 30 * 86400, "all": None}
