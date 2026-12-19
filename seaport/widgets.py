"""Embeddable Cupola360 HUD widgets and the /display showcase route."""

import json
from flask import Response, request

from .state import app

WIDGET_BASE_CSS = r"""
  html, body { margin: 0; padding: 0; background: transparent !important; }
  body { font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #ffffff; padding: 6px; }
  .glass {
    background: rgba(8, 14, 26, 0.48);
    backdrop-filter: blur(24px) saturate(210%);
    -webkit-backdrop-filter: blur(24px) saturate(210%);
    border: 1.5px solid rgba(255, 255, 255, 0.16);
    border-radius: 16px;
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.45);
    transition: transform 0.25s ease, border-color 0.25s ease, box-shadow 0.25s ease, background 0.25s ease;
  }
  .glass:hover {
    background: rgba(14, 22, 40, 0.62);
    border-color: rgba(0, 245, 160, 0.65);
    box-shadow: 0 12px 35px -5px rgba(0, 0, 0, 0.6), 0 0 20px rgba(0, 245, 160, 0.28);
  }
  .stale .glass {
    background: rgba(127, 29, 29, 0.58);
    border-color: rgba(255, 42, 95, 0.78);
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.45), 0 0 22px rgba(255, 42, 95, 0.35);
  }
  .plain .glass { background: transparent; border: none; box-shadow: none; -webkit-backdrop-filter: none; backdrop-filter: none; }
  .ts { text-shadow: 0 2px 4px rgba(0,0,0,0.9); }
  @keyframes pulseAnim { 0%, 100% { opacity: 1; transform: scale(1); } 50% { opacity: 0.4; transform: scale(0.85); } }
"""

# ---------------- sensor widget ----------------

SENSOR_FIELDS = {
    # key: (channel, label)
    "voltage": ("both", "Voltage"), "current": ("both", "Current"), "power": ("both", "Power"),
    "run": ("dc", "Run time"), "idle": ("dc", "Idle time"), "util": ("dc", "Utilization"),
    "cycles": ("dc", "Cycles"), "phase": ("dc", "Move"), "energy": ("both", "Energy"),
    "motor2_state": ("motor2", "Motor state"), "motor2_speed": ("motor2", "Motor speed"),
    "road_state": ("road", "Road motor"), "road_sensor": ("road", "Object sensor"),
}

