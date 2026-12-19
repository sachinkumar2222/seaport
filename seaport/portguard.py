"""PortGuard event/dispatch engine, camera monitoring, and DLT status widgets."""

import json
import math
import os
import re
import statistics
import threading
import time
import uuid
from collections import deque
from urllib.parse import quote

import requests
from flask import Response, jsonify, request

from .config import (
    DC_CURRENT_WARN_MA, ESP32_BASE_URL, LIVE_KEYS, RFID_WEAK_RSSI, SV_CURRENT_WARN_MA,
)
from .db import counters, db
from .state import app, containers, rfid_lock

# ======================================================================
# PORTGUARD EVENT / DISPATCH ENGINE (prototype only)
# ======================================================================
# The existing dashboard, endpoints and database stay intact. All new
# tables are additive. Camera processing is optional and runs off-thread.

PG_LOCK = threading.RLock()
PG_STARTED = time.monotonic()
PG = {
    "raw": {}, "last_good": 0.0, "order": None, "previous": {}, "previous_tags": {},
    "last_tick": None, "road_mwh": 0.0, "last_refresh": 0.0, "cycle": None,
    "maintenance": {}, "alarm_until": 0.0, "alarm_pattern": 0,
    "alarm_id": 0, "alarm_code": "", "last_siren_send": 0, "pending_siren": deque(),
}

# Pattern number is stable for DLT, physical buzzer and dashboard audio.
# Distinct pulse counts/timing; the browser also uses distinct pitches.
PG_ALERTS = {
    "travel_warning": ("Crane travel warning", "warning", 1, [880, 660]),
    "travel_limit_stop": ("Crane travel limit stop", "critical", 2, [1160, 560, 1160]),
    "crane1_suspected_jam": ("Crane 1 suspected jam", "critical", 3, [360, 360, 950]),
    "crane1_overload": ("Crane 1 overcurrent", "critical", 4, [720, 1050, 720]),
    "crane2_overload": ("Crane 2 overcurrent", "critical", 5, [540, 820, 1080]),
    "road_overcurrent": ("Road motor overcurrent", "critical", 6, [260, 780, 260]),
    "position_sensor_stale": ("Position sensor stale", "critical", 7, [1300, 900, 500]),
    "controller_link_timeout": ("ESP32 communication lost", "critical", 8, [440, 440, 220]),
    "crane1_current_sensor_fault": ("Crane 1 INA219 fault", "critical", 9, [650, 350, 650]),
    "crane2_current_sensor_fault": ("Crane 2 INA219 fault", "critical", 10, [850, 350, 850]),
    "road_current_sensor_fault": ("Road INA219 fault", "critical", 11, [1050, 350, 1050]),
    "dispatch_lease_expired": ("Dispatch connection expired", "critical", 12, [350, 700, 1050]),
    "truck_tag_lost": ("Truck RFID lost during loading", "critical", 13, [950, 450, 450]),
    "movement_interlock": ("Conflicting motor movements", "critical", 14, [1450, 700, 1450]),
    "inactivity_timeout": ("Automatic idle shutdown", "warning", 15, [420, 320, 220]),
    "operator_stop": ("Operator stop", "critical", 16, [650, 650, 650, 260]),
    "unauthorised_truck": ("Unauthorised truck or ambiguous RFID", "critical", 17, [1200, 1200, 400]),
    "unexpected_absence": ("Unexpected container absence", "critical", 18, [890, 390, 890, 390]),
    "cargo_mismatch": ("Cargo dispatch mismatch", "critical", 19, [1100, 550, 1100, 550]),
    "obstruction": ("Loading zone obstruction", "critical", 20, [1500, 450, 900]),
    "camera_unavailable": ("Camera unavailable", "warning", 21, [500, 950, 500]),
    "maintenance": ("Equipment inspection recommended", "warning", 22, [390, 590, 790]),
    "truck_delay": ("Truck turnaround delay", "warning", 23, [700, 700, 450, 450]),
    "rfid_unavailable": ("RFID reader unavailable", "warning", 24, [600, 300, 300]),
    "positioning_fault": ("Crane positioning fault", "warning", 25, [1000, 800, 600]),
    "rfid_weak": ("RFID weak signal", "warning", 26, [1100, 700]),
    "dc_current_warning": ("Crane 1 high current", "warning", 27, [600, 850]),
    "sv_current_warning": ("Crane 2 high current", "warning", 28, [750, 1050]),
    "dc_voltage_warning": ("Crane 1 supply out of range", "warning", 29, [300, 650]),
    "sv_voltage_warning": ("Crane 2 supply out of range", "warning", 30, [450, 750]),
    "dispatch_aborted": ("Dispatch aborted or controller restarted", "critical", 31, [1250, 450, 250]),
    "sensor_fault": ("Sensor or controller fault", "critical", 32, [950, 650, 350]),
}

PG_CAMERA = {
    "url": os.environ.get("SEAPORT_CAMERA_RTSP", ""), "required": False,
    "roi": [0.15, 0.15, 0.7, 0.7], "state": "disabled", "last": 0.0,
    "score": None, "baseline": None, "calibrate": False, "jpg": None,
    "threshold": 0.08, "candidate": None, "count": 0, "error": "",
}
PG_CAMERA_LOCK = threading.Lock()
PG_DWELL_S = 30.0
PG_CAMERA_MAX_AGE = 4.0
PG_CATALOG = {}
PG_EXTRA_KEYS = [
    "reset_reason", "boots", "uptime_s", "i2c_found", "ina_dc_drops", "ina_sv_drops",
    "ina_road_drops", "i2c_bus_clears", "motorA_pwm_percent", "portguard.pg_actual_pwm",
    "portguard.pg_arrival", "portguard.pg_buzzer_active", "portguard.pg_buzzer_configured",
    "portguard.pg_buzzer_output", "portguard.pg_buzzer_pattern",
    "portguard.pg_buzzer_remote_pattern", "portguard.pg_c1_limit_ma", "portguard.pg_c1_used",
    "portguard.pg_c2_limit_ma", "portguard.pg_c2_stopped", "portguard.pg_c2_used",
    "portguard.pg_fault", "portguard.pg_fault_seq", "portguard.pg_home_clear",
    "portguard.pg_idle_sec", "portguard.pg_mode", "portguard.pg_order",
    "portguard.pg_slow_pwm", "portguard.pg_stage", "portguard.pg_stop_cm",
    "portguard.pg_tolerance_cm", "portguard.pg_truck_present", "portguard.pg_velocity_cm_s",
    "portguard.pg_warn_cm", "portguard.pg_warning", "rfid.antenna", "rfid.bad_crc",
    "rfid.dc_voltage", "rfid.device", "rfid.endpoints", "rfid.error", "rfid.frames",
    "rfid.initialized", "rfid.invalid_tags", "rfid.ip", "rfid.last_frame", "rfid.last_reply",
    "rfid.mac", "rfid.max_tags", "rfid.missing_after_ms", "rfid.phase", "rfid.power_cdbm",
    "rfid.power_sweep_max_cdbm", "rfid.power_sweep_message", "rfid.power_sweep_min_cdbm",
    "rfid.power_sweep_selected_cdbm", "rfid.power_sweep_state", "rfid.power_sweep_steps",
    "rfid.power_sweep_tags", "rfid.present_tags", "rfid.requested_running",
    "rfid.road_voltage", "rfid.running", "rfid.sv_voltage", "rfid.tags",
    "rfid.total_reads", "rfid.ui", "rfid.unique_tags", "rfid.uptime_s", "rfid.tags.count",
]


def pg_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def pg_exact(value):
    v = str(value or "").strip().upper()
    return v if re.fullmatch(r"[0-9A-F]{4,64}", v) else ""


def pg_connect():
    import sqlite3
    conn = db()
    conn.row_factory = sqlite3.Row
    return conn


def pg_init():
    with pg_connect() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS pg_events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, code TEXT NOT NULL,
        severity TEXT NOT NULL, title TEXT NOT NULL, detail TEXT NOT NULL, asset TEXT NOT NULL,
        active INTEGER NOT NULL, pattern INTEGER NOT NULL, tones TEXT NOT NULL,
        order_id TEXT, ack INTEGER DEFAULT 0)""")
        c.execute("""CREATE TABLE IF NOT EXISTS pg_orders(
        id TEXT PRIMARY KEY, truck_epc TEXT NOT NULL, cargo_epc TEXT NOT NULL,
        opened REAL NOT NULL, stage TEXT NOT NULL, arrived REAL, loading REAL,
        released REAL, completed REAL, result TEXT, mismatch INTEGER DEFAULT 0,
        expected_absence INTEGER DEFAULT 0, energy_mwh REAL DEFAULT 0, camera_required INTEGER DEFAULT 0)""")
        c.execute("""CREATE TABLE IF NOT EXISTS pg_cycles(
        id INTEGER PRIMARY KEY AUTOINCREMENT, started REAL, ended REAL, task TEXT, pwm REAL,
        avg_ma REAL, peak_ma REAL, energy_mwh REAL, result TEXT, duration_s REAL)""")
        c.execute("CREATE TABLE IF NOT EXISTS pg_metrics(key TEXT PRIMARY KEY, value REAL NOT NULL)")
        row = c.execute("SELECT value FROM pg_metrics WHERE key='road_mwh'").fetchone()
        PG["road_mwh"] = float(row[0]) if row else 0.0
        c.execute("UPDATE pg_orders SET stage='aborted', result='host restarted; manual reset required' WHERE stage NOT IN ('complete','aborted')")
        c.commit()


pg_init()


def pg_event(code, detail="", asset="terminal", active=True, info=False, order=None):
    # Event storage is independent from any browser; silence/reset events have no siren.
    with PG_LOCK:
        definition = PG_ALERTS.get(code)
        if definition and active and not info:
            title, severity, pattern, tones = definition
        else:
            title = definition[0] if definition else code.replace("_", " ").title()
            severity, pattern, tones = "info", 0, []
        oid = order or (PG["order"] or {}).get("id")
        now = time.time()
        with pg_connect() as c:
            cur = c.execute(
                """INSERT INTO pg_events(ts,code,severity,title,detail,asset,active,pattern,tones,order_id)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (now, code, severity, title, str(detail), str(asset), int(active), pattern, json.dumps(tones), oid),
            )
            event_id = cur.lastrowid
            c.commit()
        if pattern:
            PG["pending_siren"].append((event_id, pattern, code))
        return event_id


