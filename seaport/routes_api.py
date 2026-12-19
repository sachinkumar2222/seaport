"""REST API routes for cranes, road motor, RFID, telemetry history, and ESP32 control."""

import csv
import html as html_lib
import io
import json
import math
import sqlite3
import time
from collections import Counter
from datetime import datetime
import requests
from flask import Response, jsonify, request

from .config import (
    BAY_COUNT, BERTH, CARGO_TYPES, CONTAINER_COLS, CRANE_ID, DC_CURRENT_DANGER_MA,
    DC_CURRENT_WARN_MA, DC_RATED_POWER_MW, DC_RUN_CURRENT_MA, DC_VOLTAGE_HIGH,
    DC_VOLTAGE_LOW, DC_VOLTAGE_PRESENT_V, DESTINATIONS, EDITABLE_FIELDS, ESP32_BASE_URL,
    HISTORY_MAX_POINTS, HISTORY_RANGE_SECONDS, HTTP_TIMEOUT_SEC, ISO_TYPES, LINE_BY_CODE,
    MOTOR2_VOLTAGE_HIGH, MOTOR2_VOLTAGE_LOW, MOVE_RUN_S, POLL_FAILURES_BEFORE_OFFLINE,
    POLL_INTERVAL_SEC, POLL_SUCCESSES_BEFORE_ONLINE, PORT_NAME, RFID_MISSING_AFTER_SEC,
    RFID_SESSION_END_GRACE_SEC, RFID_STATUS_CONFIRM_SEC, RFID_WEAK_RSSI, ROW_COUNT,
    SHIPPING_LINES, SV_CURRENT_DANGER_MA, SV_CURRENT_WARN_MA, SV_RATED_POWER_MW,
    SV_VOLTAGE_PRESENT_V, TELEMETRY_COLS, TEXT_COLS, TIER_COUNT, US_FRONT_DEFAULT_CM,
    US_HOME_DEFAULT_CM, VESSEL_NAME, VESSEL_OPERATOR, VOYAGE_NO,
)
from .db import COUNTER_KEYS, counters, db, save_counters
from .rfid import (
    add_preloaded, container_view, end_session, log_event, make_container_no, pos_text,
    position_to_slot, rfid_stats, session_view, start_session, unacked_alerts,
    upsert_containers, wipe_containers,
)
from .state import (
    access_lock, access_state, app, containers, data_lock, latest_data, reader_state,
    rfid_lock, rfid_runtime, rfid_session, rfid_timeline, runtime,
)
from .telemetry import _road_normalize

def last_cycle():
    conn = db()
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM move_cycles ORDER BY id DESC LIMIT 1").fetchone()
    conn.close()
    return dict(row) if row else None


@app.get("/api/data")
def api_data():
    with data_lock:
        d = dict(latest_data)
        d["counters"] = dict(counters)
        d["c1_state"] = runtime["c1_state"]
        since = runtime["c1_state_since"]
        d["c1_state_for_s"] = (time.time() - since) if since else None
        d["c2_moving"] = runtime["c2_moving"]
        d["cycle_open"] = runtime["cycle"] is not None
    d["last_cycle"] = last_cycle()
    with rfid_lock:
        s = rfid_stats()
        d["rfid"] = {"online": reader_state["online"], "initialized": reader_state["initialized"],
                     "running": reader_state["running"], "present": s["present"],
                     "missing": s["missing"], "tracked": s["tracked"], "total": s["total"],
                     "weak": s["weak"], "read_rate": reader_state["read_rate"],
                     "avg_rssi": s["avg_rssi"], "error": reader_state["error"],
                     "power_sweep_state": reader_state["power_sweep_state"],
                     "power_sweep_tags": reader_state["power_sweep_tags"],
                     "power_sweep_steps": reader_state["power_sweep_steps"],
                     "power_sweep_selected_cdbm": reader_state["power_sweep_selected_cdbm"],
                     "power_sweep_min_cdbm": reader_state["power_sweep_min_cdbm"],
                     "power_sweep_max_cdbm": reader_state["power_sweep_max_cdbm"],
                     "power_sweep_message": reader_state["power_sweep_message"],
                     "session": session_view(time.time())}
    d["cfg"] = {
        "poll_interval_sec": POLL_INTERVAL_SEC,
        "offline_after_failures": POLL_FAILURES_BEFORE_OFFLINE,
        "online_after_successes": POLL_SUCCESSES_BEFORE_ONLINE, "move_run_s": MOVE_RUN_S,
         "esp32": ESP32_BASE_URL,
        "us_home_default_cm": US_HOME_DEFAULT_CM, "us_front_default_cm": US_FRONT_DEFAULT_CM,
        "dc_run_current_mA": DC_RUN_CURRENT_MA, "dc_voltage_present_V": DC_VOLTAGE_PRESENT_V,
        "dc_current_warn_mA": DC_CURRENT_WARN_MA, "dc_current_danger_mA": DC_CURRENT_DANGER_MA,
        "dc_voltage_low": DC_VOLTAGE_LOW, "dc_voltage_high": DC_VOLTAGE_HIGH, "dc_rated_power_mW": DC_RATED_POWER_MW,
        "sv_voltage_present_V": SV_VOLTAGE_PRESENT_V,
        "sv_current_warn_mA": SV_CURRENT_WARN_MA, "sv_current_danger_mA": SV_CURRENT_DANGER_MA,
        "sv_voltage_low": MOTOR2_VOLTAGE_LOW, "sv_voltage_high": MOTOR2_VOLTAGE_HIGH, "sv_rated_power_mW": SV_RATED_POWER_MW,
    }
    return jsonify(d)


@app.get("/api/counters")
def api_counters():
    with data_lock:
        return jsonify(dict(counters))


@app.post("/api/counters/reset")
def api_counters_reset():
    """curl -X POST http://<pc-ip>:5000/api/counters/reset"""
    with data_lock:
        for k in COUNTER_KEYS:
            counters[k] = 0.0
        counters["since"] = time.time()
        snapshot = dict(counters)
    save_counters(snapshot)
    return jsonify(snapshot)


def _forward(path, params, update_keys):
    try:
        r = requests.get(f"{ESP32_BASE_URL}{path}", params=params, timeout=HTTP_TIMEOUT_SEC)
        body = r.json()
        if r.ok:
            with data_lock:
                for k in update_keys:
                    if k in body:
                        latest_data[k] = body[k]
        return jsonify(body), r.status_code
    except requests.RequestException as e:
        print(f"[API] ESP32 request failed for {path} {params}: {e}")
        return jsonify({"error": f"ESP32 request failed: {e}"}), 502
    except ValueError as e:
        print(f"[API] Invalid ESP32 JSON for {path} {params}: {e}")
        return jsonify({"error": f"Invalid ESP32 response: {e}"}), 502


DC_ECHO_KEYS = ["dc_state", "dc_phase", "dc_pos_pct", "dc_elapsed_s", "dc_left_s",
                "dc_cycles", "dc_cycle_id", "move_run_s",
                "dc_control", "dc_target_cm", "dc_target_pos", "dc_note",
                "us_cm", "us_ok", "us_pos_pct", "us_home_cm", "us_front_cm"]


@app.get("/api/dc/<action>")
def api_dc(action):
    """Crane 1.
        goto?cm=25     drive until the HC-SR04 reads 25 cm, then stop
        goto?pos=60    the same, given as 0-100 % along the jib
        home           drive back to the home distance
        move           the old fixed-time out-and-back trip
        stop           emergency stop
        calibrate?at=home|front   store where the trolley is standing now
    """
    if action not in ("goto", "home", "move", "stop", "calibrate"):
        return jsonify({"error": "action must be goto, home, move, stop or calibrate"}), 400
    params = {"action": action}
    if action == "move":
        params["run_s"] = MOVE_RUN_S
    elif action == "goto":
        cm, pos = request.args.get("cm", type=float), request.args.get("pos", type=float)
        if cm is not None:
            with data_lock:
                home, front = latest_data.get("us_home_cm"), latest_data.get("us_front_cm")
            if not math.isfinite(cm):
                return jsonify({"error": "cm must be a finite number"}), 400
            if not isinstance(home, (int, float)) or not isinstance(front, (int, float)):
                home, front = US_HOME_DEFAULT_CM, US_FRONT_DEFAULT_CM
            if cm < min(home, front) or cm > max(home, front):
                return jsonify({
                    "error": f"Target must be within the calibrated range "
                             f"{min(home, front):.1f}-{max(home, front):.1f} cm."
                }), 400
            params["cm"] = cm
        elif pos is not None:
            params["pos"] = pos
        else:
            return jsonify({"error": "goto needs cm=<distance> or pos=<0-100>"}), 400
    elif action == "calibrate":
        at = request.args.get("at", "")
        if at not in ("home", "front"):
            return jsonify({"error": "at must be home or front"}), 400
        params["at"] = at
    return _forward("/dc", params, DC_ECHO_KEYS)


@app.post("/api/motor2")
def api_motor2():
    body = request.get_json(silent=True) or {}
    action = str(body.get("action", "")).lower()
    if action not in ("move", "forward", "reverse", "stop"):
        return jsonify({"error": "action must be move or stop"}), 400
    if action == "move":
        action = "forward"

    params = {"action": action}
    if action in ("forward", "reverse"):
        with data_lock:
            current_direction = latest_data.get("motor2_dir")
        if (action == "forward" and current_direction == "reverse") or (
            action == "reverse" and current_direction == "forward"
        ):
            return jsonify({"error": "Stop motor 2 before changing direction"}), 409
    return _forward("/motor2", params, MOTOR2_PWM_KEYS)


MOTOR2_PWM_KEYS = ["motor2_dir", "motor2_enabled", "motor2_pwm_percent", "motor2_output_percent", "motor2_pwm_ready"]

@app.route("/api/motor2/pwm", methods=["GET", "POST"])
def api_motor2_pwm():
    if request.method == "GET":
        return _forward("/motor2", {"action": "status"}, MOTOR2_PWM_KEYS)
    body = request.get_json(silent=True)
    value = body.get("percent") if isinstance(body, dict) else None
    if type(value) is not int or not 1 <= value <= 100:
        return jsonify({"error": "PWM must be an integer from 1 to 100"}), 400
    return _forward("/motor2", {"action": "set_pwm", "percent": value}, MOTOR2_PWM_KEYS)


def _downsample(rows, target):
    """Bucket rows (dicts) down to about `target` points: numeric columns are
    averaged, text columns take the most common value in the bucket."""
    n = len(rows)
    if n <= target:
        return rows
    size = n / target
    out, i = [], 0.0
    while int(i) < n:
        chunk = rows[int(i):max(int(i) + 1, int(i + size))]
        merged = {"ts": chunk[len(chunk) // 2]["ts"]}
        for col in TELEMETRY_COLS[1:]:
            vals = [r[col] for r in chunk if r[col] is not None]
            if col in TEXT_COLS:
                merged[col] = Counter(vals).most_common(1)[0][0] if vals else None
            else:
                merged[col] = sum(vals) / len(vals) if vals else None
        out.append(merged)
        i += size
    return out


def _range_cutoff():
    seconds = HISTORY_RANGE_SECONDS.get(request.args.get("range", "1h"), 3600)
    return 0 if seconds is None else time.time() - seconds


@app.get("/api/history")
def api_history():
    """/api/history?range=1h|6h|24h|7d|1m|all[&start=..&end=..] - telemetry, oldest first, downsampled."""
    start = request.args.get("start", type=float)
    end = request.args.get("end", type=float)
    conn = db()
    conn.row_factory = sqlite3.Row
    if start is not None and end is not None and end > start:
        rows = [dict(r) for r in conn.execute(
            f"SELECT {', '.join(TELEMETRY_COLS)} FROM telemetry WHERE ts >= ? AND ts <= ? ORDER BY id",
            (start, end))]
    else:
        rows = [dict(r) for r in conn.execute(
            f"SELECT {', '.join(TELEMETRY_COLS)} FROM telemetry WHERE ts >= ? ORDER BY id", (_range_cutoff(),))]
    conn.close()
    return jsonify(_downsample(rows, HISTORY_MAX_POINTS))


@app.get("/api/cycles")
def api_cycles():
    """/api/cycles?range=24h&limit=30 - logged move cycles, newest first."""
    limit = max(1, min(500, request.args.get("limit", 30, type=int)))
    conn = db()
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM move_cycles WHERE started_ts >= ? ORDER BY id DESC LIMIT ?", (_range_cutoff(), limit))]
    conn.close()
    return jsonify(rows)

@app.get("/api/rfid")
def api_rfid():
    now = time.time()
    with rfid_lock:
        stats = rfid_stats()
        reader = dict(reader_state)
        items = [container_view(c, now) for c in containers.values()]
    items.sort(key=lambda x: (x["slot"] if x["slot"] is not None else 999, x["container_no"] or ""))
    with data_lock:
        connected = bool(latest_data["connected"])
        last_update = latest_data["last_update"]
    return jsonify({
        "connected": connected, "last_update": last_update, "server_ts": now,
        "reader": reader, "stats": stats, "containers": items,
        "session": session_view(now),
        "alerts": unacked_alerts(),
        "vessel": {"name": VESSEL_NAME, "voyage": VOYAGE_NO, "operator": VESSEL_OPERATOR,
                   "berth": BERTH, "port": PORT_NAME,
                   "bays": BAY_COUNT, "rows": ROW_COUNT, "tiers": TIER_COUNT},
        "lines": SHIPPING_LINES,
        "cargo_types": CARGO_TYPES, "destinations": DESTINATIONS, "iso_types": ISO_TYPES,
        "cfg": {"missing_after_sec": RFID_MISSING_AFTER_SEC, "status_confirm_sec": RFID_STATUS_CONFIRM_SEC, "weak_rssi": RFID_WEAK_RSSI,
                "esp32": ESP32_BASE_URL, "poll_interval_sec": POLL_INTERVAL_SEC,
        "offline_after_failures": POLL_FAILURES_BEFORE_OFFLINE,
        "online_after_successes": POLL_SUCCESSES_BEFORE_ONLINE,
                "session_end_grace_sec": RFID_SESSION_END_GRACE_SEC},
    })


@app.post("/api/rfid/<action>")
def api_rfid_action(action):
    """start | stop | clear | reinit - forwarded to the reader on the ESP32."""
    if action not in ("start", "stop", "clear", "reinit"):
        return jsonify({"error": "action must be start, stop, clear or reinit"}), 400
    try:
        r = requests.get(f"{ESP32_BASE_URL}/rfid", params={"action": action}, timeout=HTTP_TIMEOUT_SEC)
        body = r.json()
        now = time.time()
        if r.ok and action == "stop":
            # Pressing Stop is deliberate: close the session at once instead of
            # waiting for the grace period, and delete its container rows.
            with rfid_lock:
                reader_state["running"] = False
                if rfid_session["active"]:
                    end_session(now, "stopped from the dashboard")
                rfid_runtime["down_since"] = now
        elif r.ok and action == "clear":
            # The reader forgot its tag table, so this session's rows go too.
            with rfid_lock:
                log_event(now, "cleared", "info",
                          "Reader tag table cleared from the dashboard - this session's "
                          "container records were deleted and will be rebuilt as tags are read")
                wipe_containers("tag table cleared")
                rfid_session["registered"] = 0
            if rfid_session["active"]:
                add_preloaded(now)
        return jsonify({"ok": r.ok, "reader": body}), r.status_code
    except Exception as e:
        return jsonify({"error": str(e)}), 502


@app.post("/api/rfid/container/<epc>")
def api_rfid_container(epc):
    """Edit one container's identity. Body: any of container_no, line_code,
    cargo, weight_t, destination, iso_type, seal, bay, row_no, tier."""
    epc = epc.upper()
    body = request.get_json(silent=True) or {}
    now = time.time()
    with rfid_lock:
        c = containers.get(epc)
        if c is None:
            return jsonify({"error": "unknown EPC"}), 404
        changes = []
        for k, v in body.items():
            if k not in EDITABLE_FIELDS:
                continue
            if k == "line_code":
                line = LINE_BY_CODE.get(str(v).upper())
                if not line:
                    continue
                c["line_code"] = line["code"]
                c["line_name"] = line["name"]
                c["color"] = line["color"]
                if not body.get("container_no"):
                    c["container_no"] = make_container_no(line["code"], epc)
                changes.append(f"line -> {line['name']}")
            elif k == "weight_t":
                try:
                    c["weight_t"] = round(float(v), 1)
                    changes.append(f"weight -> {c['weight_t']} t")
                except (TypeError, ValueError):
                    pass
            elif k in ("bay", "row_no", "tier"):
                try:
                    c[k] = int(v)
                    changes.append(f"{k} -> {c[k]}")
                except (TypeError, ValueError):
                    pass
            else:
                c[k] = str(v)[:60]
                changes.append(f"{k} -> {c[k]}")
        if any(k in body for k in ("bay", "row_no", "tier")):
            c["slot"] = position_to_slot(c.get("bay") or 1, c.get("row_no") or 1, c.get("tier") or 1)
        c["edited"] = 1
        view = container_view(c, now)
    upsert_containers([epc])
    if changes:
        log_event(now, "edited", "info", "Manifest updated: " + ", ".join(changes), c)
    return jsonify(view)


@app.post("/api/rfid/container/<epc>/tracking")
def api_rfid_tracking(epc):
    """Body {"tracked": 0|1}. An untracked container never raises an alarm -
    use it when a box has been discharged off the vessel."""
    epc = epc.upper()
    body = request.get_json(silent=True) or {}
    tracked = 1 if body.get("tracked", 1) in (1, True, "1", "true") else 0
    now = time.time()
    with rfid_lock:
        c = containers.get(epc)
        if c is None:
            return jsonify({"error": "unknown EPC"}), 404
        c["tracked"] = tracked
        c["status"] = "untracked" if not tracked else "unknown"
        c["missing_since"] = None
        view = container_view(c, now)
    upsert_containers([epc])
    log_event(now, "tracking", "info",
              ("Tracking resumed - container expected on board" if tracked
               else "Discharged / tracking stopped - alarms disabled"), c)
    return jsonify(view)


@app.post("/api/rfid/container/<epc>/forget")
def api_rfid_forget(epc):
    """Remove a container from the registry completely."""
    epc = epc.upper()
    now = time.time()
    with rfid_lock:
        c = containers.pop(epc, None)
    if c is None:
        return jsonify({"error": "unknown EPC"}), 404
    try:
        conn = db()
        conn.execute("DELETE FROM containers WHERE epc = ?", (epc,))
        conn.commit()
        conn.close()
    except Exception as e:
        print("[DB] forget error:", e)
    log_event(now, "tracking", "info", "Container removed from the registry", c)
    return jsonify({"ok": True, "epc": epc})


@app.post("/api/rfid/alerts/ack")
def api_rfid_ack():
    """Body {"ids":[1,2,3]} or {"all": true}."""
    body = request.get_json(silent=True) or {}
    now = time.time()
    conn = db()
    if body.get("all"):
        n = conn.execute("UPDATE rfid_events SET ack = 1, ack_ts = ? WHERE ack = 0", (now,)).rowcount
    else:
        ids = [int(i) for i in body.get("ids", []) if str(i).isdigit()]
        if not ids:
            conn.close()
            return jsonify({"error": "no ids"}), 400
        q = ",".join("?" * len(ids))
        n = conn.execute(f"UPDATE rfid_events SET ack = 1, ack_ts = ? WHERE id IN ({q})",
                         [now] + ids).rowcount
    conn.commit()
    conn.close()
    return jsonify({"acknowledged": n})


@app.get("/api/rfid/events")
def api_rfid_events():
    """/api/rfid/events?limit=120&kind=missing&unacked=1&tag=468033"""
    limit = max(1, min(500, request.args.get("limit", 120, type=int)))
    kind = request.args.get("kind")
    where, args = ["ts >= ?"], [_range_cutoff() if request.args.get("range") else 0]
    if kind:
        where.append("kind = ?")
        args.append(kind)
    tag_filter = str(request.args.get("tag", request.args.get("epc", ""))).strip().upper()
    if tag_filter:
        where.append("UPPER(epc) LIKE ?")
        args.append("%" + tag_filter + "%")
    if request.args.get("unacked") == "1":
        where.append("ack = 0")
    if request.args.get("session") == "current" and rfid_session["id"]:
        where.append("session_id = ?")
        args.append(rfid_session["id"])
    conn = db()
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        f"SELECT * FROM rfid_events WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?",
        args + [limit])]
    conn.close()
    return jsonify(rows)


