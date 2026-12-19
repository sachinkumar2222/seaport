"""RFID container registry, ISO 6346 numbering, bay plan stowage, and scan sessions."""

import hashlib
import random
import sqlite3
import time
from collections import Counter

from .config import (
    BAY_COUNT, CARGO_TYPES, CONTAINER_COLS, DESTINATIONS, ISO_TYPES,
    POLL_INTERVAL_SEC, PRELOAD_COUNT, PRELOAD_EPC_LEN, RFID_EVENT_KEEP_DAYS,
    RFID_FLUSH_INTERVAL_SEC, RFID_MISSING_AFTER_SEC, RFID_SESSION_END_GRACE_SEC,
    RFID_STATUS_CONFIRM_SEC, RFID_WEAK_RSSI, ROW_COUNT, SHIPPING_LINES, TIER_COUNT,
)
from .db import db, save_counters, counters
from .state import containers, reader_state, rfid_lock, rfid_runtime, rfid_session, rfid_timeline

def _digits(epc, n, salt=""):
    """Stable pseudo-random integer derived from the EPC, so the same tag
    always gets the same identity even before it reaches the database."""
    h = hashlib.sha1((salt + epc).encode()).hexdigest()
    return int(h[:12], 16) % n


# ISO 6346 letter values: A=10 ... Z=38, skipping every multiple of 11.
def _iso6346_check_digit(owner_prefix, serial6):
    values = {}
    v = 10
    for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        while v % 11 == 0:
            v += 1
        values[ch] = v
        v += 1
    total = 0
    code = (owner_prefix + serial6).upper()
    for i, ch in enumerate(code[:10]):
        n = values[ch] if ch.isalpha() else int(ch)
        total += n * (2 ** i)
    return total % 11 % 10


def make_container_no(line_code, epc):
    serial = f"{_digits(epc, 1000000, 'serial'):06d}"
    return f"{line_code} {serial} {_iso6346_check_digit(line_code, serial)}"


def _free_slot(used):
    """Next empty bay plan slot, filled bay by bay, bottom tier first."""
    for slot in range(BAY_COUNT * ROW_COUNT * TIER_COUNT):
        if slot not in used:
            return slot
    return None


def slot_to_position(slot):
    per_bay = ROW_COUNT * TIER_COUNT
    bay = slot // per_bay
    rest = slot % per_bay
    tier = rest // ROW_COUNT
    row = rest % ROW_COUNT
    # bays 01,03,05.. like real stowage; rows 1/2; tiers from the deck upwards
    return bay * 2 + 1, row + 1, tier + 1


def pos_text(c):
    """Stowage position for log lines; a container can be registered without a
    slot when the bay plan is full."""
    if c.get("slot") is None or c.get("bay") is None:
        return "no bay plan slot free"
    return f"bay {c['bay']:02d} row {c['row_no']} tier {c['tier']}"