WIDGET_SENSORS_HTML = r"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<style>__BASE_CSS__
  body { font-size: __SIZE__px; }
  .wrap { display: inline-flex; flex-direction: __DIR__; gap: 14px; align-items: flex-start; }
  .panel { padding: 18px 20px; position: relative; overflow: hidden; min-width: 340px; }
  .head {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    font-size: 19px; font-weight: 800; letter-spacing: 0.04em; text-transform: uppercase; color: #ffffff;
    margin-bottom: 14px; padding: 6px 12px;
    background: rgba(0, 0, 0, 0.60); border-radius: 8px; border: 1px solid rgba(255, 255, 255, 0.12);
    text-shadow: 0 2px 4px #000000; box-shadow: 0 2px 8px rgba(0, 0, 0, 0.45);
  }
  .grid { display: grid; grid-template-columns: 1fr auto auto; column-gap: 14px; row-gap: 10px; align-items: baseline; }
  .k { color: #e2e8f0; font-size: 17px; font-weight: 700; white-space: nowrap; }
  .v { color: #ffbe0b; font-family: "JetBrains Mono", ui-monospace, monospace; font-size: clamp(20px, 4.5vw, 30px); font-weight: 800; text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; text-shadow: 0 2px 4px #000000; }
  .u { color: #00f5a0; font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 16px; font-weight: 800; min-width: 2.2em; }
  .inline .grid { display: flex; flex-wrap: wrap; gap: 8px 18px; }
  .inline .grid .row { display: inline-flex; gap: 8px; align-items: baseline; white-space: nowrap; }
  .grid .row { display: contents; }
  .stale .v { color: #94a3b8; opacity: 0.6; }
  .tabs { display: flex; gap: 8px; margin-bottom: 14px; }
  .tabs button {
    flex: 1; border: 1.5px solid rgba(var(--neon-rgb, 255,255,255), 0.35); background: rgba(0, 0, 0, 0.35); color: #e2e8f0;
    border-radius: 9px; padding: 8px 12px; font-size: 15px; font-weight: 800; letter-spacing: 0.06em;
    text-transform: uppercase; cursor: pointer; transition: all 0.2s ease; text-shadow: 0 1px 3px #000;
  }
  .tabs button:hover { background: rgba(var(--neon-rgb, 255,255,255), 0.16); color: #fff; }
  .tabs button.on { background: var(--neon, #00f5a0); color: #06121a; border-color: var(--neon, #00f5a0); text-shadow: none; box-shadow: 0 0 16px rgba(var(--neon-rgb, 0,245,160), 0.55); }
  .stale .tabs button.on { color: #ffffff; }
  .pane { display: none; }
  .pane.on { display: block; }
  .hist-box { padding: 12px 14px; border-radius: 12px; background: rgba(0, 0, 0, 0.32); border: 1.5px solid rgba(255, 255, 255, 0.14); }
  .inline .tabs, .inline .hist-box, .nograph .tabs, .nograph .hist-box { display: none !important; }
  .hist-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px; flex-wrap: wrap; }
  .hist-title { font-size: 17px; font-weight: 800; letter-spacing: 0.04em; text-transform: uppercase; color: #00f5a0; text-shadow: 0 2px 4px #000; }
  .hist-ranges { display: flex; gap: 5px; align-items: center; flex-wrap: wrap; }
  .hist-ranges button, .zoom-btn { border: 1.5px solid rgba(255,255,255,0.20); background: rgba(15, 23, 42, 0.75); color: #ffffff; border-radius: 8px; padding: 4px 9px; font-size: 13px; font-weight: 800; cursor: pointer; text-shadow: 0 1px 3px #000; transition: all 0.2s ease; }
  .hist-ranges button:hover, .zoom-btn:hover { background: rgba(30, 41, 59, 0.95); border-color: rgba(0, 245, 160, 0.55); }
  .hist-ranges button.on { background: linear-gradient(135deg, #00f5a0, #059669); color: #022c22; border-color: #00f5a0; text-shadow: none; box-shadow: 0 0 14px rgba(0, 245, 160, 0.55); }
  .hist-live { font-size: 16px; font-weight: 800; color: #ffbe0b; letter-spacing: 0.06em; }
  .hist-canvas { display: block; width: 100%; height: 240px; cursor: crosshair; }
  .hist-foot { display: flex; justify-content: space-between; font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 18px; font-weight: 800; color: #cbd5e1; margin-top: 8px; }
  .hist-foot b { color: #ffbe0b; }
  .panel.theme-dc { background: rgba(8, 28, 64, 0.45); border-color: rgba(56, 189, 248, 0.55); --neon: #38bdf8; --neon-rgb: 56, 189, 248; }
  .panel.theme-sv { background: rgba(42, 14, 72, 0.45); border-color: rgba(192, 132, 252, 0.55); --neon: #c084fc; --neon-rgb: 192, 132, 252; }
  .panel.theme-road { background: rgba(22, 28, 38, 0.48); border-color: rgba(148, 163, 184, 0.50); --neon: #e2e8f0; --neon-rgb: 226, 232, 240; }
  .panel .hist-title { color: var(--neon, #00f5a0); }
  .panel .hist-ranges button.on { background: var(--neon, #00f5a0); color: #06121a; border-color: var(--neon, #00f5a0); box-shadow: 0 0 14px rgba(var(--neon-rgb, 0,245,160), 0.6); }
  .stale .panel.glass {
    background: rgba(88, 14, 22, 0.48);
    border-color: rgba(255, 42, 95, 0.80);
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.45), 0 0 22px rgba(255, 42, 95, 0.38);
    --neon: #ff2a5f; --neon-rgb: 255, 42, 95;
  }
  .trolley-box { display: flex; flex-direction: column; gap: 10px; padding-top: 6px; border-top: 1px solid rgba(255,255,255,0.14); }
  .trolley-in { display: flex; gap: 10px; align-items: center; }
  .trolley-in input { width: 112px; height: 48px; border: 1.5px solid rgba(255,255,255,0.24); border-radius: 10px; background: rgba(0,0,0,0.45); color: #fff; font: 800 20px "JetBrains Mono", ui-monospace, monospace; padding: 0 12px; }
  .trolley-in .go { flex: 1; height: 48px; font-size: 19px; border-radius: 10px; background: linear-gradient(135deg, #00f5a0, #059669); color: #022c22; border-color: #00f5a0; }
  .trolley-presets { display: flex; gap: 6px; }
  .trolley-presets button { flex: 1; height: 42px; font-size: 16px; font-weight: 800; border-radius: 9px; background: rgba(0,0,0,0.42); border: 1.5px solid rgba(255,255,255,0.20); color: #e2e8f0; text-transform: none; letter-spacing: 0; }
  .trolley-presets button:hover:not(:disabled) { border-color: #00f5a0; color: #00f5a0; }
</style></head>
<body class="__BODY_CLASSES__">
<div class="wrap" id="wrap"></div>
<script>
const GROUPS = __GROUPS__;
const SHOW_HEAD = __SHOW_HEAD__;
function num(v, d) { return (v === null || v === undefined || isNaN(v)) ? "--" : Number(v).toFixed(d); }
function dur(s) {
  if (!(s >= 0)) return "--";
  s = Math.floor(s);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
  if (h) return h + "h " + String(m).padStart(2, "0") + "m";
  if (m) return m + "m " + String(x).padStart(2, "0") + "s";
  return x + "s";
}
const PHASE = { home: "AT HOME", outbound: "OUTBOUND", return: "RETURN", stopped: "STOPPED" };
const K = d => d.counters || {};
// [label, value(d, prefix), unit]
const DEF = {
  voltage: ["Voltage", (d, p) => num(d[p + "_voltage"], 2), "V"],
  current: ["Current", (d, p) => num(d[p + "_current_mA"], 1), "mA"],
  power:   ["Power", (d, p) => num(d[p + "_power_mW"], 0), "mW"],
  energy:  ["Energy", (d, p) => num(K(d)[(p === "dc" ? "c1" : p === "sv" ? "c2" : "road") + "_energy_mWh"], 1), "mWh"],
  run:     ["12 V driver active", d => dur(K(d).c1_run_s), ""],
  idle:    ["12 V driver idle", d => dur(K(d).c1_idle_s), ""],
  util:    ["Driver utilization", d => { const k = K(d), t = (k.c1_run_s || 0) + (k.c1_idle_s || 0); return t > 0 ? (k.c1_run_s / t * 100).toFixed(1) : "--"; }, "%"],
  cycles:  ["Cycles", d => num(K(d).c1_cycles, 0), ""],
  phase:   ["Move", d => PHASE[d.dc_phase] || "--", ""],
  motor2_state: ["Motor state", d => d.motor2_dir ? String(d.motor2_dir).toUpperCase() : "--", ""],
  motor2_speed: ["Crane 2 drive", d => Number.isInteger(d.motor2_output_percent) ? d.motor2_output_percent + "%" : "--", ""],
  road_state: ["Road motor", d => d.motorA_dir && d.motorA_dir !== "stop" ? String(d.motorA_dir).toUpperCase() : "STOPPED", ""],
  road_sensor: ["Object sensor", d => d.road_sensor_detected ? "DETECTED" : "CLEAR", ""],
};
const wrap = document.getElementById("wrap");
wrap.innerHTML = GROUPS.map((g, gi) =>
  '<div class="panel glass ts theme-' + g.prefix + '">' +
  '<div class="tabs" data-gi="' + gi + '"><button type="button" class="on" data-tab="live">Live</button><button type="button" data-tab="hist">History</button></div>' +
  '<div class="pane on" id="pane-live-' + gi + '"><div class="grid">' + g.fields.map(f =>
    '<div class="row"><span class="k">' + DEF[f][0] + '</span><span class="v" id="v' + gi + f + '">--</span><span class="u">' + DEF[f][2] + '</span></div>'
  ).join("") + '</div></div>' +
  '<div class="pane" id="pane-hist-' + gi + '"><div class="hist-box"><div class="hist-head"><span class="hist-title">Power History</span>' +
  '<div class="hist-ranges" data-gi="' + gi + '">' +
  ['1h','24h','7d','1m'].map((r, ri) => '<button type="button" data-r="' + r + '"' + (ri === 0 ? ' class="on"' : '') + '>' + r.toUpperCase() + '</button>').join("") +
  '</div>' +
  '</div><canvas class="hist-canvas" id="hc' + gi + '" data-gi="' + gi + '"></canvas>' +
  '<div class="hist-foot"><span>Avg: <b id="ha' + gi + '">--</b></span><span>Peak: <b id="hp' + gi + '">--</b></span></div></div></div>' +
  '</div>').join("");

const RANGE_SEC = { "1h": 3600, "24h": 24 * 3600, "2d": 2 * 86400, "7d": 7 * 86400, "1m": 30 * 86400 };
const MIN_ZOOM_SEC = 60; // zoom in down to 1 minute in every tab
const ranges = GROUPS.map(() => "1h");
const roadBuf = [];
const gState = GROUPS.map(() => ({ pts: [], maxStart: 0, maxEnd: 0, winStart: 0, winEnd: 0, hoverTs: null, dragX: null, fetchTimer: null }));

function initWindow(gi, reset = false) {
  const st = gState[gi], now = Date.now() / 1000;
  const span = RANGE_SEC[ranges[gi]] || 3600;
  st.maxEnd = now;
  st.maxStart = now - span;
  if (reset || st.winEnd <= st.winStart) {
    st.winStart = st.maxStart;
    st.winEnd = st.maxEnd;
  } else {
    const curSpan = Math.min(span, Math.max(MIN_ZOOM_SEC, st.winEnd - st.winStart));
    if (st.winEnd > st.maxEnd) { st.winEnd = st.maxEnd; st.winStart = Math.max(st.maxStart, st.winEnd - curSpan); }
    if (st.winStart < st.maxStart) { st.winStart = st.maxStart; st.winEnd = Math.min(st.maxEnd, st.winStart + curSpan); }
  }
}

function setGraphPts(gi, pts) {
  const clean = pts.filter(p => p && p.v !== null && p.v !== undefined && !isNaN(p.v) && p.ts).map(p => ({ v: Number(p.v), ts: Number(p.ts) }));
  gState[gi].pts = clean;
  drawGraph(gi);
}

function scheduleZoomFetch(gi) {
  const g = GROUPS[gi], st = gState[gi];
  if (!g) return;
  clearTimeout(st.fetchTimer);
  st.fetchTimer = setTimeout(() => loadHistoryFor(gi, true), 160);
}

function zoomGraph(gi, factor, anchorFrac = 0.5) {
  const st = gState[gi];
  if (st.winEnd <= st.winStart) initWindow(gi, true);
  const maxSpan = st.maxEnd - st.maxStart;
  const curSpan = st.winEnd - st.winStart;
  const newSpan = Math.max(MIN_ZOOM_SEC, Math.min(maxSpan, curSpan * factor));
  const anchor = st.winStart + curSpan * anchorFrac;
  let ns = anchor - newSpan * anchorFrac;
  let ne = ns + newSpan;
  if (ns < st.maxStart) { ns = st.maxStart; ne = Math.min(st.maxEnd, ns + newSpan); }
  if (ne > st.maxEnd) { ne = st.maxEnd; ns = Math.max(st.maxStart, ne - newSpan); }
  st.winStart = ns;
  st.winEnd = ne;
  drawGraph(gi);
  scheduleZoomFetch(gi);
}

function fmtAxisLabel(ts, visSpan) {
  const dt = new Date(ts * 1000);
  if (visSpan > 2 * 86400) {
    return dt.toLocaleDateString([], { month: "short", day: "numeric" });
  }
  if (visSpan > 12 * 3600) {
    return dt.toLocaleDateString([], { month: "short", day: "numeric" }) + " " + dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  if (visSpan <= 600) {
    return dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  }
  return dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function fmtTipLabel(ts, visSpan) {
  const dt = new Date(ts * 1000);
  if (visSpan > 12 * 3600) {
    return dt.toLocaleDateString([], { month: "short", day: "numeric" }) + " " + dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  return dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function drawGraph(gi) {
  const cv = document.getElementById("hc" + gi);
  if (!cv || !cv.clientWidth) return;
  const dpr = window.devicePixelRatio || 1;
  const w = cv.clientWidth, h = cv.clientHeight || 240;
  if (cv.width !== w * dpr || cv.height !== h * dpr) { cv.width = w * dpr; cv.height = h * dpr; }
  const ctx = cv.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const st = gState[gi];
  if (st.winEnd <= st.winStart) initWindow(gi, true);
  const ws = st.winStart, we = st.winEnd, visSpan = Math.max(1, we - ws);
  const clean = st.pts.filter(p => p.ts >= ws && p.ts <= we);
  const avgEl = document.getElementById("ha" + gi), pkEl = document.getElementById("hp" + gi);
  const padL = 46, padR = 12, padT = 16, padB = 26, pw = w - padL - padR, ph = h - padT - padB;
  const X = ts => padL + pw * (ts - ws) / visSpan;

  ctx.fillStyle = "#ffffff"; ctx.font = "bold 11px 'JetBrains Mono', monospace";
  [ws, (ws + we) / 2, we].forEach((ts, j) => {
    ctx.textAlign = j === 0 ? "left" : (j === 2 ? "right" : "center");
    ctx.fillText(fmtAxisLabel(ts, visSpan), X(ts), h - 6);
  });

  if (clean.length < 2) {
    ctx.fillStyle = "#94a3b8"; ctx.font = "14px Inter, Arial"; ctx.textAlign = "center";
    ctx.fillText("No telemetry in this window", w / 2, h / 2);
    if (avgEl) avgEl.textContent = "--";
    if (pkEl) pkEl.textContent = "--";
    return;
  }
  const vals = clean.map(p => p.v);
  const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
  const pk = Math.max(...vals);
  if (avgEl) avgEl.textContent = avg.toFixed(0) + " mW";
  if (pkEl) pkEl.textContent = pk.toFixed(0) + " mW";
  let mn = Math.min(...vals), mx = Math.max(...vals);
  if (mx - mn < 1) { mn = Math.max(0, mn - 1); mx += 1; }
  ctx.strokeStyle = "rgba(255,255,255,0.12)"; ctx.fillStyle = "#cbd5e1"; ctx.font = "bold 12px 'JetBrains Mono', monospace"; ctx.textAlign = "right"; ctx.lineWidth = 1;
  for (let k = 0; k <= 3; k++) {
    const v = mn + (mx - mn) * (3 - k) / 3, y = padT + ph * k / 3;
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke();
    ctx.fillText(v.toFixed(0), padL - 6, y + 4);
  }
  const Y = v => padT + ph - (v - mn) / (mx - mn) * ph;
  const lineColors = { dc: ["#38bdf8", "56,189,248"], sv: ["#c084fc", "192,132,252"], road: ["#e2e8f0", "226,232,240"] };
  const [lineHex, lineRgb] = lineColors[(GROUPS[gi] || {}).prefix] || ["#00f5a0", "0,245,160"];
  const grad = ctx.createLinearGradient(0, padT, 0, h - padB);
  grad.addColorStop(0, "rgba(" + lineRgb + ", 0.42)"); grad.addColorStop(1, "rgba(" + lineRgb + ", 0.0)");
  const stepPath = () => {
    ctx.beginPath();
    clean.forEach((p, i) => {
      if (i === 0) ctx.moveTo(X(p.ts), Y(p.v));
      else {
        ctx.lineTo(X(p.ts), Y(clean[i - 1].v));
        ctx.lineTo(X(p.ts), Y(p.v));
      }
    });
  };
  stepPath();
  ctx.lineTo(X(clean[clean.length - 1].ts), h - padB); ctx.lineTo(X(clean[0].ts), h - padB); ctx.closePath();
  ctx.fillStyle = grad; ctx.fill();
  stepPath();
  ctx.save();
  ctx.strokeStyle = lineHex; ctx.lineWidth = 2.6; ctx.lineJoin = "miter";
  ctx.shadowColor = lineHex; ctx.shadowBlur = 10; ctx.stroke();
  ctx.restore();
  ctx.fillStyle = "#ffbe0b"; ctx.beginPath(); ctx.arc(X(clean[clean.length - 1].ts), Y(clean[clean.length - 1].v), 4, 0, Math.PI * 2); ctx.fill();

  if (st.hoverTs !== null) {
    let best = clean[0], bestD = Math.abs(clean[0].ts - st.hoverTs);
    for (let i = 1; i < clean.length; i++) {
      const d = Math.abs(clean[i].ts - st.hoverTs);
      if (d < bestD) { bestD = d; best = clean[i]; }
    }
    const hx = X(best.ts), hy = Y(best.v);
    ctx.save();
    ctx.setLineDash([4, 3]); ctx.strokeStyle = "rgba(255, 190, 11, 0.75)"; ctx.lineWidth = 1.2;
    ctx.beginPath(); ctx.moveTo(hx, padT); ctx.lineTo(hx, h - padB); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = "#ffbe0b"; ctx.beginPath(); ctx.arc(hx, hy, 5.5, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = "#06121a"; ctx.lineWidth = 2; ctx.stroke();
    const tStr = fmtTipLabel(best.ts, visSpan);
    const vStr = best.v.toFixed(1) + " mW";
    ctx.font = "bold 12px 'JetBrains Mono', monospace";
    const tw = Math.max(ctx.measureText(vStr).width, ctx.measureText(tStr).width) + 18;
    const th = 42;
    let bx = hx + 10;
    if (bx + tw > w - 4) bx = hx - tw - 10;
    if (bx < 4) bx = 4;
    let by = Math.max(padT, Math.min(h - padB - th, hy - th / 2));
    ctx.fillStyle = "rgba(6, 10, 19, 0.92)";
    ctx.strokeStyle = lineHex; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.roundRect(bx, by, tw, th, 8); ctx.fill(); ctx.stroke();
    ctx.textAlign = "left";
    ctx.fillStyle = "#ffbe0b"; ctx.fillText(vStr, bx + 9, by + 16);
    ctx.fillStyle = "#cbd5e1"; ctx.font = "600 11px 'JetBrains Mono', monospace"; ctx.fillText(tStr, bx + 9, by + 33);
    ctx.restore();
  }
}

async function loadHistoryFor(gi, useWindow = false) {
  const g = GROUPS[gi], st = gState[gi];
  if (!g) return;
  if (!useWindow) initWindow(gi, true);
  try {
    const url = useWindow
      ? "/api/history?start=" + st.winStart.toFixed(2) + "&end=" + st.winEnd.toFixed(2)
      : "/api/history?range=" + encodeURIComponent(ranges[gi]);
    const rows = await (await fetch(url, { cache: "no-store" })).json();
    const key = g.prefix + "_power_mW";
    setGraphPts(gi, rows.map(r => ({ v: r[key], ts: r.ts })));
  } catch (e) {}
}

wrap.addEventListener("click", ev => {
  const tabBtn = ev.target.closest(".tabs button[data-tab]");
  if (tabBtn) {
    const tabs = tabBtn.closest(".tabs"), gi = Number(tabs.dataset.gi), which = tabBtn.dataset.tab;
    tabs.querySelectorAll("button").forEach(b => b.classList.toggle("on", b === tabBtn));
    document.getElementById("pane-live-" + gi).classList.toggle("on", which === "live");
    document.getElementById("pane-hist-" + gi).classList.toggle("on", which === "hist");
    if (which === "hist") loadHistoryFor(gi, false);
    return;
  }
  const zBtn = ev.target.closest("button[data-z]");
  if (zBtn) {
    const gi = Number(zBtn.closest(".hist-ranges").dataset.gi), z = zBtn.dataset.z;
    if (z === "in") zoomGraph(gi, 0.5);
    else if (z === "out") zoomGraph(gi, 2.0);
    else { initWindow(gi, true); loadHistoryFor(gi, false); }
    return;
  }
  const btn = ev.target.closest(".hist-ranges button[data-r]");
  if (!btn) return;
  const box = btn.closest(".hist-ranges");
  const gi = Number(box.dataset.gi);
  ranges[gi] = btn.dataset.r;
  gState[gi].pts = [];
  initWindow(gi, true);
  box.querySelectorAll("button[data-r]").forEach(b => b.classList.toggle("on", b === btn));
  loadHistoryFor(gi, false);
});

wrap.addEventListener("wheel", ev => {
  const cv = ev.target.closest("canvas.hist-canvas");
  if (!cv) return;
  ev.preventDefault();
  const gi = Number(cv.dataset.gi), rect = cv.getBoundingClientRect();
  const frac = Math.max(0, Math.min(1, (ev.clientX - rect.left - 46) / Math.max(1, rect.width - 58)));
  zoomGraph(gi, ev.deltaY < 0 ? 0.72 : 1.38, frac);
}, { passive: false });

wrap.addEventListener("mousemove", ev => {
  const cv = ev.target.closest("canvas.hist-canvas");
  if (!cv) return;
  const gi = Number(cv.dataset.gi), st = gState[gi], rect = cv.getBoundingClientRect();
  const visSpan = Math.max(1, st.winEnd - st.winStart);
  if (st.dragX !== null) {
    const dx = ev.clientX - st.dragX;
    const dt = -dx / Math.max(1, rect.width - 58) * visSpan;
    if (dt !== 0) {
      let ns = Math.max(st.maxStart, Math.min(st.maxEnd - visSpan, st.winStart + dt));
      st.winStart = ns; st.winEnd = ns + visSpan; st.dragX = ev.clientX;
      drawGraph(gi);
      scheduleZoomFetch(gi);
    }
    return;
  }
  const frac = Math.max(0, Math.min(1, (ev.clientX - rect.left - 46) / Math.max(1, rect.width - 58)));
  st.hoverTs = st.winStart + frac * visSpan;
  drawGraph(gi);
});

wrap.addEventListener("mousedown", ev => {
  const cv = ev.target.closest("canvas.hist-canvas");
  if (cv) gState[Number(cv.dataset.gi)].dragX = ev.clientX;
});
window.addEventListener("mouseup", () => gState.forEach(s => s.dragX = null));
wrap.addEventListener("mouseleave", ev => {
  const cv = ev.target.closest("canvas.hist-canvas");
  if (cv) { const gi = Number(cv.dataset.gi); gState[gi].hoverTs = null; drawGraph(gi); }
}, true);
wrap.addEventListener("dblclick", ev => {
  const cv = ev.target.closest("canvas.hist-canvas");
  if (!cv) return;
  const gi = Number(cv.dataset.gi);
  initWindow(gi, true); loadHistoryFor(gi, false);
});
refresh();
GROUPS.forEach((_, gi) => loadHistoryFor(gi));
setInterval(refresh, 1000);
setInterval(() => GROUPS.forEach((_, gi) => loadHistoryFor(gi)), 15000);
</script>
</body></html>
"""


@app.get("/widget/sensors")
def widget_sensors():
    """
    All sensor readings in one widget, inline label / value / unit.

      /widget/sensors                          both motors: voltage, current, power
      /widget/sensors?channel=dc               Crane 1 motor supply/current (INA219 #1)
      /widget/sensors?channel=motor2           Crane 2 Motor 2 (5 V, INA219 #2)
      /widget/sensors?channel=motor2&show=voltage,current,power,motor2_state,motor2_speed
      /widget/sensors?layout=inline            one line per group
      /widget/sensors?arrange=row              groups side by side (channel=both)
      /widget/sensors?panel=0                  plain text, no glass panel
      /widget/sensors?title=0                  hide the group headings
      /widget/sensors?size=20                  font size px (default 16)
    """
    channel = request.args.get("channel", "both").lower()
    if channel == "servo":
        channel = "motor2"
    if channel not in ("dc", "motor2", "road", "both", "all"):
        return "channel must be dc, motor2, road, both or all", 400
    wanted = [s.strip().lower() for s in request.args.get("show", "voltage,current,power").split(",")]
    wanted = [s for s in wanted if s in SENSOR_FIELDS] or ["voltage", "current", "power"]

    groups = []
    for ch, prefix, title in (("dc", "dc", "Crane 1 \u00b7 INA219 #1"),
                              ("motor2", "sv", "Crane 2 \u00b7 INA219 #2"),
                              ("road", "road", "Road motor \u00b7 INA219 #3")):
        if channel not in (ch, "both", "all"):
            continue
        fields = [f for f in wanted if SENSOR_FIELDS[f][0] in (ch, "both")]
        if ch == "road":
            fields = [f for f in fields if f in ("voltage", "current", "power", "road_state", "road_sensor")]
        if fields:
            groups.append({"title": title, "prefix": prefix, "fields": fields})

    body_classes = []
    if request.args.get("layout") == "inline":
        body_classes.append("inline")
    if request.args.get("panel", "1") == "0":
        body_classes.append("plain")
    show_head = request.args.get("title", "1") != "0"
    return (WIDGET_SENSORS_HTML
            .replace("__BASE_CSS__", WIDGET_BASE_CSS)
            .replace("__GROUPS__", json.dumps(groups))
            .replace("__SHOW_HEAD__", "true" if show_head else "false")
            .replace("__BODY_CLASSES__", " ".join(body_classes))
            .replace("__DIR__", "row" if request.args.get("arrange") == "row" else "column")
            .replace("__SIZE__", str(request.args.get("size", 16, type=int))))


# ---------------- control widget ----------------

WIDGET_CONTROL_HTML = r"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<style>__BASE_CSS__
  html, body { margin: 0; padding: 0; background: transparent !important; }
  body { box-sizing: border-box; padding: 6px; font-size: 16px; }
  .wrap { display: flex; flex-direction: __DIR__; gap: 14px; align-items: flex-start; }
  .group {
    position: relative; overflow: hidden;
    box-sizing: border-box; flex: 0 0 auto; width: 420px; max-width: 100%; padding: 18px 20px;
    display: flex; flex-direction: column; gap: 14px; color: #ffffff;
    background: rgba(8, 14, 26, 0.48);
    border: 1.5px solid rgba(255, 255, 255, 0.16);
    border-radius: 16px;
    box-shadow: 0 8px 28px rgba(0,0,0,0.45);
    backdrop-filter: blur(24px) saturate(210%);
    -webkit-backdrop-filter: blur(24px) saturate(210%);
    transition: transform 0.25s ease, border-color 0.25s ease, box-shadow 0.25s ease, background 0.25s ease;
  }
  .group:hover {
    background: rgba(14, 22, 40, 0.62);
    border-color: rgba(0, 245, 160, 0.65);
    box-shadow: 0 12px 35px -5px rgba(0,0,0,0.6), 0 0 20px rgba(0, 245, 160, 0.28);
  }
  .group.theme-dc { background: rgba(8, 42, 54, 0.45); border-color: rgba(34, 211, 238, 0.55); }
  .group.theme-motor2 { background: rgba(68, 12, 44, 0.45); border-color: rgba(244, 114, 182, 0.55); }
  .group.theme-road { background: rgba(26, 24, 76, 0.45); border-color: rgba(129, 140, 248, 0.55); }
  .group.is-off {
    background: rgba(88, 14, 22, 0.48);
    border-color: rgba(255, 42, 95, 0.80);
    box-shadow: 0 8px 28px rgba(0,0,0,0.45), 0 0 22px rgba(255, 42, 95, 0.38);
  }
  .head-row {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    padding: 7px 12px; background: rgba(0, 0, 0, 0.60); border-radius: 9px;
    border: 1px solid rgba(255, 255, 255, 0.12); box-shadow: 0 2px 8px rgba(0,0,0,0.45);
  }
  .title { font-size: 19px; line-height: 24px; font-weight: 800; letter-spacing: .04em; text-transform: uppercase; color: #ffffff; text-shadow: 0 2px 4px #000000; }
  .grid { display: grid; grid-template-columns: 1fr auto; column-gap: 14px; row-gap: 10px; align-items: baseline; }
  .k { color: #e2e8f0; font-size: 20px; font-weight: 700; white-space: nowrap; }
  .v { color: #ffbe0b; font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 32px; font-weight: 800; text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; text-shadow: 0 2px 4px #000000; }
  .group.is-on .v.accent { color: #00f5a0; }
  .pwm-row { display: flex; flex-direction: column; gap: 6px; padding-top: 4px; }
  .pwm-head { display: flex; justify-content: space-between; align-items: baseline; }
  .pwm-head span { color: #e2e8f0; font-size: 20px; font-weight: 700; }
  .pwm-head b { font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 28px; font-weight: 800; color: #ffbe0b; text-shadow: 0 2px 4px #000; }
  .pwm-slider { width: 100%; accent-color: #00f5a0; cursor: pointer; height: 6px; }
  .row { display: flex; gap: 10px; margin-top: 2px; }
  button {
    flex: 1; height: 50px; border: 1.5px solid rgba(255,255,255,.16); border-radius: 10px; color: #fff;
    font: inherit; font-size: 19px; font-weight: 800; letter-spacing: 0.05em; text-transform: uppercase;
    cursor: pointer; transition: filter .15s, transform .1s, box-shadow .15s;
  }
  button:hover:not(:disabled) { filter: brightness(1.10); transform: translateY(-1px); }
  button:active:not(:disabled) { transform: scale(.97); }
  button:focus-visible { outline: 2px solid #00f5a0; outline-offset: 2px; }
  .on:not(:disabled) { background: linear-gradient(135deg, #00f5a0, #059669); color: #022c22; border-color: #00f5a0; box-shadow: 0 0 18px rgba(0, 245, 160, 0.50); }
  .off:not(:disabled) { background: linear-gradient(135deg, #ff2a5f, #c9184a); color: #ffffff; border-color: #ff2a5f; box-shadow: 0 0 18px rgba(255, 42, 95, 0.50); text-shadow: 0 1px 3px #000000; }
  button:disabled { background: rgba(0, 0, 0, 0.35); border-color: rgba(255, 255, 255, 0.14); color: #94a3b8; box-shadow: none; opacity: 0.55; cursor: default; }
  .trolley-box { display: flex; flex-direction: column; gap: 10px; padding-top: 6px; border-top: 1px solid rgba(255,255,255,0.14); }
  .trolley-in { display: flex; gap: 10px; align-items: center; }
  .trolley-in input { width: 112px; height: 48px; border: 1.5px solid rgba(255,255,255,0.24); border-radius: 10px; background: rgba(0,0,0,0.45); color: #fff; font: 800 20px "JetBrains Mono", ui-monospace, monospace; padding: 0 12px; }
  .trolley-in .go { flex: 1; height: 48px; font-size: 19px; border-radius: 10px; background: linear-gradient(135deg, #00f5a0, #059669); color: #022c22; border-color: #00f5a0; }
  .trolley-presets { display: flex; gap: 6px; }
  .trolley-presets button { flex: 1; height: 42px; font-size: 16px; font-weight: 800; border-radius: 9px; background: rgba(0,0,0,0.42); border: 1.5px solid rgba(255,255,255,0.20); color: #e2e8f0; text-transform: none; letter-spacing: 0; }
  .trolley-presets button:hover:not(:disabled) { border-color: #00f5a0; color: #00f5a0; }
</style></head>
<body>
<div class="wrap" id="wrap"></div>
<script>
const MOTORS = __MOTORS__;
const wrap = document.getElementById("wrap");
const meta = {
  dc:     { name: "CRANE 1 · CONTROLLER", k1: "Phase",     k2: "Trip",  pwmUrl: "/api/crane1/pwm" },
  motor2: { name: "CRANE 2 · CONTROLLER", k1: "Direction", k2: "Moves", pwmUrl: "/api/motor2/pwm" },
  road:   { name: "ROAD · CONTROLLER",    k1: "Lane",      k2: "Stops", pwmUrl: "/api/road/pwm" },
};
for (const id of MOTORS) {
  const m = meta[id];
  wrap.insertAdjacentHTML("beforeend",
    '<section class="group theme-' + id + '" id="grp-' + id + '">' +
      '<div class="grid">' +
        '<span class="k">' + m.k1 + '</span><span class="v accent" id="k1-' + id + '">--</span>' +
        (id !== "dc" ? '<span class="k">' + m.k2 + '</span><span class="v" id="k2-' + id + '">--</span>' : '') +
      '</div>' +
      '<div class="pwm-row">' +
        '<div class="pwm-head"><span>PWM Speed</span><b id="pwm-val-' + id + '">--%</b></div>' +
        '<input class="pwm-slider" id="pwm-in-' + id + '" data-motor="' + id + '" type="range" min="1" max="100" value="100">' +
      '</div>' +
      (id === "dc" ? (
        '<div class="trolley-box">' +
          '<div class="trolley-in">' +
            '<input id="trolley-cm" type="number" step="0.1" placeholder="cm">' +
            '<button type="button" class="go" id="trolley-go">Move to</button>' +
          '</div>' +
          '<div class="trolley-presets">' +
            '<button type="button" data-pos="0">Home</button>' +
            '<button type="button" data-pos="25">25%</button>' +
            '<button type="button" data-pos="50">50%</button>' +
            '<button type="button" data-pos="75">75%</button>' +
            '<button type="button" data-pos="100">Front</button>' +
          '</div>' +
        '</div>'
      ) : '') +
      '<div class="row">' +
        '<button type="button" class="on" id="on-' + id + '" data-motor="' + id + '" data-action="on">ENGAGE</button>' +
        '<button type="button" class="off" id="off-' + id + '" data-motor="' + id + '" data-action="off">STOP</button>' +
      '</div>' +
    '</section>');
}
const busy = new Set();
const sliding = new Set();
function paint(id, on, enabled=true) {
  const grp = document.getElementById("grp-" + id);
  if (grp) {
    grp.classList.toggle("is-on", !!on);
    grp.classList.toggle("is-off", !on && !enabled);
  }
  const state = document.getElementById("state-" + id);
  if (state) state.title = on ? "ACTIVE" : (enabled ? "IDLE" : "OFFLINE");
  const onButton = document.getElementById("on-" + id);
  const offButton = document.getElementById("off-" + id);
  if (onButton) onButton.disabled = busy.has(id) || (id !== "road" && (!!on || !enabled));
  if (offButton) offButton.disabled = busy.has(id) || (id !== "road" && !on);
}
function syncPwm(id, pct) {
  if (sliding.has(id)) return;
  const valEl = document.getElementById("pwm-val-" + id);
  const inEl = document.getElementById("pwm-in-" + id);
  if (Number.isFinite(Number(pct)) && Number(pct) > 0) {
    if (valEl) valEl.textContent = Math.round(Number(pct)) + "%";
    if (inEl) inEl.value = Math.round(Number(pct));
  } else {
    if (valEl) valEl.textContent = "--%";
  }
}
async function refresh() {
  try {
    if (MOTORS.includes("dc") || MOTORS.includes("motor2")) {
      const response = await fetch("/api/data", { cache: "no-store" });
      const d = await response.json();
      const k = d.counters || {};
      if (MOTORS.includes("dc")) {
        const phase = d.dc_phase;
        paint("dc", phase === "outbound" || phase === "return", !!d.connected);
        document.getElementById("k1-dc").textContent = phase ? String(phase).toUpperCase() : "--";
        const k2dc = document.getElementById("k2-dc");
        if (k2dc) k2dc.textContent = Number.isFinite(Number(d.dc_elapsed_s)) ? Math.round(Number(d.dc_elapsed_s)) + "s" : (k.c1_cycles != null ? Math.round(k.c1_cycles) + " cyc" : "--");
        syncPwm("dc", d.crane1_pwm_percent ?? d.crane1_output_percent);
      }
      if (MOTORS.includes("motor2")) {
        paint("motor2", d.motor2_dir === "forward" || d.motor2_dir === "reverse", !!d.connected);
        document.getElementById("k1-motor2").textContent = d.motor2_dir ? String(d.motor2_dir).toUpperCase() : "--";
        document.getElementById("k2-motor2").textContent = k.c2_moves != null ? Math.round(k.c2_moves) : "--";
        syncPwm("motor2", d.motor2_pwm_percent ?? d.motor2_output_percent);
      }
    }
    if (MOTORS.includes("road")) {
      const response = await fetch("/api/road", { cache: "no-store" });
      const d = await response.json();
      paint("road", !!d.motor_dir && d.motor_dir !== "stop", !!d.connected && !d.sensor_paused);
      document.getElementById("k1-road").textContent = d.sensor_detected ? "BLOCKED" : "CLEAR";
      document.getElementById("k2-road").textContent = d.overcurrent_stops != null ? d.overcurrent_stops : "0";
      syncPwm("road", d.pwm_percent ?? d.output_percent);
    }
  } catch (e) { /* Leave current display on transient poll failure. */ }
}
wrap.addEventListener("input", event => {
  const slider = event.target.closest("input.pwm-slider[data-motor]");
  if (!slider) return;
  const id = slider.dataset.motor;
  sliding.add(id);
  const valEl = document.getElementById("pwm-val-" + id);
  if (valEl) valEl.textContent = slider.value + "%";
});
wrap.addEventListener("change", async event => {
  const slider = event.target.closest("input.pwm-slider[data-motor]");
  if (!slider) return;
  const id = slider.dataset.motor;
  const pct = parseInt(slider.value, 10);
  try {
    await fetch(meta[id].pwmUrl, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ percent: pct })
    });
  } catch (e) { console.warn("PWM update failed", id, e); }
  finally { sliding.delete(id); await refresh(); }
});
wrap.addEventListener("click", async event => {
  const preset = event.target.closest(".trolley-presets button[data-pos]");
  if (preset) {
    try { await fetch("/api/dc/goto?pos=" + encodeURIComponent(preset.dataset.pos), { cache: "no-store" }); } catch (e) {}
    await refresh();
    return;
  }
  if (event.target.closest("#trolley-go")) {
    const cm = (document.getElementById("trolley-cm") || {}).value;
    if (cm !== undefined && String(cm).trim() !== "") {
      try { await fetch("/api/dc/goto?cm=" + encodeURIComponent(cm), { cache: "no-store" }); } catch (e) {}
      await refresh();
    }
    return;
  }
  const button = event.target.closest("button[data-motor][data-action]");
  if (button) command(button.dataset.motor, button.dataset.action === "on");
});
async function command(id, turnOn) {
  busy.add(id);
  await refresh();
  try {
    let response;
    if (id === "dc") response = await fetch("/api/dc/" + (turnOn ? "move" : "stop"), { method: "GET", cache: "no-store" });
    else if (id === "motor2") response = await fetch("/api/motor2", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: turnOn ? "move" : "stop" })
    });
    else response = await fetch("/api/road/motor", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: turnOn ? "on" : "off" })
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.error || ("HTTP " + response.status));
  } catch (e) {
    console.warn("Motor command failed", id, e);
  } finally {
    busy.delete(id);
    await refresh();
  }
}
refresh();
setInterval(refresh, 1000);
</script>
</body></html>
"""

@app.get("/widget/control")
def widget_control(motor_override=None):
    """
    All controls for a motor in one widget.

      /widget/control?motor=dc      Crane 1 ON/OFF card
      /widget/control?motor=motor2  Crane 2 ON/OFF card
      /widget/control?motor=road    Road motor ON/OFF card
      /widget/control?motor=both    Crane 1 and Crane 2 cards
      /widget/control?motor=all     all three motor cards
      &layout=row  place cards side by side
    """
    motor = (motor_override or request.args.get("motor", "both")).lower()
    if motor == "servo":
        motor = "motor2"
    motors = {"dc": ["dc"], "motor2": ["motor2"], "road": ["road"],
              "both": ["dc", "motor2"], "all": ["dc", "motor2", "road"]}.get(motor)
    if motors is None:
        return "motor must be dc, motor2, road, both or all", 400
    return (WIDGET_CONTROL_HTML
            .replace("__BASE_CSS__", WIDGET_BASE_CSS)
            .replace("__MOTORS__", json.dumps(motors))
            .replace("__SHOW_TITLE__", "true" if request.args.get("title", "1") != "0" else "false")
            .replace("__DIR__", "row" if request.args.get("layout") == "row" else "column")
            .replace("__SIZE__", str(request.args.get("size", 15, type=int))))


@app.get("/widget/dc")
def widget_dc():
    return widget_control("dc")


@app.get("/widget/servo")
def widget_servo():
    return widget_control("motor2")


# ---------------- reader, event and trolley widgets ----------------

WIDGET_LIVE_HTML = r"""<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
  @keyframes pulseAnim{0%,100%{opacity:1;transform:scale(1)}50%{opacity:.4;transform:scale(.85)}}
  body{margin:0;padding:6px;background:transparent !important;font:16px "Inter",-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:#ffffff}
  .card{position:relative;overflow:hidden;box-sizing:border-box;width:420px;max-width:100%;padding:18px 20px;border:1.5px solid rgba(255,255,255,0.16);border-radius:16px;background:rgba(8,14,26,0.48);box-shadow:0 8px 28px rgba(0,0,0,0.45);backdrop-filter:blur(24px) saturate(210%);-webkit-backdrop-filter:blur(24px) saturate(210%);transition:transform .25s ease,border-color .25s ease,box-shadow .25s ease,background .25s ease}
  .card:hover{background:rgba(14,22,40,0.62);border-color:rgba(0,245,160,0.65);box-shadow:0 12px 35px -5px rgba(0,0,0,0.6),0 0 20px rgba(0,245,160,0.28)}
  .card.theme-trolley{background:rgba(16,34,60,0.45);border-color:rgba(96,165,250,0.55)}
  .card.theme-reader{background:rgba(6,48,38,0.45);border-color:rgba(0,245,160,0.55)}
  .card.theme-events{background:rgba(56,14,54,0.45);border-color:rgba(232,121,249,0.55)}
  .card.is-off{background:rgba(88,14,22,0.48);border-color:rgba(255,42,95,0.80);box-shadow:0 8px 28px rgba(0,0,0,0.45),0 0 22px rgba(255,42,95,0.38)}
  .title{display:flex;align-items:center;justify-content:space-between;gap:10px;font-size:19px;font-weight:800;letter-spacing:.04em;text-transform:uppercase;color:#ffffff;margin-bottom:14px;padding:6px 12px;background:rgba(0,0,0,0.60);border-radius:8px;border:1px solid rgba(255,255,255,0.12);text-shadow:0 2px 4px #000000}
  .value{font-family:"JetBrains Mono",ui-monospace,monospace;font-size:38px;line-height:1.1;font-weight:800;color:#ffbe0b;font-variant-numeric:tabular-nums;text-shadow:0 2px 4px #000000}
  .sub{margin-top:8px;font-size:14px;font-weight:600;color:#e2e8f0;text-shadow:0 1px 2px #000000}
  .grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:9px;width:100%}
  .metric{min-width:0;padding:10px 12px;border-radius:10px;background:rgba(0,0,0,0.48);border:1px solid rgba(255,255,255,0.14);display:flex;flex-direction:column;gap:4px}
  .metric b{display:block;font-size:22px;font-weight:900;letter-spacing:.03em;text-transform:uppercase;color:#00f5a0;font-family:"JetBrains Mono",ui-monospace,monospace;text-shadow:0 1px 2px #000;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .metric b.amber{color:#ffbe0b}
  .metric b.warn{color:#ffbe0b}
  .metric b.bad{color:#ff2a5f}
  .metric span{display:block;font-size:20px;font-weight:700;color:#cbd5e1;font-family:"JetBrains Mono",ui-monospace,monospace;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .panel.theme-dc { background: rgba(8, 28, 64, 0.45); border-color: rgba(56, 189, 248, 0.55); --neon: #38bdf8; --neon-rgb: 56, 189, 248; }
  .panel.theme-sv { background: rgba(42, 14, 72, 0.45); border-color: rgba(192, 132, 252, 0.55); --neon: #c084fc; --neon-rgb: 192, 132, 252; }
  .panel.theme-road { background: rgba(22, 28, 38, 0.48); border-color: rgba(148, 163, 184, 0.50); --neon: #e2e8f0; --neon-rgb: 226, 232, 240; }
  .panel .hist-title { color: var(--neon, #00f5a0); }
  .panel .hist-ranges button.on { background: var(--neon, #00f5a0); color: #06121a; border-color: var(--neon, #00f5a0); box-shadow: 0 0 14px rgba(var(--neon-rgb, 0,245,160), 0.6); }
  .stale .panel.glass {
    background: rgba(88, 14, 22, 0.48);
    border-color: rgba(255, 42, 95, 0.80);
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.45), 0 0 22px rgba(255, 42, 95, 0.38);
    --neon: #ff2a5f; --neon-rgb: 255, 42, 95;
  }
  .trolley-box { display: flex; flex-direction: column; gap: 10px; padding-top: 6px; border-top: 1px solid rgba(255,255,255,0.14); }
  .trolley-in { display: flex; gap: 10px; align-items: center; }
  .trolley-in input { width: 112px; height: 48px; border: 1.5px solid rgba(255,255,255,0.24); border-radius: 10px; background: rgba(0,0,0,0.45); color: #fff; font: 800 20px "JetBrains Mono", ui-monospace, monospace; padding: 0 12px; }
  .trolley-in .go { flex: 1; height: 48px; font-size: 19px; border-radius: 10px; background: linear-gradient(135deg, #00f5a0, #059669); color: #022c22; border-color: #00f5a0; }
  .trolley-presets { display: flex; gap: 6px; }
  .trolley-presets button { flex: 1; height: 42px; font-size: 16px; font-weight: 800; border-radius: 9px; background: rgba(0,0,0,0.42); border: 1.5px solid rgba(255,255,255,0.20); color: #e2e8f0; text-transform: none; letter-spacing: 0; }
  .trolley-presets button:hover:not(:disabled) { border-color: #00f5a0; color: #00f5a0; }
</style></head><body>
<div class="card" id="card"><div id="body" class="value">--</div><div id="sub" class="sub"></div></div>
<script>
const kind=location.pathname.split("/").pop();const card=document.getElementById("card"),body=document.getElementById("body"),sub=document.getElementById("sub");
card.classList.add("theme-"+kind);
const esc=s=>String(s||"").replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));
function setLed(state){card.classList.toggle("is-idle",state==="idle");card.classList.toggle("is-off",state==="off");}
async function refresh(){try{if(kind==="trolley"){const d=await(await fetch("/api/data",{cache:"no-store"})).json();setLed(d.connected?"on":"off");body.textContent=d.us_ok===true&&Number.isFinite(Number(d.us_cm))?Number(d.us_cm).toFixed(1)+" cm":"-- cm";sub.style.display="none";}else{const d=await(await fetch("/api/rfid",{cache:"no-store"})).json();if(kind==="reader"){const r=d.reader||{},st=d.stats||{};setLed(r.running?"on":(d.connected?"idle":"off"));body.className="grid";const pres=st.present??0,miss=st.missing??0,rate=Number(r.read_rate||0).toFixed(1)+"/s",pwr=r.power_cdbm?(Number(r.power_cdbm)/100).toFixed(1)+" dBm":"--";body.innerHTML='<div class="metric"><b>'+pres+'</b><span>Present</span></div><div class="metric"><b class="'+(miss>0?'bad':'amber')+'">'+miss+'</b><span>Missing</span></div><div class="metric"><b class="amber">'+esc(rate)+'</b><span>Read Rate</span></div><div class="metric"><b class="amber">'+esc(pwr)+'</b><span>TX Power</span></div>';sub.style.display="none";}else{const tag=new URLSearchParams(location.search).get("tag");setLed(d.reader?.running?"on":(d.connected?"idle":"off"));const url="/api/rfid/events?limit=20"+(tag?"&tag="+encodeURIComponent(tag):"");const rows=await(await fetch(url,{cache:"no-store"})).json();body.className="grid";body.innerHTML=rows.length?rows.slice(0,4).map(e=>{const ev=String(e.event||e.kind||"Event");const cls=/down|miss|alert|unauth/i.test(ev)?"bad":/end|stop|warn/i.test(ev)?"warn":"";const idTxt=String(e.truck_name||e.tag_id||e.container_no||e.epc||"").trim();const shortId=idTxt.length>14?"…"+idTxt.slice(-10):idTxt;const tm=new Date(Number(e.ts)*1000).toLocaleTimeString([],{hour:"2-digit",minute:"2-digit",second:"2-digit"});return '<div class="metric"><b class="'+cls+'">'+esc(ev.replace(/_/g," "))+'</b><span>'+esc(tm)+(shortId?' · '+esc(shortId):'')+'</span></div>';}).join(""):'<div class="metric"><span>No events yet</span></div>';sub.style.display=tag?"block":"none";sub.textContent=tag?"Filtered for "+tag:"";}}}catch(e){setLed("off");body.textContent="Unavailable";}}
refresh();setInterval(refresh,2000);
</script></body></html>"""

@app.get("/widget/trolley")
def widget_trolley():
    return Response(WIDGET_LIVE_HTML, mimetype="text/html")

@app.get("/widget/reader")
def widget_reader():
    return Response(WIDGET_LIVE_HTML, mimetype="text/html")

@app.get("/widget/events")
def widget_events():
    return Response(WIDGET_LIVE_HTML, mimetype="text/html")


WIDGET_DISPLAY_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Seaport — All Widgets Display</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { min-height: 100vh; }
  body {
    font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    color: #ffffff;
    background:
      radial-gradient(1100px 600px at 15% -10%, rgba(0, 245, 160, 0.10), transparent 60%),
      radial-gradient(900px 500px at 90% 10%, rgba(255, 190, 11, 0.08), transparent 55%),
      #060a13;
    padding: 20px 24px 48px;
  }
  body.embed { background: transparent !important; }
  .topbar {
    max-width: 1440px; margin: 0 auto 20px; padding: 14px 18px;
    display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px;
    background: rgba(8, 14, 26, 0.58);
    backdrop-filter: blur(20px) saturate(190%); -webkit-backdrop-filter: blur(20px) saturate(190%);
    border: 1.5px solid rgba(0, 245, 160, 0.28); border-radius: 14px;
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.45);
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .dot { width: 10px; height: 10px; border-radius: 50%; background: #00f5a0; box-shadow: 0 0 12px #00f5a0; }
  .brand h1 { font-size: 18px; font-weight: 800; letter-spacing: 0.04em; text-transform: uppercase; text-shadow: 0 2px 4px #000; }
  .brand p { font-size: 12px; color: #cbd5e1; margin-top: 2px; }
  .actions { display: flex; gap: 8px; flex-wrap: wrap; }
  .nav-btn {
    text-decoration: none; color: #fff; font-size: 12px; font-weight: 700; padding: 8px 13px;
    border-radius: 9px; border: 1px solid rgba(255,255,255,0.18); background: rgba(0,0,0,0.45);
    cursor: pointer; transition: border-color .15s, background .15s;
  }
  .nav-btn:hover { border-color: #00f5a0; background: rgba(0,245,160,0.12); }
  .grid {
    max-width: 1480px; margin: 0 auto;
    display: grid; grid-template-columns: repeat(auto-fit, minmax(440px, 1fr)); gap: 18px;
  }
  .slot {
    background: rgba(8, 14, 26, 0.42);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 16px; padding: 14px;
    display: flex; flex-direction: column; gap: 10px;
    box-shadow: 0 8px 24px rgba(0,0,0,0.35);
  }
  .slot-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .slot-title { font-size: 12px; font-weight: 800; letter-spacing: 0.06em; text-transform: uppercase; color: #ffbe0b; }
  .slot-tools { display: flex; gap: 6px; }
  .slot-tools button, .slot-tools a {
    font: inherit; font-size: 11px; font-weight: 700; text-decoration: none;
    color: #e2e8f0; background: rgba(0,0,0,0.55); border: 1px solid rgba(255,255,255,0.16);
    border-radius: 7px; padding: 4px 9px; cursor: pointer;
  }
  .slot-tools button:hover, .slot-tools a:hover { border-color: #00f5a0; color: #00f5a0; }
  .frame-wrap { display: flex; justify-content: center; align-items: flex-start; min-height: 120px; }
  iframe { width: 100%; border: none; background: transparent; display: block; }
  .url-box {
    font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 11px; color: #94a3b8;
    background: rgba(0,0,0,0.45); border: 1px solid rgba(255,255,255,0.1); border-radius: 7px;
    padding: 6px 8px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
</style>
</head>
<body class="__BODY_CLS__">
  <div class="topbar">
    <div class="brand">
      <span class="dot"></span>
      <div>
        <h1>Seaport Terminal · Widgets Display</h1>
        <p>Live Factory-style glassmorphic HUD widgets — ready for Cupola360 &amp; operator screens</p>
      </div>
    </div>
    <div class="actions">
      <a class="nav-btn" href="/">Main Dashboard</a>
      <a class="nav-btn" href="/portguard">PortGuard</a>
      <a class="nav-btn" href="/control-center">Control Center</a>
      <a class="nav-btn" href="/display?embed=1">Transparent Mode</a>
    </div>
  </div>
  <div class="grid" id="grid"></div>
<script>
const WIDGETS = [
  { title: "Crane 1 · Power & Telemetry", path: "/widget/sensors?channel=dc&show=voltage,current,power,energy,util", h: 415 },
  { title: "Crane 2 · Power & Telemetry", path: "/widget/sensors?channel=motor2&show=voltage,current,power,energy", h: 415 },
  { title: "Road Motor · Power & Telemetry", path: "/widget/sensors?channel=road&show=voltage,current,power,road_sensor", h: 415 },
  { title: "Crane 1 · Motor Controller", path: "/widget/control?motor=dc", h: 335 },
  { title: "Crane 2 · Motor Controller", path: "/widget/control?motor=motor2", h: 255 },
  { title: "Road · Motor Controller", path: "/widget/control?motor=road", h: 255 },
  { title: "Trolley · Ultrasonic Distance", path: "/widget/trolley", h: 98 },
  { title: "RFID · Reader Status", path: "/widget/reader", h: 210 },
  { title: "RFID · Recent Events", path: "/widget/events", h: 210 }
];
const origin = location.origin;
const grid = document.getElementById("grid");
grid.innerHTML = WIDGETS.map((w, i) => {
  const full = origin + w.path;
  return '<div class="slot">' +
    '<div class="slot-head"><span class="slot-title">' + w.title + '</span>' +
    '<div class="slot-tools"><button type="button" onclick="copyUrl(' + i + ', this)">Copy URL</button>' +
    '<a href="' + w.path + '" target="_blank" rel="noopener">Open</a></div></div>' +
    '<div class="frame-wrap"><iframe src="' + w.path + '" height="' + w.h + '" allowtransparency="true"></iframe></div>' +
    '<div class="url-box" title="' + full + '">' + full + '</div></div>';
}).join("");
function copyUrl(i, btn) {
  const u = origin + WIDGETS[i].path;
  navigator.clipboard?.writeText(u).then(() => {
    const old = btn.textContent; btn.textContent = "Copied!";
    setTimeout(() => btn.textContent = old, 1200);
  });
}
</script>
</body>
</html>
"""


@app.get("/display")
def widget_display():
    embed = request.args.get("embed", "0") == "1" or request.args.get("bg") == "transparent"
    return Response(
        WIDGET_DISPLAY_HTML.replace("__BODY_CLS__", "embed" if embed else ""),
        mimetype="text/html",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )

