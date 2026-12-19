"""ESP32 polling loop, motor/cycle accounting, road presence, and access evaluation."""

import math
import sqlite3
import time
from datetime import datetime
import requests

from .config import (
    DC_RUN_CURRENT_MA, DC_VOLTAGE_PRESENT_V, ESP32_BASE_URL, HTTP_TIMEOUT_SEC,
    LIVE_KEYS, MAX_COUNT_GAP_SEC, POLL_FAILURES_BEFORE_OFFLINE, POLL_INTERVAL_SEC,
    POLL_SUCCESSES_BEFORE_ONLINE, SV_VOLTAGE_PRESENT_V, TELEMETRY_INTERVAL_SEC,
)
from .db import counters, db, delete_old_rows, insert_telemetry, save_counters
from .portguard import pg_tick
from .rfid import process_rfid
from .state import (
    access_lock, access_state, containers, data_lock, latest_data, reader_state,
    rfid_lock, rfid_session, runtime,
)

def classify_dc(voltage, current_mA):
    if voltage is None or voltage < DC_VOLTAGE_PRESENT_V:
        return "off"
    if current_mA is not None and abs(current_mA) > DC_RUN_CURRENT_MA:
        return "running"
    return "idle"


def motor2_is_moving(state):
    return state in ("forward", "reverse")