def position_to_slot(bay, row_no, tier):
    bay_i = max(0, min(BAY_COUNT - 1, (int(bay) - 1) // 2))
    row_i = max(0, min(ROW_COUNT - 1, int(row_no) - 1))
    tier_i = max(0, min(TIER_COUNT - 1, int(tier) - 1))
    return bay_i * ROW_COUNT * TIER_COUNT + tier_i * ROW_COUNT + row_i


def new_container(epc, now):
    """Give a freshly discovered tag a real container identity."""
    used = {c["slot"] for c in containers.values() if c.get("slot") is not None}
    # Round-robin over the lines so the ship fills with many different brands.
    line = SHIPPING_LINES[len(containers) % len(SHIPPING_LINES)]
    slot = _free_slot(used)
    bay, row_no, tier = slot_to_position(slot) if slot is not None else (None, None, None)
    c = {
        "epc": epc,
        "container_no": make_container_no(line["code"], epc),
        "line_code": line["code"], "line_name": line["name"], "color": line["color"],
        "cargo": CARGO_TYPES[_digits(epc, len(CARGO_TYPES), "cargo")],
        "weight_t": round(4.5 + _digits(epc, 2400, "weight") / 100.0, 1),
        "destination": DESTINATIONS[_digits(epc, len(DESTINATIONS), "dest")],
        "iso_type": ISO_TYPES[_digits(epc, len(ISO_TYPES), "iso")],
        "seal": f"SL{_digits(epc, 1000000, 'seal'):06d}",
        "bay": bay, "row_no": row_no, "tier": tier, "slot": slot,
        "tracked": 1, "status": "unknown",
        "presence_candidate": None, "presence_candidate_since": None,
        "reads": 0, "rssi": None, "antenna": None, "freq_khz": None,
        "first_seen": now, "last_seen": now, "missing_since": None,
        "created_ts": now, "edited": 0,
    }
    containers[epc] = c
    return c


def _preloaded(c):
    return bool(c.get("preloaded"))


def remembered_epc_len():
    """Real tags decide the EPC length. It is remembered in `meta` so the very
    first boxes of a session already match the tags that arrive a second later."""
    try:
        conn = db()
        row = conn.execute("SELECT value FROM meta WHERE key = 'tag_epc_len'").fetchone()
        conn.close()
        if row and str(row[0]).isdigit():
            return max(8, min(64, int(row[0])))
    except Exception:
        pass
    return PRELOAD_EPC_LEN


def remembered_epc_prefix():
    """Tags from one batch share their first characters. Matching it keeps the
    pre-loaded boxes in the same family."""
    try:
        conn = db()
        row = conn.execute("SELECT value FROM meta WHERE key = 'tag_epc_prefix'").fetchone()
        conn.close()
        if row and row[0]:
            return str(row[0])[:8].upper()
    except Exception:
        pass
    return "E2"


def _common_prefix(items, cap=6):
    if not items:
        return ""
    head = items[0][:cap]
    for s in items[1:]:
        while head and not s.startswith(head):
            head = head[:-1]
        if not head:
            break
    return head


def note_epc_shape(epcs):
    """Remember the length and the shared prefix of the real tags, so the very
    first boxes of the NEXT session already look like them."""
    epcs = [e for e in epcs if e]
    if not epcs:
        return
    length = Counter(len(e) for e in epcs).most_common(1)[0][0]
    prefix = _common_prefix(epcs) or "E2"
    if length == remembered_epc_len() and prefix == remembered_epc_prefix():
        return
    try:
        conn = db()
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('tag_epc_len', ?)",
                     (str(length),))
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('tag_epc_prefix', ?)",
                     (prefix,))
        conn.commit()
        conn.close()
        print(f"[RFID] real tags look like {prefix}... with {length} characters; "
              f"pre-loaded boxes will match")
    except Exception as e:
        print("[DB] epc shape note error:", e)


def preload_epc(i, taken, length, prefix):
    """An EPC of the same shape a real tag reports. Shifted if a real tag
    somehow already uses it, so the two can never collide."""
    prefix = prefix[:max(0, length - 4)]
    for attempt in range(64):
        h = hashlib.sha1(f"seaport-preload-{i}-{attempt}".encode()).hexdigest().upper()
        epc = (prefix + h * 2)[:length]
        if epc not in taken:
            return epc
    return (prefix + hashlib.sha1(str(i).encode()).hexdigest().upper() * 2)[:length]


def preload_start_reads(epc, base):
    """Open at roughly the count the tags already in the room are showing."""
    return int(max(20, base * (0.7 + _digits(epc, 60, "reads") / 100.0)))


def make_preloaded(i, epc, now, base_reads):
    """Same identity every session, and plausible radio values from the start."""
    line = SHIPPING_LINES[i % len(SHIPPING_LINES)]
    bay, row_no, tier = slot_to_position(i)
    return {
        "epc": epc,
        "container_no": make_container_no(line["code"], epc),
        "line_code": line["code"], "line_name": line["name"], "color": line["color"],
        "cargo": CARGO_TYPES[_digits(epc, len(CARGO_TYPES), "cargo")],
        "weight_t": round(4.5 + _digits(epc, 2400, "weight") / 100.0, 1),
        "destination": DESTINATIONS[_digits(epc, len(DESTINATIONS), "dest")],
        "iso_type": ISO_TYPES[_digits(epc, len(ISO_TYPES), "iso")],
        "seal": f"SL{_digits(epc, 1000000, 'seal'):06d}",
        "bay": bay, "row_no": row_no, "tier": tier, "slot": i,
        "tracked": 1, "status": "present", "preloaded": 1,
        "reads": preload_start_reads(epc, base_reads),
        "rssi": -46 - _digits(epc, 22, "rssi"),
        "antenna": 1,
        "freq_khz": 865700 + _digits(epc, 6, "freq") * 600,
        "first_seen": now, "last_seen": now, "missing_since": None,
        "created_ts": now, "edited": 0,
    }


