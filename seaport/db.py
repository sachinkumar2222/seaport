"""SQLite database initialization, telemetry storage, and persistent counters."""

import sqlite3
import time

from .config import COUNTER_KEYS, DB_PATH, HISTORY_KEEP_DAYS, RFID_EVENT_KEEP_DAYS, TELEMETRY_COLS

def db():
    return sqlite3.connect(DB_PATH)


def init_db():
    conn = db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS telemetry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL,
            dc_voltage REAL, dc_current_mA REAL, dc_power_mW REAL,
            dc_state TEXT, dc_phase TEXT, dc_pos_pct REAL,
            sv_voltage REAL, sv_current_mA REAL, sv_power_mW REAL,
            servo_state TEXT, servo_angle INTEGER, hoist_pct REAL,
            motor2_dir TEXT, motor2_enabled INTEGER,
            us_cm REAL                  -- trolley distance from the HC-SR04
        )""")
    _tel_cols = [r[1] for r in conn.execute("PRAGMA table_info(telemetry)")]
    if "motor2_dir" not in _tel_cols:
        conn.execute("ALTER TABLE telemetry ADD COLUMN motor2_dir TEXT")
    if "motor2_enabled" not in _tel_cols:
        conn.execute("ALTER TABLE telemetry ADD COLUMN motor2_enabled INTEGER")
    if "motor2_pwm" in _tel_cols:
        conn.execute(
            "UPDATE telemetry SET motor2_enabled = CASE WHEN motor2_pwm > 0 THEN 1 ELSE 0 END "
            "WHERE motor2_enabled IS NULL AND motor2_pwm IS NOT NULL"
        )
    if "hoist_pct" not in _tel_cols:
        conn.execute("ALTER TABLE telemetry ADD COLUMN hoist_pct REAL")   # upgrade from v4
    if "us_cm" not in _tel_cols:
        conn.execute("ALTER TABLE telemetry ADD COLUMN us_cm REAL")       # upgrade from v8
    # Additive migration: existing history is retained; old road readings remain NULL.
    for col, typ in {
        "road_voltage": "REAL", "road_current_mA": "REAL", "road_power_mW": "REAL",
        "motorA_dir": "TEXT", "road_pwm_percent": "REAL", "road_output_percent": "REAL",
        "road_sensor_detected": "INTEGER", "road_motor_sensor_paused": "INTEGER",
        "road_overcurrent": "INTEGER", "road_overcurrent_stops": "INTEGER", "ina_road_ok": "INTEGER"
    }.items():
        if col not in _tel_cols:
            conn.execute(f"ALTER TABLE telemetry ADD COLUMN {col} {typ}")
    conn.execute("""CREATE TABLE IF NOT EXISTS road_motor_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, event TEXT NOT NULL,
        detail TEXT NOT NULL, current_ma REAL, trips INTEGER NOT NULL DEFAULT 0)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_road_motor_events_ts ON road_motor_events(ts)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_telemetry_ts ON telemetry(ts)")
    conn.execute("CREATE TABLE IF NOT EXISTS counters (key TEXT PRIMARY KEY, value REAL NOT NULL)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS move_cycles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_ts REAL NOT NULL,
            ended_ts REAL,
            result TEXT,                -- completed | aborted
            duration_s REAL,
            outbound_avg_mA REAL,
            return_avg_mA REAL,
            avg_current_mA REAL,
            peak_current_mA REAL,
            energy_mWh REAL
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_cycles_ts ON move_cycles(started_ts)")
    conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")

    # ---- RFID container tracking (v6) ----
    conn.execute("""
        CREATE TABLE IF NOT EXISTS containers (
            epc TEXT PRIMARY KEY,
            container_no TEXT, line_code TEXT, line_name TEXT, color TEXT,
            cargo TEXT, weight_t REAL, destination TEXT, iso_type TEXT, seal TEXT,
            bay INTEGER, row_no INTEGER, tier INTEGER, slot INTEGER,
            tracked INTEGER DEFAULT 1,
            status TEXT,                -- present | missing | unknown | untracked
            reads INTEGER DEFAULT 0, rssi REAL, antenna INTEGER, freq_khz INTEGER,
            first_seen REAL, last_seen REAL, missing_since REAL,
            created_ts REAL, edited INTEGER DEFAULT 0,
            preloaded INTEGER DEFAULT 0
        )""")
    if "preloaded" not in [r[1] for r in conn.execute("PRAGMA table_info(containers)")]:
        conn.execute("ALTER TABLE containers ADD COLUMN preloaded INTEGER DEFAULT 0")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS rfid_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL, epc TEXT, container_no TEXT, line_code TEXT, line_name TEXT,
            kind TEXT,                  -- session_start | session_end | new | missing | returned |
                                        -- reader_down | reader_up | edited | tracking | cleared
            severity TEXT,              -- alert | warn | info
            detail TEXT,
            ack INTEGER DEFAULT 0, ack_ts REAL,
            session_id INTEGER
        )""")
    if "session_id" not in [r[1] for r in conn.execute("PRAGMA table_info(rfid_events)")]:
        conn.execute("ALTER TABLE rfid_events ADD COLUMN session_id INTEGER")   # upgrade from v6
    conn.execute("CREATE INDEX IF NOT EXISTS idx_rfid_events_ts ON rfid_events(ts)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS rfid_scans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL, tracked INTEGER, present INTEGER, missing INTEGER,
            total_reads INTEGER, read_rate REAL, avg_rssi REAL, running INTEGER
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_rfid_scans_ts ON rfid_scans(ts)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS road_trucks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tag_id TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            state TEXT NOT NULL DEFAULT 'unknown',
            created_ts REAL NOT NULL,
            last_transition_ts REAL
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_road_trucks_tag ON road_trucks(tag_id)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS road_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL,
            tag_id TEXT NOT NULL,
            truck_name TEXT NOT NULL,
            event TEXT NOT NULL,
            direction TEXT NOT NULL,
            rssi REAL
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_road_events_ts ON road_events(ts)")

    # One-time import of the previous single-sensor 'readings' table.
    done = conn.execute("SELECT value FROM meta WHERE key = 'readings_migrated'").fetchone()
    has_old = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='readings'").fetchone()
    if has_old and not done:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(readings)")]
        sv_state = "servo_state" if "servo_state" in cols else "NULL"
        sv_angle = "servo_angle" if "servo_angle" in cols else "NULL"
        n = conn.execute(f"""
            INSERT INTO telemetry (ts, dc_voltage, dc_current_mA, dc_power_mW, dc_state, servo_state, servo_angle)
            SELECT timestamp, voltage, current_mA, power_mW, motor_state, {sv_state}, {sv_angle}
            FROM readings ORDER BY id""").rowcount
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('readings_migrated', ?)", (str(time.time()),))
        print(f"[DB] imported {n} rows from the old 'readings' table into 'telemetry'")
    conn.execute("CREATE TABLE IF NOT EXISTS access_events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, elapsed_s REAL NOT NULL, detail TEXT NOT NULL)")
    conn.commit()
    conn.close()
    print(f"[DB] Ready: {DB_PATH}")


init_db()


def insert_telemetry(d, ts):
    try:
        d = dict(d)
        if d.get("ina_road_ok") is not True:
            for k in ("road_voltage", "road_current_mA", "road_power_mW"):
                d[k] = None
        conn = db()
        conn.execute(
            f"INSERT INTO telemetry ({', '.join(TELEMETRY_COLS)}) VALUES ({', '.join('?' * len(TELEMETRY_COLS))})",
            [ts] + [d.get(c) for c in TELEMETRY_COLS[1:]])
        conn.commit()
        conn.close()
    except Exception as e:
        print("[DB] insert error:", e)


def delete_old_rows(days=HISTORY_KEEP_DAYS):
    try:
        conn = db()
        conn.execute("DELETE FROM telemetry WHERE ts < ?", (time.time() - days * 86400,))
        conn.execute("DELETE FROM road_motor_events WHERE ts < ?", (time.time() - days * 86400,))
        conn.execute("DELETE FROM rfid_scans WHERE ts < ?", (time.time() - days * 86400,))
        conn.execute("DELETE FROM rfid_events WHERE ts < ? AND ack = 1",
                     (time.time() - RFID_EVENT_KEEP_DAYS * 86400,))
        conn.commit()
        conn.close()
    except Exception as e:
        print("[DB] cleanup error:", e)


def save_counters(snapshot):
    try:
        conn = db()
        conn.executemany("INSERT OR REPLACE INTO counters (key, value) VALUES (?, ?)", list(snapshot.items()))
        conn.commit()
        conn.close()
    except Exception as e:
        print("[DB] counter save error:", e)


def load_counters():
    c = {k: 0.0 for k in COUNTER_KEYS}
    conn = db()
    for key, value in conn.execute("SELECT key, value FROM counters"):
        if key in c:
            c[key] = float(value)
    conn.close()
    if not c["since"]:
        c["since"] = time.time()
        save_counters(c)
    return c


counters = load_counters()