def pg_signal(code, condition, detail="", asset="terminal"):
    """Transition edge only; None means unknown and must not manufacture a clear."""
    if condition is None:
        return
    key = (code, asset)
    previous = PG["previous"].get(key)
    PG["previous"][key] = bool(condition)
    if condition and previous is not True:
        pg_event(code, detail, asset)
    elif previous is True and not condition:
        pg_event(code, "Condition cleared: " + detail, asset, active=False)


def pg_order_save():
    o = PG["order"]
    if not o:
        return
    keys = (
        "id", "truck_epc", "cargo_epc", "opened", "stage", "arrived", "loading",
        "released", "completed", "result", "mismatch", "expected_absence", "energy_mwh", "camera_required",
    )
    with pg_connect() as c:
        c.execute(
            "INSERT OR REPLACE INTO pg_orders(" + ",".join(keys) + ") VALUES(" + ",".join("?" for _ in keys) + ")",
            tuple(o.get(k) for k in keys),
        )
        c.commit()


def pg_call(action, **params):
    try:
        r = requests.post(ESP32_BASE_URL + "/portguard", params={"action": action, **params}, timeout=(0.8, 1.4))
        d = r.json()
        if not isinstance(d, dict):
            return {"error": "invalid firmware response"}, 502
        return d, r.status_code
    except (requests.RequestException, ValueError) as e:
        return {"error": "ESP32 PortGuard request failed: " + str(e)}, 502


def pg_apply_reply(reply):
    if "pg_stage" in reply:
        PG["raw"].setdefault("portguard", {}).update(reply)


def pg_healthy_rf(d):
    rf = (d or {}).get("rfid") or {}
    return rf.get("initialized") is True and rf.get("running") is True and rf.get("power_sweep_state") in (2, 3)


def pg_physical_tags(d):
    if not pg_healthy_rf(d):
        return set()
    return {
        epc
        for t in ((d.get("rfid") or {}).get("tags") or [])
        if t.get("present") is True
        and (epc := pg_exact(t.get("epc")))
        and pg_number(t.get("last_seen_seconds"))
        and t["last_seen_seconds"] <= 1.0
    }


def pg_registered():
    with pg_connect() as c:
        return {epc for r in c.execute("SELECT tag_id FROM road_trucks WHERE enabled=1") if (epc := pg_exact(r["tag_id"]))}


def pg_camera_state():
    with PG_CAMERA_LOCK:
        st = {k: v for k, v in PG_CAMERA.items() if k not in ("baseline", "jpg", "url", "candidate", "count", "calibrate")}
        st["configured"] = bool(PG_CAMERA["url"])
        if not st["configured"]:
            st["state"] = "disabled"
        elif time.monotonic() - st["last"] > PG_CAMERA_MAX_AGE:
            st["state"] = "unavailable"
        return st