def _close_cycle(cyc, now, result):
    """Write a finished move cycle to move_cycles."""
    n_all = cyc["n_out"] + cyc["n_ret"]
    row = (cyc["started"], now, result, now - cyc["started"],
           cyc["sum_out"] / cyc["n_out"] if cyc["n_out"] else None,
           cyc["sum_ret"] / cyc["n_ret"] if cyc["n_ret"] else None,
           (cyc["sum_out"] + cyc["sum_ret"]) / n_all if n_all else None,
           cyc["peak"], cyc["energy"])
    try:
        conn = db()
        conn.execute("""INSERT INTO move_cycles (started_ts, ended_ts, result, duration_s, outbound_avg_mA,
                        return_avg_mA, avg_current_mA, peak_current_mA, energy_mWh)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", row)
        conn.commit()
        conn.close()
    except Exception as e:
        print("[DB] cycle insert error:", e)


def update_counters(d, now):
    """Credit the time since the previous successful poll to the state seen
    in this reading, track move cycles, then persist the counters."""
    with data_lock:
        last = runtime["last_ok_ts"]
        dt = now - last if last else 0.0
        if dt < 0 or dt > MAX_COUNT_GAP_SEC:
            dt = 0.0

        # ---- Crane 1 trolley supply/current (INA219 #1) ----
        v, c, p = d.get("dc_voltage"), d.get("dc_current_mA"), d.get("dc_power_mW")
        state = classify_dc(v, c)
        counters[{"running": "c1_run_s", "idle": "c1_idle_s", "off": "c1_off_s"}[state]] += dt
        if state != "off" and p is not None:
            counters["c1_energy_mWh"] += abs(p) * dt / 3600.0
        if c is not None:
            counters["c1_peak_mA"] = max(counters["c1_peak_mA"], abs(c))
        if state == "running" and runtime["c1_state"] in ("idle", "off"):
            counters["c1_starts"] += 1
        if state != runtime["c1_state"]:
            runtime["c1_state"], runtime["c1_state_since"] = state, now

        # ---- move cycle log (one row per fresh start; a resumed trip is not a new cycle) ----
        phase, cid = d.get("dc_phase"), d.get("dc_cycle_id")
        cyc = runtime["cycle"]
        if cyc is None and phase in ("outbound", "return") and (cid is None or cid != runtime["closed_cycle_id"]):
            cyc = runtime["cycle"] = {"started": now, "id": cid, "n_out": 0, "sum_out": 0.0, "n_ret": 0,
                                      "sum_ret": 0.0, "peak": 0.0, "energy": 0.0}
        if cyc is not None:
            if c is not None and phase == "outbound":
                cyc["n_out"] += 1; cyc["sum_out"] += abs(c)
            if c is not None and phase == "return":
                cyc["n_ret"] += 1; cyc["sum_ret"] += abs(c)
            if c is not None:
                cyc["peak"] = max(cyc["peak"], abs(c))
            if p is not None:
                cyc["energy"] += abs(p) * dt / 3600.0
            if phase in ("home", "stopped"):
                result = "completed" if phase == "home" else "aborted"
                counters["c1_cycles" if result == "completed" else "c1_aborts"] += 1
                _close_cycle(cyc, now, result)
                runtime["closed_cycle_id"] = cyc["id"]
                runtime["cycle"] = None

        # ---- Crane 2 DC motor (INA219 #2) ----
        moving = motor2_is_moving(d.get("motor2_dir"))
        if moving:
            counters["c2_move_s"] += dt
            if not runtime["c2_moving"]:
                counters["c2_moves"] += 1
        runtime["c2_moving"] = moving
        sv, si, sp = d.get("sv_voltage"), d.get("sv_current_mA"), d.get("sv_power_mW")
        if sv is not None and sv >= SV_VOLTAGE_PRESENT_V and sp is not None:
            counters["c2_energy_mWh"] += abs(sp) * dt / 3600.0
        if si is not None:
            counters["c2_peak_mA"] = max(counters["c2_peak_mA"], abs(si))

        # Credit only consecutive observed road samples, never an outage.
        prev = runtime.get("road_previous")
        cur = {"moving": d.get("motorA_dir") not in (None, "", "stop", "idle"),
               "power": d.get("road_power_mW") if d.get("ina_road_ok") is True else None,
               "trips": d.get("road_overcurrent_stops", d.get("road_reverse_trips")),
               "boots": d.get("boots"), "sensor": d.get("road_sensor_detected"),
               "overcurrent": d.get("road_overcurrent"), "paused": d.get("road_motor_sensor_paused"),
               "healthy": d.get("ina_road_ok"), "known": d.get("motorA_dir") is not None}
        events = []
        if prev and 0 < dt <= MAX_COUNT_GAP_SEC and prev["boots"] == cur["boots"]:
            if prev["known"] and prev["moving"]:
                counters["road_run_s"] += dt
            if isinstance(prev["power"], (int, float)) and math.isfinite(prev["power"]):
                counters["road_energy_mWh"] += abs(prev["power"]) * dt / 3600
            if cur["known"] and prev["known"] and cur["moving"] != prev["moving"]:
                if cur["moving"]:
                    counters["road_starts"] += 1
                events.append(("motor_started" if cur["moving"] else "motor_stopped", "Drive state changed", 0))
            if type(cur["trips"]) is int and type(prev["trips"]) is int and cur["trips"] > prev["trips"]:
                count = cur["trips"] - prev["trips"]
                counters["road_overcurrent_events"] += count
                events.append(("overcurrent_stop", f"{count} firmware-reported overcurrent stop(s)", count))
            for key, on, off in [("sensor", "truck_detected", "truck_cleared"),
                                 ("paused", "checkpoint_pause", "checkpoint_resume"),
                                 ("overcurrent", "overcurrent_active", "overcurrent_cleared"),
                                 ("healthy", "sensor_recovered", "sensor_fault")]:
                if type(cur[key]) is bool and type(prev[key]) is bool and cur[key] != prev[key]:
                    events.append((on if cur[key] else off, key + " changed", 0))
        if events:
            try:
                with db() as conn:
                    conn.executemany(
                        "INSERT INTO road_motor_events(ts,event,detail,current_ma,trips) VALUES(?,?,?,?,?)",
                        [(now, code, detail, d.get("road_current_mA"), count) for code, detail, count in events])
            except Exception as e:
                print("[ROAD EVENT]", e)
        amps = d.get("road_current_mA")
        if cur["healthy"] is True and isinstance(amps, (int, float)) and math.isfinite(amps):
            counters["road_peak_mA"] = max(counters["road_peak_mA"], abs(amps))
        runtime["road_previous"] = cur
        runtime["last_ok_ts"] = now
        snapshot = dict(counters)
    save_counters(snapshot)


def mark_offline(now):
    with data_lock:
        last = runtime["last_attempt_ts"]
        dt = now - last if last else 0.0
        if 0 < dt <= MAX_COUNT_GAP_SEC:
            counters["offline_s"] += dt
        runtime.update({"last_ok_ts": None, "c1_state": "unknown", "c1_state_since": None,
                        "c2_moving": False, "road_previous": None})
        snapshot = dict(counters)
    save_counters(snapshot)


def _road_normalize(value):
    return "".join(ch for ch in str(value or "").upper() if ch.isalnum())


def sync_road_presence(now):
    with rfid_lock:
        if not (rfid_session["active"] and reader_state["online"] and reader_state["running"]):
            return
        registry = [dict(c) for c in containers.values()]

    conn = db()
    conn.row_factory = sqlite3.Row
    trucks = conn.execute(
        "SELECT id, tag_id, name, state FROM road_trucks WHERE enabled = 1"
    ).fetchall()
    for truck in trucks:
        key = _road_normalize(truck["tag_id"])
        match = next(
            (c for c in registry
             if key in (_road_normalize(c.get("epc")), _road_normalize(c.get("container_no")))
             or (len(key) >= 4 and any(
                 _road_normalize(c.get(field)).endswith(key)
                 for field in ("epc", "container_no")
             ))),
            None,
        )
        if match is None:
            continue
        if match.get("status") == "present":
            state = "detected"
        elif match.get("status") == "missing":
            state = "undetected"
        else:
            continue
        previous = truck["state"]
        if state == previous:
            continue

        conn.execute(
            "UPDATE road_trucks SET state = ?, last_transition_ts = ? WHERE id = ?",
            (state, now, truck["id"]),
        )
        if state == "detected" or previous == "detected":
            conn.execute(
                "INSERT INTO road_events (ts, tag_id, truck_name, event, direction, rssi) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (now, truck["tag_id"], truck["name"], state, "fixed", match.get("rssi")),
            )
    conn.commit()
    conn.close()



def evaluate_access(d):
    tick = time.monotonic()
    rf = (d or {}).get("rfid") or {}
    sensor = (d or {}).get("road_sensor_detected")
    healthy = sensor is not None and rf.get("initialized") is True and rf.get("running") is True and not rf.get("power_pending")
    matched = []
    if healthy and sensor:
        conn = db()
        try:
            registered = [( _road_normalize(k), name) for k,name in conn.execute("SELECT tag_id,name FROM road_trucks WHERE enabled=1")]
        finally:
            conn.close()
        for tag in rf.get("tags") or []:
            epc = _road_normalize(tag.get("epc"))
            if tag.get("present") is True and epc:
                matched.extend(name for key,name in registered if key and (epc == key or (len(key)>=4 and epc.endswith(key))))
    with access_lock:
        st = access_state
        gap = st["last"] is not None and tick-st["last"] > 2.0
        st.update(last=tick, sensor=sensor, matched=sorted(set(matched)))
        if gap or not healthy or not sensor or matched:
            st.update(since=None, elapsed_s=0, alerted=False)
        if sensor is False:
            st["status"] = "CLEAR"
        elif not healthy:
            st["status"] = "MONITORING UNAVAILABLE"
        elif matched:
            st["status"] = "AUTHORIZED TAG PRESENT"
        else:
            if st["since"] is None: st["since"] = tick
            st["elapsed_s"] = round(tick-st["since"], 2)
            st["status"] = "UNAUTHORIZED ACCESS" if tick-st["since"] > 5 else "VERIFYING TRUCK"
            if st["status"] == "UNAUTHORIZED ACCESS" and not st["alerted"]:
                conn = db()
                try:
                    conn.execute("INSERT INTO access_events(ts,elapsed_s,detail) VALUES(?,?,?)", (time.time(), st["elapsed_s"], "Proximity active without registered truck RFID for over 5 seconds"))
                    conn.commit()
                finally: conn.close()
                st["alerted"] = True
                print("[ACCESS] UNAUTHORIZED ACCESS — no registered truck tag")


def poll_loop():
    cleanup_tick = 0
    consecutive_failures = 0
    consecutive_successes = 0
    while True:
        now = time.time()
        try:
            r = requests.get(f"{ESP32_BASE_URL}/sensors", timeout=HTTP_TIMEOUT_SEC)
            r.raise_for_status()
            d = r.json()
            consecutive_failures = 0
            consecutive_successes += 1
        except Exception as e:
            d = None
            consecutive_successes = 0
            consecutive_failures += 1
            with data_lock:
                runtime["road_previous"] = None
            if consecutive_failures >= POLL_FAILURES_BEFORE_OFFLINE:
                with data_lock:
                    latest_data["connected"] = False
                if consecutive_failures == POLL_FAILURES_BEFORE_OFFLINE:
                    print("[POLL] ESP32 unreachable after consecutive failures:", e)
                mark_offline(now)

        if d is not None:
            with data_lock:
                for k in LIVE_KEYS:
                    latest_data[k] = d.get(k)
                # Require two consecutive good replies after an outage to prevent
                # the online badge from flapping on a single recovered packet.
                if consecutive_successes >= POLL_SUCCESSES_BEFORE_ONLINE:
                    latest_data["connected"] = True
                latest_data["last_update"] = datetime.now().strftime("%H:%M:%S")
            if now - runtime["last_telemetry_ts"] >= TELEMETRY_INTERVAL_SEC:
                runtime["last_telemetry_ts"] = now
                insert_telemetry(d, now)
            try:
                update_counters(d, now)
            except Exception as e:
                print("[COUNTERS] update error:", e)

        if d is not None or consecutive_failures >= POLL_FAILURES_BEFORE_OFFLINE:
            try:
                process_rfid(d, now, d is not None)
                sync_road_presence(now)
            except Exception as e:
                print("[RFID] processing error:", e)

        try:
            evaluate_access(d)
        except Exception as e:
            print("[ACCESS] evaluation error:", e)
        try:
            pg_tick(d, now)
        except Exception as e:
            print("[PORTGUARD]", e)
        with data_lock:
            runtime["last_attempt_ts"] = now

        cleanup_tick += 1
        if cleanup_tick >= 3600:       # about once an hour
            delete_old_rows()
            cleanup_tick = 0

        time.sleep(POLL_INTERVAL_SEC)