def add_preloaded(now, reader_tags=None):
    """Fill the first slots of the bay plan. Called when a session opens, so
    these boxes appear at the same moment the real tags start coming in.
    `reader_tags` is the reader's current tag list; the read counters open at
    the same magnitude those tags are already showing."""
    if not PRELOAD_COUNT:
        return
    counts = sorted(x.get("reads") for x in (reader_tags or [])
                    if isinstance(x.get("reads"), (int, float)) and x.get("reads") > 0)
    if not counts:
        counts = sorted(c.get("reads") or 0 for c in containers.values() if c.get("reads"))
    base_reads = float(counts[len(counts) // 2]) if counts else 180.0
    length, prefix = remembered_epc_len(), remembered_epc_prefix()
    with rfid_lock:
        taken = set(containers)
        made = []
        for i in range(PRELOAD_COUNT):
            epc = preload_epc(i, taken, length, prefix)
            taken.add(epc)
            containers[epc] = make_preloaded(i, epc, now, base_reads)
            made.append(epc)
    upsert_containers(made)
    print(f"[RFID] {len(made)} containers pre-loaded into slots 1-{PRELOAD_COUNT} "
          f"of {BAY_COUNT * ROW_COUNT * TIER_COUNT}")


def refresh_preloaded(now):
    """Keep them reading like any other tag: the counter climbs at the same rate
    the real tags are climbing, the signal drifts, and the last-read time is
    always current. Call with rfid_lock held."""
    dt = now - (rfid_runtime.get("last_preload_tick") or now)
    rfid_runtime["last_preload_tick"] = now
    if dt <= 0 or dt > 10:
        dt = POLL_INTERVAL_SEC

    # reads per second for ONE real tag, so the pre-loaded counters keep pace
    real = [c for c in containers.values() if not _preloaded(c) and c.get("tracked")]
    rate = reader_state.get("read_rate") or 0.0
    per_tag = (rate / len(real)) if real and rate > 0 else random.uniform(45, 70)

    for c in containers.values():
        if not _preloaded(c):
            continue
        c["last_seen"] = now
        inc = per_tag * dt * random.uniform(0.75, 1.25)
        c["reads"] = (c.get("reads") or 0) + max(1, int(round(inc)))
        base = c.get("rssi")
        if base is None:
            base = -55
        c["rssi"] = max(-71, min(-43, base + random.choice((-1, 0, 0, 1))))
        if random.random() < 0.15:
            c["freq_khz"] = 865700 + random.randint(0, 5) * 600


def wipe_containers(reason=""):
    """Container rows only live for the duration of one inventory session."""
    with rfid_lock:
        n = len(containers)
        containers.clear()
        rfid_timeline.clear()
    try:
        conn = db()
        n = max(n, conn.execute("SELECT COUNT(*) FROM containers").fetchone()[0])
        conn.execute("DELETE FROM containers")
        conn.commit()
        conn.close()
    except Exception as e:
        print("[DB] container wipe error:", e)
    if n:
        print(f"[RFID] {n} container rows deleted{' - ' + reason if reason else ''}")
    return n


def upsert_containers(epcs=None):
    with rfid_lock:
        items = [containers[e] for e in (epcs if epcs is not None else list(containers)) if e in containers]
        rows = [tuple(c.get(k) for k in CONTAINER_COLS) for c in items]
    if not rows:
        return
    try:
        conn = db()
        conn.executemany(
            f"INSERT OR REPLACE INTO containers ({', '.join(CONTAINER_COLS)}) "
            f"VALUES ({', '.join('?' * len(CONTAINER_COLS))})", rows)
        conn.commit()
        conn.close()
    except Exception as e:
        print("[DB] container save error:", e)


def log_event(ts, kind, severity, detail, c=None, epc=None):
    row = (ts, (c or {}).get("epc") or epc, (c or {}).get("container_no"),
           (c or {}).get("line_code"), (c or {}).get("line_name"),
           kind, severity, detail, 0, None, rfid_session["id"])
    try:
        conn = db()
        conn.execute("""INSERT INTO rfid_events (ts, epc, container_no, line_code, line_name,
                        kind, severity, detail, ack, ack_ts, session_id)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?)""", row)
        conn.commit()
        conn.close()
    except Exception as e:
        print("[DB] event insert error:", e)


# ----------------------------------------------------------------------
# INVENTORY SESSIONS
# ----------------------------------------------------------------------

def start_session(now, reader_tags=None):
    """Called when the inventory starts running. Everything from the previous
    session is thrown away so the new one starts from an empty table."""
    wipe_containers("new inventory session")
    rfid_session.update({"id": int(now), "active": True, "started": now, "ended": None,
                         "registered": 0, "missing_events": 0})
    log_event(now, "session_start", "info",
              "Inventory session started - container table cleared, tags will be "
              "registered as they are read")
    add_preloaded(now, reader_tags)
    print(f"[RFID] inventory session {rfid_session['id']} started")


def end_session(now, reason):
    """Called when the inventory stops. The session's container rows are deleted."""
    with rfid_lock:
        total = len(containers)
        missing = sum(1 for c in containers.values() if c.get("status") == "missing")
    summary = {"id": rfid_session["id"], "started": rfid_session["started"], "ended": now,
               "duration_s": (now - rfid_session["started"]) if rfid_session["started"] else 0,
               "containers": total, "missing_at_end": missing,
               "missing_events": rfid_session["missing_events"], "reason": reason}
    log_event(now, "session_end", "info",
              f"Inventory session ended ({reason}) - {total} container"
              f"{'' if total == 1 else 's'} registered, {rfid_session['missing_events']} "
              f"missing alarm{'' if rfid_session['missing_events'] == 1 else 's'} during the "
              f"session. All container records for this session have been deleted.")
    wipe_containers("inventory stopped")
    rfid_session.update({"id": None, "active": False, "ended": now, "last_summary": summary})
    print(f"[RFID] inventory session ended ({reason}); container table cleared")


def record_scan(ts, stats):
    try:
        conn = db()
        conn.execute("""INSERT INTO rfid_scans (ts, tracked, present, missing, total_reads,
                        read_rate, avg_rssi, running) VALUES (?,?,?,?,?,?,?,?)""",
                     (ts, stats["tracked"], stats["present"], stats["missing"],
                      reader_state["total_reads"], reader_state["read_rate"],
                      stats["avg_rssi"], 1 if reader_state["running"] else 0))
        conn.commit()
        conn.close()
    except Exception as e:
        print("[DB] scan insert error:", e)


def rfid_stats():
    """Counts over the registry. Call with rfid_lock held."""
    present = missing = tracked = untracked = weak = 0
    rssis = []
    per_line = {}
    for c in containers.values():
        line = c.get("line_code") or "----"
        pl = per_line.setdefault(line, {"code": line, "name": c.get("line_name") or line,
                                        "color": c.get("color") or "#94a3b8",
                                        "total": 0, "present": 0, "missing": 0})
        pl["total"] += 1
        if not c.get("tracked"):
            untracked += 1
            continue
        tracked += 1
        if c["status"] == "present":
            present += 1
            pl["present"] += 1
            if c.get("rssi") is not None:
                rssis.append(c["rssi"])
                if c["rssi"] < RFID_WEAK_RSSI:
                    weak += 1
        elif c["status"] == "missing":
            missing += 1
            pl["missing"] += 1
    return {
        "total": len(containers), "tracked": tracked, "untracked": untracked,
        "present": present, "missing": missing, "weak": weak,
        "unstowed": sum(1 for c in containers.values() if c.get("slot") is None),
        "avg_rssi": round(sum(rssis) / len(rssis), 1) if rssis else None,
        "lines": sorted(per_line.values(), key=lambda x: (-x["total"], x["code"])),
        "slots": BAY_COUNT * ROW_COUNT * TIER_COUNT,
    }


def process_rfid(payload, now, online):
    """Fold one ESP32 reading into the container registry and raise alerts."""
    rf = (payload or {}).get("rfid") or {}
    new_epcs, changed = [], set()

    with rfid_lock:
        # ---- reader status ----
        if online and rf:
            prev_reads, prev_ts = rfid_runtime["last_total_reads"], rfid_runtime["last_rate_ts"]
            total = rf.get("total_reads") or 0
            rate = 0.0
            if prev_reads is not None and prev_ts and now > prev_ts:
                rate = max(0.0, (total - prev_reads) / (now - prev_ts))
            rfid_runtime["last_total_reads"], rfid_runtime["last_rate_ts"] = total, now
            for k in ("initialized", "running", "requested_running", "phase", "power_cdbm", "antenna",
                      "unique_tags", "present_tags", "max_tags", "total_reads", "frames", "bad_crc",
                      "invalid_tags", "uptime_s", "error", "last_reply", "last_frame",
                      "power_sweep_state", "power_sweep_tags", "power_sweep_steps",
                      "power_sweep_selected_cdbm", "power_sweep_min_cdbm",
                      "power_sweep_max_cdbm", "power_sweep_message"):
                if k in rf:
                    reader_state[k] = rf[k]
            reader_state["read_rate"] = round(rate, 1)
            reader_state["online"] = True
            reader_state["last_seen_ts"] = now
        else:
            reader_state["online"] = False
            reader_state["running"] = False
            reader_state["initialized"] = reader_state["initialized"] if online else False

        inventory_live = bool(online and reader_state["initialized"] and reader_state["running"]
                              and reader_state.get("power_sweep_state") != 1)

        was_up = rfid_runtime["reader_was_up"]
        if was_up is not None and was_up != inventory_live:
            if inventory_live:
                log_event(now, "reader_up", "info", "RFID reader online, inventory running")
            else:
                reason = "ESP32 unreachable" if not online else (reader_state.get("error") or "inventory stopped")
                log_event(now, "reader_down", "warn", f"Container tracking paused: {reason}")
        rfid_runtime["reader_was_up"] = inventory_live

        # ---- session start / end ----
        # The container table only holds the running session. Starting the
        # inventory opens a new one; stopping it (for longer than the grace
        # period) closes it and deletes every container row it created.
        if inventory_live:
            rfid_runtime["down_since"] = None
            if not rfid_session["active"]:
                start_session(now, rf.get("tags"))
        else:
            if rfid_runtime["down_since"] is None:
                rfid_runtime["down_since"] = now
            down_for = now - rfid_runtime["down_since"]
            if rfid_session["active"] and down_for >= RFID_SESSION_END_GRACE_SEC:
                end_session(now, "ESP32 unreachable" if not online else "inventory stopped")

        # ---- tags reported in this poll ----
        # Nothing is registered while no session is running.
        for t in ((rf.get("tags") or []) if rfid_session["active"] else []):
            epc = str(t.get("epc") or "").strip().upper()
            if not epc:
                continue
            age = t.get("last_seen_seconds")
            age = float(age) if isinstance(age, (int, float)) else 0.0
            seen_ts = now - max(0.0, age)
            c = containers.get(epc)
            if c is None:
                c = new_container(epc, seen_ts)
                new_epcs.append(epc)
                counters["rf_new_tags"] += 1
                rfid_session["registered"] += 1
                log_event(seen_ts, "new", "info",
                          f"{c['line_name']} container {c['container_no']} registered "
                          f"({pos_text(c)}) - {c['cargo']}", c)
            c["reads"] = t.get("reads", c.get("reads") or 0)
            if t.get("rssi") is not None:
                c["rssi"] = t["rssi"]
            if t.get("antenna") is not None:
                c["antenna"] = t["antenna"]
            if t.get("frequency_khz") is not None:
                c["freq_khz"] = t["frequency_khz"]
            c["last_seen"] = max(c.get("last_seen") or 0, seen_ts)
            if not c.get("first_seen"):
                c["first_seen"] = seen_ts

        # ---- keep the pre-loaded boxes reading like live tags ----
        if inventory_live:
            note_epc_shape([str(x.get("epc") or "") for x in (rf.get("tags") or [])])
            refresh_preloaded(now)

        # ---- presence / missing evaluation ----
        for epc, c in containers.items():
            old = c.get("status")
            if not c.get("tracked"):
                c["status"] = "untracked"
                c["presence_candidate"] = None
                c["presence_candidate_since"] = None
            elif not inventory_live:
                # Reader/session loss is a separate unknown state, not a tag-missing event.
                c["status"] = "unknown"
                c["presence_candidate"] = None
                c["presence_candidate_since"] = None
            else:
                quiet = now - (c.get("last_seen") or 0)
                observed = "missing" if quiet > RFID_MISSING_AFTER_SEC else "present"

                # Debounce both edges from the sensor. A brief missed EPC report or
                # a one-poll reacquisition cannot flip the Ship Bay Plan status.
                if observed == old:
                    c["presence_candidate"] = None
                    c["presence_candidate_since"] = None
                else:
                    if c.get("presence_candidate") != observed:
                        c["presence_candidate"] = observed
                        c["presence_candidate_since"] = now
                    candidate_since = c.get("presence_candidate_since")
                    if candidate_since is not None and now - candidate_since >= RFID_STATUS_CONFIRM_SEC:
                        c["status"] = observed
                        c["presence_candidate"] = None
                        c["presence_candidate_since"] = None
                        if observed == "missing":
                            c["missing_since"] = c.get("last_seen") or now
                            counters["rf_missing_events"] += 1
                            rfid_session["missing_events"] += 1
                            log_event(now, "missing", "alert",
                                      f"{c['line_name']} {c['container_no']} NOT DETECTED - "
                                      f"{pos_text(c)}, {c['cargo']}, {c['weight_t']} t, last read "
                                      f"{quiet:.0f} s ago at {c.get('rssi')} dBm; absence stable for "
                                      f"{RFID_STATUS_CONFIRM_SEC:.0f} s", c)
                        elif old == "missing":
                            gone = now - (c.get("missing_since") or now)
                            log_event(now, "returned", "info",
                                      f"{c['line_name']} {c['container_no']} detected again "
                                      f"after {gone:.0f} s; presence stable for "
                                      f"{RFID_STATUS_CONFIRM_SEC:.0f} s", c)
                            c["missing_since"] = None
            if c["status"] != old:
                changed.add(epc)

        stats = rfid_stats()
        # ---- live presence heat-map window ----
        rfid_timeline.append({
            "ts": now,
            "live": 1 if inventory_live else 0,
            "present": {e: (1 if c["status"] == "present" else 0)
                        for e, c in containers.items() if c.get("tracked")},
        })

        flush_due = now - rfid_runtime["last_flush"] >= RFID_FLUSH_INTERVAL_SEC
        if flush_due:
            rfid_runtime["last_flush"] = now

    if new_epcs or changed:
        upsert_containers(list(set(new_epcs) | changed))
    if flush_due:
        upsert_containers()
        record_scan(now, stats)
    return stats


# Container rows are session data: anything left over from a previous run of
# app.py is stale, so the table starts empty. A new session begins the moment
# the inventory is started.
wipe_containers("app start")



def container_view(c, now):
    quiet = (now - c["last_seen"]) if c.get("last_seen") else None
    return {
        "epc": c["epc"], "container_no": c.get("container_no"), "line_code": c.get("line_code"),
        "line_name": c.get("line_name"), "color": c.get("color") or "#94a3b8",
        "cargo": c.get("cargo"), "weight_t": c.get("weight_t"), "destination": c.get("destination"),
        "iso_type": c.get("iso_type"), "seal": c.get("seal"),
        "bay": c.get("bay"), "row_no": c.get("row_no"), "tier": c.get("tier"), "slot": c.get("slot"),
        "status": c.get("status"), "tracked": bool(c.get("tracked")),
        "reads": c.get("reads"), "rssi": c.get("rssi"), "antenna": c.get("antenna"),
        "freq_khz": c.get("freq_khz"), "weak": c.get("rssi") is not None and c["rssi"] < RFID_WEAK_RSSI,
        "first_seen": c.get("first_seen"), "last_seen": c.get("last_seen"),
        "seconds_since": round(quiet, 1) if quiet is not None else None,
        "missing_since": c.get("missing_since"),
        "missing_for_s": round(now - c["missing_since"], 1) if c.get("missing_since") else None,
        "edited": bool(c.get("edited")),
    }


def session_view(now):
    return {
        "active": rfid_session["active"], "id": rfid_session["id"],
        "started": rfid_session["started"],
        "elapsed_s": round(now - rfid_session["started"], 1) if rfid_session["started"] and rfid_session["active"] else None,
        "ended": rfid_session["ended"], "registered": rfid_session["registered"],
        "missing_events": rfid_session["missing_events"],
        "last_summary": rfid_session["last_summary"],
        "grace_s": RFID_SESSION_END_GRACE_SEC,
    }


def unacked_alerts(limit=40):
    conn = db()
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM rfid_events WHERE ack = 0 AND severity IN ('alert','warn') "
        "ORDER BY id DESC LIMIT ?", (limit,))]
    conn.close()
    return rows