@app.get("/api/rfid/timeline")
def api_rfid_timeline():
    """Live presence window used by the heat map (server side, so it survives
    a page reload)."""
    with rfid_lock:
        frames = list(rfid_timeline)
        order = [{"epc": c["epc"], "container_no": c.get("container_no"),
                  "line_code": c.get("line_code"), "color": c.get("color"),
                  "status": c.get("status")}
                 for c in sorted(containers.values(),
                                 key=lambda x: (x.get("slot") if x.get("slot") is not None else 999))
                 if c.get("tracked")]
    return jsonify({"containers": order, "frames": frames,
                    "window_s": len(frames) * POLL_INTERVAL_SEC})


@app.get("/api/rfid/scans")
def api_rfid_scans():
    """Stored presence history for the trend chart."""
    conn = db()
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM rfid_scans WHERE ts >= ? ORDER BY id", (_range_cutoff(),))]
    conn.close()
    return jsonify(rows[-400:])


@app.get("/api/rfid/export.csv")
def api_rfid_export():
    now = time.time()
    with rfid_lock:
        items = [container_view(c, now) for c in containers.values()]
    items.sort(key=lambda x: (x["slot"] if x["slot"] is not None else 999))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Container", "Line", "EPC", "Status", "Bay", "Row", "Tier", "ISO", "Cargo",
                "Weight_t", "Destination", "Seal", "Reads", "RSSI_dBm", "Antenna",
                "Frequency_kHz", "Seconds_since_last_read", "First_seen", "Last_seen", "Tracked"])
    for c in items:
        w.writerow([c["container_no"], c["line_name"], c["epc"], (c["status"] or "").upper(),
                    c["bay"], c["row_no"], c["tier"], c["iso_type"], c["cargo"], c["weight_t"],
                    c["destination"], c["seal"], c["reads"], c["rssi"], c["antenna"], c["freq_khz"],
                    c["seconds_since"],
                    datetime.fromtimestamp(c["first_seen"]).isoformat(timespec="seconds") if c["first_seen"] else "",
                    datetime.fromtimestamp(c["last_seen"]).isoformat(timespec="seconds") if c["last_seen"] else "",
                    "YES" if c["tracked"] else "NO"])
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="manifest-{stamp}.csv"'})