def pg_camera_loop():
    # OpenCV is optional; no camera means disabled, not artificially clear.
    try:
        import cv2
        import numpy as np
    except ImportError:
        with PG_CAMERA_LOCK:
            PG_CAMERA["error"] = "Install opencv-python if an existing RTSP camera is to be used."
        return
    cap = None
    old_url = ""
    while True:
        with PG_CAMERA_LOCK:
            url = PG_CAMERA["url"]
        if url != old_url or cap is None:
            if cap:
                cap.release()
            cap = None
            old_url = url
            if url:
                try:
                    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 3000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 2000])
                except Exception:
                    cap = None
            if cap is None or not cap.isOpened():
                with PG_CAMERA_LOCK:
                    PG_CAMERA.update(state="unavailable" if url else "disabled", error="Cannot open RTSP stream" if url else "")
                if cap:
                    cap.release()
                cap = None
                time.sleep(1)
                continue
        ok, frame = cap.read()
        if not ok or frame is None:
            cap.release()
            cap = None
            with PG_CAMERA_LOCK:
                PG_CAMERA.update(state="unavailable", error="No camera frames")
            time.sleep(1)
            continue
        frame = cv2.resize(frame, (640, 360))
        with PG_CAMERA_LOCK:
            x, y, w, h = PG_CAMERA["roi"]
            x1, y1 = int(x * 640), int(y * 360)
            x2, y2 = int((x + w) * 640), int((y + h) * 360)
            roi = cv2.cvtColor(frame[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
            roi = cv2.GaussianBlur(roi, (5, 5), 0)
            if PG_CAMERA["calibrate"]:
                PG_CAMERA.update(baseline=roi.copy(), calibrate=False, candidate=None, count=0, state="unknown")
            base = PG_CAMERA["baseline"]
            if base is not None and base.shape == roi.shape:
                score = float(np.mean(cv2.absdiff(roi, base) > 30))
                candidate = "occupied" if score >= PG_CAMERA["threshold"] else "clear"
                PG_CAMERA["count"] = PG_CAMERA["count"] + 1 if PG_CAMERA["candidate"] == candidate else 1
                PG_CAMERA["candidate"] = candidate
                if PG_CAMERA["count"] >= 3:
                    PG_CAMERA["state"] = candidate
                PG_CAMERA["score"] = round(score, 4)
            else:
                PG_CAMERA.update(state="unknown", score=None)
            PG_CAMERA.update(last=time.monotonic(), error="")
            color = (0, 200, 0) if PG_CAMERA["state"] == "clear" else (0, 0, 255)
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(frame, PG_CAMERA["state"].upper(), (x1, max(y1 - 6, 15)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
            ret, jpg = cv2.imencode(".jpg", frame)
            PG_CAMERA["jpg"] = jpg.tobytes() if ret else None
        time.sleep(0.15)


def pg_tick(d, now):
    with PG_LOCK:
        if not d:
            if time.monotonic() - (PG["last_good"] or PG_STARTED) > 3:
                pg_signal("controller_link_timeout", True, "No recent ESP32 telemetry", "ESP32")
            if PG["cycle"]:
                PG["cycle"]["valid"] = False
            PG["last_tick"] = None
            return
        tick = time.monotonic()
        dt = tick - PG["last_tick"] if PG["last_tick"] is not None else 0
        dt = dt if 0 <= dt <= 2.5 else 0
        PG["last_tick"] = tick
        PG["raw"] = d
        PG["last_good"] = tick
        p = d.get("portguard") or {}
        fw = p.get("pg_stage")
        pg_signal("controller_link_timeout", False, "ESP32 telemetry restored", "ESP32")
        if not fw:
            return  # uploaded older firmware must not be mistaken for validated interlock
        fault = p.get("pg_fault") or ""
        previous_fault = PG.get("firmware_fault", "")
        if fault != previous_fault:
            PG["firmware_fault"] = fault
            if previous_fault and previous_fault != "controller_link_timeout":
                pg_event(previous_fault if previous_fault in PG_ALERTS else "sensor_fault", "Controller fault cleared", "ESP32", False)
            if fault:
                code = fault if fault in PG_ALERTS else "sensor_fault"
                if not (code == "controller_link_timeout" and PG["previous"].get((code, "ESP32"))):
                    pg_event(code, fault, "ESP32")
        trip = d.get("road_overcurrent_stops")
        if type(trip) is int:
            old_trip = PG.get("road_trip")
            if old_trip and old_trip[0] == d.get("boots") and trip > old_trip[1] and fault != "road_overcurrent":
                pg_event("road_overcurrent", "Firmware stop counter advanced by " + str(trip - old_trip[1]), "road")
            PG["road_trip"] = (d.get("boots"), trip)
        pg_signal("travel_warning", p.get("pg_warning") == "travel_limit_warning", "Position " + str(d.get("us_cm")) + " cm", "crane1")
        pg_signal("rfid_unavailable", not pg_healthy_rf(d), "Reader not ready", "RFID")
        # Source-specific health signals (false means an actual reported fault).
        for k, code, asset in (
            ("ina_dc_ok", "crane1_current_sensor_fault", "crane1"),
            ("ina_sv_ok", "crane2_current_sensor_fault", "crane2"),
            ("ina_road_ok", "road_current_sensor_fault", "road"),
        ):
            pg_signal(code, d[k] is False if k in d else None, "Sensor health", asset)

        def outside(k, lo, hi):
            v = d.get(k)
            return (v < lo or v > hi) if pg_number(v) and v > 1 else None

        pg_signal("dc_voltage_warning", outside("dc_voltage", 10.8, 13.2), "12 V supply outside configured range", "crane1")
        pg_signal("sv_voltage_warning", outside("sv_voltage", 4.5, 5.5), "5 V supply outside configured range", "crane2")
        for k, code, threshold, asset in (
            ("dc_current_mA", "dc_current_warning", DC_CURRENT_WARN_MA, "crane1"),
            ("sv_current_mA", "sv_current_warning", SV_CURRENT_WARN_MA, "crane2"),
        ):
            v = d.get(k)
            pg_signal(code, abs(v) > threshold if pg_number(v) else None, "Motor current " + str(v) + " mA", asset)
        note = str(d.get("dc_note") or "")
        pg_signal("positioning_fault", ("timed out" in note or "stale" in note or "not confirmed" in note), note, "crane1")
        cam = pg_camera_state()
        if cam["configured"]:
            pg_signal("obstruction", cam["state"] == "occupied" if cam["state"] in ("clear", "occupied") else None, "Camera ROI occupancy", "camera")
            pg_signal("camera_unavailable", cam["state"] == "unavailable", "RTSP frame unavailable", "camera")
        tags = pg_physical_tags(d)
        registered = pg_registered()
        visible = tags & registered
        if pg_healthy_rf(d):
            with rfid_lock:
                physical = {
                    pg_exact(epc): dict(c)
                    for epc, c in containers.items()
                    if not c.get("preloaded") and c.get("tracked") and pg_exact(epc) and pg_exact(epc) not in registered
                }
            previous = PG["previous_tags"]
            o = PG["order"]
            for epc, c in physical.items():
                st = c.get("status")
                old = previous.get(epc)
                if st == "missing" and old == "present":
                    if o and o["stage"] == "loading" and epc == o["cargo_epc"]:
                        o["expected_absence"] = 1
                        pg_order_save()
                        pg_event("expected_cargo_absence", "Assigned EPC no longer detected; operator confirmation required", epc, info=True)
                    else:
                        pg_signal("unexpected_absence", True, "Physical EPC missing after reader debounce", epc)
                        if o and o["stage"] in ("hold", "loading"):
                            o["mismatch"] = 1
                            pg_order_save()
                            pg_event("cargo_mismatch", "Unexpected EPC " + epc + " absent in order", epc)
                elif st == "present" and old == "missing":
                    pg_signal("unexpected_absence", False, "Physical EPC detected again", epc)
                    if o and epc == o["cargo_epc"] and o["stage"] == "loading":
                        o["expected_absence"] = 0
                        pg_order_save()
                if st in ("present", "missing"):
                    previous[epc] = st
                rssi = c.get("rssi")
                pg_signal("rfid_weak", st == "present" and pg_number(rssi) and rssi < RFID_WEAK_RSSI, "Signal " + str(rssi) + " dBm", epc)
        else:
            # Session or link outage is unknown rather than missing.
            PG["previous_tags"].clear()
        if d.get("road_sensor_detected") and pg_healthy_rf(d):
            since = PG.get("access_since") or tick
            PG["access_since"] = since
            pg_signal("unauthorised_truck", len(visible) != 1 and tick - since > 5, "No unique full registered EPC at checkpoint", "road")
        else:
            PG["access_since"] = None
            pg_signal("unauthorised_truck", False, "Checkpoint cleared", "road")
        # Real energy integration, capped gaps, persistent total.
        rp = d.get("road_power_mW")
        if rp is None:
            rp = d.get("road_power_mW", d.get("road_power_mw"))
        if pg_number(rp) and d.get("ina_road_ok") is True:
            PG["road_mwh"] += abs(rp) * dt / 3600
        o = PG["order"]
        if o:
            watts = [d.get("dc_power_mW"), d.get("sv_power_mW"), rp]
            if all(pg_number(v) for v in watts):
                o["energy_mwh"] += sum(abs(v) for v in watts) * dt / 3600
        # Baseline by task and requested PWM. Compare real successful cycles only.
        moving = d.get("dc_state") not in (None, "stop", "idle")
        cycle = PG["cycle"]
        amp = d.get("dc_current_mA")
        power = d.get("dc_power_mW")
        if moving and cycle is None:
            cycle = PG["cycle"] = {
                "start": now,
                "task": str(d.get("dc_control") or "manual") + ":" + str(d.get("dc_target_cm") or ""),
                "pwm": d.get("crane1_pwm_percent", d.get("dc_pwm_percent")),
                "currents": [],
                "energy": 0.0,
                "valid": True,
            }
        if moving and cycle:
            if pg_number(amp):
                cycle["currents"].append(abs(amp))
            else:
                cycle["valid"] = False
            if pg_number(power):
                cycle["energy"] += abs(power) * dt / 3600
            if cycle["pwm"] != d.get("crane1_pwm_percent", d.get("dc_pwm_percent")):
                cycle["valid"] = False
        if not moving and cycle:
            result = "completed" if (d.get("dc_phase") in ("home", "positioned") and not fault and cycle["valid"] and cycle["currents"]) else "aborted"
            values = cycle["currents"]
            avg_val = statistics.mean(values) if values else None
            peak_val = max(values) if values else None
            with pg_connect() as c:
                prior = [
                    r[0]
                    for r in c.execute(
                        "SELECT avg_ma FROM pg_cycles WHERE task=? AND pwm=? AND result='completed' AND avg_ma IS NOT NULL ORDER BY id DESC LIMIT 10",
                        (cycle["task"], cycle["pwm"]),
                    )
                ]
                c.execute(
                    "INSERT INTO pg_cycles(started,ended,task,pwm,avg_ma,peak_ma,energy_mwh,result,duration_s) VALUES(?,?,?,?,?,?,?,?,?)",
                    (cycle["start"], now, cycle["task"], cycle["pwm"], avg_val, peak_val, cycle["energy"], result, now - cycle["start"]),
                )
                c.commit()
            if result == "completed" and len(prior) >= 5 and avg_val is not None and statistics.median(prior) > 0:
                base = statistics.median(prior)
                key = (cycle["task"], cycle["pwm"])
                m = PG["maintenance"].get("streak", 0) if PG["maintenance"].get("key") == str(key) else 0
                m = m + 1 if avg_val > base * 1.25 else 0
                PG["maintenance"] = {
                    "key": str(key), "baseline_ma": round(base, 1),
                    "current_ma": round(avg_val, 1),
                    "deviation_pct": round((avg_val / base - 1) * 100, 1), "streak": m,
                }
                pg_signal("maintenance", m >= 3, "Three comparable cycles over 25% baseline", "crane1")
            PG["cycle"] = None
        if tick - PG.get("last_persist", 0) > 5:
            with pg_connect() as c:
                c.execute("INSERT OR REPLACE INTO pg_metrics(key,value) VALUES('road_mwh',?)", (PG["road_mwh"],))
                c.commit()
            if o:
                pg_order_save()
            PG["last_persist"] = tick
        if o and o["stage"] not in ("complete", "aborted"):
            oid = o["id"]
            if p.get("pg_order") != oid or fault or fw in ("aborted", "fault", "manual"):
                o.update(stage="aborted", result=fault or "controller state changed", completed=now)
                pg_order_save()
                pg_event("dispatch_aborted", o["result"], "dispatch")
            else:
                old = o["stage"]
                if old != fw:
                    o["stage"] = fw
                    if fw == "hold":
                        o["arrived"] = now
                    if fw == "loading":
                        o["loading"] = now
                    if fw == "released":
                        o["released"] = now
                    if fw == "complete":
                        o.update(completed=now, result="checkpoint completion inferred; not GPS exit")
                    pg_order_save()
                    pg_event("dispatch_" + fw, oid, "dispatch", info=True)
                required = bool(o.get("camera_required"))
                if fw == "loading" and (o.get("mismatch") or (required and cam["state"] != "clear")):
                    reply, status = pg_call("stop")
                    if status == 200:
                        pg_apply_reply(reply)
                    o.update(stage="aborted", result="cargo mismatch or camera unavailable/occupied", completed=now)
                    pg_order_save()
                    pg_event("dispatch_aborted", o["result"], "dispatch")
                elif fw not in ("complete", "fault", "aborted"):
                    if tick - PG["last_refresh"] > 1.0:
                        reply, status = pg_call("refresh", order=oid)
                        PG["last_refresh"] = tick
                        if status == 200:
                            pg_apply_reply(reply)
                    if fw == "hold" and visible == {o["truck_epc"]} and o["cargo_epc"] in tags and not o.get("mismatch") and (not required or cam["state"] == "clear"):
                        reply, status = pg_call("permit", order=oid)
                        if status == 200:
                            pg_apply_reply(reply)
                            o.update(stage="loading", loading=now)
                            pg_order_save()
                            pg_event("dispatch_loading", "Unique assigned truck verified; loading enabled", "dispatch", info=True)
                    pg_signal("truck_delay", bool(o["arrived"] and now - o["arrived"] > PG_DWELL_S), "Checkpoint dwell exceeds configured limit", "dispatch")
        else:
            pg_signal("truck_delay", False, "No active transaction", "dispatch")
        # Motor stops are separate DLT events, even when no alarm is required.
        for k in ("dc_state", "dc_phase", "motor2_dir", "motorA_dir", "road_sensor_detected",
                  "road_motor_sensor_paused", "road_overcurrent", "ina_dc_ok", "ina_sv_ok",
                  "ina_road_ok", "us_ok", "boots"):
            value = d.get(k)
            if k in PG["previous"] and PG["previous"][k] != value:
                pg_event("status_" + k, str(value), k, info=True)
            PG["previous"][k] = value


def pg_alarm_loop():
    while True:
        item = None
        with PG_LOCK:
            if time.monotonic() >= PG["alarm_until"] and PG["pending_siren"]:
                item = PG["pending_siren"].popleft()
                eid, pattern, code = item
                PG.update(alarm_until=time.monotonic() + 4.0, alarm_pattern=pattern, alarm_id=eid, alarm_code=code)
            online = bool(PG["last_good"] and time.monotonic() - PG["last_good"] <= 3)
        if item and online:
            reply, status = pg_call("siren", pattern=item[1])
            with PG_LOCK:
                PG["last_buzzer_delivery"] = "sent" if status == 200 else "not delivered"
                if status == 200:
                    pg_apply_reply(reply)
        elif item:
            with PG_LOCK:
                PG["last_buzzer_delivery"] = "ESP32 offline"
        time.sleep(0.1)


def pg_rows(query, params=()):
    with pg_connect() as c:
        return [dict(r) for r in c.execute(query, params)]


def pg_event_rows(after=0, limit=100, code=None):
    cond = "id>?"
    params = [after]
    if code:
        cond += " AND code=?"
        params.append(code)
    params.append(limit)
    rows = pg_rows("SELECT * FROM pg_events WHERE " + cond + " ORDER BY id ASC LIMIT ?", params)
    for row in rows:
        row["tones"] = json.loads(row["tones"])
    return rows


def pg_flatten(data, prefix=""):
    result = {}
    for k, v in data.items():
        key = prefix + str(k)
        if isinstance(v, dict):
            result.update(pg_flatten(v, key + "."))
        elif isinstance(v, (str, int, float, bool)) or v is None:
            result[key] = v
        elif isinstance(v, list):
            result[key + ".count"] = len(v)
            for i, item in enumerate(v):
                if isinstance(item, dict):
                    ident = str(item.get("epc") or i)
                    result.update(pg_flatten(item, key + "." + ident + "."))
                elif isinstance(item, (str, int, float, bool)) or item is None:
                    result[key + "." + str(i)] = item
    return result


def pg_snapshot():
    with PG_LOCK:
        online = bool(PG["last_good"] and time.monotonic() - PG["last_good"] <= 3)
        raw = dict(PG["raw"])
        pg = raw.get("portguard") or {}
        flat = pg_flatten(raw)
        for k in LIVE_KEYS + PG_EXTRA_KEYS:
            flat.setdefault(k, None)
        PG_CATALOG.update({k: True for k in flat})
        for k in PG_CATALOG:
            flat.setdefault(k, None)
        if not online:
            flat = {k: None for k in flat}
        flat.update({
            "esp32.online": online,
            "esp32.age_s": round(time.monotonic() - PG["last_good"], 1) if PG["last_good"] else None,
            "buzzer.active": time.monotonic() < PG["alarm_until"],
            "buzzer.pattern": PG["alarm_pattern"] if time.monotonic() < PG["alarm_until"] else 0,
            "buzzer.event_id": PG["alarm_id"],
            "buzzer.code": PG["alarm_code"],
            "buzzer.pending": len(PG["pending_siren"]),
            "buzzer.delivery": PG.get("last_buzzer_delivery", "not sent"),
            "energy.road_mwh": round(counters.get("road_energy_mWh", 0), 4),
        })
        order = dict(PG["order"]) if PG["order"] else None
        if order:
            flat.update(pg_flatten(order, "dispatch."))
            flat["dispatch.elapsed_s"] = round((order.get("completed") or time.time()) - order["opened"], 1)
        else:
            flat["dispatch.stage"] = "none"
        for k in ("id", "truck_epc", "cargo_epc", "opened", "arrived", "loading", "released",
                  "completed", "result", "mismatch", "expected_absence", "energy_mwh",
                  "camera_required", "elapsed_s"):
            flat.setdefault("dispatch." + k, None)
        for k in ("baseline_ma", "current_ma", "deviation_pct", "streak"):
            flat.setdefault("maintenance." + k, None)
        flat.update(pg_flatten(pg_camera_state(), "camera."))
        flat.update(pg_flatten(PG["maintenance"], "maintenance."))
        return {
            "online": online,
            "firmware": bool(pg),
            "status": flat,
            "order": order,
            "controller": pg if online else {},
            "camera": pg_camera_state(),
            "maintenance": dict(PG["maintenance"]),
            "buzzer": {
                "active": flat["buzzer.active"],
                "pattern": flat["buzzer.pattern"],
                "event_id": PG["alarm_id"],
                "code": PG["alarm_code"],
                "physical_configured": pg.get("pg_buzzer_configured", False) if online else False,
                "physical_active": pg.get("pg_buzzer_active", False) if online else False,
                "physical_pattern": pg.get("pg_buzzer_pattern", 0) if online else None,
                "delivery": PG.get("last_buzzer_delivery", "not sent"),
                "pending": len(PG["pending_siren"]),
            },
        }


@app.get("/api/portguard/status")
def api_pg_status():
    return jsonify(pg_snapshot())


@app.get("/api/portguard/events")
def api_pg_events():
    after = max(0, request.args.get("after", 0, type=int) or 0)
    limit = min(500, max(1, request.args.get("limit", 100, type=int) or 100))
    code = request.args.get("code")
    if not after and request.args.get("tail") == "1":
        where = " WHERE code=?" if code else ""
        params = (code, limit) if code else (limit,)
        rows = list(reversed(pg_rows("SELECT * FROM pg_events" + where + " ORDER BY id DESC LIMIT ?", params)))
        for row in rows:
            row["tones"] = json.loads(row["tones"])
    else:
        rows = pg_event_rows(after, limit, code)
    return jsonify(events=rows, latest_id=(pg_rows("SELECT COALESCE(MAX(id),0) AS id FROM pg_events")[0]["id"]), buzzer=pg_snapshot()["buzzer"])


@app.get("/api/portguard/signals")
def api_pg_signals():
    snap = pg_snapshot()
    with PG_LOCK:
        active = {}
        for key, val in PG["previous"].items():
            if isinstance(key, tuple) and len(key) == 2:
                active[key[0]] = active.get(key[0], False) or bool(val)
        fault = (snap["controller"] or {}).get("pg_fault")
        if fault:
            active[fault] = True
    signals = {}
    for code, (title, severity, pattern, tones) in PG_ALERTS.items():
        rows = pg_rows("SELECT id,ts,active,detail,ack FROM pg_events WHERE code=? ORDER BY id DESC LIMIT 1", (code,))
        last = rows[0] if rows else None
        signals[code] = {
            "title": title, "severity": severity, "pattern": pattern, "tones": tones,
            "active": active.get(code, bool(last and last["active"])),
            "event_id": last["id"] if last else 0, "last": last,
        }
    return jsonify(online=snap["online"], signals=signals, buzzer=snap["buzzer"])


@app.get("/api/portguard/orders")
def api_pg_orders():
    return jsonify(
        orders=pg_rows("SELECT * FROM pg_orders ORDER BY opened DESC LIMIT 100"),
        cycles=pg_rows("SELECT * FROM pg_cycles ORDER BY id DESC LIMIT 100"),
    )


@app.post("/api/portguard/action")
def api_pg_action():
    body = request.get_json(silent=True) or {}
    act = str(body.get("action") or "")
    with PG_LOCK:
        o = PG["order"]
        snap = pg_snapshot()
        if act == "ack_event":
            eid = body.get("event_id")
            if type(eid) != int:
                return jsonify(error="invalid event ID"), 400
            with pg_connect() as c:
                c.execute("UPDATE pg_events SET ack=1 WHERE id=?", (eid,))
                c.commit()
            return jsonify(ok=True)
        if act == "test_siren":
            code = body.get("code")
            if code not in PG_ALERTS:
                return jsonify(error="select a known alarm"), 400
            eid = pg_event(code, "Operator sound test; not a real fault", "sound_test")
            with pg_connect() as c:
                c.execute("UPDATE pg_events SET active=0 WHERE id=?", (eid,))
                c.commit()
            return jsonify(ok=True, event_id=eid)
        if act == "mute_buzzer":
            PG["pending_siren"].clear()
            PG.update(alarm_until=0, alarm_pattern=0)
            reply, status = pg_call("siren", pattern=0)
            return jsonify(reply), status
        if act == "camera_config":
            if o and o["stage"] not in ("complete", "aborted"):
                return jsonify(error="finish or abort dispatch first"), 409
            roi = body.get("roi", [0.15, 0.15, 0.7, 0.7])
            threshold = body.get("threshold", 0.08)
            if (not isinstance(roi, list) or len(roi) != 4 or not all(pg_number(x) for x in roi)
                    or roi[0] < 0 or roi[1] < 0 or roi[2] < 0.05 or roi[3] < 0.05
                    or roi[0] + roi[2] > 1 or roi[1] + roi[3] > 1
                    or not pg_number(threshold) or not 0.01 <= threshold <= 0.9):
                return jsonify(error="invalid camera ROI/threshold"), 400
            with PG_CAMERA_LOCK:
                url = str(body.get("url", PG_CAMERA["url"])).strip()
                if url and not url.startswith("rtsp://"):
                    return jsonify(error="RTSP URL required"), 400
                PG_CAMERA.update(url=url, roi=roi, threshold=threshold, baseline=None, state="unknown", last=0)
            return jsonify(ok=True)
        if act == "camera_calibrate":
            if o and o["stage"] not in ("complete", "aborted"):
                return jsonify(error="finish or abort dispatch first"), 409
            if body.get("empty_confirmed") is not True:
                return jsonify(error="confirm loading zone is empty"), 400
            with PG_CAMERA_LOCK:
                PG_CAMERA["calibrate"] = True
                PG_CAMERA["state"] = "unknown"
            return jsonify(ok=True)
        if act == "config":
            settings = {k: body[k] for k in ("warn_cm", "stop_cm", "tolerance_cm", "slow_pwm", "c1_limit_ma", "c2_limit_ma", "idle_sec") if k in body}
            if not settings or not all(pg_number(v) for v in settings.values()):
                return jsonify(error="numeric settings required"), 400
            reply, status = pg_call("config", **settings)
        elif act == "arm":
            if not snap["online"] or not snap["firmware"]:
                return jsonify(error="new ESP32 firmware must be online"), 409
            if o and o["stage"] not in ("complete", "aborted"):
                return jsonify(error="existing dispatch active"), 409
            truck, cargo = pg_exact(body.get("truck_epc")), pg_exact(body.get("cargo_epc"))
            registered = pg_registered()
            if not truck or truck not in registered or not cargo or cargo == truck or cargo in registered:
                return jsonify(error="use exact full enabled truck EPC and distinct container EPC"), 400
            if cargo not in pg_physical_tags(PG["raw"]):
                return jsonify(error="assigned physical container must be freshly detected"), 409
            with rfid_lock:
                c = containers.get(cargo)
                if not c or c.get("preloaded") or not c.get("tracked") or c.get("status") != "present":
                    return jsonify(error="assigned container must be physical, tracked, and confirmed present"), 409
            required = bool(body.get("camera_required"))
            if required and snap["camera"]["state"] != "clear":
                return jsonify(error="calibrate existing camera and clear loading zone first"), 409
            oid = uuid.uuid4().hex
            reply, status = pg_call("arm", truck_epc=truck, order=oid)
            if status == 200:
                now = time.time()
                PG["order"] = {
                    "id": oid, "truck_epc": truck, "cargo_epc": cargo, "opened": now,
                    "stage": reply.get("pg_stage", "approach"),
                    "arrived": now if reply.get("pg_stage") == "hold" else None,
                    "loading": None, "released": None, "completed": None, "result": None,
                    "mismatch": 0, "expected_absence": 0, "energy_mwh": 0.0,
                    "camera_required": int(required),
                }
                pg_order_save()
                pg_event("dispatch_armed", "Physical container selected; start road drive from existing control", "dispatch", info=True)
                PG["last_refresh"] = time.monotonic()
        elif act == "release":
            if not o or o["stage"] != "loading" or o["mismatch"] or not o["expected_absence"] or body.get("confirmed") is not True:
                return jsonify(error="require expected tag absence, no cargo mismatch, and operator confirms actual load and clear hoist"), 409
            if not snap["online"] or not pg_healthy_rf(PG["raw"]) or o["truck_epc"] not in pg_physical_tags(PG["raw"]) or o["cargo_epc"] in pg_physical_tags(PG["raw"]):
                return jsonify(error="fresh assigned truck RFID and confirmed cargo tag absence required"), 409
            if o["camera_required"] and snap["camera"]["state"] != "clear":
                return jsonify(error="camera zone not clear"), 409
            reply, status = pg_call("release", order=o["id"], confirmed="1")
            if status == 200:
                o.update(stage="released", released=time.time())
                pg_order_save()
                pg_event("dispatch_released", "Operator confirmed assigned physical cargo and hoist clearance", "dispatch", info=True)
        elif act == "complete":
            if not o or o["stage"] not in ("released", "complete") or body.get("confirmed") is not True:
                return jsonify(error="confirm physical truck departure after release"), 409
            reply, status = pg_call("complete", order=o["id"])
            if status == 200:
                o.update(stage="complete", completed=time.time(), result="operator-confirmed departure")
                pg_order_save()
                pg_event("dispatch_complete", "Operator confirmed departure", "dispatch", info=True)
        elif act in ("stop", "disarm", "ack"):
            reply, status = pg_call(act)
            if status == 200 and o and o["stage"] not in ("complete", "aborted"):
                o.update(stage="aborted", completed=time.time(), result="operator " + act)
                pg_order_save()
                pg_event("dispatch_aborted", o["result"], "dispatch")
        else:
            return jsonify(error="unknown action"), 400
        if status == 200:
            pg_apply_reply(reply)
        return jsonify(reply), status


@app.get("/portguard/camera.jpg")
def pg_camera_jpg():
    with PG_CAMERA_LOCK:
        jpg = PG_CAMERA["jpg"]
    return Response(jpg, mimetype="image/jpeg", headers={"Cache-Control": "no-store"}) if jpg else Response("No camera frame", status=503)


PG_INFO_EVENTS = (
    ["dispatch_" + x for x in ("armed", "hold", "loading", "released", "complete", "approach", "aborted")]
    + ["expected_cargo_absence"]
    + ["status_" + k for k in (
        "dc_state", "dc_phase", "motor2_dir", "motorA_dir", "road_sensor_detected",
        "road_motor_sensor_paused", "road_overcurrent", "ina_dc_ok", "ina_sv_ok",
        "ina_road_ok", "us_ok", "boots",
    )]
)


@app.get("/api/portguard/catalog")
def api_pg_catalog():
    flat = pg_snapshot()["status"]
    status = [{"id": k, "url": "/widget/portguard/status?id=" + quote(k, safe=""), "api": "/api/portguard/signal/" + quote(k, safe="")} for k in sorted(flat)]
    events = [
        {
            "id": k,
            "label": PG_ALERTS[k][0] if k in PG_ALERTS else k.replace("_", " ").title(),
            "pattern": PG_ALERTS[k][2] if k in PG_ALERTS else 0,
            "url": "/widget/portguard/event?id=" + quote(k, safe=""),
        }
        for k in sorted(set(PG_ALERTS) | set(PG_INFO_EVENTS))
    ]
    return jsonify(status=status, events=events, special=[{"id": k, "url": "/widget/portguard/" + k} for k in ("events", "buzzer", "ship-truck")])


@app.get("/api/portguard/signal/<path:key>")
def api_pg_one_signal(key):
    d = pg_snapshot()
    if key not in d["status"]:
        return jsonify(error="unknown status"), 404
    return jsonify(id=key, value=d["status"][key], online=d["online"])


@app.get("/api/portguard/alert/<code>")
def api_pg_one_alert(code):
    if code not in PG_ALERTS and code not in PG_INFO_EVENTS:
        return jsonify(error="unknown event"), 404
    with PG_LOCK:
        rows = pg_rows("SELECT * FROM pg_events WHERE code=? ORDER BY id DESC LIMIT 1", (code,))
        last = rows[0] if rows else None
        matching = [bool(v) for k, v in PG["previous"].items() if isinstance(k, tuple) and k[0] == code]
        if PG.get("firmware_fault") == code:
            matching.append(True)
        if last:
            last["tones"] = json.loads(last["tones"])
        active = any(matching) if matching else bool(last and last["active"] and code in PG_ALERTS)
    definition = PG_ALERTS.get(code, (code.replace("_", " ").title(), "info", 0, []))
    snap = pg_snapshot()
    trigger = pg_rows("SELECT id,ts,pattern FROM pg_events WHERE code=? AND pattern>0 ORDER BY id DESC LIMIT 1", (code,))
    pulse = bool(snap["buzzer"]["active"] and snap["buzzer"]["code"] == code)
    return jsonify(
        id=code, title=definition[0], severity=definition[1], pattern=definition[2],
        active=active, event_id=last["id"] if last else 0, last=last,
        trigger_id=trigger[0]["id"] if trigger else 0,
        trigger_ts=trigger[0]["ts"] if trigger else None,
        pulse_active=pulse, online=snap["online"],
    )


PG_AUDIO_SCRIPT = r"""<script>
(()=>{if(window.pgAudioInstalled)return;window.pgAudioInstalled=true;
let ctx=null, enabled=false, last=null, busy=false, queue=[], running=false;
const btn=()=>document.getElementById('pg-audio')||document.getElementById('sound-btn');
function paint(){const b=btn();if(b)b.textContent=enabled?'🔊 Sirens enabled':'🔇 Enable alert audio';}
window.pgToggleAudio=async()=>{if(enabled){enabled=false;queue=[];if(ctx)await ctx.suspend();paint();return;}
 try{ctx=ctx||new(window.AudioContext||window.webkitAudioContext)();await ctx.resume();enabled=true;paint();play();}catch(e){enabled=false;paint();}};
const nap=ms=>new Promise(r=>setTimeout(r,ms));
function tone(freq,when,dur){const o=ctx.createOscillator(),g=ctx.createGain();o.type='triangle';o.frequency.value=freq;
g.gain.setValueAtTime(0.0001,when);g.gain.exponentialRampToValueAtTime(.12,when+.02);g.gain.exponentialRampToValueAtTime(.0001,when+dur);o.connect(g);g.connect(ctx.destination);o.start(when);o.stop(when+dur+.02);}
async function play(){if(running||!enabled||!ctx)return;running=true;
 try{while(queue.length&&enabled){const e=queue.shift(),p=e.pattern||1,notes=e.tones||[800];let t=ctx.currentTime+.03;
 for(let i=0;i<5;i++){const dur=((p-1)&(1<<i))?.42:.13;tone(notes[i%notes.length],t+i*.6,dur);}await nap(3600);}}finally{running=false;}}
async function poll(){if(busy)return;busy=true;
 try{const url=last===null?'/api/portguard/events?tail=1&limit=1':'/api/portguard/events?after='+last+'&limit=200';const response=await fetch(url,{cache:'no-store'});if(!response.ok)throw Error('event feed');const d=await response.json();
 if(last===null)last=d.latest_id;else{for(const e of d.events){last=Math.max(last,e.id);if(enabled&&e.pattern)queue.push(e);}play();}}
 catch(e){}finally{busy=false;}}
paint();poll();setInterval(poll,700);
})();</script>"""

PG_WIDGET_HTML = r"""<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<style>
  *{box-sizing:border-box}
  html,body{background:transparent;margin:0;padding:6px;color:#ffffff;font:15px/1.4 "Inter",-apple-system,"Segoe UI",Roboto,sans-serif}
  article{padding:14px 16px;border:1.5px solid rgba(0,245,160,0.45);border-radius:16px;background:rgba(15,23,42,0.82);-webkit-backdrop-filter:blur(12px);backdrop-filter:blur(12px);box-shadow:0 8px 24px rgba(0,0,0,0.45);display:flex;gap:10px;align-items:center;flex-wrap:wrap}
  .head{width:100%;display:flex;align-items:center;justify-content:space-between;gap:10px;padding:6px 10px;background:rgba(0,0,0,0.45);border:1px solid rgba(255,255,255,0.10);border-radius:10px}
  h3{margin:0;font-size:14px;font-weight:800;letter-spacing:.04em;text-transform:uppercase;color:#e2e8f0}
  strong{font-family:"JetBrains Mono",ui-monospace,monospace;font-size:20px;font-weight:800;overflow-wrap:anywhere;color:#ffbe0b;text-shadow:0 1px 3px rgba(0,0,0,0.6)}
  .detail{width:100%;font-size:12.5px;color:#cbd5e1;overflow-wrap:anywhere}
  .warn{color:#ffbe0b!important}.critical{color:#ff2a5f!important}.good{color:#00f5a0!important}.muted{color:#94a3b8!important}
  button{background:rgba(0,245,160,0.15);color:#00f5a0;border:1px solid rgba(0,245,160,0.5);border-radius:999px;padding:6px 12px;font:700 12px inherit;cursor:pointer}
  button:hover{background:#00f5a0;color:#022c22}
  .row{padding:7px 8px;border-bottom:1px solid rgba(255,255,255,0.09);font-size:13px;border-radius:6px}
  .row:last-child{border-bottom:none}
  .bays-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px;width:100%;margin:6px 0}
  .bay-card{background:rgba(0,0,0,0.35);border:1px solid rgba(255,255,255,0.12);border-radius:10px;padding:8px}
  .bay-title{font-size:11px;font-weight:800;letter-spacing:.05em;text-transform:uppercase;color:#00f5a0;margin-bottom:6px;text-align:center}
  .slots{display:grid;gap:4px;width:100%}
  .slot{border:1px dashed rgba(148,163,184,0.35);border-radius:6px;min-height:26px;display:flex;align-items:center;justify-content:center;font-family:"JetBrains Mono",ui-monospace,monospace;font-size:11px;font-weight:700;color:#94a3b8;padding:2px 4px;overflow:hidden}
  .truck{border-left:3px solid #00f5a0;background:rgba(0,245,160,0.08);padding:6px 10px;margin:5px 0;border-radius:0 8px 8px 0;font-size:13px;font-weight:600}
  .subhead{font-size:12px;font-weight:700;color:#e2e8f0;margin:8px 0 4px;padding:5px 8px;background:rgba(255,255,255,0.06);border-radius:6px}
</style></head>
<body><article><div class=head><h3 id=title>PortGuard</h3><strong id=value>—</strong></div><div id=detail class=detail></div><section id=list style="width:100%"></section>__SOUND__</article>
<script>
const kind=__KIND__,id=__ID__,title=document.getElementById('title'),value=document.getElementById('value'),detail=document.getElementById('detail'),list=document.getElementById('list');
let inFlight=false;
function show(v){return v===null||v===undefined?'—':typeof v==='boolean'?(v?'TRUE':'FALSE'):typeof v==='number'?Number(v.toFixed(3)).toString():String(v);}
function row(parent,txt,cls){const el=document.createElement('div');el.className=cls||'row';el.textContent=txt;parent.appendChild(el);return el;}
async function tick(){if(inFlight)return;inFlight=true;try{
 if(kind==='status'){const d=await (await fetch('/api/portguard/signal/'+encodeURIComponent(id),{cache:'no-store'})).json();title.textContent=id.replaceAll('_',' ').replaceAll('.',' · ');value.textContent=show(d.value);detail.textContent=d.online?'ESP32 live':'ESP32 offline / derived values only';value.className=d.value===false?'muted':'';}
 else if(kind==='event'){const d=await (await fetch('/api/portguard/alert/'+encodeURIComponent(id),{cache:'no-store'})).json();title.textContent=d.title||id;value.textContent=d.active?'ACTIVE':d.event_id?'CLEARED / LOGGED':'NO EVENT';value.className=d.active?d.severity:'good';detail.textContent=d.last?'#'+d.event_id+' · '+new Date(d.last.ts*1000).toLocaleString()+' · '+d.last.detail+(d.last.ack?' · ACK':'')+' · pattern '+d.pattern:'Waiting for an event · pattern '+d.pattern;}
 else if(kind==='buzzer'){const d=(await (await fetch('/api/portguard/status',{cache:'no-store'})).json()).buzzer;title.textContent='Alarm / buzzer';value.textContent=d.active?'PATTERN '+d.pattern:'IDLE';value.className=d.active?'critical':'good';detail.textContent=(d.code||'No alarm')+' · event #'+d.event_id+' · '+d.pending+' queued · physical '+(d.physical_configured?(d.physical_active?'ACTIVE':'IDLE'):'not configured')+' · '+d.delivery;}
 else if(kind==='events'){const d=await (await fetch('/api/portguard/events?tail=1&limit=6',{cache:'no-store'})).json();title.textContent='PortGuard event stream';value.textContent='#'+d.latest_id;list.replaceChildren();d.events.slice().reverse().forEach(e=>row(list,new Date(e.ts*1000).toLocaleTimeString()+' · '+e.title+' · '+e.detail,e.severity+' row'));}
 else if(kind==='ship-truck'){const [r,t]=await Promise.all([fetch('/api/rfid',{cache:'no-store'}).then(x=>x.json()),fetch('/api/road',{cache:'no-store'}).then(x=>x.json())]);title.textContent=r.vessel.name+' · Ship bay & truck';value.textContent=r.connected?'LIVE':'OFFLINE';value.className=r.connected?'good':'critical';list.replaceChildren();const items=r.containers||[];const present=items.filter(c=>c.status==='present');detail.textContent='Detected containers '+present.filter(c=>!c.preloaded).length+' · simulated '+present.filter(c=>c.preloaded).length;
 const baysWrap=document.createElement('div');baysWrap.className='bays-grid';
 for(let bay=0;bay<r.vessel.bays;bay++){const bc=document.createElement('div');bc.className='bay-card';row(bc,'Bay '+(bay*2+1),'bay-title');const grid=document.createElement('div');grid.className='slots';grid.style.gridTemplateColumns='repeat('+r.vessel.rows+',minmax(28px,1fr))';
 for(let tier=r.vessel.tiers;tier>=1;tier--)for(let rr=1;rr<=r.vessel.rows;rr++){const c=items.find(x=>Number(x.bay)===bay*2+1&&Number(x.row_no)===rr&&Number(x.tier)===tier);const el=row(grid,c?(c.preloaded?'SIM':(c.container_no||c.epc).slice(-5)):'—','slot');if(c){el.title=c.container_no+' '+c.status;el.style.color='#fff';el.style.borderStyle='solid';el.style.background=c.status==='present'?(c.preloaded?'rgba(100,116,139,0.45)':'rgba(0,245,160,0.32)'):c.status==='missing'?'rgba(255,42,95,0.45)':'transparent';el.style.borderColor=c.status==='present'?(c.preloaded?'#64748b':'#00f5a0'):c.status==='missing'?'#ff2a5f':'rgba(148,163,184,0.35)';}}bc.appendChild(grid);baysWrap.appendChild(bc);}
 list.appendChild(baysWrap);
 row(list,'Truck drive: '+(t.connected?String(t.motor_dir).toUpperCase():'UNKNOWN')+' · Checkpoint: '+(t.connected?(t.sensor_detected?'OCCUPIED':'CLEAR'):'UNKNOWN'),'subhead');
 (t.trucks||[]).forEach(x=>row(list,x.name+' · '+x.tag_id+' · '+String(x.state).toUpperCase(),'truck'));}
 }catch(e){value.textContent='Unavailable';detail.textContent='Connection error';}finally{inFlight=false;}}
tick();setInterval(tick,1000);
</script>__AUDIO__</body></html>"""


@app.get("/widget/portguard/<kind>")
def pg_widget(kind):
    if kind not in ("status", "event", "events", "buzzer", "ship-truck"):
        return "Unknown widget", 404
    key = request.args.get("id", "esp32.online" if kind == "status" else "travel_warning")
    keyjson = json.dumps(key).replace("<", "\\u003c")
    sound = request.args.get("sound") == "1"
    page = (
        PG_WIDGET_HTML.replace("__COLOR__", "#f1f5f9" if request.args.get("theme") == "dark" else "#172b3f")
        .replace("__KIND__", json.dumps(kind))
        .replace("__ID__", keyjson)
        .replace("__SOUND__", '<button id="pg-audio" onclick="pgToggleAudio()">Enable alert audio</button>' if sound else "")
        .replace("__AUDIO__", PG_AUDIO_SCRIPT if sound else "")
    )
    return Response(page, mimetype="text/html", headers={"Cache-Control": "no-store"})


@app.get("/widget/ship-truck")
def pg_ship_truck():
    return pg_widget("ship-truck")


PG_PAGE = r"""<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>PortGuard · Operations</title>
<style>
  :root{--bg:#070b14;--surface:#0f172a;--soft:#131c2e;--border:#263449;--text:#ffffff;--dim:#e2e8f0;--mute:#94a3b8;--teal:#00f5a0;--amber:#ffbe0b;--red:#ff2a5f;--shadow:0 8px 24px rgba(0,0,0,0.55)}
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--text);font:16px/1.45 "Inter",-apple-system,"Segoe UI",Roboto,sans-serif;padding:20px 24px 60px}
  .wrap{max-width:1320px;margin:0 auto}
  header{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:14px;padding:18px 22px;background:var(--surface);border:1.5px solid rgba(0,245,160,0.40);border-radius:16px;box-shadow:var(--shadow);margin-bottom:18px}
  .brand{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
  h1{font-size:26px;font-weight:800;margin:0;letter-spacing:0.04em;text-transform:uppercase;background:linear-gradient(90deg,#ffffff 0%,#ffbe0b 100%);-webkit-background-clip:text;-webkit-text-fill-color:transparent}
  .nav-links{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
  h2{font-size:18px;font-weight:800;margin:0 0 12px;color:var(--teal);letter-spacing:0.03em;text-transform:uppercase}
  h3{font-size:15px;margin:12px 0 6px;color:var(--dim)}
  main{display:flex;flex-direction:column;gap:16px}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(380px,1fr));gap:16px}
  .card{border:1.5px solid var(--border);background:var(--surface);padding:20px 22px;border-radius:16px;box-shadow:var(--shadow);transition:border-color 0.2s ease}
  .card:hover{border-color:rgba(0,245,160,0.50)}
  .wide{grid-column:1/-1}
  label{display:flex;flex-direction:column;gap:6px;margin:10px 0;font-size:14px;font-weight:600;color:var(--dim)}
  label:has(input[type=checkbox]){flex-direction:row;align-items:center;gap:8px;cursor:pointer}
  input,select{border:1.5px solid var(--border);border-radius:10px;padding:10px 12px;font:inherit;max-width:100%;background:var(--soft);color:var(--text);outline:none}
  input:focus,select:focus{border-color:var(--teal)}
  input[type=checkbox]{width:18px;height:18px;accent-color:var(--teal);padding:0}
  button,a.btn{border:1.5px solid var(--border);border-radius:999px;background:var(--soft);padding:9px 15px;color:var(--dim);text-decoration:none;cursor:pointer;font:700 14px inherit;display:inline-flex;align-items:center;gap:6px;margin:3px 2px;transition:all 0.15s ease}
  button:hover,a.btn:hover{border-color:rgba(0,245,160,0.65);color:#fff;background:#182338}
  button.primary{background:linear-gradient(135deg,#00f5a0,#059669);color:#022c22;border-color:#00f5a0;font-weight:800;box-shadow:0 0 14px rgba(0,245,160,0.35)}
  button.primary:hover{filter:brightness(1.08);color:#022c22}
  button.danger{background:rgba(255,42,95,0.14);color:#ff6b8b;border-color:rgba(255,42,95,0.55)}
  button.danger:hover{background:var(--red);color:#fff;border-color:var(--red)}
  .row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:12px}
  .metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:10px}
  .metric{padding:12px 14px;background:var(--soft);border:1px solid var(--border);border-radius:12px;font-size:13px;font-weight:600;color:var(--mute)}
  .metric b{display:block;margin-top:6px;overflow-wrap:anywhere;font-size:20px;font-family:"JetBrains Mono",ui-monospace,monospace;color:var(--amber)}
  .muted{color:var(--mute);font-size:13px;line-height:1.5}
  .critical{color:var(--red)!important}.warning{color:var(--amber)!important}.good{color:var(--teal)!important}
  .scroll{max-height:390px;overflow:auto;padding-right:4px}
  .event{border-bottom:1px solid var(--border);display:flex;justify-content:space-between;align-items:center;gap:10px;padding:10px 4px;font-size:13.5px}
  .event:last-child{border-bottom:none}
  .mono{font-family:"JetBrains Mono",ui-monospace,monospace;font-size:13px;overflow-wrap:anywhere;background:var(--soft);padding:10px 12px;border-radius:10px;border:1px solid var(--border);margin-top:8px}
  img{max-width:100%;border-radius:10px;border:1px solid var(--border);margin-top:8px}
  a{color:var(--teal)}
  #banner{font-size:14px;font-weight:800;padding:6px 13px;border-radius:999px;background:var(--soft);border:1px solid var(--border);letter-spacing:0.03em}
  #result{white-space:pre-wrap;margin:10px 0 0;font-weight:700;font-size:14px}
  .twocol{display:grid;grid-template-columns:1fr 1fr;gap:10px}
  @media(max-width:600px){.twocol,.grid{grid-template-columns:1fr}}
  iframe{border:1px solid var(--border);border-radius:12px;width:100%;height:330px;background:var(--soft)}
</style></head><body><div class="wrap">
<header>
  <div class="brand"><h1>&#128737; PortGuard &middot; Operations</h1><span id=banner>Connecting&hellip;</span></div>
  <div class="nav-links">
    <a class=btn href="/">&#9875; Main Dashboard</a>
    <a class=btn href="/control-center">&#9881; Control Center</a>
    <a class=btn href="/display">&#128421; Widgets</a>
    <a class=btn href="/?tab=trends">&#128200; History</a>
    <a class=btn href="/portguard/widgets">&#128225; DLT Widgets</a>
    <button id=pg-audio onclick="pgToggleAudio()">&#128263; Enable alert audio</button>
  </div>
</header>
<main><div class="card"><h2>Live terminal state</h2><div class=metrics id=metrics></div><div class=row><button class=danger onclick="act('stop')">&#9632; Stop all motors</button><button onclick="act('ack')">Acknowledge controller fault</button><button onclick="act('disarm')">Disarm / return to manual</button><span class=muted>Acknowledgement never restarts a motor.</span></div><div id=result role=status></div></div>
<div class=grid>
<div class=card><h2>1–4 &middot; Crane protection &amp; condition</h2><p class=muted>Verify calibrated distance and safe motor current on the miniature before enabling movement. Changes apply only while motors are stopped and disarmed.</p><div class=twocol id=cfg></div><div class=row><button class=primary onclick="saveConfig()">Apply settings</button></div><div id=maintenance class=muted style="margin-top:10px"></div></div>
<div class=card><h2>5–9 &middot; Cargo dispatch &amp; truck authorization</h2><label>Registered truck full EPC<input id=truck placeholder="Full hexadecimal EPC"></label><label>Tracked physical container full EPC<input id=cargo placeholder="Full hexadecimal EPC"></label><label><input id=camrequired type=checkbox><span>Require calibrated clear camera zone</span></label><div class=row><button class=primary onclick="arm()">Arm dispatch</button><button onclick="location.href='/control-center'">Start road / crane from controls</button></div><div id=order class=mono></div><label><input id=confirm type=checkbox><span>I verified the correct physical load and hoist clearance / trolley home</span></label><button onclick="act('release',{confirmed:document.getElementById('confirm').checked})">Release truck</button><label><input id=departure type=checkbox><span>I observed truck departure</span></label><button onclick="act('complete',{confirmed:document.getElementById('departure').checked})">Confirm departure</button><p class=muted>RFID alone cannot establish physical loading; manual confirmation is required. Disarm before arming another order.</p></div>
<div class=card><h2>10 &middot; Camera obstruction</h2><label>Existing RTSP feed<input id=rtsp placeholder="rtsp://camera-ip:554"></label><label>ROI x,y,width,height (0–1)<input id=roi value="0.15,0.15,0.7,0.7"></label><label>Changed pixel fraction<input id=threshold type=number min=.01 max=.9 step=.01 value=.08></label><button onclick="cameraConfig()">Set camera</button><label><input id=empty type=checkbox><span>Loading area is physically empty</span></label><button onclick="act('camera_calibrate',{empty_confirmed:document.getElementById('empty').checked})">Calibrate empty scene</button><p id=camstate class=muted></p><img id=camframe alt="Existing camera ROI preview" hidden></div>
<div class=card><h2>11 &middot; Energy and history</h2><p id=energy></p><div class=row><a class=btn href="/?tab=trends">1H / 24H / 7D / 1M charts</a><a class=btn href="/road-history/widgets">Road history widgets</a><a class=btn href="/api/portguard/orders">Order / cycle history JSON</a></div><h2 style="margin-top:22px">12 &middot; Fault recovery &amp; alert output</h2><label>Test distinct alert<select id=alarm></select></label><div class=row><button onclick="act('test_siren',{code:document.getElementById('alarm').value})">Test siren + buzzer event</button><button onclick="act('mute_buzzer')">Clear remote buzzer queue</button></div><p class=muted>Local fault buzzer retains priority. Browser audio requires a click. Set the already-wired buzzer GPIO in firmware; no GPIO is assumed.</p><p id=buzstate class=muted></p></div>
<div class=card><h2>Ship bay &amp; truck movement</h2><iframe src="/widget/portguard/ship-truck?theme=dark" title="Ship bay and truck"></iframe></div>
<div class=card><h2>Latest events &amp; acknowledgement</h2><div id=events class=scroll></div></div>
</div></main></div>
<script>
const $=id=>document.getElementById(id);
const settings=[['warn_cm','Warning (cm)'],['stop_cm','Hard-limit measurement (cm)'],['tolerance_cm','Position tolerance (cm)'],['slow_pwm','Maximum approach PWM (%)'],['c1_limit_ma','Crane 1 current trip (mA)'],['c2_limit_ma','Crane 2 current trip (mA)'],['idle_sec','Motor inactivity limit (s)']];
for(const [key,label] of settings){const l=document.createElement('label');l.textContent=label;const i=document.createElement('input');i.type='number';i.step='any';i.id='cfg-'+key;l.appendChild(i);$('cfg').appendChild(l);}
async function act(action,args={}){try{const r=await fetch('/api/portguard/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,...args})});const d=await r.json();$('result').textContent=r.ok?'Accepted: '+action:(d.error||'Request rejected');$('result').className=r.ok?'good':'critical';await poll();}catch(e){$('result').textContent='Request failed: '+e;}}
function saveConfig(){const body={};for(const [key] of settings){const v=$('cfg-'+key).value;if(v!=='')body[key]=Number(v);}act('config',body);}
function arm(){act('arm',{truck_epc:$('truck').value,cargo_epc:$('cargo').value,camera_required:$('camrequired').checked});}
function cameraConfig(){act('camera_config',{url:$('rtsp').value,roi:$('roi').value.split(',').map(Number),threshold:Number($('threshold').value)});}
function pretty(v){return v===null||v===undefined?'—':typeof v==='number'?Number(v.toFixed(3)):String(v);}
let busy=false, initialized=false;
async function poll(){if(busy)return;busy=true;try{
const [d,e]=await Promise.all([fetch('/api/portguard/status',{cache:'no-store'}).then(r=>r.json()),fetch('/api/portguard/events?tail=1&limit=30',{cache:'no-store'}).then(r=>r.json())]);
$('banner').textContent=d.online?(d.firmware?'ESP32 ONLINE':'OLD FIRMWARE'):'ESP32 OFFLINE';$('banner').className=d.online&&d.firmware?'good':'critical';
const p=d.controller,s=d.status, metrics=[['Position (cm)',s.us_cm],['Crane 1 current (mA)',s.dc_current_mA],['Crane 2 current (mA)',s.sv_current_mA],['Road current (mA)',s.road_current_mA],['Warning',p.pg_warning||'—'],['Fault',p.pg_fault||'—'],['Dispatch stage',p.pg_stage],['Truck tag',p.pg_truck_present],['Road motor',s.motorA_dir],['Camera',d.camera.state],['Actual trolley PWM',p.pg_actual_pwm],['Buzzer pattern',d.buzzer.pattern]];
$('metrics').replaceChildren();for(const [k,v] of metrics){const div=document.createElement('div');div.className='metric';div.textContent=k;const b=document.createElement('b');b.textContent=pretty(v);div.appendChild(b);$('metrics').appendChild(div);}
for(const [key] of settings){const el=$('cfg-'+key);if(!el.value&&p['pg_'+key]!=null)el.value=p['pg_'+key];}
$('maintenance').textContent=d.maintenance.baseline_ma==null?'Maintenance baseline: needs at least five comparable successful cycles.':'Baseline '+d.maintenance.baseline_ma+' mA · latest '+d.maintenance.current_ma+' mA · deviation '+d.maintenance.deviation_pct+'% · streak '+d.maintenance.streak;
$('order').textContent=d.order?JSON.stringify(d.order,null,2):'No active dispatch';$('order').style.whiteSpace='pre-wrap';
$('camstate').textContent=d.camera.state+' · score '+pretty(d.camera.score)+(d.camera.error?' · '+d.camera.error:'');
$('camframe').hidden=!d.camera.configured||d.camera.state==='unavailable';if(!$('camframe').hidden)$('camframe').src='/portguard/camera.jpg?'+Date.now();
$('energy').textContent='Road measured cumulative: '+pretty(s['energy.road_mwh'])+' mWh · active order: '+pretty(d.order&&d.order.energy_mwh)+' mWh.';
$('buzstate').textContent='Event #'+d.buzzer.event_id+' · '+d.buzzer.pending+' queued · '+(d.buzzer.active?'pattern '+d.buzzer.pattern:'idle')+' · physical '+(d.buzzer.physical_configured?(d.buzzer.physical_active?'active':'idle'):'not configured')+' · '+d.buzzer.delivery;
$('events').replaceChildren();for(const x of e.events.reverse()){const div=document.createElement('div');div.className='event '+x.severity;const span=document.createElement('span');span.textContent=new Date(x.ts*1000).toLocaleTimeString()+' #'+x.id+' '+x.title+' · '+x.detail;div.appendChild(span);if(!x.ack&&x.pattern){const b=document.createElement('button');b.textContent='ACK';b.onclick=()=>act('ack_event',{event_id:x.id});div.appendChild(b);}$('events').appendChild(div);}
if(!initialized){const a=await fetch('/api/portguard/catalog').then(r=>r.json());for(const x of a.events.filter(x=>x.pattern)){const opt=document.createElement('option');opt.value=x.id;opt.textContent=x.pattern+' · '+x.label;$('alarm').appendChild(opt);}initialized=true;}
}catch(e){$('banner').textContent='Backend unavailable';}finally{busy=false;}}
poll();setInterval(poll,1000);
</script>__AUDIO__</body></html>"""


@app.get("/portguard")
def pg_page():
    return Response(PG_PAGE.replace("__AUDIO__", PG_AUDIO_SCRIPT), mimetype="text/html", headers={"Cache-Control": "no-store"})


@app.get("/portguard/widgets")
def pg_widget_catalog():
    return Response(
        r"""<!doctype html><html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>PortGuard · DLT Widgets</title>
<style>
  :root{--bg:#070b14;--surface:#0f172a;--soft:#131c2e;--border:#263449;--text:#fff;--dim:#e2e8f0;--teal:#00f5a0}
  *{box-sizing:border-box}
  body{font:15px "Inter",-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--text);margin:0;padding:24px}
  .wrap{max-width:1200px;margin:0 auto}
  header{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px;padding:16px 20px;background:var(--surface);border:1.5px solid rgba(0,245,160,0.4);border-radius:16px;margin-bottom:16px}
  h2{margin:0;font-size:22px;font-weight:800;background:linear-gradient(90deg,#fff,#ffbe0b);-webkit-background-clip:text;-webkit-text-fill-color:transparent}
  .nav{display:flex;gap:8px;flex-wrap:wrap}
  a.btn,button{border:1.5px solid var(--border);border-radius:999px;background:var(--soft);color:var(--dim);padding:7px 14px;font:700 13px inherit;text-decoration:none;cursor:pointer}
  a.btn:hover,button:hover{border-color:var(--teal);color:#fff}
  .card{background:var(--surface);border:1.5px solid var(--border);border-radius:16px;padding:18px 20px}
  p{color:#94a3b8;margin-top:0}
  input{padding:10px 14px;width:100%;max-width:460px;background:var(--soft);border:1.5px solid var(--border);border-radius:10px;color:#fff;font:inherit;margin-bottom:14px}
  input:focus{outline:none;border-color:var(--teal)}
  table{width:100%;border-collapse:collapse}
  td,th{text-align:left;padding:10px;border-bottom:1px solid var(--border);overflow-wrap:anywhere}
  th{color:var(--teal);font-size:13px;text-transform:uppercase;letter-spacing:0.04em}
  a{color:var(--teal)}
</style>
<div class="wrap">
<header><h2>&#128225; PortGuard &middot; DLT Widget Directory</h2><div class="nav"><a class="btn" href="/portguard">&#128737; PortGuard</a><a class="btn" href="/">&#9875; Main Dashboard</a><a class="btn" href="/display">&#128421; Widgets</a></div></header>
<div class="card">
<p>Each iframe has a fully transparent page and card. Add <code>&amp;theme=dark</code> for white text and <code>&amp;sound=1</code> for optional audio in one iframe only.</p>
<input id=q placeholder="Search status, sensor, event, buzzer...">
<table><thead><tr><th>Signal / event</th><th>Iframe URL</th><th>Copy</th></tr></thead><tbody id=rows></tbody></table>
</div></div>
<script>let items=[];function draw(){const b=document.getElementById('rows');b.replaceChildren();const q=document.getElementById('q').value.toLowerCase();for(const item of items.filter(x=>x.id.toLowerCase().includes(q))){const tr=b.insertRow();tr.insertCell().textContent=item.id;const td=tr.insertCell(),a=document.createElement('a');a.href=item.url+(item.url.includes('?')?'&':'?')+'theme=dark';a.textContent=new URL(a.href,location.origin).href;a.target='_blank';td.appendChild(a);const button=document.createElement('button');button.textContent='Copy URL';button.onclick=async()=>{try{await navigator.clipboard.writeText(a.href);button.textContent='Copied!';setTimeout(()=>button.textContent='Copy URL',1200);}catch(e){window.prompt('Copy URL',a.href);}};tr.insertCell().appendChild(button);}}document.getElementById('q').oninput=draw;async function load(){const d=await fetch('/api/portguard/catalog',{cache:'no-store'}).then(r=>r.json());items=[...d.special,...d.events,...d.status];draw();}load();setInterval(load,10000);</script></html>""",
        mimetype="text/html",
    )
