"""Shared Flask app instance and thread-safe runtime state."""

import threading
from collections import deque
from flask import Flask

from .config import LIVE_KEYS, RFID_TIMELINE_POINTS

app = Flask(__name__)

data_lock = threading.Lock()
latest_data = {k: None for k in LIVE_KEYS}
latest_data.update({"connected": False, "last_update": None})

rfid_lock = threading.RLock()
containers = {}                 # epc -> dict (authoritative in-memory registry)
reader_state = {                # last reader status reported by the ESP32
    "initialized": False, "running": False, "requested_running": None, "phase": "UNKNOWN",
    "power_cdbm": 0, "antenna": None, "unique_tags": 0, "present_tags": 0, "max_tags": 60,
    "total_reads": 0, "frames": 0, "bad_crc": 0, "invalid_tags": 0, "uptime_s": 0,
    "error": "", "last_reply": "", "last_frame": "", "read_rate": 0.0, "online": False,
    "power_sweep_state": 0, "power_sweep_tags": 0, "power_sweep_steps": 0,
    "power_sweep_selected_cdbm": 0, "power_sweep_min_cdbm": 2000,
    "power_sweep_max_cdbm": 3000, "power_sweep_message": "Startup tag check pending",
    "last_seen_ts": None,
}
rfid_timeline = deque(maxlen=RFID_TIMELINE_POINTS)   # [{ts, present:{epc:1/0}}]
rfid_runtime = {"last_total_reads": None, "last_rate_ts": None, "last_flush": 0.0,
                "reader_was_up": None, "down_since": None, "dirty": set()}
# the inventory session that the container rows belong to
rfid_session = {"id": None, "active": False, "started": None, "ended": None,
                "registered": 0, "missing_events": 0, "last_summary": None}


runtime = {
    "c1_state": "unknown", "c1_state_since": None,
    "c2_moving": False, "road_previous": None,
    "last_ok_ts": None, "last_attempt_ts": None, "last_telemetry_ts": 0.0,
    "cycle": None,       # open move cycle being measured
    "closed_cycle_id": None,
}


access_lock = threading.Lock()
access_state = {"status": "WAITING", "elapsed_s": 0, "sensor": None, "matched": [], "since": None, "last": None, "alerted": False}