@app.post("/api/esp32/reboot")
def api_esp32_reboot():
    """Soft-reboot the ESP32. The firmware stops both motors, answers, then
    restarts - so a dropped connection right after the request is normal."""
    now = time.time()
    log_event(now, "reboot", "warn",
              "ESP32 reboot requested from the dashboard - both cranes stopped, "
              "the reader restarts and the running inventory session ends")
    try:
        r = requests.get(f"{ESP32_BASE_URL}/reboot", timeout=HTTP_TIMEOUT_SEC)
        body = r.json() if r.content else {}
        ok = r.ok
    except Exception as e:
        # The board often resets before the reply is read; that is not a failure.
        body, ok = {"message": "no reply - the board most likely restarted already",
                    "detail": str(e)}, True
    with rfid_lock:
        reader_state.update({"online": False, "running": False, "initialized": False})
        if rfid_session["active"]:
            end_session(now, "ESP32 reboot")
        rfid_runtime["down_since"] = now
    with data_lock:
        latest_data["connected"] = False
    print("[ESP32] reboot requested from the dashboard")
    return jsonify({"ok": ok, "rebooting": True,
                    "message": body.get("message", "ESP32 restarting"),
                    "back_in_s": 15}), (200 if ok else 502)


@app.post("/api/rfid/registry/reset")
def api_rfid_registry_reset():
    """Wipe the current session's containers AND the whole event log."""
    with rfid_lock:
        wipe_containers("manual reset")
        rfid_runtime.update({"last_total_reads": None, "last_rate_ts": None, "reader_was_up": None})
        rfid_session.update({"registered": 0, "missing_events": 0, "last_summary": None})
        if rfid_session["active"]:
            add_preloaded(time.time())
    try:
        conn = db()
        conn.execute("DELETE FROM rfid_events")
        conn.execute("DELETE FROM rfid_scans")
        conn.commit()
        conn.close()
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    return jsonify({"ok": True})

# ----------------------------------------------------------------------
# API - ROAD CONTROLS AND TRUCK RFID ATTENDANCE

@app.get("/api/road")
def api_road():
    limit = min(max(request.args.get("limit", default=100, type=int) or 100, 1), 500)
    conn = db()
    conn.row_factory = sqlite3.Row
    trucks = [dict(row) for row in conn.execute(
        "SELECT id, tag_id, name, enabled, state, created_ts, last_transition_ts "
        "FROM road_trucks ORDER BY name COLLATE NOCASE, id"
    )]
    events = [dict(row) for row in conn.execute(
        "SELECT id, ts, tag_id, truck_name, event, rssi "
        "FROM road_events ORDER BY id DESC LIMIT ?", (limit,)
    )]
    conn.close()
    with data_lock:
        connected = bool(latest_data["connected"])
        motor_dir = latest_data.get("motorA_dir") or "stop"
        road_voltage = latest_data.get("road_voltage")
        road_current = latest_data.get("road_current_mA")
        road_power = latest_data.get("road_power_mW")
        road_current_threshold = latest_data.get("road_current_threshold_mA")
        road_overcurrent = bool(latest_data.get("road_overcurrent"))
        road_overcurrent_latched = bool(latest_data.get("road_overcurrent_latched"))
        road_reverse_trips = latest_data.get("road_overcurrent_stops")
        road_pwm = {k: latest_data.get(k) for k in ROAD_PWM_KEYS}
        ina_road_ok = latest_data.get("ina_road_ok")
        sensor_detected = bool(latest_data.get("road_sensor_detected"))
        sensor_paused = bool(latest_data.get("road_motor_sensor_paused"))
        sensor_pause_remaining_s = latest_data.get("road_motor_pause_remaining_s") or 0
    with rfid_lock:
        reader_online = bool(reader_state["online"] and reader_state["running"])
    if not reader_online:
        for truck in trucks:
            truck["state"] = "unknown"
    return jsonify({
        "trucks": trucks, "events": events, **road_pwm,
        "motor_dir": motor_dir, "connected": connected, "reader_online": reader_online,
        "road_voltage": road_voltage, "road_current_mA": road_current, "road_power_mW": road_power,
        "road_current_threshold_mA": road_current_threshold,
        "road_overcurrent": road_overcurrent, "road_overcurrent_latched": road_overcurrent_latched,
        "road_reverse_trips": road_reverse_trips, "ina_road_ok": ina_road_ok,
        "sensor_detected": sensor_detected, "sensor_paused": sensor_paused,
        "sensor_pause_remaining_s": sensor_pause_remaining_s,
    })


@app.post("/api/road/trucks")
def api_road_truck_save():
    body = request.get_json(silent=True) or {}
    tag_id = str(body.get("tag_id", "")).strip()[:64]
    name = str(body.get("name", "")).strip()[:80]
    if not tag_id or not _road_normalize(tag_id):
        return jsonify({"error": "A valid RFID tag ID is required"}), 400
    if not name:
        return jsonify({"error": "A truck name is required"}), 400
    conn = db()
    conn.row_factory = sqlite3.Row
    conn.execute(
        "INSERT INTO road_trucks (tag_id, name, created_ts) VALUES (?, ?, ?) "
        "ON CONFLICT(tag_id) DO UPDATE SET name = excluded.name, enabled = 1",
        (tag_id.upper(), name, time.time()),
    )
    conn.commit()
    row = conn.execute(
        "SELECT id, tag_id, name, enabled, state, created_ts, last_transition_ts "
        "FROM road_trucks WHERE tag_id = ?", (tag_id.upper(),)
    ).fetchone()
    conn.close()
    return jsonify(dict(row))


@app.delete("/api/road/trucks/<int:truck_id>")
def api_road_truck_delete(truck_id):
    conn = db()
    cursor = conn.execute("DELETE FROM road_trucks WHERE id = ?", (truck_id,))
    conn.commit()
    conn.close()
    if cursor.rowcount == 0:
        return jsonify({"error": "Truck not found"}), 404
    return jsonify({"ok": True})


@app.post("/api/road/motor")
def api_road_motor():
    body = request.get_json(silent=True) or {}
    action = str(body.get("action", "")).strip().lower()
    action = {"on": "cw", "start": "cw", "move": "cw", "off": "stop"}.get(action, action)
    if action not in ("cw", "stop"):
        return jsonify({"error": "action must be on/start/cw or off/stop"}), 400
    # Send to the actual ESP32 even when the cached polling state is stale.
    # Firmware remains responsible for all motor safety interlocks.
    print(f"[ROAD][COMMAND] {action} -> {ESP32_BASE_URL}/motorA", flush=True)
    response, status = _forward("/motorA", {"action": action}, ROAD_PWM_KEYS)
    print(f"[ROAD][REPLY] HTTP {status} {response.get_json()}", flush=True)
    return response, status


CRANE1_PWM_KEYS = ["crane1_pwm_percent", "crane1_output_percent", "crane1_pwm_ready", "crane1_pwm_storage_ok", "dc_state"]

@app.route("/api/crane1/pwm", methods=["GET", "POST"])
def api_crane1_pwm():
    if request.method == "GET":
        return _forward("/dc", {"action": "status"}, CRANE1_PWM_KEYS)
    body = request.get_json(silent=True)
    value = body.get("percent") if isinstance(body, dict) else None
    if type(value) is not int or not 1 <= value <= 100:
        return jsonify({"error": "PWM must be an integer from 1 to 100"}), 400
    return _forward("/dc", {"action": "set_pwm", "percent": value}, CRANE1_PWM_KEYS)

ROAD_PWM_KEYS = ["motorA_dir", "road_pwm_percent", "road_output_percent", "road_pwm_ready", "road_pwm_storage_ok"]

@app.route("/api/road/pwm", methods=["GET", "POST"])
def api_road_pwm():
    if request.method == "GET":
        return _forward("/motorA", {"action": "status"}, ROAD_PWM_KEYS)
    body = request.get_json(silent=True)
    value = body.get("percent") if isinstance(body, dict) else None
    if type(value) is not int or not 1 <= value <= 100:
        return jsonify({"error": "PWM must be an integer from 1 to 100"}), 400
    return _forward("/motorA", {"action": "set_pwm", "percent": value}, ROAD_PWM_KEYS)

@app.get("/api/access")
def api_access():
    with access_lock:
        state = dict(access_state)
    if state["last"] is None or time.monotonic()-state["last"] > 2:
        state.update(status="MONITORING UNAVAILABLE", elapsed_s=0, sensor=None, matched=[])
    conn = db()
    conn.row_factory = sqlite3.Row
    try:
        events = [dict(r) for r in conn.execute("SELECT * FROM access_events ORDER BY id DESC LIMIT 200")]
        total = conn.execute("SELECT COUNT(*) FROM access_events").fetchone()[0]
    finally: conn.close()
    return jsonify(state=state, events=events, total=total)

@app.route("/api/rfid/settings", methods=["GET", "POST"])
def api_rfid_settings():
    params = {}
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        value = body.get("cdbm")
        if type(value) is not int or not 2000 <= value <= 3000:
            return jsonify(error="Power must be 20.00–30.00 dBm"), 400
        params = {"action":"set_power", "cdbm":value}
    try:
        r = requests.get(f"{ESP32_BASE_URL}/rfid", params=params, timeout=HTTP_TIMEOUT_SEC)
        return jsonify(r.json()), r.status_code
    except Exception as e:
        return jsonify(error=str(e)), 502

@app.get("/api/build")
def api_build():
    return jsonify(
        build="PORTGUARD-12-R1",
        features=[
            "portguard_12_use_cases", "32_alert_patterns", "road_history", "dlt_status_widgets",
            "road_pwm_control_center", "crane1_pwm_control_center", "rfid_settings", "unauthorized_access",
        ],
    )


@app.get("/api/road/history")
def api_road_history():
    cutoff = _range_cutoff()
    with db() as conn:
        conn.row_factory = sqlite3.Row
        summary = dict(conn.execute("""WITH ordered AS (
            SELECT ts, road_current_mA, road_power_mW, motorA_dir,
                LEAD(ts) OVER (ORDER BY ts,id) - ts AS dt
            FROM telemetry WHERE ts>=? AND motorA_dir IS NOT NULL)
            SELECT COUNT(*) AS samples, MAX(ABS(road_current_mA)) AS peak_ma,
              SUM(CASE WHEN dt BETWEEN 0 AND 5 AND road_power_mW IS NOT NULL THEN ABS(road_power_mW)*dt/3600.0 END) AS energy_mwh,
              SUM(CASE WHEN dt BETWEEN 0 AND 5 THEN CASE WHEN motorA_dir NOT IN ('stop','idle','') THEN dt ELSE 0 END END) AS run_s
            FROM ordered""", (cutoff,)).fetchone())
        summary["overcurrent_stops"] = conn.execute(
            "SELECT COALESCE(SUM(trips),0) FROM road_motor_events WHERE ts>=?", (cutoff,)
        ).fetchone()[0]
        events = [dict(r) for r in conn.execute(
            "SELECT * FROM road_motor_events WHERE ts>=? ORDER BY id DESC LIMIT 100", (cutoff,)
        )]
    with data_lock:
        totals = {k: v for k, v in counters.items() if k.startswith("road_")}
    return jsonify(summary=summary, events=events, totals=totals)


ROAD_WIDGET_FIELDS = {
    "voltage": ("Road voltage", "road_voltage", "V"),
    "current": ("Road current", "road_current_mA", "mA"),
    "power": ("Road power", "road_power_mW", "mW"),
    "pwm": ("Road PWM", "road_output_percent", "%"),
    "proximity": ("Truck proximity", "road_sensor_detected", ""),
    "paused": ("Checkpoint pause", "road_motor_sensor_paused", ""),
    "overcurrent": ("Road overcurrent", "road_overcurrent", ""),
    "motor": ("Road Motor", "motorA_dir", ""),
    "ina": ("Road INA219", "ina_road_ok", ""),
    "online": ("ESP32 connection", "connected", ""),
    "energy": ("Road cumulative energy", "road_energy_mWh", "mWh"),
    "runtime": ("Road cumulative drive-on time", "road_run_s", "s"),
    "stops": ("Road overcurrent stops", "road_overcurrent_events", ""),
    "event": ("Latest Road Motor event", "event", ""),
}


@app.get("/road-history/widgets")
def road_history_widgets():
    links = "".join(
        f'<li>{html_lib.escape(label)}: <a href="/widget/road-history?metric={key}">/widget/road-history?metric={key}</a></li>'
        for key, (label, _, _) in ROAD_WIDGET_FIELDS.items()
    )
    return Response(
        "<html><meta charset=utf-8><h2>Road Motor transparent DLT widgets</h2>"
        "<p>Use each URL as an iframe source. Add ?metric=...&amp;theme=dark for a dark display.</p>"
        "<ul>" + links + "</ul><p><a href='/api/road/history?range=1m'>History API (30 days)</a></p></html>",
        mimetype="text/html",
    )


@app.get("/api/road/widget")
def api_road_widget():
    key = request.args.get("metric", "current")
    if key not in ROAD_WIDGET_FIELDS:
        return jsonify(error="unknown metric"), 400
    title, field, unit = ROAD_WIDGET_FIELDS[key]
    with data_lock:
        online = bool(latest_data.get("connected"))
        if field in counters:
            value = counters[field]
        elif field == "connected":
            value = online
        else:
            value = latest_data.get(field) if online else None
    if key == "event":
        with db() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM road_motor_events ORDER BY id DESC LIMIT 1").fetchone()
        value = dict(row) if row else None
    return jsonify(metric=key, title=title, value=value, unit=unit, online=online)


@app.get("/widget/road-history")
def widget_road_history():
    key = request.args.get("metric", "current")
    if key not in ROAD_WIDGET_FIELDS:
        return "Unknown metric", 400
    color = "#f1f5f9" if request.args.get("theme") == "dark" else "#16283a"
    title = html_lib.escape(ROAD_WIDGET_FIELDS[key][0])
    page = r"""<!doctype html><html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<style>html,body{background:transparent;margin:0;padding:4px;color:#fff;font:15px "Inter",system-ui}article{display:flex;gap:12px;align-items:center;padding:12px 14px;border:1.5px solid rgba(0,245,160,0.45);border-radius:14px;background:rgba(15,23,42,0.82);backdrop-filter:blur(10px);box-shadow:0 6px 20px rgba(0,0,0,0.4)}span{color:#e2e8f0;font-weight:700}strong{font-family:"JetBrains Mono",monospace;font-size:22px;color:#ffbe0b;margin-left:auto}small{color:#94a3b8} .warn{color:#ff2a5f}</style>
<article><span>TITLE</span><strong id=v>—</strong><small id=state></small></article><script>
async function tick(){try{const r=await fetch('/api/road/widget?metric='+METRIC,{cache:'no-store'}),d=await r.json();let x=d.value;
if(x&&typeof x==='object')x=x.event.replaceAll('_',' ')+' · '+new Date(x.ts*1000).toLocaleTimeString();
else if(typeof x==='boolean')x=METRIC==='online'?(x?'ONLINE':'OFFLINE'):METRIC==='ina'?(x?'OK':'FAULT'):METRIC==='proximity'?(x?'DETECTED':'CLEAR'):x?'ACTIVE':'CLEAR';
else if(typeof x==='number')x=x.toFixed(METRIC==='stops'?0:2)+' '+d.unit;
document.getElementById('v').textContent=x??'—';document.getElementById('state').textContent=d.online?'':'ESP32 offline';
document.getElementById('v').classList.toggle('warn',METRIC==='overcurrent'&&d.value===true);
}catch(e){document.getElementById('v').textContent='—';document.getElementById('state').textContent='No connection';}}
tick();setInterval(tick,1000);</script></html>"""
    return Response(
        page.replace("COLOR", color).replace("TITLE", title).replace("METRIC", json.dumps(key)),
        mimetype="text/html",
        headers={"Cache-Control": "no-store"},
    )

