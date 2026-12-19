"""Main tabbed SCADA dashboard HTML and routes."""

import html as html_lib
import json
from flask import Response, request

from .config import BERTH, CRANE_ID, PORT_NAME
from .state import app

DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sea_port - Crane &amp; Container Control</title>
<style>
  :root {
    --bg: #070b14; --surface: #0f172a; --border: #263449; --soft: #131c2e;
    --text: #ffffff; --text-dim: #e2e8f0; --text-mute: #94a3b8;
    --navy: #00f5a0; --teal: #00f5a0; --teal-bg: #062e24;
    --amber: #ffbe0b; --amber-bg: #2e2206;
    --blue: #ffbe0b; --blue-bg: #2e2206;
    --violet: #e879f9; --slate: #cbd5e1;
    --red: #ff2a5f; --red-bg: #330b16;
    --shadow: 0 8px 24px rgba(0, 0, 0, 0.55);
    --sea: #0b2236; --sea-deep: #071726; --deck: #131d29;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; color: var(--text);
    background: #070b14;
    font-family: "Inter", -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    font-size: 17px;
    padding: 20px 24px 60px;
  }
  .wrap { max-width: 1320px; margin: 0 auto; }
  .num { font-family: "JetBrains Mono", ui-monospace, monospace; font-variant-numeric: tabular-nums; }
  .card {
    background: #0f172a;
    border: 1.5px solid var(--border); border-radius: 16px; box-shadow: var(--shadow);
    transition: border-color 0.2s ease, box-shadow 0.2s ease;
  }
  .card:hover { border-color: rgba(0, 245, 160, 0.55); }

  header {
    display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 14px;
    padding: 18px 22px; background: #0f172a;
    border: 1.5px solid rgba(0, 245, 160, 0.40); border-radius: 16px;
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.55);
  }
  .brand h1 {
    font-size: 28px; font-weight: 800; margin: 0 0 4px; letter-spacing: 0.04em; text-transform: uppercase;
    background: linear-gradient(90deg, #ffffff 0%, #ffbe0b 100%);
    -webkit-background-clip: text; -webkit-text-fill-color: transparent;
  }
  .brand p { margin: 0; font-size: 17px; font-weight: 600; color: var(--text-dim); letter-spacing: 0.01em; }
  .head-right { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .status-pill { display: flex; align-items: center; gap: 8px; background: #131c2e; border: 1px solid var(--border);
    border-radius: 999px; padding: 9px 16px; font-size: 15px; font-weight: 700; color: var(--text); }
  .beacon { width: 11px; height: 11px; border-radius: 50%; background: var(--red); position: relative; box-shadow: 0 0 10px var(--red); }
  .beacon.ok { background: var(--teal); box-shadow: 0 0 12px var(--teal); }
  .beacon.ok::after { content: ""; position: absolute; inset: -4px; border-radius: 50%; border: 2px solid var(--teal);
    opacity: 0.5; animation: pulse 2s ease-out infinite; }
  @keyframes pulse { 0% { transform: scale(0.6); opacity: 0.6; } 100% { transform: scale(1.8); opacity: 0; } }
  @media (prefers-reduced-motion: reduce) { .beacon.ok::after { animation: none; } }
  .sound-btn { display: inline-flex; align-items: center; gap: 7px; background: #131c2e; border: 1px solid var(--border);
    border-radius: 999px; padding: 9px 15px; font-size: 15px; font-weight: 700; letter-spacing: 0.02em; color: var(--text-dim); cursor: pointer; }
  .sound-btn.on { border-color: rgba(0,245,160,0.6); color: var(--teal); background: var(--teal-bg); }
  .sound-btn.reboot { border-color: rgba(255,42,95,0.55); color: #ff6b8b; }
  .sound-btn.reboot:hover:not(:disabled) { background: var(--red-bg); border-color: var(--red); }
  .sound-btn.reboot:disabled { opacity: 0.55; cursor: default; background: var(--soft); border-color: var(--border); color: var(--text-mute); }
  .sound-btn.reboot.busy { animation: rebootpulse 1.1s ease-in-out infinite; }
  @keyframes rebootpulse { 50% { background: var(--amber-bg); color: var(--amber); border-color: rgba(255,190,11,0.5); } }

  .section-title { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; flex-wrap: wrap;
    margin: 26px 2px 10px; font-size: 20px; font-weight: 800; letter-spacing: 0.05em; text-transform: uppercase; color: #00f5a0; }
  .section-title .aside { font-size: 15.5px; font-weight: 600; text-transform: none; letter-spacing: 0; color: var(--text-dim); }
  .sensor-chip { font-size: 13px; font-weight: 700; font-family: "JetBrains Mono", ui-monospace, monospace; padding: 3px 9px; border-radius: 6px; background: #131c2e; border: 1px solid var(--border); color: var(--amber); margin-left: 8px; vertical-align: 1px; }

  .tag { display: inline-block; font-size: 13px; font-weight: 800; letter-spacing: 0.04em; text-transform: uppercase; padding: 4px 10px; border-radius: 6px; background: #131c2e; color: var(--text-dim); white-space: nowrap; }
  .tag.ok { background: var(--teal-bg); color: var(--teal); border: 1px solid rgba(0,245,160,0.35); }
  .tag.warn { background: var(--amber-bg); color: var(--amber); border: 1px solid rgba(255,190,11,0.35); }
  .tag.danger { background: var(--red-bg); color: #ff6b8b; border: 1px solid rgba(255,42,95,0.4); }
  .tag.mute { background: #131c2e; color: var(--slate); }

  /* ---------------- tab bar ---------------- */
  .tabbar { position: sticky; top: 8px; z-index: 30; display: flex; gap: 6px; margin: 14px 0 8px; padding: 8px;
    background: #0f172a;
    border: 1.5px solid var(--border); border-radius: 14px; box-shadow: 0 8px 24px rgba(0,0,0,0.55); flex-wrap: wrap; overflow: visible; }
  .tabbar button { position: relative; flex: none; display: inline-flex; align-items: center; gap: 7px; border: 1px solid transparent;
    background: transparent; color: var(--text-dim); font-size: 16.5px; font-weight: 750; padding: 10px 16px;
    border-radius: 10px; cursor: pointer; white-space: nowrap; transition: background 0.15s, color 0.15s, border-color 0.15s; }
  .tabbar button:hover { background: #182338; color: #fff; border-color: var(--border); }
  .tabbar button.on { background: linear-gradient(135deg, #00f5a0, #059669); color: #022c22; border-color: #00f5a0; box-shadow: 0 0 16px rgba(0,245,160,0.45); }
  .tabbar button .ic { font-size: 14px; line-height: 1; }
  .tabbar .tb { min-width: 19px; height: 19px; padding: 0 5px; border-radius: 999px; background: var(--red); color: #fff;
    font-size: 11px; font-weight: 700; display: none; align-items: center; justify-content: center; }
  .tabbar .tb.show { display: inline-flex; }
  .tabbar button.on .tb { background: #fff; color: var(--red); }
  .tabbar .tb.alarm { animation: badgeflash 1s steps(1) infinite; }
  @keyframes badgeflash { 50% { background: #fff; color: var(--red); box-shadow: 0 0 0 2px var(--red); } }
  .tabpanel { display: none; }
  .tabpanel.on { display: block; animation: fadein 0.18s ease-out; }
  @keyframes fadein { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: none; } }
  .panel-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin: 18px 2px 12px; }
  .panel-head h2 { margin: 0; font-size: 26px; font-weight: 800; color: #00f5a0; letter-spacing: 0.04em; text-transform: uppercase; }
  .panel-head p { margin: 4px 0 0; font-size: 18px; color: var(--text-dim); }

  /* overview */
  .overview { display: grid; grid-template-columns: 1.25fr 1fr 1fr; gap: 14px; margin-top: 6px; }
  @media (max-width: 960px) { .overview { grid-template-columns: 1fr; } }
  .ov { padding: 18px 20px; display: flex; flex-direction: column; gap: 10px; }
  .ov-head { display: flex; justify-content: space-between; align-items: center; font-size: 18px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.04em; color: #ffffff; padding: 7px 12px; background: #131c2e; border-radius: 8px; border: 1px solid var(--border); }
  .health-body { display: flex; align-items: center; gap: 14px; }
  canvas.ring { width: 96px; height: 96px; flex: none; }
  .health-notes { font-size: 15.5px; color: var(--text-dim); line-height: 1.75; }
  .health-notes div::before { content: ""; display: inline-block; width: 6px; height: 6px; border-radius: 50%; margin-right: 6px; background: var(--dotc, var(--teal)); vertical-align: middle; }
  .big { font-size: 40px; font-weight: 800; letter-spacing: -0.5px; color: #ffbe0b; }
  .big small { font-size: 20px; font-weight: 800; color: #00f5a0; margin-left: 4px; }
  .split { display: flex; height: 8px; border-radius: 999px; overflow: hidden; background: var(--soft); }
  .split span { height: 100%; transition: width 0.4s; }
  .split-legend { display: flex; justify-content: space-between; font-size: 11.5px; color: var(--text-dim); }
  .split-legend i { display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin-right: 5px; }
  canvas.spark-wide { display: block; width: 100%; height: 38px; }
  .kv { display: flex; justify-content: space-between; font-size: 16px; color: var(--text-dim); padding: 7px 0; border-bottom: 1px solid var(--border); }
  .kv:last-child { border-bottom: none; }
  .kv b { color: var(--text); font-weight: 600; }

  /* crane blocks */
  .crane { display: grid; grid-template-columns: 360px 1fr; gap: 14px; }
  @media (max-width: 1000px) { .crane { grid-template-columns: 1fr; } }
  .ctrl { padding: 18px 20px; display: flex; flex-direction: column; gap: 14px; }
  .ctrl-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
  .ctrl-head .what { font-size: 13px; font-weight: 700; }
  .badge { display: inline-flex; align-items: center; gap: 7px; font-size: 12px; font-weight: 700; padding: 5px 11px; border-radius: 999px; background: var(--soft); color: var(--slate); }
  .badge::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
  .badge.home { background: var(--soft); color: var(--slate); }
  .badge.outbound { background: var(--blue-bg); color: var(--blue); }
  .badge.dwell { background: var(--amber-bg); color: var(--amber); }
  .badge.return { background: var(--teal-bg); color: var(--teal); }
  .badge.stopped { background: var(--red-bg); color: var(--red); }
  .badge.moving { background: var(--teal-bg); color: var(--teal); }

  .move-btn { width: 100%; border: 1px solid rgba(0,245,160,0.55); border-radius: 12px; padding: 16px; font-size: 16px; font-weight: 800; letter-spacing: 0.04em; text-transform: uppercase; color: #fff;
    background: linear-gradient(135deg, #00c880, #009e64); cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 10px;
    box-shadow: 0 4px 16px rgba(0,245,160,0.28); text-shadow: 0 1px 2px #000; transition: transform 0.1s, filter 0.15s; }
  .move-btn:hover:not(:disabled) { filter: brightness(1.12); }
  .move-btn:active:not(:disabled) { transform: scale(0.98); }
  .move-btn:focus-visible { outline: 2px solid var(--navy); outline-offset: 3px; }
  .move-btn:disabled { opacity: 0.45; cursor: default; box-shadow: none; }
  .move-btn.return-home { background: linear-gradient(135deg, #ffbe0b, #d97706); border-color: rgba(255,190,11,0.6); color: #1a1100; text-shadow: none; box-shadow: 0 4px 16px rgba(255,190,11,0.28); }

  /* ---- trolley target control (ultrasonic) ---- */
  .dist-row { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; }
  .dist-now { display: flex; align-items: baseline; gap: 5px; }
  .dist-now b { font-size: 32px; font-weight: 800; color: #ffbe0b; font-family: "JetBrains Mono", ui-monospace, monospace; letter-spacing: -0.6px; font-variant-numeric: tabular-nums; text-shadow: 0 2px 4px #000; }
  .dist-now span { font-size: 14px; color: #00f5a0; font-weight: 700; }
  .dist-side { text-align: right; font-size: 11.5px; color: var(--text-dim); line-height: 1.6; }
  .dist-side b { color: var(--text); font-weight: 600; }
  .target-box { border: 1px solid var(--border); border-radius: 12px; padding: 12px 14px; background: rgba(0,0,0,0.42); }
  .target-head { display: flex; justify-content: space-between; align-items: center; font-size: 12px;
    font-weight: 700; color: var(--text-dim); margin-bottom: 9px; text-transform: uppercase; letter-spacing: 0.04em; }
  .target-in { display: flex; gap: 8px; align-items: center; }
  .target-in input[type=number] { width: 86px; border: 1px solid var(--border); border-radius: 9px; background: rgba(0,0,0,0.5); color: #fff;
    padding: 9px 10px; font-size: 14px; font-family: "JetBrains Mono", ui-monospace, monospace; font-weight: 700; font-variant-numeric: tabular-nums; }
  .target-in .go { flex: 1; border: 1px solid rgba(0,245,160,0.5); border-radius: 9px; padding: 10px 12px; font-size: 13.5px;
    font-weight: 800; color: #fff; background: linear-gradient(135deg, #00c880, #009e64); cursor: pointer; text-shadow: 0 1px 2px #000; }
  .target-in .go:hover:not(:disabled) { filter: brightness(1.12); }
  .target-in .go:disabled { opacity: 0.45; cursor: default; }
  input[type=range].pos { width: 100%; margin: 12px 0 2px; accent-color: #00f5a0; }
  .motor2-safety { margin-top: 10px; padding: 9px 11px; border-radius: 9px; font-size: 12px; line-height: 1.45; }
  .motor2-safety.ready { color: var(--teal); background: var(--teal-bg); }
  .motor2-safety.blocked { color: var(--red); background: var(--red-bg); }
  .pos-scale { display: flex; justify-content: space-between; font-size: 11px; color: var(--text-mute); }
  .preset-row { display: flex; gap: 6px; margin-top: 10px; }
  .preset-row button { flex: 1; border: 1px solid var(--border); background: var(--surface); color: var(--text-dim);
    border-radius: 8px; padding: 7px 4px; font-size: 11.5px; font-weight: 600; cursor: pointer; }
  .preset-row button:hover { border-color: var(--navy); color: var(--navy); }
  .cal-row { display: flex; gap: 6px; align-items: center; margin-top: 10px; font-size: 11px; color: var(--text-mute); }
  .cal-row button { border: 1px dashed var(--border); background: transparent; color: var(--text-dim);
    border-radius: 7px; padding: 5px 9px; font-size: 11px; cursor: pointer; }
  .cal-row button:hover { border-color: var(--navy); color: var(--navy); }
  .badge.seeking { background: var(--blue-bg); color: var(--blue); }
  .badge.nosensor { background: var(--red-bg); color: var(--red); }
  .track { position: relative; display: flex; height: 12px; border-radius: 999px; overflow: hidden; background: var(--soft); }
  .track .seg { height: 100%; }
  .track .seg + .seg { border-left: 2px solid #fff; }
  .track .fill { position: absolute; left: 0; top: 0; bottom: 0; background: rgba(27,73,101,0.85); width: 0; transition: width 0.9s linear; }
  .track-labels { display: flex; font-size: 11px; color: var(--text-mute); }
  .track-labels span { text-align: center; }
  .cycle-meta { display: flex; justify-content: space-between; font-size: 12.5px; color: var(--text-dim); }
  .cycle-meta b { color: var(--text); }
  .ctrl-foot { display: flex; align-items: center; justify-content: space-between; gap: 10px; border-top: 1px solid var(--soft); padding-top: 12px; }
  .estop { border: 1.5px solid var(--red); color: var(--red); background: transparent; border-radius: 999px; padding: 7px 14px;
    font-size: 12.5px; font-weight: 700; cursor: pointer; white-space: nowrap; }
  .estop:hover { background: var(--red); color: #fff; }
  .estop:focus-visible { outline: 2px solid var(--red); outline-offset: 2px; }
  .last-cycle { font-size: 11.5px; color: var(--text-dim); text-align: right; line-height: 1.5; }
  .last-cycle b { color: var(--text); }

  .seg-ctl { display: flex; gap: 6px; background: rgba(0,0,0,0.45); padding: 5px; border-radius: 999px; border: 1px solid var(--border); }
  .seg-ctl button { flex: 1; padding: 11px 8px; border-radius: 999px; border: none; background: transparent; color: var(--text-dim);
    font-size: 14px; font-weight: 700; cursor: pointer; transition: background 0.15s, color 0.15s; }
  .seg-ctl button:hover { color: #fff; background: rgba(255,255,255,0.08); }
  .seg-ctl button:focus-visible { outline: 2px solid var(--navy); outline-offset: 2px; }
  .seg-ctl button.on { color: #fff; }
  canvas.rail { display: block; width: 100%; height: 92px; }
  .crane > *, .tiles > *, .overview > * { min-width: 0; }

  .tiles { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
  @media (max-width: 640px) { .tiles { grid-template-columns: 1fr; } }
  .tile { padding: 16px 18px 14px; display: flex; flex-direction: column; }
  .tile-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; gap: 8px; }
  .tile-name { display: flex; align-items: center; gap: 8px; font-size: 17px; font-weight: 700; color: var(--text-dim); }
  .chip { width: 26px; height: 26px; border-radius: 8px; display: grid; place-items: center; font-size: 12px; font-weight: 700; }
  .reading { display: flex; align-items: baseline; gap: 4px; }
  .reading .value { font-size: 38px; font-weight: 800; letter-spacing: -0.5px; color: #ffbe0b; text-shadow: 0 2px 4px #000; }
  .reading .unit { font-size: 19px; color: #00f5a0; font-weight: 800; }
  .delta { margin-left: auto; font-size: 11.5px; font-weight: 600; color: var(--text-mute); }
  .spark-box { position: relative; flex: 1; min-height: 50px; margin: 10px 0 8px; }
  .spark-box canvas { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
  .stats { display: flex; justify-content: space-between; font-size: 11px; color: var(--text-mute); border-top: 1px dashed var(--border); padding-top: 8px; margin-top: auto; }
  .stats b { color: var(--text-dim); font-weight: 600; }

  .stat-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-top: 14px; }
  .stat-grid.three { grid-template-columns: repeat(3, 1fr); }
  @media (max-width: 760px) { .stat-grid, .stat-grid.three { grid-template-columns: repeat(2, 1fr); } }
  .stat { padding: 14px 16px; display: flex; flex-direction: column; gap: 4px; }
  .stat .k { font-size: 16px; font-weight: 700; color: var(--text-dim); display: flex; align-items: center; gap: 7px; }
  .stat .k i { width: 8px; height: 8px; border-radius: 2px; display: inline-block; }
  .stat .v { font-size: 34px; font-weight: 800; letter-spacing: -0.3px; color: #ffbe0b; }
  .stat .s { font-size: 14px; color: var(--text-mute); }
  .meter { height: 6px; border-radius: 999px; background: var(--soft); overflow: hidden; margin-top: 4px; }
  .meter span { display: block; height: 100%; width: 0; background: var(--teal); border-radius: 999px; transition: width 0.4s; }

  /* analytics */
  .history { padding: 20px 22px; }
  .history-head { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; margin-bottom: 14px; }
  .history-head .what { font-size: 13.5px; font-weight: 700; }
  .range-toggle { display: flex; gap: 4px; background: rgba(0,0,0,0.45); border: 1px solid var(--border); border-radius: 999px; padding: 4px; }
  .range-toggle button { border: none; background: transparent; padding: 6px 13px; border-radius: 999px; font-size: 12.5px; font-weight: 800; color: var(--text-dim); cursor: pointer; }
  .range-toggle button.active { background: linear-gradient(135deg, #00f5a0, #059669); color: #022c22; box-shadow: 0 0 12px rgba(0,245,160,0.4); }
  .chart-wrap { height: 240px; margin-bottom: 10px; }
  .chart-wrap canvas { display: block; width: 100%; height: 100%; }
  .legend { display: flex; gap: 16px; font-size: 12px; color: var(--text-dim); flex-wrap: wrap; }
  .legend span { display: inline-flex; align-items: center; gap: 6px; }
  .legend i { width: 9px; height: 9px; border-radius: 2px; display: inline-block; }
  .strip-label { font-size: 11.5px; color: var(--text-dim); margin: 16px 0 6px; }
  .state-strip { display: flex; height: 14px; border-radius: 4px; overflow: hidden; border: 1px solid var(--border); margin-bottom: 10px; }
  .state-strip span { flex: 1; }
  .grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-top: 14px; }
  @media (max-width: 760px) { .grid2 { grid-template-columns: 1fr; } }
  .chart-card { padding: 16px 18px; }
  .chart-card.full { margin-top: 14px; }
  .chart-card h3 { margin: 0 0 4px; font-size: 19px; font-weight: 800; color: #00f5a0; letter-spacing: 0.04em; text-transform: uppercase; }
  .chart-card .sub { font-size: 15px; color: var(--text-dim); margin-bottom: 12px; }
  .chart-card canvas { display: block; width: 100%; height: 170px; }
  .donut-row { display: flex; align-items: center; gap: 18px; }
  .donut-row canvas { width: 150px; height: 150px; flex: none; }
  .donut-legend { flex: 1; font-size: 12.5px; }
  .donut-legend .row { display: flex; justify-content: space-between; gap: 8px; padding: 7px 0; border-bottom: 1px solid var(--border); color: var(--text-dim); }
  .donut-legend .row:last-child { border-bottom: none; }
  .donut-legend i { display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 7px; }
  .donut-legend b { color: var(--text); }
  .table-wrap { overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; font-size: 16px; }
  th { text-align: left; font-weight: 800; font-size: 15px; text-transform: uppercase; letter-spacing: 0.04em; color: #00f5a0; padding: 11px 10px; border-bottom: 1px solid var(--border); white-space: nowrap; }
  td { padding: 9px 10px; border-bottom: 1px solid rgba(255,255,255,0.08); white-space: nowrap; }
  td.r, th.r { text-align: right; }
  tr:last-child td { border-bottom: none; }
  .empty { color: var(--text-mute); text-align: center; padding: 18px; }
  .kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
  @media (max-width: 760px) { .kpis { grid-template-columns: repeat(2, 1fr); } }
  .kpi { background: #131c2e; border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; }
  .kpi b { display: block; font-size: 26px; font-weight: 800; font-family: "JetBrains Mono", ui-monospace, monospace; color: #ffbe0b; margin-bottom: 2px; }
  .kpi span { font-size: 14px; color: var(--text-dim); }

  /* ================= RFID / CONTAINER TRACKING ================= */

  /* ship tab: ONE fixed-height status line, so the page never grows on an alarm */
  .ship-status { display: flex; align-items: center; gap: 12px; height: 60px; padding: 0 18px;
    margin-bottom: 14px; border-radius: 14px; border: 1.5px solid var(--border); background: var(--surface);
    box-shadow: var(--shadow); overflow: hidden; }
  .ship-status .sdot { width: 11px; height: 11px; border-radius: 50%; background: var(--slate); flex: none; }
  .ship-status .msg { flex: 1; min-width: 0; font-size: 15px; color: var(--text-dim);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .ship-status .msg b { color: var(--text); font-weight: 700; }
  .ship-status.alarm { border-color: rgba(239,68,68,0.45); background: rgba(127,29,29,0.22); }
  .ship-status.alarm .sdot { background: var(--red); animation: siren 1.4s ease-out infinite; }
  .ship-status.alarm .msg b { color: #fca5a5; }
  .ship-status.ok { border-color: rgba(16,185,129,0.35); background: rgba(6,78,59,0.20); }
  .ship-status.ok .sdot { background: var(--teal); }
  .ship-status.idle { border-color: rgba(245,158,11,0.35); background: rgba(120,53,15,0.20); }
  .ship-status.idle .sdot { background: var(--amber); }

  /* session card on the reader tab */
  .session-card { display: flex; align-items: center; gap: 18px; flex-wrap: wrap; padding: 16px 18px; margin-bottom: 14px; }
  .session-card .sc-main { display: flex; align-items: center; gap: 12px; min-width: 240px; flex: 1; }
  .session-card .sc-dot { width: 12px; height: 12px; border-radius: 50%; background: var(--slate); flex: none; }
  .session-card.live .sc-dot { background: var(--teal); animation: siren 2s ease-out infinite; }
  .session-card .sc-title { font-size: 18px; font-weight: 800; color: #00f5a0; text-transform: uppercase; letter-spacing: 0.04em; }
  .session-card .sc-sub { font-size: 14px; color: var(--text-dim); margin-top: 2px; }
  .session-card .sc-figs { display: flex; gap: 22px; flex-wrap: wrap; }
  .session-card .sc-figs b { display: block; font-size: 24px; font-weight: 800; font-family: "JetBrains Mono", ui-monospace, monospace; color: #ffbe0b; }
  .session-card .sc-figs span { font-size: 13px; color: var(--text-mute); }

  /* alert strip */
  .alerts-wrap { display: flex; flex-direction: column; gap: 10px; margin-bottom: 16px; }
  .alarm-bar { border-radius: 10px; padding: 14px 18px; display: flex; align-items: center; gap: 14px; flex-wrap: wrap;
    background: linear-gradient(100deg, rgba(127,29,29,0.36), rgba(69,10,10,0.45)); border: 1.5px solid rgba(239,68,68,0.5);
    box-shadow: 0 6px 22px rgba(220,38,38,0.22); }
  .alarm-bar.quiet { background: linear-gradient(100deg, rgba(6,78,59,0.28), rgba(6,95,70,0.20)); border-color: rgba(16,185,129,0.4); box-shadow: 0 2px 10px rgba(16,185,129,0.12); }
  .alarm-bar .siren { width: 42px; height: 42px; border-radius: 50%; flex: none; display: grid; place-items: center;
    background: var(--red); color: #fff; font-size: 20px; font-weight: 700; box-shadow: 0 0 0 0 rgba(220,38,38,0.55);
    animation: siren 1.4s ease-out infinite; }
  .alarm-bar.quiet .siren { background: var(--teal); animation: none; box-shadow: none; }
  @keyframes siren { 0% { box-shadow: 0 0 0 0 rgba(220,38,38,0.5); } 70% { box-shadow: 0 0 0 16px rgba(220,38,38,0); } 100% { box-shadow: 0 0 0 0 rgba(220,38,38,0); } }
  .alarm-bar .txt { flex: 1; min-width: 220px; }
  .alarm-bar .txt b { display: block; font-size: 15px; font-weight: 700; color: #fca5a5; letter-spacing: -0.2px; }
  .alarm-bar.quiet .txt b { color: #34d399; }
  .alarm-bar .txt span { font-size: 12.5px; color: var(--text-dim); }
  .btn { border: 1px solid rgba(0,245,160,0.5); border-radius: 9px; padding: 10px 16px; font-size: 15px; font-weight: 800; cursor: pointer;
    background: linear-gradient(135deg, #00c880, #009e64); color: #fff; white-space: nowrap; }
  .btn:hover { filter: brightness(1.12); }
  .btn.ghost { background: #131c2e; border: 1px solid var(--border); color: var(--text-dim); }
  .btn.ghost:hover { border-color: #00f5a0; color: #00f5a0; }
  .btn.danger { background: var(--red); border-color: rgba(248,113,113,0.4); }
  .btn.sm { padding: 8px 13px; font-size: 13.5px; border-radius: 7px; }
  .btn:disabled { opacity: 0.45; cursor: default; }

  .miss-card { display: grid; grid-template-columns: 6px 1fr auto; gap: 14px; align-items: center; padding: 0;
    overflow: hidden; border: 1px solid rgba(239,68,68,0.45); border-radius: 10px; background: var(--surface);
    box-shadow: 0 2px 12px rgba(220,38,38,0.16); animation: missflash 1.8s ease-in-out infinite; }
  @keyframes missflash { 0%, 100% { border-color: #f0bcbc; } 50% { border-color: #dc2626; } }
  .miss-card .bar { background: var(--red); align-self: stretch; }
  .miss-card .body { padding: 13px 0; }
  .miss-card .l1 { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .miss-card .cno { font-size: 15.5px; font-weight: 700; letter-spacing: 0.3px; }
  .miss-card .l2 { margin-top: 5px; font-size: 12px; color: var(--text-dim); display: flex; gap: 14px; flex-wrap: wrap; }
  .miss-card .l2 b { color: var(--text); font-weight: 600; }
  .miss-card .act { padding-right: 14px; display: flex; gap: 8px; align-items: center; }
  .line-chip { display: inline-flex; align-items: center; gap: 6px; font-size: 11px; font-weight: 700; color: #fff;
    padding: 3px 9px; border-radius: 6px; letter-spacing: 0.3px; }

  /* KPI strip */
  .rf-kpis { display: grid; grid-template-columns: repeat(6, 1fr); gap: 12px; }
  @media (max-width: 1000px) { .rf-kpis { grid-template-columns: repeat(3, 1fr); } }
  @media (max-width: 560px) { .rf-kpis { grid-template-columns: repeat(2, 1fr); } }
  .rf-kpi { padding: 13px 15px; position: relative; overflow: hidden; }
  .rf-kpi .k { font-size: 15.5px; font-weight: 700; color: var(--text-dim); text-transform: uppercase; letter-spacing: 0.4px; }
  .rf-kpi .v { font-size: 38px; font-weight: 800; letter-spacing: -0.6px; margin-top: 3px; color: #ffbe0b; }
  .rf-kpi .s { font-size: 14px; color: var(--text-mute); }
  .rf-kpi::after { content: ""; position: absolute; right: -18px; top: -18px; width: 58px; height: 58px; border-radius: 50%;
    background: var(--accent, var(--blue)); opacity: 0.08; }
  .rf-kpi.alarm { border-color: #f0bcbc; background: #fff8f8; }
  .rf-kpi.alarm .v { color: var(--red); }

  /* vessel bay plan */
  .vessel-card { padding: 18px 20px 14px; }
  .vessel-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 12px; }
  .vessel-head h3 { margin: 0; font-size: 18px; font-weight: 800; color: #00f5a0; text-transform: uppercase; letter-spacing: 0.04em; }
  .vessel-head .sub { font-size: 13.5px; color: var(--text-mute); margin-top: 2px; }
  .vessel { position: relative; border-radius: 10px; padding: 16px 18px 0;
    background: linear-gradient(180deg, #0d1b2a 0%, #10253a 58%, var(--sea) 58%, var(--sea-deep) 100%);
    border: 1px solid var(--border); overflow: hidden; }
  .vessel .sky-sun { position: absolute; right: 6%; top: 10px; width: 46px; height: 46px; border-radius: 50%;
    background: radial-gradient(circle, rgba(56,189,248,0.35), rgba(56,189,248,0.1) 60%, transparent 70%); }
  .vessel .wave { position: absolute; left: 0; right: 0; bottom: 0; height: 42%; opacity: 0.28;
    background: repeating-linear-gradient(115deg, rgba(56,189,248,0.35) 0 2px, rgba(255,255,255,0) 2px 16px); }
  .deckline { position: relative; display: flex; align-items: flex-end; gap: 8px; z-index: 2; }
  .accom { flex: none; width: 74px; margin-bottom: 0; }
  .accom .house { height: 86px; border-radius: 6px 6px 0 0; background: linear-gradient(180deg, #1e293b, #0f172a);
    border: 1px solid #334155; border-bottom: none; position: relative; display: flex; flex-direction: column;
    justify-content: flex-end; gap: 4px; padding: 7px 6px; }
  .accom .house::before { content: ""; position: absolute; top: -16px; right: 10px; width: 14px; height: 18px;
    background: #0ea5e9; border-radius: 3px 3px 0 0; box-shadow: inset 0 -5px 0 #f59e0b; }
  .accom .win { height: 5px; border-radius: 1px; background: #38bdf8; opacity: 0.65; }
  .accom .win.b { background: #7dd3fc; opacity: 0.85; }
  .bays { flex: 1; display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); gap: 7px; align-items: end; }
  .bay { display: flex; flex-direction: column; gap: 3px; }
  .bay .stack { display: flex; flex-direction: column-reverse; gap: 3px; }
  .bay .tierrow { display: grid; grid-template-columns: repeat(var(--rows, 2), minmax(0, 1fr)); gap: 3px; }
  .bay .bno { text-align: center; font-size: 9.5px; font-weight: 700; color: #5b7893; letter-spacing: 0.3px;
    padding-top: 4px; border-top: 1px dashed rgba(91,120,147,0.4); }
  .hullrow { position: relative; z-index: 2; height: 52px; margin: 0 -18px; }
  .hullrow svg { display: block; width: 100%; height: 100%; }

  .box { position: relative; height: 46px; border-radius: 5px; cursor: pointer; border: 1px solid rgba(0,0,0,0.12);
    display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 1px; overflow: hidden;
    font-size: 11px; font-weight: 800; letter-spacing: 0.3px; color: #fff; text-shadow: 0 1px 1px rgba(0,0,0,0.25);
    background-image: repeating-linear-gradient(90deg, rgba(0,0,0,0.11) 0 1px, rgba(255,255,255,0.07) 1px 6px);
    transition: transform 0.12s, box-shadow 0.12s; }
  .box .bno2 { font-size: 9px; font-weight: 600; opacity: 0.88; letter-spacing: 0.2px; }
  .box:hover { transform: translateY(-3px) scale(1.04); box-shadow: 0 6px 16px rgba(16,24,40,0.28); z-index: 5; }
  .box.sel { outline: 2.5px solid var(--navy); outline-offset: 2px; z-index: 4; }
  .box .dot { position: absolute; top: 3.5px; right: 3.5px; width: 6px; height: 6px; border-radius: 50%; background: #22c55e;
    box-shadow: 0 0 0 1.5px rgba(255,255,255,0.8); }
  .box.present .dot { animation: dotpulse 2.4s ease-out infinite; }
  @keyframes dotpulse { 0%, 100% { box-shadow: 0 0 0 1.5px rgba(255,255,255,0.85); } 50% { box-shadow: 0 0 0 4px rgba(34,197,94,0.4); } }
  @media (prefers-reduced-motion: reduce) { .box.present .dot, .miss-card, .alarm-bar .siren, .box.missing { animation: none; } }
  .box.empty { background: rgba(255,255,255,0.42); border: 1px dashed #b6cadb; cursor: default; background-image: none; box-shadow: none; }
  .box.empty:hover { transform: none; box-shadow: none; }
  .box.weak .dot { background: #f59e0b; }
  .box.untracked { background: #cbd5e1 !important; color: #475569; text-shadow: none; opacity: 0.75; }
  .box.untracked .dot { background: #94a3b8; }
  .box.unknown { filter: grayscale(0.75); opacity: 0.6; }
  .box.unknown .dot { background: #94a3b8; }
  .box.missing { background: #fff !important; color: var(--red); text-shadow: none; border: 1.5px solid var(--red);
    background-image: repeating-linear-gradient(45deg, rgba(220,38,38,0.16) 0 5px, rgba(255,255,255,0) 5px 10px) !important;
    animation: boxflash 1.1s ease-in-out infinite; z-index: 3; }
  @keyframes boxflash { 0%, 100% { box-shadow: 0 0 0 0 rgba(220,38,38,0.5); } 50% { box-shadow: 0 0 0 7px rgba(220,38,38,0); } }
  .box.missing .dot { background: var(--red); animation: none; }
  .box .bang { position: absolute; left: 4px; top: 2px; font-size: 13px; font-weight: 900; }
  .overflow { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 10px; padding: 10px 14px;
    border: 1px dashed rgba(255,190,11,0.45); background: rgba(255,190,11,0.10); border-radius: 10px; font-size: 13.5px; color: var(--text-dim); }
  .overflow b { color: var(--amber); }
  .overflow .ob { display: inline-flex; align-items: center; gap: 5px; padding: 3px 8px; border-radius: 6px;
    color: #fff; font-weight: 700; font-size: 10.5px; cursor: pointer; }

  .vessel-legend { display: flex; gap: 14px; flex-wrap: wrap; font-size: 11.5px; color: var(--text-dim); margin-top: 12px; }
  .vessel-legend span { display: inline-flex; align-items: center; gap: 6px; }
  .vessel-legend i { width: 14px; height: 11px; border-radius: 2px; display: inline-block; border: 1px solid rgba(0,0,0,0.12); }

  /* detail drawer */
  .rf-main { display: grid; grid-template-columns: 1fr 320px; gap: 14px; margin-top: 14px; }
  @media (max-width: 1040px) { .rf-main { grid-template-columns: 1fr; } }
  .drawer { padding: 16px 18px; align-self: start; position: sticky; top: 76px; }
  .drawer h3 { margin: 0 0 2px; font-size: 17px; font-weight: 800; color: #00f5a0; text-transform: uppercase; }
  .drawer .hint { font-size: 13.5px; color: var(--text-mute); }
  .dw-no { font-size: 22px; font-weight: 800; font-family: "JetBrains Mono", ui-monospace, monospace; color: #ffbe0b; letter-spacing: 0.4px; margin: 4px 0 2px; }
  .dw-rows { margin-top: 12px; }
  .dw-rows .r { display: flex; justify-content: space-between; gap: 10px; font-size: 14px; color: var(--text-dim);
    padding: 7px 0; border-bottom: 1px solid rgba(255,255,255,0.08); }
  .dw-rows .r b { color: var(--text); font-weight: 600; text-align: right; }
  .dw-acts { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 14px; }
  .dw-spark { height: 46px; margin-top: 10px; }
  .dw-spark canvas { display: block; width: 100%; height: 46px; }
  .rssi-wrap { margin-top: 8px; }
  .rssi-row { display: flex; align-items: center; gap: 8px; font-size: 11.5px; padding: 3px 0; }
  .rssi-row .nm { width: 96px; flex: none; color: var(--text-dim); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .rssi-row .bar { flex: 1; height: 8px; border-radius: 999px; background: var(--soft); overflow: hidden; }
  .rssi-row .bar i { display: block; height: 100%; border-radius: 999px; }
  .rssi-row .vv { width: 54px; text-align: right; flex: none; color: var(--text-dim); }

  canvas.radar { display: block; width: 100%; height: 300px; }

  /* manifest */
  .toolbar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-bottom: 12px; }
  .search { flex: 1; min-width: 180px; display: flex; align-items: center; gap: 8px; background: rgba(0,0,0,0.48);
    border: 1px solid var(--border); border-radius: 10px; padding: 9px 13px; }
  .search input { border: none; outline: none; flex: 1; font-size: 15px; background: transparent; color: #fff; }
  select, .sel { border: 1px solid var(--border); background: rgba(0,0,0,0.48); color: #fff; border-radius: 10px;
    padding: 9px 12px; font-size: 14px; font-family: inherit; }
  .filter-pills { display: flex; gap: 4px; background: rgba(0,0,0,0.45); border: 1px solid var(--border); border-radius: 999px; padding: 4px; }
  .filter-pills button { border: none; background: transparent; padding: 7px 14px; border-radius: 999px; font-size: 13.5px;
    font-weight: 700; color: var(--text-dim); cursor: pointer; }
  .filter-pills button.on { background: linear-gradient(135deg, #00f5a0, #059669); color: #022c22; }
  tr.row-missing td { background: rgba(255, 42, 95, 0.14); }
  tr.row-untracked td { color: var(--text-mute); }
  tr.clickable { cursor: pointer; }
  tr.clickable:hover td { background: rgba(0, 245, 160, 0.08); }
  .st { display: inline-flex; align-items: center; gap: 5px; font-size: 11px; font-weight: 700; padding: 3px 8px; border-radius: 999px; }
  .st.present { background: var(--teal-bg); color: var(--teal); }
  .st.missing { background: var(--red-bg); color: var(--red); }
  .st.unknown { background: var(--soft); color: var(--slate); }
  .st.untracked { background: var(--soft); color: var(--text-mute); }
  .sigmini { display: inline-flex; align-items: flex-end; gap: 1.5px; height: 11px; vertical-align: -1px; }
  .sigmini i { width: 3px; border-radius: 1px; background: var(--border); }
  .sigmini i.on { background: var(--teal); }
  .sigmini i.warn { background: var(--amber); }

  /* presence heat map */
  canvas.heat { display: block; width: 100%; }

  /* editor modal */
  .modal { position: fixed; inset: 0; background: rgba(16,24,40,0.45); display: none; align-items: center;
    justify-content: center; z-index: 60; padding: 20px; }
  .modal.on { display: flex; }
  .modal .sheet { background: #0f172a; border: 1.5px solid rgba(0,245,160,0.4); border-radius: 16px; width: 100%; max-width: 560px; padding: 24px 26px;
    box-shadow: 0 20px 50px rgba(0,0,0,0.75); max-height: 90vh; overflow-y: auto; }
  .modal h3 { margin: 0 0 4px; font-size: 16px; }
  .modal .sub { font-size: 12px; color: var(--text-mute); margin-bottom: 16px; }
  .form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  @media (max-width: 520px) { .form-grid { grid-template-columns: 1fr; } }
  .field { display: flex; flex-direction: column; gap: 5px; }
  .field label { font-size: 14.5px; font-weight: 700; color: var(--text-dim); }
  .field input, .field select { border: 1px solid var(--border); border-radius: 9px; padding: 10px 12px; font-size: 16px;
    font-family: inherit; color: #fff; background: #131c2e; }
  .field.wide { grid-column: 1 / -1; }
  .modal-foot { display: flex; justify-content: flex-end; gap: 8px; margin-top: 18px; }

  /* event log */
  #ev-list { max-height: 620px; overflow-y: auto; padding-right: 4px; }
  .evt { display: grid; grid-template-columns: 126px 1fr auto; gap: 12px; align-items: start; padding: 12px 4px;
    border-bottom: 1px solid rgba(255,255,255,0.08); font-size: 14.5px; }
  .evt:last-child { border-bottom: none; }
  .evt .when { color: var(--text-mute); font-size: 13px; font-family: "JetBrains Mono", ui-monospace, monospace; }
  .evt .what b { font-weight: 800; }
  .evt .what .d { color: var(--text-dim); margin-top: 3px; font-size: 13px; }
  .evt.alert .what b { color: var(--red); }
  .evt.warn .what b { color: var(--amber); }
  .evt.info .what b { color: #00f5a0; }
  .reader-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
  @media (max-width: 860px) { .reader-grid { grid-template-columns: repeat(2, 1fr); } }

  .toast-host { position: fixed; right: 18px; bottom: 18px; z-index: 70; display: flex; flex-direction: column; gap: 8px; }
  .toast { background: #101828; color: #fff; border-radius: 12px; padding: 12px 16px; font-size: 12.5px; max-width: 330px;
    box-shadow: 0 10px 30px rgba(16,24,40,0.35); animation: toastin 0.2s ease-out; }
  .toast.bad { background: #991b1b; }
  .toast.good { background: #0b6b53; }
  .toast b { display: block; margin-bottom: 2px; }
  @keyframes toastin { from { opacity: 0; transform: translateX(16px); } to { opacity: 1; transform: none; } }

  footer { margin-top: 22px; font-size: 12px; color: var(--text-mute); text-align: center; }

  body.embed { background: transparent; }
  body.embed .brand h1, body.embed .brand p, body.embed .section-title, body.embed .section-title .aside { color: #fff; text-shadow: 0 1px 4px rgba(0,0,0,0.65); }
  body.embed .status-pill { background: rgba(16,23,36,0.55); border-color: rgba(255,255,255,0.35); color: #e7ecf3; }
  body.embed .card { background: rgba(255,255,255,0.9); }
  body.embed footer { color: rgba(255,255,255,0.85); text-shadow: 0 1px 3px rgba(0,0,0,0.5); }
  .road-controls { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
  .road-card { padding: 18px 20px; }
  .road-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
  .road-form { display: grid; grid-template-columns: 1fr 1fr auto; gap: 8px; align-items: end; margin: 12px 0; }
  .road-form label { display: grid; gap: 5px; font-size: 12px; color: var(--text-dim); }
  .road-form input { width: 100%; border: 1px solid var(--border); border-radius: 9px; padding: 11px 12px; font: 16px inherit; color: #fff; background: #131c2e; }
  .road-hint { color: var(--text-dim); font-size: 12px; line-height: 1.5; margin-top: 9px; }
  @media (max-width: 760px) { .road-controls { grid-template-columns: 1fr; } .road-form { grid-template-columns: 1fr; } }
  .cc-pwm-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:14px; margin:14px 0; }
  @media (max-width: 980px) { .cc-pwm-grid { grid-template-columns:1fr; } }
  .cc-card { padding:18px 20px; display:flex; flex-direction:column; gap:10px; }
  .cc-card h3 { margin:0; font-size:19px; font-weight:800; letter-spacing:.04em; text-transform:uppercase; color:#fff; padding:7px 12px; background:#131c2e; border-radius:8px; border:1px solid var(--border); }
  .cc-card .sub { margin:0; font-size:15px; color:var(--text-dim); }
  .cc-card .sub b { color:#ffbe0b; font-family:"JetBrains Mono",ui-monospace,monospace; }
  .cc-card .field input { background:#131c2e; color:#fff; border:1px solid var(--border); font-family:"JetBrains Mono",ui-monospace,monospace; font-weight:700; }
  .widget-center-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(360px,1fr)); gap:14px; }
  .widget-center-card { padding:18px 20px; display:flex; flex-direction:column; gap:10px; }
  .widget-center-card h3 { margin:0; color:#00f5a0; font-size:19px; font-weight:800; letter-spacing:.04em; text-transform:uppercase; }
  .widget-center-card p { margin:0; min-height:38px; color:var(--text-dim); font-size:15px; line-height:1.45; }
  .widget-url,.widget-embed { width:100%; box-sizing:border-box; border:1px solid var(--border); border-radius:8px; padding:10px 12px; background:#131c2e; color:#e2e8f0; font:13.5px "JetBrains Mono",ui-monospace,monospace; }
  .widget-embed { min-height:62px; resize:vertical; }
  .widget-card-actions { display:flex; flex-wrap:wrap; gap:8px; }
  .widget-preview { width:100%; min-height:110px; border:1px dashed rgba(0,245,160,0.35); border-radius:12px; background:transparent; }
</style>
</head>
<body>
<div class="wrap">

  <header>
    <div class="brand">
      <h1>&#9875; {{PORT_NAME}}</h1>
      <p>{{CRANES}} &middot; {{BERTH}} &middot; crane monitor &amp; RFID container tracking &middot; <b>Build 2026-12-14 R3</b></p>
    </div>
    <div class="head-right">
      <a class="sound-btn" href="/portguard" style="text-decoration:none;border-color:rgba(0,245,160,0.55);color:var(--teal)">&#128737; PortGuard</a>
      <a class="sound-btn" href="/display" style="text-decoration:none">&#128421; Widgets</a>
      <button class="sound-btn" id="sound-btn" onclick="toggleSound()" title="Siren for missing containers">&#128266; <span id="sound-label">Siren on</span></button>
      <button class="sound-btn reboot" id="reboot-btn" onclick="rebootEsp32()" title="Restart the ESP32: both cranes stop, the reader re-initialises and the inventory session ends">&#8635; <span id="reboot-label">Reboot ESP32</span></button>
      <div class="status-pill"><span class="beacon" id="beacon"></span><span id="status-text">connecting&hellip;</span></div>
    </div>
  </header>

  <nav class="tabbar" id="tabbar">
    <button data-tab="overview"><span class="ic">&#9636;</span>Overview</button>
    <button data-tab="control-center"><span class="ic">&#9881;</span>Control Center</button>
    <button data-tab="rfid-settings">RFID Reader Settings</button>
    <button data-tab="access">Unauthorized Access</button>
    <button data-tab="crane1"><span class="ic">&#9875;</span>Crane 1 &middot; Trolley</button>
    <button data-tab="crane2"><span class="ic">&#9881;</span>Crane 2 &middot; Motor 2</button>
    <button data-tab="road"><span class="ic">&#128667;</span>Road Controls</button>
    <button data-tab="trends"><span class="ic">&#128200;</span>Trends &amp; analytics</button>
    <button data-tab="ship"><span class="ic">&#128674;</span>Ship bay plan<span class="tb" id="tb-ship"></span></button>
    <button data-tab="manifest"><span class="ic">&#128230;</span>Container manifest</button>
    <button data-tab="reader"><span class="ic">&#128225;</span>Reader &amp; alerts<span class="tb" id="tb-reader"></span></button>
  </nav>

  <!-- ================= TAB: OVERVIEW ================= -->
  <section class="tabpanel" id="tab-overview">
    <div class="panel-head">
      <div><h2>Terminal overview</h2><p>Both cranes, their power supplies and the container tracking link at a glance.</p></div>
    </div>
    <div class="overview">
      <div class="card ov">
        <div class="ov-head"><span>System health</span><span class="tag" id="health-tag">--</span></div>
        <div class="health-body"><canvas class="ring" id="ring-health"></canvas><div class="health-notes" id="health-notes"></div></div>
      </div>
      <div class="card ov">
        <div class="ov-head"><span>Total power now</span><span class="tag mute" id="total-share">--</span></div>
        <div class="big num"><span id="total-power">--</span><small>mW</small></div>
        <div class="split"><span id="split-dc" style="background:#d97706"></span><span id="split-sv" style="background:#7c3aed"></span></div>
        <div class="split-legend"><span><i style="background:#d97706"></i>12 V driver <b class="num" id="split-dc-v">--</b></span><span><i style="background:#7c3aed"></i>Motor 2 <b class="num" id="split-sv-v">--</b></span></div>
        <canvas class="spark-wide" id="spark-total"></canvas>
      </div>
      <div class="card ov">
        <div class="ov-head"><span>Sensors &amp; link</span><span class="tag" id="sensor-tag">--</span></div>
        <div class="kv"><span>INA219 #1 &middot; 12 V driver &middot; 0x40</span><b id="ina-dc">--</b></div>
        <div class="kv"><span>INA219 #2 &middot; Crane 2 5 V &middot; 0x41</span><b id="ina-sv">--</b></div>
        <div class="kv"><span>INA219 #3 &middot; Road motor &middot; 0x44</span><b id="ina-road">--</b></div>
        <div class="kv"><span>Road motor current</span><b class="num" id="road-current">--</b></div>
        <div class="kv"><span>Link offline (total)</span><b class="num" id="link-off">--</b></div>
        <div class="kv"><span>Counters since</span><b id="counting-since">--</b></div>
      </div>
    </div>

    <div class="section-title"><span>&#128674; Container tracking</span><span class="aside" id="ov-rf-aside">--</span></div>
    <div class="stat-grid">
      <div class="card stat"><div class="k"><i style="background:#0f9d78"></i>On board</div><div class="v num" id="ov-present">--</div><div class="s">containers answering the reader</div></div>
      <div class="card stat"><div class="k"><i style="background:#dc2626"></i>Missing</div><div class="v num" id="ov-missing">--</div><div class="s" id="ov-missing-sub">no alarm</div></div>
      <div class="card stat"><div class="k">Registered</div><div class="v num" id="ov-total">--</div><div class="s">unique tags in the registry</div></div>
      <div class="card stat"><div class="k">Reader</div><div class="v" id="ov-reader" style="font-size:16px">--</div><div class="s" id="ov-reader-sub">inventory status</div></div>
    </div>
    <div class="card chart-card full" style="margin-top:14px">
      <h3>Jump straight in</h3><div class="sub">Each area has its own tab - nothing is crammed into one page any more.</div>
      <div class="dw-acts">
        <button class="btn ghost" onclick="showTab('crane1')">&#9875; Crane 1 trolley</button>
        <button class="btn ghost" onclick="showTab('crane2')">&#9881; Crane 2 motor 2</button>
        <button class="btn ghost" onclick="showTab('trends')">&#128200; Trends &amp; analytics</button>
        <button class="btn" onclick="showTab('ship')">&#128674; Open the ship bay plan</button>
      </div>
    </div>
  </section>

  <!-- ================= TAB: CRANE 1 ================= -->
  <section class="tabpanel" id="tab-crane1">
    <div class="panel-head">
      <div><h2>Crane 1 &middot; Motor 1 trolley <span class="sensor-chip">12 V driver &middot; INA219 #1 &middot; 0x40</span></h2>
      <p id="cycle-config">--</p></div>
    </div>
    <div class="card chart-card" style="margin:12px 0"><h3>Crane 1 PWM control</h3><div class="sub">Starts directly at configured PWM (default 20%).</div><div class="sub">Configured: <b id="crane1-pwm-saved-crane1">--</b> &middot; Output: <b id="crane1-pwm-output-crane1">--</b></div><div class="field"><label for="crane1-pwm-input-crane1">PWM (%)</label><input id="crane1-pwm-input-crane1" type="number" min="1" max="100" step="1" value="20" oninput="editCrane1Pwm(this.value)"></div><div class="widget-card-actions"><button class="btn" id="crane1-pwm-set-crane1" onclick="saveCrane1Pwm()">Set</button><button class="btn ghost" id="crane1-pwm-reset-crane1" onclick="resetCrane1Pwm()">Reset</button><button class="btn ghost" id="crane1-pwm-default-crane1" onclick="defaultCrane1Pwm()">Default (20%)</button></div><div class="sub" id="crane1-pwm-msg-crane1" role="status"></div></div>
    <div class="crane">
      <div class="card ctrl">
        <div class="ctrl-head"><span class="what">Trolley position</span><span class="badge home" id="dc-badge">--</span></div>
        <div class="motor2-safety blocked" id="dc-supply-safety" role="status">Waiting for Crane 1 output monitor&hellip;</div>
        <div class="road-hint">Crane 1 MOSFET TRIG: GPIO19. Road MOSFET TRIG: GPIO32. Common ground; GPIO18 and GPIO33 unused.</div>
        <canvas class="rail" id="trolley-rail"></canvas>

        <div class="dist-row">
          <div class="dist-now"><b id="us-cm">--</b><span>cm from the sensor</span></div>
          <div class="dist-side">
            <div><b id="us-pos">--</b> along the jib</div>
            <div id="us-state">waiting for the sensor</div>
          </div>
        </div>

        <div class="target-box">
          <div class="target-head"><span>Move the trolley to</span><span id="target-note">&nbsp;</span></div>
          <div class="target-in">
            <input type="number" id="target-cm" step="0.5" min="0" max="400" placeholder="cm">
            <button class="go" id="go-btn" onclick="sendGoto()">&#9654; Move to</button>
          </div>
          <input type="range" class="pos" id="target-pos" min="0" max="100" step="1" value="50"
                 oninput="onTargetSlider()" onchange="onTargetSlider()">
          <div class="pos-scale"><span>Home 0%</span><span>50%</span><span>Front 100%</span></div>
          <div class="preset-row">
            <button onclick="setTargetPct(0)">Home</button>
            <button onclick="setTargetPct(25)">25%</button>
            <button onclick="setTargetPct(50)">50%</button>
            <button onclick="setTargetPct(75)">75%</button>
            <button onclick="setTargetPct(100)">Front</button>
          </div>
          <div class="cal-row">
            <span>Calibrate where it stands now:</span>
            <button onclick="calibrate('home')">set Home</button>
            <button onclick="calibrate('front')">set Front</button>
          </div>
        </div>

        <div class="cycle-meta"><span id="cycle-left">--</span><span id="cycle-pos">--</span></div>
        <div class="ctrl-foot">
          <button class="estop" onclick="sendStop()">&#9632; Emergency stop</button>
          <div class="last-cycle" id="last-cycle">No cycle logged yet</div>
        </div>
        <div style="border-top:1px solid var(--soft);padding-top:12px">
          <button class="move-btn" id="move-btn" onclick="sendMove()" style="padding:11px;font-size:13.5px;background:var(--slate);box-shadow:none">&#10227; Full out-and-back trip (timed)</button>
        </div>
      </div>
      <div class="tiles" id="tiles-dc"></div>
    </div>
    <div class="stat-grid">
      <div class="card stat"><div class="k"><i style="background:#0f9d78"></i>12 V driver active</div><div class="v num" id="c1-run">--</div><div class="s">combined driver current above <span id="run-ma">20</span> mA</div></div>
      <div class="card stat"><div class="k"><i style="background:#f59e0b"></i>12 V driver idle</div><div class="v num" id="c1-idle">--</div><div class="s">supply on, combined load below threshold</div></div>
      <div class="card stat"><div class="k">Driver utilization</div><div class="v num" id="c1-util">--</div><div class="meter"><span id="c1-util-bar"></span></div><div class="s">active &divide; (active + idle)</div></div>
      <div class="card stat"><div class="k">Cycles completed</div><div class="v num" id="c1-cycles">--</div><div class="s">full out-and-back moves</div></div>
      <div class="card stat"><div class="k">Cycles aborted</div><div class="v num" id="c1-aborts">--</div><div class="s">emergency-stopped part-way</div></div>
      <div class="card stat"><div class="k">Energy used</div><div class="v num" id="c1-energy">--</div><div class="s">Crane 1 motor (INA219 #1)</div></div>
      <div class="card stat"><div class="k">Peak current</div><div class="v num" id="c1-peak">--</div><div class="s">combined driver current</div></div>
      <div class="card stat"><div class="k"><i style="background:#94a3b8"></i>No-supply time</div><div class="v num" id="c1-off">--</div><div class="s">Crane 1 supply below <span id="v-present">1.0</span> V</div></div>
    </div>
  </section>

  <!-- ================= TAB: CRANE 2 ================= -->
  <section class="tabpanel" id="tab-crane2">
    <div class="panel-head">
      <div><h2>Crane 2 &middot; Motor 2 <span class="sensor-chip">5 V driver &middot; INA219 #2 &middot; 0x41</span></h2>
      <p>Separate motor driver &middot; IN5 GPIO 26 / IN6 GPIO 25 &middot; keep enable jumper installed (PWM direction inputs)</p></div>
    </div>
    <div class="crane">
      <div class="card ctrl">
        <div class="ctrl-head"><span class="what">Motor 2 control</span><span class="badge home" id="motor2-badge">--</span></div>
        <div class="big num"><span id="motor2-direction">STOPPED</span></div>
        <div class="seg-ctl" role="group" aria-label="Motor 2 control">
          <button id="motor2-move" onclick="toggleMotor2()">&#9654; Move</button>
        </div>
        <div class="motor2-safety blocked" id="motor2-safety" role="status">Waiting for output monitor&hellip;</div>
        <div class="road-hint">
          Wiring: driver IN5 &rarr; GPIO 26, IN6 &rarr; GPIO 25, motor outputs &rarr; motor leads.
          Keep the enable jumper installed for full enable; Crane 2 uses PWM on its direction inputs.
          Connect the 5 V / 2 A motor supply to the driver's motor-power input and join its GND to driver GND and ESP32 GND.
          At a 5 V motor supply, follow the L298N board's 5V-EN requirements and provide regulated 5 V logic if required;
          do not power the motor from the ESP32.
          Check motor stall current is within the driver's and supply's limits. L298N voltage drop can make a 5 V motor run weakly;
          a TB6612FNG/DRV8833 is a better low-voltage alternative.
        </div>
      </div>
      <div class="tiles" id="tiles-sv"></div>
    </div>
    <div class="card chart-card" style="margin:12px 0"><h3>Crane 2 PWM control</h3><div class="sub">Configured: <b id="pwm-saved-crane">--</b> &middot; Output: <b id="pwm-output-crane">--</b></div><div class="field"><label for="pwm-input-crane">PWM (%)</label><input id="pwm-input-crane" type="number" min="1" max="100" step="1" value="20" oninput="editCranePwm(this.value)"></div><div class="widget-card-actions"><button class="btn" id="pwm-set-crane" onclick="saveCranePwm()">Set</button><button class="btn ghost" id="pwm-reset-crane" onclick="resetCranePwm()">Reset</button><button class="btn ghost" id="pwm-default-crane" onclick="editCranePwm('20')">Default (20%)</button></div><div class="sub" id="pwm-msg-crane" role="status"></div></div>
    <div class="stat-grid three">
      <div class="card stat"><div class="k"><i style="background:#0f9d78"></i>Run time</div><div class="v num" id="c2-move">--</div><div class="s">motor 2 active</div></div>
      <div class="card stat"><div class="k">Starts</div><div class="v num" id="c2-moves">--</div><div class="s">Move commands</div></div>
      <div class="card stat"><div class="k">Drive output</div><div class="v num" id="c2-travel">--</div><div class="s" id="c2-strokes">PWM output</div></div>
      <div class="card stat"><div class="k">Direction</div><div class="v num" id="c2-pos">--</div><div class="meter"><span id="c2-pos-bar" style="background:#2563eb"></span></div><div class="s" id="c2-pos-sub">Motor 2 status</div></div>
      <div class="card stat"><div class="k">Energy used</div><div class="v num" id="c2-energy">--</div><div class="s">motor 2 supply</div></div>
      <div class="card stat"><div class="k">Peak current</div><div class="v num" id="c2-peak">--</div><div class="s">highest motor 2 reading</div></div>
    </div>
  </section>

  <!-- ================= TAB: ROAD CONTROLS ================= -->
  <section class="tabpanel" id="tab-road">
    <div class="panel-head">
      <div><h2>Motor 3 &middot; Road truck <span class="sensor-chip">12 V driver &middot; INA219 #3 &middot; 0x44</span></h2>
      <p>Road truck drive motor &middot; adjustable PWM with automatic overload stop.</p></div>
    </div>
    <div class="crane">
      <div class="card ctrl">
        <div class="ctrl-head"><span class="what">Motor 3 control</span><span class="badge home" id="road-motor-state">--</span></div>
        <div class="big num"><span id="road-motor-direction">STOPPED</span></div>
        <div class="kv"><span>ESP32 link</span><b id="road-esp-state">--</b></div>
        <div class="kv"><span>Overcurrent stops</span><b class="num" id="road-reverse-trips">--</b></div>
        <div class="kv"><span>Proximity sensor</span><b id="road-sensor-state">--</b></div>
        <div class="motor2-safety ready" id="road-driver-safety" role="status">INA219 current protection is enabled.</div>
        <div class="seg-ctl" role="group" aria-label="Road motor control">
          <button class="btn" id="road-motor-on" style="background:#16a34a" onclick="roadMotor('on')">&#9654; Motor ON</button>
          <button class="btn danger" id="road-motor-off" onclick="roadMotor('off')">&#9632; Motor OFF / STOP</button>
        </div>
        <div class="sub" id="road-command-feedback" role="status" aria-live="polite"></div>
        <div class="road-hint">Road MOSFET fixed direction: GPIO32 to TRIG/PWM; common ground. GPIO13 proximity pause and INA219 2000 mA stop protection are active.</div>
    <div class="card chart-card" style="margin:12px 0"><h3>Road motor PWM control</h3><div class="sub">Starts directly at configured PWM (default 20%).</div><div class="sub">Configured: <b id="road-pwm-saved-road">--</b> &middot; Output: <b id="road-pwm-output-road">--</b></div><div class="field"><label for="road-pwm-input-road">PWM (%)</label><input id="road-pwm-input-road" type="number" min="1" max="100" step="1" value="20" oninput="editRoadPwm(this.value)"></div><div class="widget-card-actions"><button class="btn" id="road-pwm-set-road" onclick="saveRoadPwm()">Set</button><button class="btn ghost" id="road-pwm-reset-road" onclick="resetRoadPwm()">Reset</button><button class="btn ghost" id="road-pwm-default-road" onclick="defaultRoadPwm()">Default (20%)</button></div><div class="sub" id="road-pwm-msg-road" role="status"></div></div>
      </div>
      <div class="tiles" id="tiles-road"></div>
    </div>
    <div class="panel-head" style="margin-top:22px">
      <div><h2>Truck RFID attendance</h2>
      <p>Configure truck tags and review their detected / undetected history.</p></div>
    </div>
    <div class="road-controls">
      <div class="card road-card">
        <div class="ctrl-head"><span class="what">RFID reader</span><span class="st unknown" id="road-reader-state">--</span></div>
        <div class="road-hint">Register each truck's RFID tag ID below. Tags are matched against the live ship-bay reader inventory. A present tag logs <b>Detected</b>; when it leaves reader range the history records <b>Undetected</b>.</div>
        <form class="road-form" id="road-truck-form" onsubmit="saveRoadTruck(event)">
          <label>Truck name / number<input id="road-truck-name" type="text" maxlength="80" required placeholder="e.g. Truck 12"></label>
          <label>RFID tag ID<input id="road-truck-tag" type="text" maxlength="64" required placeholder="Full EPC or tag suffix"></label>
          <button class="btn" type="submit">Add / update</button>
        </form>
        <div class="road-hint">Use a full EPC when possible. A tag suffix of at least four characters is also supported.</div>
      </div>
    </div>
    <div class="card chart-card full">
      <h3>Configured trucks</h3>
      <div class="table-wrap"><table>
        <thead><tr><th>Truck</th><th>RFID tag</th><th>Current state</th><th>Last change</th><th></th></tr></thead>
        <tbody id="road-trucks-body"><tr><td colspan="5" class="empty">Loading truck tags&hellip;</td></tr></tbody>
      </table></div>
    </div>
    <div class="card chart-card full">
      <h3>Truck attendance history</h3>
      <div class="table-wrap"><table>
        <thead><tr><th>Time</th><th>Truck</th><th>RFID tag</th><th>Event</th><th>Signal</th></tr></thead>
        <tbody id="road-events-body"><tr><td colspan="5" class="empty">No RFID transitions recorded yet</td></tr></tbody>
      </table></div>
    </div>
  </section>

  <!-- ================= TAB: TRENDS ================= -->
  <section class="tabpanel" id="tab-trends">
    <div class="panel-head">
      <div><h2>Trends &amp; analytics</h2><p id="range-note">last 1 hour</p></div>
    </div>
    <div class="card history">
      <div class="history-head">
        <span class="what">Current draw &middot; monitored motors</span>
        <div class="range-toggle" id="range-toggle">
          <button data-range="1h" class="active">1H</button><button data-range="6h">6H</button>
          <button data-range="24h">24H</button><button data-range="7d">7D</button><button data-range="all">All</button>
        </div>
      </div>
      <div class="chart-wrap"><canvas id="history-chart"></canvas></div>
      <div class="legend"><span><i style="background:#d97706"></i> Crane 1 motor &middot; INA219 #1 (mA)</span><span><i style="background:#7c3aed"></i> Crane 2 motor &middot; INA219 #2 (mA)</span><span><i style="background:rgba(37,99,235,0.18)"></i> Trolley trip in progress</span></div>
      <div class="strip-label">Crane 1 trolley trip over this range</div>
      <div class="state-strip" id="phase-strip"></div>
      <div class="legend" id="phase-legend"></div>
    </div>

    <div class="grid2">
      <div class="card chart-card"><h3>Crane 1 current during trolley trips</h3><div class="sub">INA219 #1 (0x40) monitors Crane 1 only.</div><canvas id="bars-cycles"></canvas></div>
      <div class="card chart-card"><h3>Crane 1 motor time share</h3><div class="sub">Based on INA219 #1 readings; road motor is not monitored.</div><div class="donut-row"><canvas id="donut-c1"></canvas><div class="donut-legend" id="legend-c1"></div></div></div>
      <div class="card chart-card"><h3>Crane 1 supply</h3><div class="sub">INA219 #1 (0x40) monitors Crane 1 only; it does not measure the road motor.</div><canvas id="line-dc-v"></canvas></div>
      <div class="card chart-card"><h3>Motor 2 output terminal voltage</h3><div class="sub">INA219 #2 (0x41) &middot; green band is the nominal reference range</div><canvas id="line-sv-v"></canvas></div>
      <div class="card chart-card"><h3>Crane 2 drive state</h3><div class="sub">Digital enable state: 0 = off, 1 = on</div><canvas id="line-angle"></canvas></div>
      <div class="card chart-card"><h3>Trolley distance</h3><div class="sub">Measured by the HC-SR04 in front of the trolley</div><canvas id="line-us"></canvas></div>
      <div class="card chart-card"><h3>Energy split</h3><div class="sub">Which motor used the energy in this range</div><div class="donut-row"><canvas id="donut-energy"></canvas><div class="donut-legend" id="legend-energy"></div></div></div>
      <div class="card chart-card"><h3>Crane 1 current profile</h3><div class="sub">INA219 #1 (0x40); road motor readings are shown in Road Controls.</div><canvas id="hist-dc"></canvas></div>
      <div class="card chart-card"><h3>Motor 2 current load profile</h3><div class="sub">How often each motor current level occurs</div><canvas id="hist-sv"></canvas></div>
      <div class="card chart-card"><h3>Containers on board over time</h3><div class="sub">Tracked containers answering the reader in this range</div><canvas id="line-present"></canvas></div>
      <div class="card chart-card"><h3>Tag read rate</h3><div class="sub">RFID reads per second reported by the reader</div><canvas id="line-rate"></canvas></div>
    </div>
    <div class="card chart-card full">
      <h3>Recent move cycles</h3><div class="sub">Logged automatically in the move_cycles table</div>
      <div class="table-wrap"><table>
        <thead><tr><th>Started</th><th>Result</th><th class="r">Duration</th><th class="r">Out avg</th><th class="r">Back avg</th><th class="r">Peak</th><th class="r">Energy</th></tr></thead>
        <tbody id="cycles-body"><tr><td colspan="7" class="empty">No cycles in this range</td></tr></tbody>
      </table></div>
    </div>
    <div class="card chart-card full">
      <h3>Range summary</h3><div class="sub">Computed from the readings in the selected range</div>
      <div class="kpis" id="kpis"></div>
    </div>
  </section>

  <!-- ================= TAB: SHIP BAY PLAN ================= -->
  <section class="tabpanel" id="tab-ship">
    <div class="panel-head">
      <div><h2 id="vessel-title">Ship bay plan</h2><p id="vessel-sub">Live RFID stowage check</p></div>
      <div class="dw-acts" style="margin:0">
        <button class="btn ghost sm" onclick="showTab('manifest')">&#128230; Manifest</button>
        <button class="btn ghost sm" onclick="rfAction('reinit')">&#8635; Re-init reader</button>
        <button class="btn sm" id="inv-btn" onclick="toggleInventory()">&#9654; Start inventory</button>
      </div>
    </div>

    <!-- one fixed-height line: this tab never grows when a container goes missing,
         the alarm detail lives on the Reader & alerts tab -->
    <div class="ship-status" id="ship-status"></div>

    <div class="rf-kpis">
      <div class="card rf-kpi" style="--accent:#0f9d78"><div class="k">On board</div><div class="v num" id="rf-present">--</div><div class="s" id="rf-present-sub">answering now</div></div>
      <div class="card rf-kpi" id="rf-missing-card" style="--accent:#dc2626"><div class="k">Missing</div><div class="v num" id="rf-missing">--</div><div class="s" id="rf-missing-sub">no alarm</div></div>
      <div class="card rf-kpi" style="--accent:#2563eb"><div class="k">Slots filled</div><div class="v num" id="rf-slots">--</div><div class="s" id="rf-slots-sub">of the bay plan</div></div>
      <div class="card rf-kpi" style="--accent:#7c3aed"><div class="k">Read rate</div><div class="v num" id="rf-rate">--</div><div class="s">tag reads / second</div></div>
      <div class="card rf-kpi" style="--accent:#d97706"><div class="k">Avg signal</div><div class="v num" id="rf-rssi">--</div><div class="s" id="rf-rssi-sub">dBm across the bay</div></div>
      <div class="card rf-kpi" style="--accent:#64748b"><div class="k">Cargo on board</div><div class="v num" id="rf-weight">--</div><div class="s">tonnes declared</div></div>
    </div>

    <div class="card vessel-card" style="margin-top:14px">
      <div class="vessel-head">
        <div><h3>Stowage elevation &middot; every box is one RFID tag</h3>
          <div class="sub">Colour = shipping line. Click a container for its full detail. A box that stops answering flashes red and raises the alarm.</div></div>
        <div class="filter-pills" id="ship-filter">
          <button data-f="all" class="on">All lines</button>
          <button data-f="missing">Missing only</button>
          <button data-f="weak">Weak signal</button>
        </div>
      </div>
      <div class="vessel">
        <div class="sky-sun"></div>
        <div class="deckline">
          <div class="accom"><div class="house"><div class="win b"></div><div class="win"></div><div class="win"></div></div></div>
          <div class="bays" id="bays"></div>
        </div>
        <div class="hullrow">
          <svg viewBox="0 0 1000 52" preserveAspectRatio="none" aria-hidden="true">
            <path d="M0 0 L1000 0 L940 40 Q930 50 905 50 L60 50 Q20 50 8 24 Z" fill="#1b4965"></path>
            <path d="M0 0 L1000 0 L996 6 L4 6 Z" fill="#132f41"></path>
            <path d="M30 26 L905 26 L900 33 L36 33 Z" fill="#d97706" opacity="0.85"></path>
            <text x="120" y="22" fill="#ffffff" font-size="13" font-weight="700" font-family="Segoe UI, Arial" id="hull-name">SEA_PORT</text>
          </svg>
        </div>
        <div class="wave"></div>
      </div>
      <div class="overflow" id="overflow" style="display:none"></div>
      <div class="vessel-legend">
        <span><i style="background:#0a8dc1"></i>present (brand colour)</span>
        <span><i style="background:#fff;border-color:#dc2626;background-image:repeating-linear-gradient(45deg,rgba(220,38,38,.3) 0 4px,#fff 4px 8px)"></i>missing - alarm</span>
        <span><i style="background:#cbd5e1"></i>discharged / not tracked</span>
        <span><i style="background:rgba(255,255,255,.5);border-style:dashed"></i>empty slot</span>
        <span id="legend-count"></span>
      </div>
    </div>

    <div class="rf-main">
      <div>
        <div class="card chart-card">
          <h3>Antenna sector scan &middot; 180&deg; in front of the reader</h3>
          <div class="sub">Each dot is a tag. Its bearing on the fan is its stowage slot (port to starboard), its distance is the signal strength - the closer to the antenna, the stronger the return. Missing tags sit on the outer arc in red.</div>
          <canvas class="radar" id="radar"></canvas>
        </div>
        <div class="grid2">
          <div class="card chart-card"><h3>Containers by shipping line</h3><div class="sub">What the vessel is carrying</div>
            <div class="donut-row"><canvas id="donut-lines"></canvas><div class="donut-legend" id="legend-lines"></div></div></div>
          <div class="card chart-card"><h3>Signal strength per container</h3><div class="sub">Strongest first &middot; weaker than <span id="weak-th">-70</span> dBm is flagged</div>
            <div class="rssi-wrap" id="rssi-list"></div></div>
        </div>
        <div class="card chart-card full">
          <h3>Presence heat map &middot; live window</h3>
          <div class="sub" id="heat-sub">One row per container, newest on the right. Green = answering, red = not detected.</div>
          <canvas class="heat" id="heat"></canvas>
        </div>
      </div>
      <div class="card drawer" id="drawer">
        <h3>Container detail</h3>
        <div class="hint" id="dw-hint">Click any box in the bay plan to inspect it.</div>
        <div id="dw-body" style="display:none">
          <div class="l1" style="margin-top:10px"><span class="line-chip" id="dw-line">--</span></div>
          <div class="dw-no" id="dw-no">--</div>
          <div class="hint" id="dw-epc">--</div>
          <div class="dw-spark"><canvas id="dw-rssi"></canvas></div>
          <div class="dw-rows" id="dw-rows"></div>
          <div class="dw-acts">
            <button class="btn sm" onclick="openEditor()">&#9998; Edit manifest</button>
            <button class="btn ghost sm" id="dw-track" onclick="toggleTracking()">Discharge</button>
            <button class="btn ghost sm" onclick="ackForSelected()">&#10003; Acknowledge</button>
          </div>
        </div>
      </div>
    </div>
  </section>

  <!-- ================= TAB: MANIFEST ================= -->
  <section class="tabpanel" id="tab-manifest">
    <div class="panel-head">
      <div><h2>Container manifest</h2><p id="mf-sub">Every tag detected in the running inventory session, with its real container identity. Click a row to edit it. The records are deleted when the inventory is stopped.</p></div>
      <div class="dw-acts" style="margin:0">
        <a class="btn ghost sm" href="/api/rfid/export.csv">&#8681; Export CSV</a>
        <button class="btn ghost sm" onclick="resetRegistry()">Reset registry</button>
      </div>
    </div>
    <div class="card chart-card full" style="margin-top:0">
      <div class="toolbar">
        <div class="search">&#128269;<input id="mf-search" placeholder="Search container number, line, EPC, cargo, destination, bay..." oninput="renderManifest()"></div>
        <select id="mf-line" onchange="renderManifest()"><option value="">All lines</option></select>
        <div class="filter-pills" id="mf-filter">
          <button data-f="all" class="on">All</button>
          <button data-f="present">On board</button>
          <button data-f="missing">Missing</button>
          <button data-f="untracked">Discharged</button>
        </div>
        <select id="mf-sort" onchange="renderManifest()">
          <option value="slot">Sort: bay position</option>
          <option value="status">Sort: status first</option>
          <option value="line">Sort: shipping line</option>
          <option value="rssi">Sort: signal strength</option>
          <option value="reads">Sort: read count</option>
          <option value="seen">Sort: last seen</option>
        </select>
      </div>
      <div class="table-wrap"><table>
        <thead><tr>
          <th>Container</th><th>Shipping line</th><th>Status</th><th>Bay / row / tier</th><th>Cargo</th>
          <th class="r">Weight</th><th>Destination</th><th class="r">Signal</th><th class="r">Reads</th><th class="r">Last read</th><th>EPC</th>
        </tr></thead>
        <tbody id="mf-body"><tr><td colspan="11" class="empty">No tags seen yet - start the inventory on the Ship bay plan tab</td></tr></tbody>
      </table></div>
      <div class="legend" style="margin-top:12px"><span id="mf-count"></span></div>
    </div>
  </section>

  <!-- ================= TAB: READER & ALERTS ================= -->
  <section class="tabpanel" id="tab-reader">
    <div class="panel-head">
      <div><h2>RFID reader &amp; alert log</h2><p id="reader-sub">IDE3700 / Moduletech UHF reader on the crane ESP32</p></div>
      <div class="dw-acts" style="margin:0">
        <button class="btn ghost sm" onclick="rfAction('start')">&#9654; Start</button>
        <button class="btn ghost sm" onclick="rfAction('stop')">&#9632; Stop</button>
        <button class="btn ghost sm" onclick="rfAction('clear')">Clear tag table</button>
        <button class="btn sm" onclick="rfAction('reinit')">&#8635; Reinitialize</button>
      </div>
    </div>
    <div class="alerts-wrap" id="alerts-wrap"></div>

    <div class="card session-card" id="session-card">
      <div class="sc-main">
        <div class="sc-dot" id="sc-dot"></div>
        <div>
          <div class="sc-title" id="sc-title">--</div>
          <div class="sc-sub" id="sc-sub">--</div>
        </div>
      </div>
      <div class="sc-figs">
        <div><b class="num" id="sc-count">--</b><span>containers this session</span></div>
        <div><b class="num" id="sc-missnow">--</b><span>missing now</span></div>
        <div><b class="num" id="sc-missev">--</b><span>alarms this session</span></div>
        <div><b class="num" id="sc-elapsed">--</b><span>session length</span></div>
      </div>
      <button class="btn" id="sc-btn" onclick="toggleInventory()">&#9654; Start inventory</button>
    </div>

    <div class="reader-grid">
      <div class="card stat"><div class="k">Reader</div><div class="v" id="rd-init" style="font-size:18px">--</div><div class="s" id="rd-phase">firmware phase</div></div>
      <div class="card stat"><div class="k">Inventory</div><div class="v" id="rd-run" style="font-size:18px">--</div><div class="s" id="rd-uptime">ESP32 uptime</div></div>
      <div class="card stat"><div class="k">Antenna power</div><div class="v num" id="rd-power">--</div><div class="s" id="rd-ant">antenna</div></div>
      <div class="card stat"><div class="k">Unique tags</div><div class="v num" id="rd-unique">--</div><div class="s" id="rd-maxtags">reader table</div></div>
      <div class="card stat"><div class="k">Total reads</div><div class="v num" id="rd-reads">--</div><div class="s" id="rd-rate">reads / s</div></div>
      <div class="card stat"><div class="k">Frames decoded</div><div class="v num" id="rd-frames">--</div><div class="s">valid UART frames</div></div>
      <div class="card stat"><div class="k">CRC errors</div><div class="v num" id="rd-crc">--</div><div class="s" id="rd-invalid">invalid reports</div></div>
      <div class="card stat"><div class="k">Missing events</div><div class="v num" id="rd-missevents">--</div><div class="s">since counters were reset</div></div>
    </div>
    <div class="card chart-card full">
      <h3>Reader diagnostics</h3><div class="sub">Straight from the ESP32 - useful when a tag will not read</div>
      <div class="kv"><span>Startup tag check</span><b id="rd-power-sweep">--</b></div>
      <div class="kv"><span>Power range / selected</span><b id="rd-power-sweep-power">--</b></div>
      <div class="kv"><span>Tags found during check</span><b id="rd-power-sweep-tags">--</b></div>
      <div class="kv"><span>Check details</span><b id="rd-power-sweep-message">--</b></div>
      <div class="kv"><span>Last error</span><b id="rd-error">none</b></div>
      <div class="kv"><span>Last reply</span><b id="rd-reply">--</b></div>
      <div class="kv"><span>Last RX frame</span><b id="rd-frame" style="font-family:ui-monospace,Consolas,monospace;font-size:11px;max-width:60%;overflow-wrap:anywhere;text-align:right">--</b></div>
      <div class="kv"><span>ESP32 endpoint</span><b id="rd-esp">--</b></div>
      <div class="kv"><span>Missing confirmed after</span><b id="rd-missafter">--</b></div>
      <div class="kv"><span>Crane 2 motor</span><b id="rd-motor2">--</b></div>
      <div class="kv"><span>Last ESP32 reset</span><b id="rd-reset">--</b></div>
    </div>
    <div class="card chart-card full">
      <div class="history-head">
        <span class="what">Alert &amp; audit log</span>
        <div class="dw-acts" style="margin:0">
          <div class="filter-pills" id="ev-filter">
            <button data-f="all" class="on">All</button>
            <button data-f="session">This session</button>
            <button data-f="alert">Alarms</button>
            <button data-f="unacked">Unacknowledged</button>
          </div>
          <button class="btn sm" onclick="ackAll()">&#10003; Acknowledge all</button>
        </div>
      </div>
      <div class="sub">Every container that went missing, came back, was registered or edited - newest first.</div>
      <div id="ev-list"><div class="empty">No events yet</div></div>
    </div>
  </section>

  <!-- ================= TAB: CONTROL CENTER ================= -->
  <section class="tabpanel" id="tab-rfid-settings">
    <div class="panel-head"><div><h2>RFID Reader Settings</h2><p>Manual antenna power · no automatic sweep</p></div></div>
    <div class="card" style="padding:24px;max-width:750px">
      <div class="kv"><span>Applied reader power</span><b id="rp-active">--</b></div>
      <div class="kv"><span>Saved power</span><b id="rp-saved">--</b></div>
      <div class="kv"><span>Reader status</span><b id="rp-status">--</b></div>
      <p><label for="rp-input">Antenna power (dBm)</label></p>
      <input id="rp-input" type="number" min="20" max="30" step="0.01" value="24" oninput="rpDirty=true" style="padding:10px;width:120px">
      <button class="btn" onclick="saveReaderPower()">Set &amp; Save</button>
      <button class="btn" onclick="rpDirty=false;loadReaderPower()">Reset</button>
      <button class="btn" onclick="$('rp-input').value=24;rpDirty=true;saveReaderPower()">Default 24 dBm</button>
      <p id="rp-message" role="status"></p><p>Inventory pauses briefly while applying power. Use only power levels permitted for your reader, antenna and region.</p>
    </div>
  </section>
  <section class="tabpanel" id="tab-access">
    <div class="panel-head"><div><h2>Unauthorized Access</h2><p>Truck proximity vs. registered truck RFID · continuous 5-second verification</p></div></div>
    <div class="card" style="padding:24px">
      <h2 id="ac-status">WAITING</h2>
      <div class="kv"><span>Proximity sensor</span><b id="ac-sensor">--</b></div>
      <div class="kv"><span>Matching registered truck</span><b id="ac-tag">--</b></div>
      <div class="kv"><span>Unverified duration</span><b id="ac-time">--</b></div>
      <div class="kv"><span>Total incidents</span><b id="ac-count">--</b></div>
      <p>Register truck EPCs under Road Controls. Reader outages are shown as monitoring unavailable, not unauthorized access. This is an alert only, not a motor interlock.</p>
    </div>
    <div class="card" style="padding:24px;margin-top:16px"><h3>Incident history</h3><div style="overflow:auto"><table><thead><tr><th>Time</th><th>Duration</th><th>Incident</th></tr></thead><tbody id="ac-events"></tbody></table></div></div>
  </section>
  <section class="tabpanel" id="tab-control-center">
    <div class="panel-head"><div><h2>Control Center</h2><p>Motor PWM controls, standalone widget URLs, and iframe snippets for Cupola360 &amp; operator screens.</p></div></div>
    <div class="cc-pwm-grid">
      <div class="card cc-card"><h3>Crane 1 PWM control</h3><div class="sub">Starts directly at configured PWM (default 20%).</div><div class="sub">Configured: <b id="crane1-pwm-saved-center">--</b> &middot; Output: <b id="crane1-pwm-output-center">--</b></div><div class="field"><label for="crane1-pwm-input-center">PWM (%)</label><input id="crane1-pwm-input-center" type="number" min="1" max="100" step="1" value="20" oninput="editCrane1Pwm(this.value)"></div><div class="widget-card-actions"><button class="btn sm" id="crane1-pwm-set-center" onclick="saveCrane1Pwm()">Set</button><button class="btn ghost sm" id="crane1-pwm-reset-center" onclick="resetCrane1Pwm()">Reset</button><button class="btn ghost sm" id="crane1-pwm-default-center" onclick="defaultCrane1Pwm()">Default (20%)</button></div><div class="widget-card-actions"><button class="btn sm" onclick="crane1CenterMotor('move')">Crane 1 ON (timed)</button><button class="btn danger sm" onclick="crane1CenterMotor('stop')">Crane 1 OFF</button></div><div class="sub" id="crane1-center-command" role="status"></div><div class="sub" id="crane1-pwm-msg-center" role="status"></div></div>
      <div class="card cc-card"><h3>Crane 2 PWM control</h3><div class="sub">Adjust Crane 2 secondary motor PWM speed.</div><div class="sub">Configured: <b id="pwm-saved-center">--</b> &middot; Output: <b id="pwm-output-center">--</b></div><div class="field"><label for="pwm-input-center">PWM (%)</label><input id="pwm-input-center" type="number" min="1" max="100" step="1" value="20" oninput="editCranePwm(this.value)"></div><div class="widget-card-actions"><button class="btn sm" id="pwm-set-center" onclick="saveCranePwm()">Set</button><button class="btn ghost sm" id="pwm-reset-center" onclick="resetCranePwm()">Reset</button><button class="btn ghost sm" id="pwm-default-center" onclick="editCranePwm('20')">Default (20%)</button></div><div class="sub" id="pwm-msg-center" role="status"></div></div>
      <div class="card cc-card"><h3>Road motor PWM control</h3><div class="sub">Starts directly at configured PWM (default 20%).</div><div class="sub">Configured: <b id="road-pwm-saved-center">--</b> &middot; Output: <b id="road-pwm-output-center">--</b></div><div class="field"><label for="road-pwm-input-center">PWM (%)</label><input id="road-pwm-input-center" type="number" min="1" max="100" step="1" value="20" oninput="editRoadPwm(this.value)"></div><div class="widget-card-actions"><button class="btn sm" id="road-pwm-set-center" onclick="saveRoadPwm()">Set</button><button class="btn ghost sm" id="road-pwm-reset-center" onclick="resetRoadPwm()">Reset</button><button class="btn ghost sm" id="road-pwm-default-center" onclick="defaultRoadPwm()">Default (20%)</button></div><div class="widget-card-actions"><button class="btn sm" onclick="roadCenterMotor('on')">Road Motor ON</button><button class="btn danger sm" onclick="roadCenterMotor('off')">Road Motor OFF</button></div><div class="sub" id="road-center-command" role="status"></div><div class="sub" id="road-pwm-msg-center" role="status"></div></div>
    </div>
    <div class="card cc-card" style="margin-bottom:16px"><h3>Event data URL</h3><div class="sub">JSON feed for the latest RFID and road events.</div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center"><input class="widget-url" style="flex:1;min-width:240px" id="event-data-url" readonly><button class="btn sm" onclick="copyWidgetValue('event-data-url')">Copy event URL</button><a class="btn ghost sm" href="/display" target="_blank" rel="noopener" style="text-decoration:none">Open /display</a></div>
    </div>
    <div class="widget-center-grid" id="widget-center-grid"></div>
  </section>

  <footer>Live values refresh every second &middot; trends refresh every 15 seconds &middot; all data stored in sea_port.db</footer>
</div>

<!-- container editor -->
<div class="modal" id="editor" onclick="if(event.target===this)closeEditor()">
  <div class="sheet">
    <h3>Edit container manifest</h3>
    <div class="sub" id="ed-epc">EPC --</div>
    <div class="form-grid">
      <div class="field"><label>Shipping line</label><select id="ed-line"></select></div>
      <div class="field"><label>Container number</label><input id="ed-no" maxlength="20"></div>
      <div class="field"><label>Cargo</label><input id="ed-cargo" list="cargo-list" maxlength="40"><datalist id="cargo-list"></datalist></div>
      <div class="field"><label>Gross weight (t)</label><input id="ed-weight" type="number" step="0.1" min="0" max="40"></div>
      <div class="field"><label>Destination</label><input id="ed-dest" list="dest-list" maxlength="40"><datalist id="dest-list"></datalist></div>
      <div class="field"><label>ISO type</label><input id="ed-iso" list="iso-list" maxlength="8"><datalist id="iso-list"></datalist></div>
      <div class="field"><label>Seal</label><input id="ed-seal" maxlength="20"></div>
      <div class="field"><label>Bay / row / tier</label>
        <div style="display:flex;gap:6px">
          <input id="ed-bay" type="number" min="1" step="2" style="flex:1">
          <input id="ed-row" type="number" min="1" style="flex:1">
          <input id="ed-tier" type="number" min="1" style="flex:1">
        </div>
      </div>
    </div>
    <div class="modal-foot">
      <button class="btn ghost" onclick="closeEditor()">Cancel</button>
      <button class="btn" onclick="saveEditor()">Save manifest</button>
    </div>
  </div>
</div>
<div class="toast-host" id="toasts"></div>
<script>
const FONT = "-apple-system, Segoe UI, Roboto, sans-serif";
const C_DC = "#d97706", C_SV = "#7c3aed";
const C1 = { running: "#0f9d78", idle: "#f59e0b", off: "#94a3b8" };
const C1_LABEL = { running: "Running", idle: "Idle", off: "No supply" };
const PH = { home: "#e2e8f0", outbound: "#2563eb", return: "#0f9d78", stopped: "#dc2626" };
const PH_LABEL = { home: "At home", outbound: "Going out", return: "Coming back", stopped: "Stopped part-way" };
const HOIST = { up: "#0f9d78", stop: "#64748b", down: "#d97706" };
const RANGE_TEXT = { "1h": "last 1 hour", "6h": "last 6 hours", "24h": "last 24 hours", "7d": "last 7 days", "all": "all stored data" };
const METRICS = {
  voltage: { chip: "V", name: "Voltage", unit: "V", dec: 2, color: "#2563eb", bg: "#e8effd", field: "_voltage" },
  current: { chip: "A", name: "Current", unit: "mA", dec: 1, color: "#d97706", bg: "#fdf2e3", field: "_current_mA" },
  power:   { chip: "W", name: "Power", unit: "mW", dec: 0, color: "#0f9d78", bg: "#e7f7f1", field: "_power_mW" },
};
let CFG = {};
const SPARK_LEN = 60;
const live = {};
let lastSeen = null, D = null, currentRange = "1h", rows = [], cycles = [], scans = [];
let activeTab = "overview";

// ---------- helpers ----------
const $ = id => document.getElementById(id);
function setText(id, v) { const el = $(id); if (el) el.textContent = v; }
function isNum(v) { return v !== null && v !== undefined && v !== "" && !isNaN(v); }
function fmt(v, d) { return isNum(v) ? Number(v).toFixed(d) : "--"; }
function fmtU(v, d, u) { return isNum(v) ? Number(v).toFixed(d) + " " + u : "--"; }
function axis(v, d) { const s = v.toFixed(d || 0); return Number(s) === 0 ? (0).toFixed(d || 0) : s; }
function avg(a) { return a.length ? a.reduce((s, v) => s + v, 0) / a.length : null; }
function setTag(id, text, cls) { const el = $(id); if (!el) return; el.textContent = text; el.className = "tag " + (cls || ""); }
function esc(s) { return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
function fmtClock(s) {
  if (!isNum(s) || s < 0) return "--";
  s = Math.floor(s);
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60), x = s % 60, p = n => String(n).padStart(2, "0");
  if (d) return d + "d " + p(h) + "h";
  if (h) return h + "h " + p(m) + "m";
  if (m) return m + "m " + p(x) + "s";
  return x + "s";
}
function mmss(s) { s = Math.max(0, Math.round(s || 0)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); }
function fmtEnergy(mWh) { return !isNum(mWh) ? "--" : mWh >= 1000 ? (mWh / 1000).toFixed(2) + " Wh" : mWh.toFixed(1) + " mWh"; }
function fmtAgo(s) { return !isNum(s) ? "never" : s < 2 ? "just now" : s < 60 ? Math.round(s) + " s ago" : s < 3600 ? Math.round(s / 60) + " min ago" : fmtClock(s) + " ago"; }
function fmtLabel(ts) {
  const d = new Date(ts * 1000), t = d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  return (currentRange === "7d" || currentRange === "all") ? d.toLocaleDateString(undefined, { month: "short", day: "numeric" }) + " " + t : t;
}
function stepSeconds(r) { const n = r.length; return n > 1 ? (r[n - 1].ts - r[0].ts) / (n - 1) : 2; }
function classifyDC(r) {
  if (!isNum(r.dc_voltage) || r.dc_voltage < (CFG.dc_voltage_present_V ?? 1)) return "off";
  if (isNum(r.dc_current_mA) && Math.abs(r.dc_current_mA) > (CFG.dc_run_current_mA ?? 20)) return "running";
  return "idle";
}
function countBy(list, fn, keys) { const c = {}; keys.forEach(k => c[k] = 0); list.forEach(r => { const k = fn(r); if (c[k] !== undefined) c[k]++; }); return c; }

// ---------- road controls and truck RFID attendance ----------
let ROAD = null;
let roadPauseDeadlineMs = 0;
async function loadRoad() {
  try {
    const r = await fetch("/api/road", { cache: "no-store" });
    ROAD = await r.json();
    if (!r.ok) throw new Error(ROAD.error || ("HTTP " + r.status));
    if (ROAD.connected) {
      Object.entries(METRICS).forEach(([metric, M]) => {
        const value = ROAD["road" + M.field];
        pushLive("road" + M.field, metric === "current" && isNum(value) ? Math.abs(value) : value);
      });
    }
    roadPauseDeadlineMs = ROAD.sensor_paused
      ? Date.now() + Math.max(0, Number(ROAD.sensor_pause_remaining_s) || 0) * 1000
      : 0;
    if (activeTab === "road") renderRoad();
  } catch (e) {
    setText("road-esp-state", "Status unavailable");
    setText("road-reader-state", "Status unavailable");
    $("road-motor-on").disabled = false;
  }
}
async function roadCenterMotor(action) {
  setText("road-center-command", "Sending command…");
  try {
    const r=await fetch("/api/road/motor", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action})});
    const b=await r.json(); if(!r.ok) throw Error(b.error||("HTTP "+r.status));
    setText("road-center-command", "ESP32 confirmed: "+(b.motorA_dir||action));
    await refresh();
  } catch(e) {setText("road-center-command", e.message);}
}
async function roadMotor(action) {
  setText("road-command-feedback", "Sending " + action.toUpperCase() + " to ESP32…");
  try {
    const r = await fetch("/api/road/motor", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action })
    });
    const b = await r.json();
    if (!r.ok) throw new Error(b.error || ("HTTP " + r.status));
    setText("road-command-feedback", "ESP32 confirmed: " + (b.motorA_dir || action));
    await loadRoad();
  } catch (e) { setText("road-command-feedback", "Command failed: " + e.message); console.warn("Road motor command failed", e); }
}
async function saveRoadTruck(event) {
  event.preventDefault();
  try {
    const r = await fetch("/api/road/trucks", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: $("road-truck-name").value, tag_id: $("road-truck-tag").value })
    });
    const b = await r.json();
    if (!r.ok) throw new Error(b.error || ("HTTP " + r.status));
    $("road-truck-name").value = "";
    $("road-truck-tag").value = "";
    toast("Truck saved", b.name + " is now tracked", "good");
    await loadRoad();
  } catch (e) { toast("Could not save truck", String(e), "bad"); }
}
async function deleteRoadTruck(id) {
  if (!confirm("Stop tracking this truck? Existing attendance history will remain.")) return;
  try {
    const r = await fetch("/api/road/trucks/" + encodeURIComponent(id), { method: "DELETE" });
    const b = await r.json();
    if (!r.ok) throw new Error(b.error || ("HTTP " + r.status));
    await loadRoad();
  } catch (e) { toast("Could not remove truck", String(e), "bad"); }
}
function renderRoad() {
  if (!ROAD) return;
  syncRoadPwm(ROAD);
  const online = !!ROAD.connected, running = ROAD.motor_dir && ROAD.motor_dir !== "stop";
  renderTiles("road");
  Object.keys(METRICS).forEach(m => {
    const M = METRICS[m], value = ROAD["road" + M.field];
    setText("v-road-" + m, fmt(m === "current" && isNum(value) ? Math.abs(value) : value, M.dec));
  });
  if (ROAD.ina_road_ok !== true) {
    setTag("tag-road-voltage", "no sensor", "mute");
    setTag("tag-road-current", "no sensor", "mute");
    setTag("tag-road-power", "no sensor", "mute");
  } else {
    setTag("tag-road-voltage", "live", "ok");
    const currentHigh = isNum(ROAD.road_current_mA) &&
      Math.abs(ROAD.road_current_mA) > Number(ROAD.road_current_threshold_mA || 2000);
    setTag("tag-road-current", currentHigh ? "above monitor threshold" : "trip " +
      fmt(ROAD.road_current_threshold_mA, 0) + " mA", currentHigh ? "danger" : "ok");
    setTag("tag-road-power", "live", "ok");
  }
  updateRoadMotorDisplay(online, running);
  setText("road-esp-state", online ? "Connected" : "Offline");
  setText("road-motor-direction", running ? String(ROAD.motor_dir).toUpperCase() : "STOPPED");
  if (!online) {
    setText("road-driver-safety", "Road motor command unavailable: ESP32 is offline.");
    $("road-driver-safety").className = "motor2-safety blocked";
  } else if (ROAD.sensor_paused) {
    setText("road-driver-safety", "Motor paused by the GPIO 13 detection sensor.");
    $("road-driver-safety").className = "motor2-safety blocked";
  } else {
    setText("road-driver-safety", "INA219 0x44 is required for road motor operation; overload stops the motor.");
    $("road-driver-safety").className = "motor2-safety ready";
  }
  setText("road-reverse-trips", fmt(ROAD.road_reverse_trips, 0));
  $("road-motor-on").disabled = false;
  $("road-motor-off").disabled = false;

  const trucks = ROAD.trucks || [];
  $("road-trucks-body").innerHTML = trucks.length ? trucks.map(t => {
    const status = t.state === "detected" ? "present" : t.state === "undetected" ? "missing" : "unknown";
    return "<tr><td>" + esc(t.name) + "</td><td class='num'>" + esc(t.tag_id) + "</td><td><span class='st " + status + "'>" +
      esc(t.state.toUpperCase()) + "</span></td><td>" +
      (t.last_transition_ts ? new Date(t.last_transition_ts * 1000).toLocaleString() : "No reads yet") +
      "</td><td><button class='btn ghost sm' onclick='deleteRoadTruck(" + Number(t.id) + ")'>Remove</button></td></tr>";
  }).join("") : '<tr><td colspan="5" class="empty">No truck tags configured</td></tr>';

  const events = ROAD.events || [];
  setText("road-reader-state", ROAD.reader_online ? "RFID ACTIVE" : "RFID NOT SCANNING");
  $("road-reader-state").className = "st " + (ROAD.reader_online ? "present" : "unknown");
  $("road-events-body").innerHTML = events.length ? events.map(e => {
    const detected = e.event === "detected";
    return "<tr><td>" + new Date(e.ts * 1000).toLocaleString() + "</td><td>" + esc(e.truck_name) +
      "</td><td class='num'>" + esc(e.tag_id) + "</td><td><span class='tag " + (detected ? "ok" : "warn") + "'>" +
      (detected ? "Detected" : "Undetected") + "</span></td><td class='r num'>" +
      (isNum(e.rssi) ? e.rssi + " dBm" : "--") + "</td></tr>";
  }).join("") : '<tr><td colspan="5" class="empty">No RFID transitions recorded yet</td></tr>';
}
function updateRoadMotorDisplay(online, running) {
  const remaining = ROAD && ROAD.sensor_paused
    ? Math.max(0, Math.ceil((roadPauseDeadlineMs - Date.now()) / 1000))
    : 0;
  setText("road-motor-state", !online ? "ESP32 offline" :
    ROAD.sensor_paused ? "PAUSED · " + remaining + " s" :
    running ? "RUNNING · " + String(ROAD.motor_dir || "").toUpperCase() : "STOPPED");
  setText("road-sensor-state", !online ? "Offline" :
    ROAD.sensor_paused ? "Object detected · resumes in " + remaining + " s" :
    ROAD.sensor_detected ? "Object detected" : "Clear");
}
setInterval(() => { if (activeTab === "road") loadRoad(); }, 1000);
setInterval(() => {
  if (activeTab === "road" && ROAD) {
    updateRoadMotorDisplay(!!ROAD.connected, !!ROAD.motor_dir && ROAD.motor_dir !== "stop");
  }
}, 250);

// ---------- standalone widget catalog ----------
const widgetCatalog = [
  {id:"ctl-crane1",title:"Crane 1 trolley control",desc:"Compact ON/OFF control for Crane 1.",path:"/widget/control?motor=dc",height:225},
  {id:"ctl-crane2",title:"Crane 2 motor control",desc:"Compact ON/OFF control for Crane 2.",path:"/widget/control?motor=motor2",height:225},
  {id:"ctl-road",title:"Road motor control",desc:"ON/OFF control with the road object-sensor interlock.",path:"/widget/control?motor=road",height:225},
  {id:"ctl-all",title:"All motor controls",desc:"Crane 1, Crane 2 and road motor controls together.",path:"/widget/control?motor=all&layout=row",height:225},
  {id:"sens-crane1",title:"Crane 1 sensor widget",desc:"Voltage, current, power and trolley cycle values.",path:"/widget/sensors?channel=dc&show=voltage,current,power,run,idle,util,cycles,phase,energy",height:125},
  {id:"sens-crane2",title:"Crane 2 sensor widget",desc:"Crane 2 INA219 values and motor state.",path:"/widget/sensors?channel=motor2&show=voltage,current,power,energy,motor2_state,motor2_speed",height:125},
  {id:"sens-road",title:"Road motor sensor widget",desc:"Road motor INA219 readings and object sensor state.",path:"/widget/sensors?channel=road&show=voltage,current,power,road_state,road_sensor",height:125},
  {id:"sens-all",title:"All sensor values",desc:"Inline sensor readings for both cranes and the road motor.",path:"/widget/sensors?channel=all&show=voltage,current,power,energy,run,idle,util,cycles,phase,motor2_state,motor2_speed,road_state,road_sensor&arrange=row&layout=inline",height:145},
  {id:"trolley",title:"Trolley ultrasonic reading",desc:"Live trolley distance from the ultrasonic sensor.",path:"/widget/trolley",height:105},
  {id:"reader",title:"RFID reader status",desc:"Reader state and live present/missing container counts.",path:"/widget/reader",height:105},
  {id:"events",title:"Recent RFID events",desc:"Compact card of the latest reader events.",path:"/widget/events",height:155},
  {id:"event-tag-468033",title:"RFID tag 468033 events",desc:"Separate live event card filtered to tag ID 468033.",path:"/widget/events?tag=468033",height:155},
];
function widgetAbsolutePath(path){return location.origin+path;}
function renderControlCenter(){
  const host=$("widget-center-grid");if(!host)return;
  $("event-data-url").value=widgetAbsolutePath("/api/rfid/events?limit=20");
  host.innerHTML=widgetCatalog.map(w=>{
    const url=widgetAbsolutePath(w.path);
    const iframe='<iframe src="'+url+'" title="'+w.title+'" width="310" height="'+w.height+'" style="border:0;background:transparent" loading="lazy"></iframe>';
    return '<article class="card widget-center-card"><h3>'+esc(w.title)+'</h3><p>'+esc(w.desc)+'</p>'+ 
      '<input class="widget-url" id="url-'+w.id+'" value="'+esc(url)+'" readonly>'+ 
      '<textarea class="widget-embed" id="embed-'+w.id+'" readonly>'+esc(iframe)+'</textarea>'+ 
      '<div class="widget-card-actions"><button class="btn sm" data-copy="url-'+w.id+'">Copy URL</button>'+ 
      '<button class="btn ghost sm" data-copy="embed-'+w.id+'">Copy iframe</button>'+ 
      '<button class="btn ghost sm" data-preview="preview-'+w.id+'" data-src="'+esc(url)+'">Preview</button></div>'+ 
      '<iframe class="widget-preview" id="preview-'+w.id+'" title="'+esc(w.title)+' preview" height="'+w.height+'" hidden loading="lazy"></iframe></article>';
  }).join("");
  host.onclick=e=>{
    const copy=e.target.closest("[data-copy]");
    if(copy)copyWidgetValue(copy.dataset.copy);
    const preview=e.target.closest("[data-preview]");
    if(preview)toggleWidgetPreview(preview.dataset.preview,preview.dataset.src);
  };
}
async function copyWidgetValue(id){
  const field=$(id);if(!field)return;
  try{await navigator.clipboard.writeText(field.value);toast("Copied","Widget link or embed code copied.","good");}
  catch(_e){field.focus();field.select();document.execCommand("copy");toast("Copied","Widget link or embed code copied.","good");}
}
function toggleWidgetPreview(id,url){
  const frame=$(id);if(!frame)return;
  frame.hidden=!frame.hidden;
  if(!frame.hidden)frame.src=url;
  else frame.removeAttribute("src");
}

// ---------- tabs ----------
const TAB_RENDER = {
  overview: () => renderLive(),
  crane1: () => { renderLive(); renderMove(D || {}); },
  crane2: () => { renderLive(); if (D) renderMotor2(D); },
  road: () => { loadRoad(); renderRoad(); },
  trends: () => renderHistory(),
  ship: () => renderRfid(true),
  manifest: () => renderManifest(),
  reader: () => { renderReader(); loadEvents(); },
  "rfid-settings": () => loadReaderPower(),
  access: () => loadAccess(),
  "control-center": () => { renderControlCenter(); resetRoadPwm(); resetCrane1Pwm(); },
};
let rpDirty=false, rpBusy=false;
async function loadReaderPower(){
  if(rpBusy)return;
  try{const r=await fetch('/api/rfid/settings',{cache:'no-store'}),d=await r.json();if(!r.ok)throw Error(d.error||'Unavailable');
    setText('rp-active',d.initialized?(d.power_cdbm/100).toFixed(2)+' dBm':'Unavailable');
    setText('rp-saved',Number.isFinite(d.configured_power_cdbm)?(d.configured_power_cdbm/100).toFixed(2)+' dBm':'Unsupported firmware');
    setText('rp-status',d.power_pending?'APPLYING':d.running?'SCANNING':d.initialized?'READY':'NOT READY');
    if(!rpDirty&&Number.isFinite(d.configured_power_cdbm))$('rp-input').value=(d.configured_power_cdbm/100).toFixed(2);
    setText('rp-message',d.power_result||'');
  }catch(e){setText('rp-status','UNAVAILABLE');setText('rp-message',e.message);}
}
async function saveReaderPower(){
 if(rpBusy)return;const n=Number($('rp-input').value);if(!Number.isFinite(n)||n<20||n>30){setText('rp-message','Enter 20–30 dBm');return;}
 rpBusy=true;try{const r=await fetch('/api/rfid/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cdbm:Math.round(n*100)})}),d=await r.json();if(!r.ok)throw Error(d.error||'Rejected');rpDirty=false;setText('rp-message','Queued — waiting for reader acknowledgement');}catch(e){setText('rp-message',e.message);}finally{rpBusy=false;}
}
async function loadAccess(){try{const r=await fetch('/api/access',{cache:'no-store'});if(!r.ok)throw Error();const d=await r.json(),s=d.state;
 setText('ac-status',s.status);$('ac-status').style.color=s.status==='UNAUTHORIZED ACCESS'?'#dc2626':s.status==='AUTHORIZED TAG PRESENT'?'#0f9d78':'#64748b';
 setText('ac-sensor',s.sensor===true?'DETECTED':s.sensor===false?'CLEAR':'UNKNOWN');setText('ac-tag',s.matched.join(', ')||'None');setText('ac-time',s.elapsed_s.toFixed(1)+' s');setText('ac-count',d.total);
 $('ac-events').innerHTML=d.events.map(e=>'<tr><td>'+esc(new Date(e.ts*1000).toLocaleString())+'</td><td>'+esc(e.elapsed_s.toFixed(1))+' s</td><td>'+esc(e.detail)+'</td></tr>').join('')||'<tr><td colspan="3">No incidents recorded</td></tr>';
 }catch(e){setText('ac-status','MONITORING UNAVAILABLE');}}

function showTab(name) {
  if (!TAB_RENDER[name]) name = "overview";
  activeTab = name;
  document.querySelectorAll(".tabpanel").forEach(p => p.classList.toggle("on", p.id === "tab-" + name));
  document.querySelectorAll("#tabbar button").forEach(b => b.classList.toggle("on", b.dataset.tab === name));
  if (location.hash !== "#" + name) history.replaceState(null, "", "#" + name);
  window.scrollTo({ top: 0, behavior: "smooth" });
  try { TAB_RENDER[name](); } catch (e) { console.error("tab render failed", e); }
}

// ---------- toasts ----------
function toast(title, body, kind) {
  const host = $("toasts"), el = document.createElement("div");
  el.className = "toast " + (kind || "");
  el.innerHTML = "<b>" + esc(title) + "</b>" + esc(body || "");
  host.appendChild(el);
  setTimeout(() => el.remove(), 6000);
}

// ---------- siren ----------
let soundOn = localStorage.getItem("seaport_siren") !== "0";
let audioCtx = null, sirenTimer = null, audioPrimed = false;
function primeAudio() {
  if (audioPrimed) return;
  try {
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    audioPrimed = true;
  } catch (e) { audioPrimed = false; }
}
document.addEventListener("click", primeAudio, { once: true });
document.addEventListener("keydown", primeAudio, { once: true });
function beep(freq, dur, gainTo) {
  if (!audioCtx) return;
  if (audioCtx.state === "suspended") audioCtx.resume();
  const o = audioCtx.createOscillator(), g = audioCtx.createGain();
  o.type = "square"; o.frequency.value = freq;
  g.gain.setValueAtTime(0.0001, audioCtx.currentTime);
  g.gain.exponentialRampToValueAtTime(gainTo || 0.16, audioCtx.currentTime + 0.02);
  g.gain.exponentialRampToValueAtTime(0.0001, audioCtx.currentTime + dur);
  o.connect(g); g.connect(audioCtx.destination);
  o.start(); o.stop(audioCtx.currentTime + dur + 0.02);
}
function sirenSweep() { beep(880, 0.22); setTimeout(() => beep(620, 0.26), 240); }
function setSiren(active) {
  if (active && soundOn) {
    if (!sirenTimer) { sirenSweep(); sirenTimer = setInterval(sirenSweep, 1800); }
  } else if (sirenTimer) { clearInterval(sirenTimer); sirenTimer = null; }
}
function toggleSound() {
  soundOn = !soundOn;
  localStorage.setItem("seaport_siren", soundOn ? "1" : "0");
  paintSoundBtn();
  if (!soundOn) setSiren(false);
  else { primeAudio(); beep(760, 0.12); }
}
function paintSoundBtn() {
  const b = $("sound-btn");
  b.classList.toggle("on", soundOn);
  b.firstChild.nodeValue = soundOn ? "🔊 " : "🔇 ";
  setText("sound-label", soundOn ? "Siren on" : "Siren muted");
}

// ---------- canvas ----------
function prep(id) {
  const c = $(id); if (!c) return null;
  const w = c.clientWidth, h = c.clientHeight; if (!w || !h) return null;
  const dpr = window.devicePixelRatio || 1;
  c.width = Math.round(w * dpr); c.height = Math.round(h * dpr);
  const ctx = c.getContext("2d"); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, w, h);
  return { ctx, w, h };
}
function emptyMsg(p, msg) { p.ctx.fillStyle = "#98a2b3"; p.ctx.font = "12px " + FONT; p.ctx.textAlign = "center"; p.ctx.fillText(msg, p.w / 2, p.h / 2); }

function drawSparkline(id, values, color) {
  const p = prep(id); if (!p) return; const { ctx, w, h } = p;
  const vals = values.filter(isNum);
  if (vals.length < 2) { ctx.strokeStyle = "#e3e8ef"; ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(0, h / 2); ctx.lineTo(w, h / 2); ctx.stroke(); ctx.setLineDash([]); return; }
  let mn = Math.min(...vals), mx = Math.max(...vals); if (mx - mn < 1e-9) { mn -= 1; mx += 1; }
  const n = vals.length, X = i => 2 + (w - 8) * i / (n - 1), Y = v => h - 5 - (v - mn) / (mx - mn) * (h - 10);
  const g = ctx.createLinearGradient(0, 0, 0, h); g.addColorStop(0, color + "40"); g.addColorStop(1, color + "00");
  const path = () => { ctx.beginPath(); vals.forEach((v, i) => i ? ctx.lineTo(X(i), Y(v)) : ctx.moveTo(X(i), Y(v))); };
  path(); ctx.lineTo(X(n - 1), h); ctx.lineTo(X(0), h); ctx.closePath(); ctx.fillStyle = g; ctx.fill();
  path(); ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.lineJoin = "round"; ctx.stroke();
  ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(X(n - 1), Y(vals[n - 1]), 3.5, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
}
function drawRing(id, pct, color, center, sub) {
  const p = prep(id); if (!p) return; const { ctx, w, h } = p;
  const cx = w / 2, cy = h / 2, r = Math.min(w, h) / 2 - 7;
  ctx.lineWidth = 9; ctx.lineCap = "round"; ctx.strokeStyle = "#1e293b"; ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.stroke();
  const f = Math.max(0, Math.min(1, (pct || 0) / 100));
  if (f > 0) { ctx.strokeStyle = color; ctx.beginPath(); ctx.arc(cx, cy, r, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * f); ctx.stroke(); }
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.fillStyle = "#f1f5f9"; ctx.font = "700 21px " + FONT; ctx.fillText(center, cx, cy - 4);
  ctx.fillStyle = "#94a3b8"; ctx.font = "10px " + FONT; ctx.fillText(sub, cx, cy + 14); ctx.textBaseline = "alphabetic";
}
function drawDonut(id, parts) {
  const p = prep(id); if (!p) return; const { ctx, w, h } = p;
  const total = parts.reduce((s, x) => s + x.value, 0); if (!total) { emptyMsg(p, "No data"); return; }
  const cx = w / 2, cy = h / 2, r = Math.min(w, h) / 2 - 4; let a = -Math.PI / 2;
  parts.forEach(pt => { if (!pt.value) return; const a2 = a + pt.value / total * Math.PI * 2; ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, r, a, a2); ctx.closePath(); ctx.fillStyle = pt.color; ctx.fill(); a = a2; });
  ctx.globalCompositeOperation = "destination-out"; ctx.beginPath(); ctx.arc(cx, cy, r * 0.62, 0, Math.PI * 2); ctx.fill(); ctx.globalCompositeOperation = "source-over";
  const top = parts.slice().sort((x, y) => y.value - x.value)[0];
  ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillStyle = "#f1f5f9"; ctx.font = "700 18px " + FONT;
  ctx.fillText(Math.round(top.value / total * 100) + "%", cx, cy - 7); ctx.fillStyle = "#94a3b8"; ctx.font = "11px " + FONT; ctx.fillText(top.label, cx, cy + 11); ctx.textBaseline = "alphabetic";
}
function donutLegend(id, parts, fmtVal) {
  const total = parts.reduce((s, x) => s + x.value, 0);
  $(id).innerHTML = parts.map(pt => '<div class="row"><span><i style="background:' + pt.color + '"></i>' + esc(pt.label) + '</span><span><b>' +
    (total ? Math.round(pt.value / total * 100) : 0) + '%</b> &middot; ' + fmtVal(pt.value) + '</span></div>').join("");
}
function drawHistogram(id, values, bins, color, unit) {
  const p = prep(id); if (!p) return; const { ctx, w, h } = p;
  const vals = values.filter(isNum).map(Math.abs); if (vals.length < 2) { emptyMsg(p, "Not enough readings yet"); return; }
  let mn = Math.min(...vals), mx = Math.max(...vals); if (mx - mn < 1e-9) { mn = Math.max(0, mn - 1); mx += 1; }
  const counts = new Array(bins).fill(0);
  vals.forEach(v => counts[Math.max(0, Math.min(bins - 1, Math.floor((v - mn) / (mx - mn) * bins)))]++);
  const cmax = Math.max(...counts), padB = 24, plotH = h - padB - 10, bw = w / bins;
  counts.forEach((c, i) => { const bh = c / cmax * plotH; if (bh < 1) return; ctx.globalAlpha = 0.45 + 0.55 * c / cmax; ctx.fillStyle = color; ctx.beginPath(); ctx.roundRect(i * bw + 2, h - padB - bh, Math.max(2, bw - 4), bh, [4, 4, 0, 0]); ctx.fill(); });
  ctx.globalAlpha = 1; ctx.strokeStyle = "#263449"; ctx.beginPath(); ctx.moveTo(0, h - padB + 0.5); ctx.lineTo(w, h - padB + 0.5); ctx.stroke();
  ctx.fillStyle = "#e2e8f0"; ctx.font = "bold 12px 'JetBrains Mono', monospace"; ctx.textAlign = "left"; ctx.fillText(mn.toFixed(0) + " " + unit, 2, h - 6);
  ctx.textAlign = "right"; ctx.fillText(mx.toFixed(0) + " " + unit, w - 2, h - 6); ctx.textAlign = "center"; ctx.fillStyle = "#94a3b8"; ctx.fillText(vals.length + " pts", w / 2, h - 6);
}
function fmtTrendTs(ts, span) {
  const dt = new Date(ts * 1000);
  if (span > 2 * 86400) return dt.toLocaleDateString([], { month: "short", day: "numeric" });
  if (span > 12 * 3600) return dt.toLocaleDateString([], { month: "short", day: "numeric" }) + " " + dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}
function drawLine(id, list, key, o) {
  const p = prep(id); if (!p) return; const { ctx, w, h } = p;
  const pts = list.filter(r => isNum(r[key]) && isNum(r.ts)).map(r => ({ ts: Number(r.ts), v: Number(r[key]) }));
  if (!pts.length) { emptyMsg(p, o.emptyMsg || "No readings in this range"); return; }
  const vals = pts.map(x => x.v);
  let mn, mx;
  if (isNum(o.fmin)) { mn = o.fmin; mx = o.fmax; }
  else { mn = Math.min(...vals, isNum(o.low) ? o.low : Infinity); mx = Math.max(...vals, isNum(o.high) ? o.high : -Infinity); const pad = (mx - mn) * 0.1 || 1; mn -= pad; mx += pad; }
  const padL = 46, padR = 12, padT = 12, padB = 24, pw = w - padL - padR, ph = h - padT - padB;
  const t0 = pts[0].ts, t1 = pts[pts.length - 1].ts, span = Math.max(1, t1 - t0);
  const X = ts => padL + (pts.length <= 1 ? pw / 2 : pw * (ts - t0) / span);
  const Y = v => padT + ph - (v - mn) / (mx - mn) * ph;
  ctx.font = "bold 12px 'JetBrains Mono', monospace";
  if (isNum(o.low)) {
    ctx.fillStyle = "rgba(0, 245, 160, 0.12)"; ctx.fillRect(padL, Y(o.high), pw, Y(o.low) - Y(o.high));
    ctx.strokeStyle = "rgba(0, 245, 160, 0.65)"; ctx.setLineDash([4, 3]);
    [o.high, o.low].forEach(v => { ctx.beginPath(); ctx.moveTo(padL, Y(v)); ctx.lineTo(padL + pw, Y(v)); ctx.stroke(); }); ctx.setLineDash([]);
    ctx.fillStyle = "#00f5a0"; ctx.textAlign = "right"; ctx.fillText(o.high.toFixed(1), padL - 6, Y(o.high) + 4); ctx.fillText(o.low.toFixed(1), padL - 6, Y(o.low) + 4);
    if (Y(o.low) < padT + ph - 14) { ctx.fillStyle = "#cbd5e1"; ctx.fillText(axis(Math.max(0, mn), 1), padL - 6, padT + ph); }
  } else {
    ctx.strokeStyle = "rgba(255,255,255,0.10)"; ctx.fillStyle = "#cbd5e1"; ctx.textAlign = "right";
    for (let g = 0; g <= 3; g++) { const v = mn + (mx - mn) * g / 3, y = Y(v); ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + pw, y); ctx.stroke(); ctx.fillText(axis(v, o.dec) + (o.unit || ""), padL - 6, y + 4); }
  }
  const trace = () => {
    ctx.beginPath();
    pts.forEach((pt, i) => {
      if (i === 0) ctx.moveTo(X(pt.ts), Y(pt.v));
      else if (o.step) { ctx.lineTo(X(pt.ts), Y(pts[i - 1].v)); ctx.lineTo(X(pt.ts), Y(pt.v)); }
      else ctx.lineTo(X(pt.ts), Y(pt.v));
    });
  };
  if (o.fill) {
    trace(); ctx.lineTo(X(t1), padT + ph); ctx.lineTo(X(t0), padT + ph); ctx.closePath();
    ctx.fillStyle = o.color + "2b"; ctx.fill();
  }
  trace();
  ctx.strokeStyle = o.color; ctx.lineWidth = 2.4; ctx.lineJoin = o.step ? "miter" : "round"; ctx.stroke();
  if (isNum(o.low)) { ctx.fillStyle = "#ff2a5f"; pts.forEach(pt => { if ((pt.v < o.low || pt.v > o.high) && !(isNum(o.ignoreBelow) && pt.v < o.ignoreBelow)) { ctx.beginPath(); ctx.arc(X(pt.ts), Y(pt.v), 2.5, 0, Math.PI * 2); ctx.fill(); } }); }
  ctx.fillStyle = "#ffffff"; ctx.font = "bold 11px 'JetBrains Mono', monospace";
  ctx.textAlign = "left"; ctx.fillText(fmtTrendTs(t0, span), padL, h - 5);
  ctx.textAlign = "right"; ctx.fillText(fmtTrendTs(t1, span), padL + pw, h - 5);
}
function drawCycleBars(id, list) {
  const p = prep(id); if (!p) return; const { ctx, w, h } = p;
  const items = list.slice().reverse().filter(c => isNum(c.avg_current_mA));
  if (!items.length) { emptyMsg(p, "No move cycles in this range"); return; }
  const max = Math.max(1, ...items.map(c => Math.max(c.avg_current_mA, c.peak_current_mA || 0)));
  const padL = 44, padB = 24, padT = 10, pw = w - padL - 8, ph = h - padB - padT, slot = pw / items.length, bw = Math.max(4, Math.min(30, slot * 0.62));
  ctx.strokeStyle = "rgba(255,255,255,0.10)"; ctx.fillStyle = "#cbd5e1"; ctx.font = "bold 12px 'JetBrains Mono', monospace"; ctx.textAlign = "right";
  for (let g = 0; g <= 3; g++) { const v = max * g / 3, y = padT + ph - v / max * ph; ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - 8, y); ctx.stroke(); ctx.fillText(v.toFixed(0), padL - 6, y + 4); }
  items.forEach((c, i) => {
    const cx = padL + slot * i + slot / 2, bh = c.avg_current_mA / max * ph;
    ctx.fillStyle = c.result === "completed" ? "#00f5a0" : "#ff2a5f"; ctx.globalAlpha = c.result === "completed" ? 0.92 : 0.78;
    ctx.beginPath(); ctx.roundRect(cx - bw / 2, padT + ph - bh, bw, Math.max(2, bh), [4, 4, 0, 0]); ctx.fill(); ctx.globalAlpha = 1;
    if (isNum(c.peak_current_mA)) { const py = padT + ph - c.peak_current_mA / max * ph; ctx.strokeStyle = "#ffbe0b"; ctx.lineWidth = 1.8; ctx.setLineDash([3, 2]); ctx.beginPath(); ctx.moveTo(cx - bw / 2 - 2, py); ctx.lineTo(cx + bw / 2 + 2, py); ctx.stroke(); ctx.setLineDash([]); }
  });
  ctx.fillStyle = "#ffffff"; ctx.font = "bold 11px 'JetBrains Mono', monospace";
  ctx.textAlign = "left"; ctx.fillText(fmtLabel(items[0].started_ts), padL, h - 5);
  ctx.textAlign = "right"; ctx.fillText(fmtLabel(items[items.length - 1].started_ts), w - 8, h - 5);
}
function drawHistoryChart(list) {
  const p = prep("history-chart"); if (!p) return; const { ctx, w, h } = p;
  const pts = list.filter(r => isNum(r.ts) && (isNum(r.dc_current_mA) || isNum(r.sv_current_mA)));
  if (!pts.length) { emptyMsg(p, "No readings in this range yet"); return; }
  const padL = 50, padR = 12, padT = 12, padB = 26, pw = w - padL - padR, ph = h - padT - padB;
  const t0 = Number(pts[0].ts), t1 = Number(pts[pts.length - 1].ts), span = Math.max(1, t1 - t0);
  const all = pts.flatMap(r => [r.dc_current_mA, r.sv_current_mA]).filter(isNum);
  let mn = Math.min(0, ...all), mx = Math.max(...all); if (mx - mn < 1e-6) mx = mn + 1;
  const X = ts => padL + (pts.length <= 1 ? pw / 2 : pw * (ts - t0) / span), Y = v => padT + ph - (v - mn) / (mx - mn) * ph;
  pts.forEach((r, i) => {
    if (!["outbound", "dwell", "return"].includes(r.dc_phase)) return;
    const x0 = X(i > 0 ? (Number(pts[i - 1].ts) + Number(r.ts)) / 2 : Number(r.ts));
    const x1 = X(i < pts.length - 1 ? (Number(r.ts) + Number(pts[i + 1].ts)) / 2 : Number(r.ts));
    ctx.fillStyle = "rgba(0, 245, 160, 0.08)"; ctx.fillRect(x0, padT, Math.max(2, x1 - x0), ph);
  });
  ctx.lineWidth = 1; ctx.font = "bold 12px 'JetBrains Mono', monospace"; ctx.textAlign = "right";
  for (let g = 0; g <= 4; g++) { const v = mn + (mx - mn) * g / 4, y = Y(v); ctx.strokeStyle = "rgba(255,255,255,0.10)"; ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + pw, y); ctx.stroke(); ctx.fillStyle = "#cbd5e1"; ctx.fillText(axis(v), padL - 6, y + 4); }
  [["sv_current_mA", "#00f5a0"], ["dc_current_mA", "#ffbe0b"]].forEach(([key, color]) => {
    const sub = pts.filter(r => isNum(r[key]));
    if (!sub.length) return;
    const g = ctx.createLinearGradient(0, padT, 0, padT + ph); g.addColorStop(0, color + "38"); g.addColorStop(1, color + "00");
    const stepTrace = () => {
      ctx.beginPath();
      sub.forEach((r, i) => {
        const x = X(Number(r.ts)), y = Y(Number(r[key]));
        if (i === 0) ctx.moveTo(x, y);
        else { ctx.lineTo(x, Y(Number(sub[i - 1][key]))); ctx.lineTo(x, y); }
      });
    };
    stepTrace();
    ctx.lineTo(X(Number(sub[sub.length - 1].ts)), Y(mn)); ctx.lineTo(X(Number(sub[0].ts)), Y(mn)); ctx.closePath();
    ctx.fillStyle = g; ctx.fill();
    stepTrace();
    ctx.strokeStyle = color; ctx.lineWidth = 2.4; ctx.lineJoin = "miter"; ctx.stroke();
  });
  ctx.fillStyle = "#ffffff"; ctx.font = "bold 11px 'JetBrains Mono', monospace";
  ctx.textAlign = "left"; ctx.fillText(fmtTrendTs(t0, span), padL, h - 6);
  ctx.textAlign = "center"; ctx.fillText(fmtTrendTs((t0 + t1) / 2, span), padL + pw / 2, h - 6);
  ctx.textAlign = "right"; ctx.fillText(fmtTrendTs(t1, span), padL + pw, h - 6);
}

// ---------- trend tiles ----------
function buildTiles(container, prefix) {
  $(container).innerHTML = Object.keys(METRICS).map(m => {
    const M = METRICS[m], id = prefix + "-" + m;
    live[prefix + M.field] = [];
    return '<div class="card tile"><div class="tile-head"><div class="tile-name"><span class="chip" style="background:' + M.bg + ';color:' + M.color + '">' + M.chip + '</span>' + M.name +
      '</div><span class="tag" id="tag-' + id + '">--</span></div><div class="reading"><span class="value num" id="v-' + id + '">--</span><span class="unit">' + M.unit +
      '</span><span class="delta num" id="d-' + id + '"></span></div><div class="spark-box"><canvas id="spark-' + id + '"></canvas></div><div class="stats num"><span>min <b id="min-' + id +
      '">--</b></span><span>avg <b id="avg-' + id + '">--</b></span><span>max <b id="max-' + id + '">--</b></span></div></div>';
  }).join("");
}
function renderTiles(prefix) {
  Object.keys(METRICS).forEach(m => {
    const M = METRICS[m], id = prefix + "-" + m, a = live[prefix + M.field];
    drawSparkline("spark-" + id, a, M.color);
    ["min", "avg", "max"].forEach(k => setText(k + "-" + id, a.length ? (k === "min" ? Math.min(...a) : k === "max" ? Math.max(...a) : avg(a)).toFixed(M.dec) : "--"));
    const el = $("d-" + id); if (!el) return;
    if (a.length < 2) { el.textContent = ""; }
    else { const diff = a[a.length - 1] - a[a.length - 2];
      if (Math.abs(diff) < Math.pow(10, -M.dec)) { el.textContent = "steady"; el.style.color = "#98a2b3"; }
      else { el.textContent = (diff > 0 ? "▲ " : "▼ ") + Math.abs(diff).toFixed(M.dec); el.style.color = diff > 0 ? "#0f9d78" : "#d97706"; } }
  });
}
function tagTiles(prefix, d) {
  const C = prefix === "dc"
    ? { present: CFG.dc_voltage_present_V, low: CFG.dc_voltage_low, high: CFG.dc_voltage_high, warn: CFG.dc_current_warn_mA, danger: CFG.dc_current_danger_mA, rated: CFG.dc_rated_power_mW }
    : { present: CFG.sv_voltage_present_V, low: CFG.sv_voltage_low, high: CFG.sv_voltage_high, warn: CFG.sv_current_warn_mA, danger: CFG.sv_current_danger_mA, rated: CFG.sv_rated_power_mW };
  const v = d[prefix + "_voltage"], c = d[prefix + "_current_mA"], pw = d[prefix + "_power_mW"];
  if (!isNum(v)) setTag("tag-" + prefix + "-voltage", "no sensor", "mute");
  else if (v < C.present) setTag("tag-" + prefix + "-voltage", "low output", "mute");
  else if (v < C.low) setTag("tag-" + prefix + "-voltage", "low", "danger");
  else if (v > C.high) setTag("tag-" + prefix + "-voltage", "high", "danger");
  else setTag("tag-" + prefix + "-voltage", "in band", "ok");
  if (!isNum(c)) setTag("tag-" + prefix + "-current", "--", "mute");
  else if (Math.abs(c) >= C.danger) setTag("tag-" + prefix + "-current", "high draw", "danger");
  else if (Math.abs(c) >= C.warn) setTag("tag-" + prefix + "-current", "elevated", "warn");
  else if (prefix === "dc") setTag("tag-dc-current", Math.abs(c) > CFG.dc_run_current_mA ? "running" : "idle", Math.abs(c) > CFG.dc_run_current_mA ? "ok" : "mute");
  else setTag("tag-sv-current", "normal", "ok");
  if (!isNum(pw)) setTag("tag-" + prefix + "-power", "--", "mute");
  else { const pct = pw / C.rated * 100; setTag("tag-" + prefix + "-power", pct.toFixed(0) + "% of rated", pct >= 100 ? "danger" : pct >= 80 ? "warn" : "ok"); }
}

// ---------- health ----------
function healthOf(d) {
  const notes = []; let score = 100;
  const chk = (label, v, c, present, low, high, warn, danger, ok) => {
    if (!ok) { score -= 10; notes.push([label + " sensor missing", "#98a2b3"]); return; }
    if (!isNum(v) || v < present) { notes.push([label + ": low output", "#98a2b3"]); return; }
    if (v < low || v > high) { score -= 20; notes.push([label + " voltage " + (v < low ? "low" : "high"), "#dc2626"]); }
    else if (isNum(c) && Math.abs(c) >= danger) { score -= 35; notes.push([label + " current very high", "#dc2626"]); }
    else if (isNum(c) && Math.abs(c) >= warn) { score -= 15; notes.push([label + " current elevated", "#d97706"]); }
    else notes.push([label + " normal", "#0f9d78"]);
  };
  chk("Crane 1 motor (INA219 #1)", d.dc_voltage, d.dc_current_mA, CFG.dc_voltage_present_V, CFG.dc_voltage_low, CFG.dc_voltage_high, CFG.dc_current_warn_mA, CFG.dc_current_danger_mA, d.ina_dc_ok !== false);
  chk("Motor 2", d.sv_voltage, d.sv_current_mA, CFG.sv_voltage_present_V, CFG.sv_voltage_low, CFG.sv_voltage_high, CFG.sv_current_warn_mA, CFG.sv_current_danger_mA, d.ina_sv_ok !== false);
  if (d.dc_phase === "stopped") { score -= 10; notes.push(["Trolley stopped part-way", "#d97706"]); }
  const rf = d.rfid || {};
  if (rf.missing > 0) { score -= Math.min(30, 10 + rf.missing * 5); notes.push([rf.missing + " container" + (rf.missing > 1 ? "s" : "") + " missing", "#dc2626"]); }
  else if (rf.running) notes.push([(rf.present || 0) + " containers tracked", "#0f9d78"]);
  else if (rf.online) notes.push(["RFID inventory stopped", "#d97706"]);
  if (d.connected) notes.push(["ESP32 link online", "#0f9d78"]); else { score -= 30; notes.push(["ESP32 link offline", "#dc2626"]); }
  return { score: Math.max(0, score), notes };
}

// ---------- crane 1: trolley trip (clockwise only) ----------
function drawTrolley(id, pct, ph, targetPct) {
  const p = prep(id); if (!p) return; const { ctx, w, h } = p;
  const L = 18, R = w - 18, beamY = 28, beamH = 12, railY = beamY + beamH;
  ctx.strokeStyle = "#1b4965"; ctx.lineWidth = 2;
  ctx.beginPath(); ctx.moveTo(L, beamY); ctx.lineTo(R, beamY); ctx.moveTo(L, railY); ctx.lineTo(R, railY); ctx.stroke();
  ctx.lineWidth = 1; ctx.beginPath();
  for (let x = L, up = true; x < R; x += 14, up = !up) { ctx.moveTo(x, up ? railY : beamY); ctx.lineTo(Math.min(R, x + 14), up ? beamY : railY); }
  ctx.stroke();
  ctx.fillStyle = "#1b4965"; ctx.fillRect(L - 6, beamY - 4, 6, beamH + 8); ctx.fillRect(R, beamY - 4, 6, beamH + 8);
  const tw = 34, span = R - L - tw, f = Math.max(0, Math.min(100, isNum(pct) ? pct : 0)) / 100, x = L + f * span;
  ctx.strokeStyle = "rgba(37,99,235,0.35)"; ctx.lineWidth = 3; ctx.beginPath(); ctx.moveTo(L + tw / 2, railY + 4); ctx.lineTo(x + tw / 2, railY + 4); ctx.stroke();
  const col = ph === "outbound" ? "#2563eb" : ph === "return" ? "#0f9d78" : ph === "stopped" ? "#dc2626" : "#64748b";
  ctx.fillStyle = col; ctx.beginPath(); ctx.roundRect(x, railY + 2, tw, 14, 3); ctx.fill();
  ctx.fillStyle = "#fff"; [x + 8, x + tw - 8].forEach(cx => { ctx.beginPath(); ctx.arc(cx, railY + 2, 3, 0, Math.PI * 2); ctx.fill(); });
  ctx.strokeStyle = "#475569"; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.moveTo(x + tw / 2, railY + 16); ctx.lineTo(x + tw / 2, railY + 30); ctx.stroke();
  ctx.strokeStyle = "#d97706"; ctx.lineWidth = 2.5; ctx.beginPath(); ctx.arc(x + tw / 2, railY + 34, 4, -Math.PI / 2, Math.PI * 0.9); ctx.stroke();
  if (ph === "outbound" || ph === "return") {
    const dir = ph === "outbound" ? 1 : -1, ax = dir > 0 ? x + tw + 8 : x - 8, ay = railY + 9;
    ctx.fillStyle = col; ctx.beginPath(); ctx.moveTo(ax, ay - 6); ctx.lineTo(ax + 9 * dir, ay); ctx.lineTo(ax, ay + 6); ctx.closePath(); ctx.fill();
  }
  // where the operator asked it to stop
  if (isNum(targetPct)) {
    const tx = L + Math.max(0, Math.min(100, targetPct)) / 100 * span + tw / 2;
    ctx.strokeStyle = "#2563eb"; ctx.lineWidth = 1.5; ctx.setLineDash([4, 3]);
    ctx.beginPath(); ctx.moveTo(tx, beamY - 6); ctx.lineTo(tx, railY + 34); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = "#2563eb"; ctx.beginPath();
    ctx.moveTo(tx, beamY - 7); ctx.lineTo(tx - 4, beamY - 14); ctx.lineTo(tx + 4, beamY - 14);
    ctx.closePath(); ctx.fill();
    ctx.font = "9.5px " + FONT; ctx.textAlign = "center";
    ctx.fillText("target", tx, beamY - 17);
  }
  ctx.fillStyle = "#98a2b3"; ctx.font = "10.5px " + FONT;
  ctx.textAlign = "left"; ctx.fillText("Home (back)", L - 6, h - 4);
  ctx.textAlign = "right"; ctx.fillText("Front", R + 6, h - 4);
}
let targetTouched = false;        // stop overwriting what the operator typed

function usPctToCm(pct, d) {
  const h = isNum(d.us_home_cm) ? d.us_home_cm : (CFG.us_home_default_cm ?? 5);
  const f = isNum(d.us_front_cm) ? d.us_front_cm : (CFG.us_front_default_cm ?? 15.3);
  return h + (f - h) * Math.max(0, Math.min(100, pct)) / 100;
}
function usCmToPct(cm, d) {
  const h = isNum(d.us_home_cm) ? d.us_home_cm : (CFG.us_home_default_cm ?? 5);
  const f = isNum(d.us_front_cm) ? d.us_front_cm : (CFG.us_front_default_cm ?? 15.3);
  if (h === f) return 0;
  return Math.max(0, Math.min(100, (h - cm) / (h - f) * 100));
}
function onTargetSlider() {
  targetTouched = true;
  const d = D || {};
  $("target-cm").value = usPctToCm(Number($("target-pos").value), d).toFixed(1);
}
function setTargetPct(p) { $("target-pos").value = p; onTargetSlider(); }

function renderMove(d) {
  const ph = d.connected ? (d.dc_phase || "home") : null, busy = ph === "outbound" || ph === "return";
  const run = d.move_run_s || CFG.move_run_s || 0, el = d.dc_elapsed_s || 0;
  const seeking = d.dc_control === "seeking";
  const sensor = d.us_ok === true && isNum(d.us_cm);
  const supply = isNum(d.dc_voltage) ? Number(d.dc_voltage) : null;
  const supplySafe = d.ina_dc_ok === true;
  const noticeEl = $("dc-supply-safety");
  if (!d.connected) {
    setText("dc-supply-safety", "ESP32 offline.");
    noticeEl.className = "motor2-safety blocked";
  } else if (!supplySafe) {
    setText("dc-supply-safety", "INA219 (0x40) unavailable; monitoring offline. Movement available.");
    noticeEl.className = "motor2-safety";
  } else {
    setText("dc-supply-safety", "Output monitor ready: " + (supply === null ? "--" : supply.toFixed(2) + " V") + ". Low voltage at rest is normal.");
    noticeEl.className = "motor2-safety ready";
  }

  // ---- live distance ----
  setText("us-cm", sensor ? fmt(d.us_cm, 1) : "--");
  setText("us-pos", sensor ? fmt(d.us_pos_pct, 0) + " %" : "--");
  setText("us-state", !d.connected ? "ESP32 offline"
    : !sensor ? "no echo from the HC-SR04"
    : seeking ? "driving to " + fmt(d.dc_target_cm, 1) + " cm"
    : "home " + fmt(d.us_home_cm, 0) + " cm · front " + fmt(d.us_front_cm, 0) + " cm");
  $("us-state").style.color = (!sensor && d.connected) ? "#dc2626" : "";

  // ---- badge ----
  const badge = $("dc-badge");
  if (!d.connected) { badge.className = "badge home"; badge.textContent = "no data"; }
  else if (seeking) { badge.className = "badge seeking"; badge.textContent = "Seeking " + fmt(d.dc_target_cm, 1) + " cm"; }
  else if (!sensor) { badge.className = "badge nosensor"; badge.textContent = "no distance"; }
  else { badge.className = "badge " + (ph || "home"); badge.textContent = PH_LABEL[ph] || ph; }

  // ---- target box ----
  const go = $("go-btn");
  go.disabled = !d.connected || busy;
  go.innerHTML = busy ? "■ Moving..." : "▶ Move to";
  if (!targetTouched && sensor) {
    $("target-cm").value = fmt(isNum(d.dc_target_cm) ? d.dc_target_cm : d.us_cm, 1);
    $("target-pos").value = Math.round(usCmToPct(Number($("target-cm").value), d));
  }
  if (isNum(d.us_home_cm) && isNum(d.us_front_cm)) {
    $("target-cm").min = Math.min(d.us_home_cm, d.us_front_cm);
    $("target-cm").max = Math.max(d.us_home_cm, d.us_front_cm);
  }
  setText("target-note", d.dc_note ? d.dc_note : (isNum(d.dc_target_cm) ? "last target " + fmt(d.dc_target_cm, 1) + " cm" : ""));

  // ---- the timed trip button is still there underneath ----
  const btn = $("move-btn");
  btn.disabled = busy || !d.connected; btn.classList.toggle("return-home", ph === "stopped");
  btn.innerHTML = !d.connected ? "ESP32 offline" : busy ? "Running · " + mmss(d.dc_left_s) + " left"
    : ph === "stopped" ? "⟳ Resume trip (returns home)" : "⟳ Full out-and-back trip (timed)";

  setText("cycle-left", seeking ? "Target " + fmt(d.dc_target_cm, 1) + " cm · now " + fmt(d.us_cm, 1) + " cm"
    : busy ? PH_LABEL[ph] + " · " + mmss(d.dc_left_s) + " left"
    : ph === "stopped" ? "Stopped part-way"
    : d.connected ? "Ready" : "--");
  $("cycle-pos").innerHTML = "<b>" + fmt(d.dc_pos_pct, 0) + "%</b> toward front";
  setText("cycle-config", sensor
    ? "position measured by the HC-SR04 · home " + fmt(d.us_home_cm, 1) + " cm · front " +
      fmt(d.us_front_cm, 1) + " cm · stops within ±" + fmt(d.us_tolerance_cm, 1) + " cm"
    : "motor clockwise only · timed trip " + mmss(run));
  const lc = d.last_cycle;
  $("last-cycle").innerHTML = lc ? "Last move <b>" + esc(lc.result) + "</b> · " + mmss(lc.duration_s) + "<br>avg " + fmtU(lc.avg_current_mA, 0, "mA") + " · peak " + fmtU(lc.peak_current_mA, 0, "mA") : "No move logged yet";
  drawTrolley("trolley-rail", d.connected ? d.dc_pos_pct : 0, ph,
              seeking && isNum(d.dc_target_pos) ? d.dc_target_pos : null);
}

async function sendGoto() {
  const cm = Number($("target-cm").value);
  if (!isFinite(cm)) { toast("Enter a distance", "Type the distance in cm, or use the slider.", "bad"); return; }
  const home = Number(D && D.us_home_cm), front = Number(D && D.us_front_cm);
  if (isFinite(home) && isFinite(front) && (cm < Math.min(home, front) || cm > Math.max(home, front))) {
    toast("Target outside calibrated range",
      "Use a distance from " + fmt(Math.min(home, front), 1) + " to " +
      fmt(Math.max(home, front), 1) + " cm, or recalibrate Home and Front.", "bad");
    return;
  }
  $("go-btn").disabled = true;
  try {
    const r = await fetch("/api/dc/goto?cm=" + encodeURIComponent(cm));
    const b = await r.json();
    if (!r.ok) toast("Move refused", b.error || ("HTTP " + r.status), "bad");
    else targetTouched = false;
  } catch (e) { toast("Move failed", String(e), "bad"); }
  refresh();
}
async function calibrate(at) {
  try {
    const r = await fetch("/api/dc/calibrate?at=" + at);
    const b = await r.json();
    if (!r.ok) toast("Calibration failed", b.error || ("HTTP " + r.status), "bad");
    else { toast("Calibrated", at + " is now " + fmt(b.us_cm, 1) + " cm", "good"); targetTouched = false; }
  } catch (e) { toast("Calibration failed", String(e), "bad"); }
  refresh();
}

// ---------- crane 2: DC motor 2 ----------
let cranePwmDraft = "20", cranePwmDirty = false, cranePwmBusy = false;
let cranePwmSaved = null, cranePwmMessage = "", cranePwmHoldUntil = 0;
function paintCranePwm() {
  for (const id of ["crane", "center"]) {
    const input = $("pwm-input-"+id); if (!input) continue;
    if (input.value !== cranePwmDraft) input.value = cranePwmDraft;
    input.disabled = cranePwmBusy;
    $("pwm-set-"+id).disabled = cranePwmBusy;
    $("pwm-reset-"+id).disabled = cranePwmBusy;
    $("pwm-default-"+id).disabled = cranePwmBusy;
    setText("pwm-saved-"+id, cranePwmSaved === null ? "--" : cranePwmSaved+"%");
    setText("pwm-msg-"+id, cranePwmMessage || (cranePwmDirty ? "Unsaved changes; press Set." : ""));
  }
}
function editCranePwm(value) { cranePwmDraft = String(value); cranePwmDirty = true; cranePwmMessage = ""; paintCranePwm(); }
function syncCranePwm(d) {
  if (!cranePwmBusy && Date.now() >= cranePwmHoldUntil && d.connected && Number.isInteger(d.motor2_pwm_percent)) {
    cranePwmSaved = d.motor2_pwm_percent;
    if (!cranePwmDirty) cranePwmDraft = String(cranePwmSaved);
  }
  for (const id of ["crane", "center"]) setText("pwm-output-"+id, d.connected && Number.isInteger(d.motor2_output_percent) ? d.motor2_output_percent+"%" : "--");
  paintCranePwm();
}
async function cranePwmRequest(save) {
  if (cranePwmBusy) return;
  const percent = Number(cranePwmDraft);
  if (save && (!cranePwmDraft.trim() || !Number.isInteger(percent) || percent < 1 || percent > 100)) { cranePwmMessage = "Enter an integer from 1 to 100."; paintCranePwm(); return; }
  cranePwmBusy = true; cranePwmMessage = save ? "Sending to ESP32…" : "Reading ESP32…"; paintCranePwm();
  try {
    const r = await fetch("/api/motor2/pwm", save ? {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({percent})} : {cache:"no-store"});
    const data = await r.json();
    if (!r.ok || !Number.isInteger(data.motor2_pwm_percent) || (save && data.motor2_pwm_percent !== percent)) throw new Error(data.error || "ESP32 did not confirm PWM; check firmware.");
    cranePwmSaved = data.motor2_pwm_percent; cranePwmDraft = String(cranePwmSaved); cranePwmDirty = false;
    cranePwmHoldUntil = Date.now()+2500;
    cranePwmMessage = save ? "Saved and confirmed by ESP32." : "Saved value restored.";
    if (D) Object.assign(D, data);
  } catch(e) { cranePwmMessage = e.message; } finally { cranePwmBusy = false; paintCranePwm(); }
  refresh();
}
function saveCranePwm() { return cranePwmRequest(true); }
function resetCranePwm() { return cranePwmRequest(false); }

let roadPwmDraft = "20", roadPwmDirty = false, roadPwmBusy = false;
let roadPwmSaved = null, roadPwmMessage = "", roadPwmHoldUntil = 0;
function paintRoadPwm() {
  for (const id of ["road", "center"]) {
    const input = $("road-pwm-input-"+id); if (!input) continue;
    if (input.value !== roadPwmDraft) input.value = roadPwmDraft;
    input.disabled = roadPwmBusy;
    $("road-pwm-set-"+id).disabled = roadPwmBusy;
    $("road-pwm-reset-"+id).disabled = roadPwmBusy;
    $("road-pwm-default-"+id).disabled = roadPwmBusy;
    setText("road-pwm-saved-"+id, roadPwmSaved === null ? "--" : roadPwmSaved+"%");
    setText("road-pwm-msg-"+id, roadPwmMessage || (roadPwmDirty ? "Unsaved changes; press Set." : ""));
  }
}
function editRoadPwm(value) { roadPwmDraft = String(value); roadPwmDirty = true; roadPwmMessage = ""; paintRoadPwm(); }
function syncRoadPwm(d) {
  if (!roadPwmBusy && Date.now() >= roadPwmHoldUntil && d.connected && Number.isInteger(d.road_pwm_percent)) {
    roadPwmSaved = d.road_pwm_percent;
    if (!roadPwmDirty) roadPwmDraft = String(roadPwmSaved);
  }
  for (const id of ["road", "center"]) setText("road-pwm-output-"+id, d.connected && Number.isInteger(d.road_output_percent) ? d.road_output_percent+"%" : "--");
  paintRoadPwm();
}
async function roadPwmRequest(save) {
  if (roadPwmBusy) return;
  const percent = Number(roadPwmDraft);
  if (save && (!roadPwmDraft.trim() || !Number.isInteger(percent) || percent < 1 || percent > 100)) { roadPwmMessage = "Enter an integer from 1 to 100."; paintRoadPwm(); return; }
  roadPwmBusy = true; roadPwmMessage = save ? "Sending to ESP32…" : "Reading ESP32…"; paintRoadPwm();
  try {
    const r = await fetch("/api/road/pwm", save ? {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({percent})} : {cache:"no-store"});
    const data = await r.json();
    if (!r.ok || !Number.isInteger(data.road_pwm_percent) || (save && data.road_pwm_percent !== percent)) throw new Error(data.error || "ESP32 did not confirm PWM; check firmware.");
    roadPwmSaved = data.road_pwm_percent; roadPwmDraft = String(roadPwmSaved); roadPwmDirty = false;
    roadPwmHoldUntil = Date.now()+2500;
    roadPwmMessage = save ? "Saved and confirmed by ESP32." : "Saved value restored.";
    if (D) Object.assign(D, data);
  } catch(e) { roadPwmMessage = e.message; } finally { roadPwmBusy = false; paintRoadPwm(); }
  refresh();
}
function saveRoadPwm() { return roadPwmRequest(true); }
function resetRoadPwm() { return roadPwmRequest(false); }

function defaultRoadPwm() { if (!roadPwmBusy) { editRoadPwm("20"); return saveRoadPwm(); } }

let crane1PwmDraft = "20", crane1PwmDirty = false, crane1PwmBusy = false;
let crane1PwmSaved = null, crane1PwmMessage = "", crane1PwmHoldUntil = 0;
function paintCrane1Pwm() {
  for (const id of ["crane1", "center"]) {
    const input = $("crane1-pwm-input-"+id); if (!input) continue;
    if (input.value !== crane1PwmDraft) input.value = crane1PwmDraft;
    input.disabled = crane1PwmBusy;
    $("crane1-pwm-set-"+id).disabled = crane1PwmBusy;
    $("crane1-pwm-reset-"+id).disabled = crane1PwmBusy;
    $("crane1-pwm-default-"+id).disabled = crane1PwmBusy;
    setText("crane1-pwm-saved-"+id, crane1PwmSaved === null ? "--" : crane1PwmSaved+"%");
    setText("crane1-pwm-msg-"+id, crane1PwmMessage || (crane1PwmDirty ? "Unsaved changes; press Set." : ""));
  }
}
function editCrane1Pwm(value) { crane1PwmDraft = String(value); crane1PwmDirty = true; crane1PwmMessage = ""; paintCrane1Pwm(); }
function syncCrane1Pwm(d) {
  if (!crane1PwmBusy && Date.now() >= crane1PwmHoldUntil && d.connected && Number.isInteger(d.crane1_pwm_percent)) {
    crane1PwmSaved = d.crane1_pwm_percent;
    if (!crane1PwmDirty) crane1PwmDraft = String(crane1PwmSaved);
  }
  for (const id of ["crane1", "center"]) setText("crane1-pwm-output-"+id, d.connected && Number.isInteger(d.crane1_output_percent) ? d.crane1_output_percent+"%" : "--");
  paintCrane1Pwm();
}
async function crane1PwmRequest(save) {
  if (crane1PwmBusy) return;
  const percent = Number(crane1PwmDraft);
  if (save && (!crane1PwmDraft.trim() || !Number.isInteger(percent) || percent < 1 || percent > 100)) { crane1PwmMessage = "Enter an integer from 1 to 100."; paintCrane1Pwm(); return; }
  crane1PwmBusy = true; crane1PwmMessage = save ? "Sending to ESP32…" : "Reading ESP32…"; paintCrane1Pwm();
  try {
    const r = await fetch("/api/crane1/pwm", save ? {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({percent})} : {cache:"no-store"});
    const data = await r.json();
    if (!r.ok || !Number.isInteger(data.crane1_pwm_percent) || (save && data.crane1_pwm_percent !== percent)) throw new Error(data.error || "ESP32 did not confirm PWM; check firmware.");
    crane1PwmSaved = data.crane1_pwm_percent; crane1PwmDraft = String(crane1PwmSaved); crane1PwmDirty = false;
    crane1PwmHoldUntil = Date.now()+2500;
    crane1PwmMessage = save ? "Saved and confirmed by ESP32." : "Saved value restored.";
    if (D) Object.assign(D, data);
  } catch(e) { crane1PwmMessage = e.message; } finally { crane1PwmBusy = false; paintCrane1Pwm(); }
  refresh();
}
function saveCrane1Pwm() { return crane1PwmRequest(true); }
function resetCrane1Pwm() { return crane1PwmRequest(false); }

function defaultCrane1Pwm() { if (!crane1PwmBusy) { editCrane1Pwm("20"); return saveCrane1Pwm(); } }

async function crane1CenterMotor(action) {
  try { const r = await fetch("/api/dc/"+action, {cache:"no-store"}); const data=await r.json(); if(!r.ok) throw new Error(data.error||"Command failed"); setText("crane1-center-command", "ESP32 confirmed: "+data.dc_state); }
  catch(e) { setText("crane1-center-command", e.message); }
  refresh();
}

function renderMotor2(d) {
  syncRoadPwm(d);
  syncCrane1Pwm(d);
  syncCranePwm(d);
  const state = d.connected ? (d.motor2_dir || "stop") : "offline";
  const active = state === "forward" || state === "reverse";
  const voltage = isNum(d.sv_voltage) ? Number(d.sv_voltage) : null;
  const voltageSafe = d.ina_sv_ok === true;
  const noticeEl = $("motor2-safety");
  if (!d.connected) {
    setText("motor2-safety", "ESP32 offline.");
    noticeEl.className = "motor2-safety blocked";
  } else if (!voltageSafe) {
    setText("motor2-safety", "INA219 (0x41) unavailable; monitoring offline. Movement available.");
    noticeEl.className = "motor2-safety";
  } else {
    setText("motor2-safety", "Output monitor ready: " + (voltage === null ? "--" : voltage.toFixed(2) + " V") + ". Low voltage at rest is normal.");
    noticeEl.className = "motor2-safety ready";
  }

  const badge = $("motor2-badge");
  if (badge) {
    badge.className = "badge " + (active ? "moving" : state === "offline" ? "stopped" : "home");
    badge.textContent = active ? "Moving" : state === "offline" ? "Offline" : "Stopped";
  }
  setText("motor2-direction", active ? "MOVING" : state.toUpperCase());
  const moveButton = $("motor2-move");
  moveButton.textContent = active ? "■ Stop" : "▶ Move";
  moveButton.classList.toggle("on", active);
  moveButton.style.background = active ? "#64748b" : "#0f9d78";
  moveButton.disabled = !d.connected;
}
function toggleMotor2() {
  const state = D && D.motor2_dir;
  sendMotor2(state === "forward" || state === "reverse" ? "stop" : "move");
}
async function sendMotor2(action) {
  try {
    const r = await fetch("/api/motor2", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action })
    });
    const body = await r.json();
    if (!r.ok) throw new Error(body.error || ("HTTP " + r.status));
    if (D) Object.assign(D, body);
  } catch (e) {
    console.warn("Motor 2 command failed", e);
  }
  refresh();
}
async function sendMove() { $("move-btn").disabled = true; try { await fetch("/api/dc/move"); } catch (e) {} refresh(); }
async function sendStop() { try { await fetch("/api/dc/stop"); } catch (e) {} refresh(); }

// ---------- live refresh ----------
function renderLive() {
  renderTiles("dc"); renderTiles("sv");
  drawSparkline("spark-total", live.total || [], "#1b4965");
  const d = D; if (!d) return;
  const hs = healthOf(d), lv = hs.score >= 85 ? ["healthy", "ok", "#0f9d78"] : hs.score >= 60 ? ["watch", "warn", "#d97706"] : ["critical", "danger", "#dc2626"];
  drawRing("ring-health", hs.score, lv[2], String(hs.score), "of 100"); setTag("health-tag", lv[0], lv[1]);
  $("health-notes").innerHTML = hs.notes.map(n => '<div style="--dotc:' + n[1] + '">' + esc(n[0]) + '</div>').join("");
  renderMotor2(d);
}
function renderCounters(d) {
  const k = d.counters || {};
  setText("c1-run", fmtClock(k.c1_run_s)); setText("c1-idle", fmtClock(k.c1_idle_s)); setText("c1-off", fmtClock(k.c1_off_s));
  const t = (k.c1_run_s || 0) + (k.c1_idle_s || 0), u = t > 0 ? k.c1_run_s / t * 100 : null;
  setText("c1-util", u === null ? "--" : u.toFixed(1) + "%"); $("c1-util-bar").style.width = (u || 0) + "%";
  setText("c1-cycles", fmt(k.c1_cycles, 0)); setText("c1-aborts", fmt(k.c1_aborts, 0));
  setText("c1-energy", fmtEnergy(k.c1_energy_mWh)); setText("c1-peak", isNum(k.c1_peak_mA) ? k.c1_peak_mA.toFixed(1) + " mA" : "--");
  setText("c2-move", fmtClock(k.c2_move_s)); setText("c2-moves", fmt(k.c2_moves, 0));
  const driveOn = d.connected && (d.motor2_dir === "forward" || d.motor2_dir === "reverse");
  setText("c2-travel", d.connected && Number.isInteger(d.motor2_output_percent) ? d.motor2_output_percent + "%" : "--");
  setText("c2-strokes", Number.isInteger(d.motor2_pwm_percent) ? "Configured: " + d.motor2_pwm_percent + "%" : "PWM unavailable");
  setText("c2-pos", d.connected ? (d.motor2_dir || "stop").toUpperCase() : "--");
  $("c2-pos-bar").style.width = driveOn ? "100%" : "0%";
  setText("c2-pos-sub", d.connected ? "Crane 2 drive output " + (driveOn ? "ON" : "OFF") : "Crane 2 status unavailable");
  setText("c2-energy", fmtEnergy(k.c2_energy_mWh)); setText("c2-peak", isNum(k.c2_peak_mA) ? k.c2_peak_mA.toFixed(1) + " mA" : "--");
  setText("link-off", fmtClock(k.offline_s)); if (isNum(k.since)) setText("counting-since", new Date(k.since * 1000).toLocaleString());
  setText("run-ma", CFG.dc_run_current_mA); setText("v-present", fmt(CFG.dc_voltage_present_V, 1));
  setText("rd-missevents", fmt(k.rf_missing_events, 0));
}
function renderOverview(d) {
  const a = isNum(d.dc_power_mW) ? Math.abs(d.dc_power_mW) : null, b = isNum(d.sv_power_mW) ? Math.abs(d.sv_power_mW) : null;
  const tot = (a || 0) + (b || 0);
  setText("total-power", (a === null && b === null) ? "--" : tot.toFixed(0));
  setText("split-dc-v", a === null ? "--" : a.toFixed(0) + " mW"); setText("split-sv-v", b === null ? "--" : b.toFixed(0) + " mW");
  $("split-dc").style.width = (tot ? (a || 0) / tot * 100 : 0) + "%"; $("split-sv").style.width = (tot ? (b || 0) / tot * 100 : 0) + "%";
  setText("total-share", tot ? "trolley " + Math.round((a || 0) / tot * 100) + "%" : "--");
  const s = ok => ok === true ? "detected" : ok === false ? "not detected" : "--";
  setText("ina-dc", s(d.ina_dc_ok)); setText("ina-sv", s(d.ina_sv_ok));
  setText("ina-road", s(d.ina_road_ok));
  setText("road-current", fmt(isNum(d.road_current_mA) ? Math.abs(d.road_current_mA) : null, 0) + " mA");
  $("ina-dc").style.color = d.ina_dc_ok === false ? "#dc2626" : ""; $("ina-sv").style.color = d.ina_sv_ok === false ? "#dc2626" : "";
  $("ina-road").style.color = d.ina_road_ok === false ? "#dc2626" : "";
  const allSensors = d.ina_dc_ok && d.ina_sv_ok && d.ina_road_ok;
  setTag("sensor-tag", !d.connected ? "offline" : allSensors ? "all online" : "check sensors", !d.connected ? "danger" : allSensors ? "ok" : "warn");

  const rf = d.rfid || {};
  setText("ov-present", isNum(rf.present) ? rf.present : "--");
  setText("ov-missing", isNum(rf.missing) ? rf.missing : "--");
  setText("ov-total", isNum(rf.total) ? rf.total : "--");
  setText("ov-missing-sub", rf.missing ? "ALARM - check the ship bay plan" : "no alarm");
  setText("ov-reader", !rf.online ? "offline" : rf.running ? "scanning" : rf.initialized ? "idle" : "init...");
  setText("ov-reader-sub", rf.online ? (isNum(rf.read_rate) ? rf.read_rate + " reads/s" : "inventory status") : "ESP32 unreachable");
  setText("ov-rf-aside", rf.online ? (rf.present || 0) + " of " + (rf.tracked || 0) + " tracked containers answering"
    : "reader unreachable");
}
function pushLive(key, v) { if (!isNum(v)) return; const a = live[key] || (live[key] = []); a.push(v); if (a.length > SPARK_LEN) a.shift(); }

async function refresh() {
  try {
    const d = await (await fetch("/api/data")).json();
    D = d; CFG = d.cfg || CFG;
    Object.keys(METRICS).forEach(m => { const M = METRICS[m]; setText("v-dc-" + m, fmt(d["dc" + M.field], M.dec)); setText("v-sv-" + m, fmt(d["sv" + M.field], M.dec)); });
    if (d.connected && d.last_update !== lastSeen) {
      lastSeen = d.last_update;
      ["dc", "sv"].forEach(p => Object.values(METRICS).forEach(M => pushLive(p + M.field, d[p + M.field])));
      if (isNum(d.dc_power_mW) || isNum(d.sv_power_mW)) pushLive("total", Math.abs(d.dc_power_mW || 0) + Math.abs(d.sv_power_mW || 0));
    }
    tagTiles("dc", d); tagTiles("sv", d);
    renderMotor2(d);
    if (activeTab === "crane1") renderMove(d);
    renderCounters(d); renderOverview(d);
    if (activeTab === "overview" || activeTab === "crane1" || activeTab === "crane2") renderLive();
    $("beacon").classList.toggle("ok", !!d.connected);
    setText("status-text", d.connected ? "ESP32 connected · last update " + (d.last_update || "--") : "ESP32 unreachable");
  } catch (e) { $("beacon").classList.remove("ok"); setText("status-text", "backend unreachable"); }
}

// ---------- history & analytics ----------
function renderPhaseStrip(list) {
  const strip = $("phase-strip"); strip.innerHTML = "";
  list.forEach(r => { const s = document.createElement("span"), ph = r.dc_phase || "home"; s.style.background = PH[ph] || "#f1f5f9"; s.title = (PH_LABEL[ph] || "no data") + " at " + new Date(r.ts * 1000).toLocaleString(); strip.appendChild(s); });
  $("phase-legend").innerHTML = Object.keys(PH).map(k => '<span><i style="background:' + PH[k] + '"></i> ' + PH_LABEL[k] + '</span>').join("");
}
function renderCycleTable(list) {
  const body = $("cycles-body");
  if (!list.length) { body.innerHTML = '<tr><td colspan="7" class="empty">No cycles in this range</td></tr>'; return; }
  body.innerHTML = list.slice(0, 12).map(c => '<tr><td>' + new Date(c.started_ts * 1000).toLocaleString() + '</td><td><span class="tag ' + (c.result === "completed" ? "ok" : "danger") + '">' + esc(c.result) +
    '</span></td><td class="r num">' + mmss(c.duration_s) + '</td><td class="r num">' + fmtU(c.outbound_avg_mA, 1, 'mA') + '</td><td class="r num">' + fmtU(c.return_avg_mA, 1, 'mA') +
    '</td><td class="r num">' + fmtU(c.peak_current_mA, 1, 'mA') + '</td><td class="r num">' + fmtEnergy(c.energy_mWh) + '</td></tr>').join("");
}
function renderKpis(list) {
  const box = $("kpis");
  if (!list.length) { box.innerHTML = '<div class="kpi"><b>--</b><span>no readings in this range</span></div>'; return; }
  const step = stepSeconds(list), c = countBy(list, classifyDC, ["running", "idle", "off"]);
  const runS = c.running * step, idleS = c.idle * step;
  const e = pfx => list.reduce((s, r) => s + (isNum(r[pfx + "_power_mW"]) ? Math.abs(r[pfx + "_power_mW"]) : 0), 0) * step / 3600;
  const peak = key => { const v = list.map(r => r[key]).filter(isNum).map(Math.abs); return v.length ? Math.max(...v) : null; };
  const done = cycles.filter(x => x.result === "completed").length;
  const items = [
    [fmtClock(runS), "trolley running time"], [fmtClock(idleS), "trolley idle time"],
    [(runS + idleS) > 0 ? (runS / (runS + idleS) * 100).toFixed(1) + "%" : "--", "trolley utilization"],
    [String(done) + (cycles.length > done ? " (+" + (cycles.length - done) + " aborted)" : ""), "move cycles completed"],
    [fmtEnergy(e("dc")), "trolley energy"], [fmtEnergy(e("sv")), "motor 2 energy"],
    [fmtU(peak("dc_current_mA"), 1, "mA"), "trolley peak current"], [fmtU(peak("sv_current_mA"), 1, "mA"), "motor 2 peak current"],
  ];
  box.innerHTML = items.map(i => '<div class="kpi"><b class="num">' + esc(i[0]) + '</b><span>' + i[1] + '</span></div>').join("");
}
function renderHistory() {
  const list = rows, step = stepSeconds(list);
  [
    () => drawHistoryChart(list),
    () => renderPhaseStrip(list),
    () => drawCycleBars("bars-cycles", cycles),
    () => { const c = countBy(list, classifyDC, ["running", "idle", "off"]); const parts = ["running", "idle", "off"].map(k => ({ label: C1_LABEL[k], value: c[k], color: C1[k] }));
            drawDonut("donut-c1", parts); donutLegend("legend-c1", parts, v => fmtClock(v * step)); },
    () => drawLine("line-dc-v", list, "dc_voltage", { color: "#38bdf8", step: true, low: CFG.dc_voltage_low, high: CFG.dc_voltage_high, ignoreBelow: CFG.dc_voltage_present_V }),
    () => drawLine("line-sv-v", list, "sv_voltage", { color: "#00f5a0", step: true, low: CFG.sv_voltage_low, high: CFG.sv_voltage_high, ignoreBelow: CFG.sv_voltage_present_V }),
    () => drawLine("line-angle", list, "motor2_enabled", { color: "#00f5a0", step: true, fmin: 0, fmax: 1, unit: " (off/on)", fill: true }),
    () => { const e = pfx => list.reduce((s, r) => s + (isNum(r[pfx + "_power_mW"]) ? Math.abs(r[pfx + "_power_mW"]) : 0), 0) * step / 3600;
            const parts = [{ label: "Crane 1 (INA219 #1)", value: e("dc"), color: "#ffbe0b" }, { label: "Crane 2 (INA219 #2)", value: e("sv"), color: "#00f5a0" }];
            drawDonut("donut-energy", parts); donutLegend("legend-energy", parts, fmtEnergy); },
    () => drawHistogram("hist-dc", list.map(r => r.dc_current_mA), 12, "#ffbe0b", "mA"),
    () => drawHistogram("hist-sv", list.map(r => r.sv_current_mA), 12, "#00f5a0", "mA"),
    () => drawLine("line-us", list, "us_cm", { color: "#38bdf8", fill: true, dec: 0, unit: " cm", emptyMsg: "No distance readings stored in this range yet" }),
    () => drawLine("line-present", scans, "present", { color: "#0f9d78", fill: true, dec: 0, emptyMsg: "No container scans stored in this range yet" }),
    () => drawLine("line-rate", scans, "read_rate", { color: "#7c3aed", fill: true, dec: 0, emptyMsg: "No reader activity stored in this range yet" }),
    () => renderCycleTable(cycles),
    () => renderKpis(list),
  ].forEach(f => { try { f(); } catch (e) { console.error("render failed", e); } });
}
async function loadHistory(range) {
  currentRange = range;
  document.querySelectorAll("#range-toggle button").forEach(b => b.classList.toggle("active", b.dataset.range === range));
  setText("range-note", RANGE_TEXT[range] || range);
  try {
    const [h, c, s] = await Promise.all([fetch("/api/history?range=" + range), fetch("/api/cycles?limit=40&range=" + range),
                                         fetch("/api/rfid/scans?range=" + range)]);
    rows = await h.json(); cycles = await c.json(); scans = await s.json();
  } catch (e) { console.error("history load failed", e); }
  if (activeTab === "trends") renderHistory();
}
</script>
<script>
// ======================================================================
//  RFID CONTAINER TRACKING
// ======================================================================
let RF = null, TL = null;
let selectedEpc = null, lastSessionId = undefined;
let shipFilter = "all", mfFilter = "all", evFilter = "all";
let events = [];
const rssiHist = {};                 // epc -> recent RSSI samples
let knownMissing = new Set();
let sweep = -Math.PI, sweepDir = 1, sweepTimer = null;
const ST_LABEL = { present: "On board", missing: "MISSING", unknown: "No reader", untracked: "Discharged" };

function shortNo(no) { return (no || "").split(" ").slice(-2).join("").slice(-6) || "----"; }
function lineChip(c) {
  return '<span class="line-chip" style="background:' + (c.color || "#64748b") + '">' + esc(c.line_name || c.line_code || "?") + '</span>';
}
function rssiColor(v) { return !isNum(v) ? "#cbd5e1" : v >= -55 ? "#0f9d78" : v >= (RF && RF.cfg ? RF.cfg.weak_rssi : -70) ? "#65a30d" : v >= -80 ? "#d97706" : "#dc2626"; }
function sigBars(v) {
  const n = !isNum(v) ? 0 : v >= -50 ? 4 : v >= -62 ? 3 : v >= -72 ? 2 : 1;
  let out = '<span class="sigmini">';
  for (let i = 1; i <= 4; i++) out += '<i class="' + (i <= n ? (n <= 2 ? "warn" : "on") : "") + '" style="height:' + (i * 2.6 + 2) + 'px"></i>';
  return out + "</span>";
}
function posText(c) {
  if (c.slot === null || c.slot === undefined || !isNum(c.bay)) return "Not stowed - bay plan full";
  return "Bay " + String(c.bay).padStart(2, "0") + " / row " + c.row_no + " / tier " + c.tier;
}

// ---------- load ----------
async function loadRfid() {
  try {
    const r = await fetch("/api/rfid", { cache: "no-store" });
    RF = await r.json();
  } catch (e) { return; }
  handleSessionChange();
  (RF.containers || []).forEach(c => {
    if (!isNum(c.rssi)) return;
    const a = rssiHist[c.epc] || (rssiHist[c.epc] = []);
    a.push(c.status === "present" ? c.rssi : null);
    if (a.length > 60) a.shift();
  });
  handleMissingChanges();
  paintBadges();
  if (activeTab === "ship") renderRfid(false);
  else if (activeTab === "manifest") renderManifest();
  else if (activeTab === "reader") renderReader();
}
async function loadTimeline() {
  try { TL = await (await fetch("/api/rfid/timeline", { cache: "no-store" })).json(); } catch (e) {}
  if (activeTab === "ship") drawHeat();
}

// A session holds the container records. When it changes, everything the page
// remembered about the previous one is thrown away too.
function handleSessionChange() {
  const se = RF.session || {}, id = se.id || null;
  if (lastSessionId === undefined) { lastSessionId = id; return; }
  if (id === lastSessionId) return;
  if (id) {
    toast("Inventory session started", "Container records cleared - tags are registered again as they are read.", "good");
  } else {
    const sum = se.last_summary;
    toast("Inventory stopped", sum ? (sum.containers + " container record" + (sum.containers === 1 ? "" : "s") +
      " deleted after " + fmtClock(sum.duration_s) + ".") : "Container records deleted.");
  }
  lastSessionId = id;
  selectedEpc = null; TL = null;
  knownMissing = new Set();
  Object.keys(rssiHist).forEach(k => delete rssiHist[k]);
  setSiren(false);
  loadEvents();
}

function handleMissingChanges() {
  const now = new Set((RF.containers || []).filter(c => c.status === "missing").map(c => c.epc));
  (RF.containers || []).forEach(c => {
    if (now.has(c.epc) && !knownMissing.has(c.epc)) {
      toast("⚠ Container not detected", c.line_name + " " + c.container_no + " · " + posText(c) + " · " + c.cargo, "bad");
    } else if (!now.has(c.epc) && knownMissing.has(c.epc) && c.status === "present") {
      toast("✓ Container detected again", c.line_name + " " + c.container_no, "good");
      if (soundOn) beep(980, 0.1);
    }
  });
  knownMissing = now;
  setSiren(now.size > 0);
}

function paintBadges() {
  const miss = RF && RF.stats ? RF.stats.missing : 0;
  const unack = RF && RF.alerts ? RF.alerts.length : 0;
  [["tb-ship", miss, true], ["tb-reader", unack, false]].forEach(([id, n, alarm]) => {
    const el = $(id); if (!el) return;
    el.textContent = n > 99 ? "99+" : n;
    el.classList.toggle("show", n > 0);
    el.classList.toggle("alarm", alarm && n > 0);
  });
}

// ---------- main ship tab render ----------
function renderRfid(full) {
  if (!RF) return;
  const s = RF.stats || {}, v = RF.vessel || {}, rd = RF.reader || {}, se = RF.session || {};
  setText("vessel-title", (v.name || "Vessel") + "  ·  " + (v.voyage || ""));
  setText("vessel-sub", (v.operator || "") + " · " + (v.berth || "") + " · " + (v.port || "") +
    " · bay plan " + v.bays + " bays × " + v.rows + " rows × " + v.tiers + " tiers");
  const hn = $("hull-name"); if (hn) hn.textContent = (v.name || "SEA_PORT").toUpperCase();
  setText("weak-th", (RF.cfg || {}).weak_rssi);

  setText("rf-present", s.present ?? "--");
  setText("rf-present-sub", se.active ? "of " + (s.tracked || 0) + " in this session" : "no session running");
  setText("rf-missing", s.missing ?? "--");
  setText("rf-missing-sub", s.missing ? "immediate attention" : "all accounted for");
  $("rf-missing-card").classList.toggle("alarm", !!s.missing);
  const seated = (s.total || 0) - (s.unstowed || 0);
  setText("rf-slots", seated + " / " + (s.slots || 0));
  setText("rf-slots-sub", Math.round(seated / Math.max(1, s.slots || 1) * 100) + "% of the bay plan" +
    (s.unstowed ? " \u00b7 " + s.unstowed + " not stowed" : ""));
  setText("rf-rate", isNum(rd.read_rate) ? rd.read_rate : "--");
  setText("rf-rssi", isNum(s.avg_rssi) ? s.avg_rssi : "--");
  setText("rf-rssi-sub", s.weak ? s.weak + " weak tag" + (s.weak > 1 ? "s" : "") : "dBm across the bay");
  const tons = (RF.containers || []).filter(c => c.status === "present").reduce((t, c) => t + (c.weight_t || 0), 0);
  setText("rf-weight", tons ? tons.toFixed(1) : "--");

  const ib = $("inv-btn");
  ib.innerHTML = rd.running ? "■ Stop inventory" : "▶ Start inventory";
  ib.className = "btn sm" + (rd.running ? " ghost" : "");

  renderShipStatus();
  renderBays();
  renderRssiList();
  renderLineDonut();
  drawRadar();
  if (full || !TL) loadTimeline(); else drawHeat();
  renderDrawer();
}

// ---------- ship tab: ONE line, never grows ----------
function renderShipStatus() {
  const s = RF.stats || {}, rd = RF.reader || {}, se = RF.session || {}, el = $("ship-status");
  const miss = s.missing || 0;
  let cls = "idle", msg;
  if (miss) {
    cls = "alarm";
    msg = "<b>" + miss + " container" + (miss > 1 ? "s" : "") + " not detected</b> · full detail and the " +
      "alarm log are on the Reader &amp; alerts tab";
  } else if (!rd.online) {
    msg = "<b>ESP32 unreachable</b> · container tracking paused · " + esc((RF.cfg || {}).esp32 || "");
  } else if (rd.power_sweep_state === 1) {
    msg = "<b>Checking RFID tags across 20.00–30.00 dBm</b> · " + esc(rd.power_sweep_steps || 0) +
      " of 11 power steps complete; normal inventory starts after the best setting is selected";
  } else if (!rd.initialized) {
    msg = "<b>Reader not initialized</b> · " + esc(rd.error || "the ESP32 retries the handshake every 6 s");
  } else if (!se.active) {
    msg = "<b>No inventory session</b> · press Start inventory to open a session and register the tags it reads";
  } else {
    cls = "ok";
    msg = "<b>All " + (s.present || 0) + " container" + (s.present === 1 ? "" : "s") + " accounted for</b> · session " +
      fmtClock(se.elapsed_s) + " · " + (rd.read_rate || 0) + " reads/s · status changes after " +
      ((RF.cfg || {}).status_confirm_sec || 3) + " s of steady sensor state";
  }
  el.className = "ship-status " + cls;
  el.innerHTML = '<span class="sdot"></span><span class="msg">' + msg + '</span>' +
    (miss ? '<button class="btn danger sm" onclick="showTab(\'reader\')">Open alerts</button>' : "") +
    (!se.active && rd.online && rd.initialized ? '<button class="btn sm" onclick="rfAction(\'start\')">▶ Start inventory</button>' : "");
}

// ---------- reader tab: every alarm, in full ----------
function renderReaderAlarms() {
  const s = RF.stats || {}, rd = RF.reader || {}, se = RF.session || {}, wrap = $("alerts-wrap");
  const missing = (RF.containers || []).filter(c => c.status === "missing")
    .sort((a, b) => (b.missing_for_s || 0) - (a.missing_for_s || 0));
  let html = "";
  if (missing.length) {
    html += '<div class="alarm-bar"><div class="siren">!</div><div class="txt"><b>' + missing.length +
      ' container' + (missing.length > 1 ? "s" : "") + ' not detected on board</b><span>The reader has not heard ' +
      (missing.length > 1 ? "these tags" : "this tag") + ' continuously for ' + ((RF.cfg || {}).status_confirm_sec || 3) +
      ' s. Check the slot before the vessel sails.</span></div>' +
      '<button class="btn danger" onclick="ackAll()">✓ Acknowledge all</button>' +
      '<button class="btn ghost" onclick="toggleSound()">' + (soundOn ? "ð Mute siren" : "🔊 Unmute") + '</button></div>';
    html += missing.map(c => '<div class="miss-card"><div class="bar"></div><div class="body">' +
      '<div class="l1">' + lineChip(c) + '<span class="cno">' + esc(c.container_no) + '</span>' +
      '<span class="st missing">NOT DETECTED</span></div>' +
      '<div class="l2"><span>' + posText(c) + '</span><span>Cargo <b>' + esc(c.cargo) + '</b></span>' +
      '<span>Gross <b>' + fmt(c.weight_t, 1) + ' t</b></span><span>To <b>' + esc(c.destination) + '</b></span>' +
      '<span>Missing for <b>' + fmtClock(c.missing_for_s) + '</b></span>' +
      '<span>Last read <b>' + fmtAgo(c.seconds_since) + '</b></span><span>Last signal <b>' + (isNum(c.rssi) ? c.rssi + " dBm" : "--") + '</b></span>' +
      '<span>EPC <b>' + esc(c.epc) + '</b></span></div></div>' +
      '<div class="act"><button class="btn ghost sm" onclick="selectBox(\'' + c.epc + '\')">Show in bay plan</button>' +
      '<button class="btn ghost sm" onclick="setTracking(\'' + c.epc + '\',0)">Discharged</button></div></div>').join("");
  } else if (!rd.online) {
    html = '<div class="alarm-bar"><div class="siren">!</div><div class="txt"><b>ESP32 unreachable</b>' +
      '<span>Container tracking is paused - no tag can be confirmed. Check power and Wi-Fi on ' + esc((RF.cfg || {}).esp32 || "") + '</span></div></div>';
  } else if (!rd.initialized) {
    html = '<div class="alarm-bar"><div class="siren">!</div><div class="txt"><b>RFID reader not initialized</b>' +
      '<span>' + esc(rd.error || "The ESP32 is retrying the reader handshake every 6 s.") + '</span></div>' +
      '<button class="btn" onclick="rfAction(\'reinit\')">Retry now</button></div>';
  } else if (!se.active) {
    html = '<div class="alarm-bar"><div class="siren">!</div><div class="txt"><b>No inventory session running</b>' +
      '<span>Nothing is being tracked, so no container can be reported missing. Starting the inventory opens a new session.</span></div>' +
      '<button class="btn" onclick="rfAction(\'start\')">▶ Start inventory</button></div>';
  } else {
    html = '<div class="alarm-bar quiet"><div class="siren">✓</div><div class="txt"><b>All ' + (s.present || 0) +
      ' tracked containers accounted for</b><span>Reader scanning on antenna ' + (rd.antenna || 1) + ' at ' +
      ((rd.power_cdbm || 0) / 100).toFixed(1) + ' dBm · ' + (rd.read_rate || 0) + ' reads/s · missing confirmed after ' +
      (RF.cfg || {}).missing_after_sec + ' s</span></div></div>';
  }
  wrap.innerHTML = html;

  // session panel
  const sc = $("session-card");
  sc.classList.toggle("live", !!se.active);
  setText("sc-title", se.active ? "Inventory session running" : "No inventory session");
  setText("sc-sub", se.active
    ? "Started " + (se.started ? new Date(se.started * 1000).toLocaleString() : "--") +
      " · tag records live only until the inventory is stopped"
    : (se.last_summary
        ? "Last session ended " + new Date(se.last_summary.ended * 1000).toLocaleString() + " after " +
          fmtClock(se.last_summary.duration_s) + " · " + se.last_summary.containers +
          " container records were deleted"
        : "Start the inventory to open a session - detected tags are stored until it is stopped"));
  setText("sc-count", se.active ? (s.total || 0) : (se.last_summary ? se.last_summary.containers : 0));
  setText("sc-missnow", se.active ? (s.missing || 0) : "--");
  setText("sc-missev", se.missing_events || 0);
  setText("sc-elapsed", se.active ? fmtClock(se.elapsed_s) : (se.last_summary ? fmtClock(se.last_summary.duration_s) : "--"));
  const btn = $("sc-btn");
  btn.innerHTML = rd.running ? "■ Stop inventory (clears records)" : "▶ Start inventory";
  btn.className = "btn" + (rd.running ? " ghost" : "");
}

// ---------- bay plan ----------
function renderBays() {
  const v = RF.vessel || {}, bays = v.bays || 4, rowsN = v.rows || 3, tiers = v.tiers || 3;
  const bySlot = {};
  (RF.containers || []).forEach(c => { if (c.slot !== null && c.slot !== undefined) bySlot[c.slot] = c; });
  const host = $("bays");
  let html = "";
  for (let b = 0; b < bays; b++) {
    html += '<div class="bay"><div class="stack">';
    for (let t = 0; t < tiers; t++) {
      html += '<div class="tierrow" style="--rows:' + rowsN + '">';
      for (let r = 0; r < rowsN; r++) {
        const slot = b * rowsN * tiers + t * rowsN + r, c = bySlot[slot];
        if (!c) { html += '<div class="box empty"></div>'; continue; }
        const dim = shipFilter === "missing" && c.status !== "missing" ? 0.22
          : shipFilter === "weak" && !(c.weak && c.status === "present") ? 0.22 : 1;
        const cls = ["box", c.status, c.weak && c.status === "present" ? "weak" : "",
                     selectedEpc === c.epc ? "sel" : ""].filter(Boolean).join(" ");
        const title = c.container_no + "  (" + c.line_name + ")\n" + posText(c) +
          "\nStatus: " + (ST_LABEL[c.status] || c.status) +
          "\nCargo: " + c.cargo + " · " + fmt(c.weight_t, 1) + " t → " + c.destination +
          "\nSignal: " + (isNum(c.rssi) ? c.rssi + " dBm" : "--") + " · reads " + (c.reads || 0) +
          "\nLast read: " + fmtAgo(c.seconds_since) + "\nEPC: " + c.epc;
        html += '<div class="' + cls + '" style="background:' + c.color + ';opacity:' + dim + '" ' +
          'data-epc="' + c.epc + '" title="' + esc(title) + '">' +
          (c.status === "missing" ? '<span class="bang">!</span>' : "") +
          '<span class="dot"></span>' + esc(c.line_code || "") +
          '<span class="bno2">' + esc(shortNo(c.container_no)) + '</span></div>';
      }
      html += '</div>';
    }
    html += '</div><div class="bno">BAY ' + String(b * 2 + 1).padStart(2, "0") + '</div></div>';
  }
  host.innerHTML = html;

  // tags read after every slot is taken: still registered, just not stowed
  const spill = (RF.containers || []).filter(c => c.slot === null || c.slot === undefined);
  const ov = $("overflow");
  if (spill.length) {
    ov.style.display = "flex";
    ov.innerHTML = '<span><b>' + spill.length + ' container' + (spill.length > 1 ? "s" : "") +
      '</b> read with no free slot on the ' + (bays * rowsN * tiers) +
      '-slot bay plan - still in the manifest:</span>' +
      spill.slice(0, 12).map(c => '<span class="ob" style="background:' + c.color + '" onclick="selectBox(\'' + c.epc +
        '\')" title="' + esc(c.container_no) + '">' + esc(c.line_code) + " " + esc(shortNo(c.container_no)) + '</span>').join("") +
      (spill.length > 12 ? '<span>+' + (spill.length - 12) + ' more</span>' : "");
  } else { ov.style.display = "none"; ov.innerHTML = ""; }

  const s = RF.stats || {}, se = RF.session || {};
  setText("legend-count", se.active
    ? ((s.total || 0) - (s.unstowed || 0)) + " of " + (s.slots || 0) + " slots filled · " +
      (s.present || 0) + " answering · " + (s.missing || 0) + " missing · " +
      (s.untracked || 0) + " discharged"
    : "no inventory session - the bay plan fills up as tags are read");
}

// ---------- signal list ----------
function renderRssiList() {
  const items = (RF.containers || []).filter(c => c.tracked)
    .sort((a, b) => (b.status === "missing" ? 1 : 0) - (a.status === "missing" ? 1 : 0) || (b.rssi ?? -120) - (a.rssi ?? -120))
    .slice(0, 14);
  if (!items.length) { $("rssi-list").innerHTML = '<div class="empty">No tags yet</div>'; return; }
  $("rssi-list").innerHTML = items.map(c => {
    const v = c.status === "missing" ? null : c.rssi;
    const pct = isNum(v) ? Math.max(4, Math.min(100, (v + 95) / 45 * 100)) : 100;
    const col = c.status === "missing" ? "#dc2626" : rssiColor(v);
    return '<div class="rssi-row"><span class="nm" title="' + esc(c.container_no) + '">' + esc(c.line_code) + " " + shortNo(c.container_no) +
      '</span><span class="bar"><i style="width:' + pct + '%;background:' + col +
      (c.status === "missing" ? ";background-image:repeating-linear-gradient(45deg,rgba(255,255,255,.45) 0 4px,transparent 4px 8px)" : "") +
      '"></i></span><span class="vv">' + (c.status === "missing" ? "lost" : (isNum(v) ? v + " dB" : "--")) + '</span></div>';
  }).join("");
}
function renderLineDonut() {
  const parts = (RF.stats.lines || []).map(l => ({ label: l.name, value: l.total, color: l.color }));
  if (!parts.length) { const p = prep("donut-lines"); if (p) emptyMsg(p, "No containers yet"); $("legend-lines").innerHTML = ""; return; }
  drawDonut("donut-lines", parts);
  const lines = RF.stats.lines || [];
  $("legend-lines").innerHTML = lines.map(l => '<div class="row"><span><i style="background:' + l.color + '"></i>' + esc(l.name) +
    '</span><span><b>' + l.total + '</b> box' + (l.total > 1 ? "es" : "") +
    (l.missing ? ' &middot; <span style="color:#dc2626;font-weight:700">' + l.missing + ' missing</span>' : "") + '</span></div>').join("");
}

// ---------- antenna sweep: half-circle sector scan ----------
// The antenna sits at the bottom centre and scans the 180 degrees in front of
// it. A tag's BEARING comes from its stowage slot (so a box always sits on the
// same line of the fan) and its DISTANCE from the signal strength.
function tagBearing(c, i, total) {
  const slots = (RF.stats && RF.stats.slots) ? RF.stats.slots : 20;
  const k = isNum(c.slot) ? (c.slot + 0.5) / slots : (i + 0.5) / Math.max(1, total);
  return -Math.PI + Math.max(0.03, Math.min(0.97, k)) * Math.PI;   // -PI (left) .. 0 (right)
}
function drawRadar() {
  const p = prep("radar"); if (!p || !RF) return; const { ctx, w, h } = p;
  const cx = w / 2, cy = h - 30, R = Math.min(w * 0.46, cy - 22);
  ctx.fillStyle = "#0b131e"; ctx.fillRect(0, 0, w, h);

  // range rings, half only
  ctx.font = "9.5px " + FONT;
  [[1, "-95 dBm"], [0.75, "-83"], [0.5, "-71"], [0.25, "-58"]].forEach(([f, lbl]) => {
    ctx.beginPath(); ctx.arc(cx, cy, R * f, Math.PI, Math.PI * 2);
    ctx.strokeStyle = "#1e3348"; ctx.lineWidth = 1; ctx.stroke();
    ctx.fillStyle = "#64748b"; ctx.textAlign = "left";
    ctx.fillText(lbl, cx + 5, cy - R * f + 11);
  });
  // bearing spokes every 30 degrees
  ctx.strokeStyle = "#162638"; ctx.lineWidth = 1;
  for (let k = 0; k <= 6; k++) {
    const a = -Math.PI + k / 6 * Math.PI;
    ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + Math.cos(a) * R, cy + Math.sin(a) * R); ctx.stroke();
  }
  // base line = the antenna face
  ctx.strokeStyle = "#2b4560"; ctx.lineWidth = 1.5;
  ctx.beginPath(); ctx.moveTo(cx - R, cy); ctx.lineTo(cx + R, cy); ctx.stroke();

  // sweep wedge, trailing the beam
  const WEDGE = 0.42;
  const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, R);
  g.addColorStop(0, "rgba(15,157,120,0.32)"); g.addColorStop(1, "rgba(15,157,120,0)");
  const from = sweepDir > 0 ? sweep - WEDGE : sweep, to = sweepDir > 0 ? sweep : sweep + WEDGE;
  ctx.beginPath(); ctx.moveTo(cx, cy);
  ctx.arc(cx, cy, R, Math.max(-Math.PI, from), Math.min(0, to));
  ctx.closePath(); ctx.fillStyle = g; ctx.fill();
  ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + Math.cos(sweep) * R, cy + Math.sin(sweep) * R);
  ctx.strokeStyle = "rgba(15,157,120,0.8)"; ctx.lineWidth = 1.6; ctx.stroke();

  // tags: one pass for the dots, a second for the labels so they can be
  // de-cluttered (only what the beam just passed, and never overlapping)
  const tags = (RF.containers || []).filter(c => c.tracked);
  const LABEL_WINDOW = 0.22;
  const marks = tags.map((c, i) => {
    const a = tagBearing(c, i, tags.length);
    const miss = c.status === "missing";
    const strength = (!miss && isNum(c.rssi)) ? Math.max(0, Math.min(1, (-c.rssi - 40) / 48)) : 1;
    const r = R * (0.22 + 0.78 * strength);
    return { c: c, a: a, miss: miss, x: cx + Math.cos(a) * r, y: cy + Math.sin(a) * r,
             delta: Math.abs(a - sweep), col: miss ? "#dc2626" : (c.color || "#0f9d78") };
  });
  marks.forEach(m => {
    const lit = m.delta < WEDGE + 0.25;
    if (lit || m.miss) {
      ctx.beginPath(); ctx.arc(m.x, m.y, m.miss ? 13 : 9 + (WEDGE + 0.25 - m.delta) * 8, 0, Math.PI * 2);
      ctx.fillStyle = m.col + (m.miss ? "33" : "2e"); ctx.fill();
    }
    ctx.globalAlpha = m.c.status === "unknown" ? 0.4 : 1;
    ctx.beginPath(); ctx.arc(m.x, m.y, m.miss ? 6 : 4.5, 0, Math.PI * 2);
    ctx.fillStyle = m.miss ? "#fff" : m.col; ctx.fill();
    ctx.lineWidth = m.miss ? 2.2 : 1.2;
    ctx.strokeStyle = m.miss ? "#dc2626" : "rgba(255,255,255,0.92)"; ctx.stroke();
    ctx.globalAlpha = 1;
  });
  // priority: missing, then selected, then whatever the beam is passing
  const boxes = [];
  marks.filter(m => m.miss || selectedEpc === m.c.epc || m.delta < LABEL_WINDOW)
       .sort((p1, p2) => (p2.miss - p1.miss) ||
                         ((selectedEpc === p2.c.epc) - (selectedEpc === p1.c.epc)) ||
                         (p1.delta - p2.delta))
       .forEach(m => {
    const label = m.c.line_code + " " + shortNo(m.c.container_no);
    const right = m.x > cx, tw = label.length * 5.4 + 6;
    const lx = m.x + (right ? 9 : -9), ly = m.y + 3;
    const box = { x1: right ? lx : lx - tw, x2: right ? lx + tw : lx, y1: ly - 9, y2: ly + 4 };
    if (boxes.some(b => box.x1 < b.x2 && box.x2 > b.x1 && box.y1 < b.y2 && box.y2 > b.y1)) return;
    boxes.push(box);
    ctx.font = (m.miss ? "700 " : "") + "9.5px " + FONT;
    ctx.textAlign = right ? "left" : "right";
    ctx.globalAlpha = (m.miss || selectedEpc === m.c.epc) ? 1 : 0.45 + (LABEL_WINDOW - m.delta) * 2.2;
    ctx.lineWidth = 3; ctx.strokeStyle = "rgba(11,19,30,0.95)";
    ctx.strokeText(label, lx, ly);
    ctx.fillStyle = m.miss ? "#f87171" : "#cbd5e1";
    ctx.fillText(label, lx, ly);
    ctx.globalAlpha = 1;
  });

  // antenna housing on the base line
  ctx.fillStyle = "#1b4965";
  ctx.beginPath(); ctx.roundRect(cx - 26, cy - 1, 52, 15, [3, 3, 5, 5]); ctx.fill();
  ctx.beginPath(); ctx.moveTo(cx - 9, cy - 1); ctx.lineTo(cx, cy - 10); ctx.lineTo(cx + 9, cy - 1); ctx.closePath(); ctx.fill();
  ctx.fillStyle = "#fff"; ctx.font = "700 8.5px " + FONT; ctx.textAlign = "center";
  ctx.fillText("ANT " + ((RF.reader || {}).antenna ?? 1), cx, cy + 10);

  // footnotes
  ctx.fillStyle = "#98a2b3"; ctx.font = "10px " + FONT;
  ctx.textAlign = "left"; ctx.fillText("port side", 6, cy - 6);
  ctx.textAlign = "right"; ctx.fillText("starboard", w - 6, cy - 6);
  ctx.textAlign = "left"; ctx.fillText("closer to the antenna = stronger return", 6, h - 6);
  ctx.textAlign = "right";
  ctx.fillText(tags.length + " tags · " + tags.filter(c => c.status === "missing").length + " lost", w - 6, h - 6);
}

// ---------- presence heat map ----------
function drawHeat() {
  const c = $("heat"); if (!c || !TL) return;
  const list = TL.containers || [], frames = TL.frames || [];
  const rowH = 11, pad = 6, labelW = 118;
  c.style.height = Math.max(60, list.length * rowH + pad * 2 + 14) + "px";
  const p = prep("heat"); if (!p) return; const { ctx, w, h } = p;
  if (!list.length || !frames.length) { emptyMsg(p, "Waiting for the first inventory rounds..."); return; }
  const cw = Math.max(1, (w - labelW - 8) / frames.length);
  ctx.font = "9.5px " + FONT; ctx.textBaseline = "middle";
  list.forEach((c0, i) => {
    const y = pad + i * rowH;
    ctx.fillStyle = "#667085"; ctx.textAlign = "left";
    ctx.fillText((c0.line_code || "") + " " + shortNo(c0.container_no), 0, y + rowH / 2);
    ctx.fillStyle = c0.color || "#94a3b8"; ctx.fillRect(labelW - 10, y + 2, 3, rowH - 4);
    frames.forEach((f, j) => {
      const v = f.present ? f.present[c0.epc] : undefined;
      ctx.fillStyle = !f.live ? "#e5e9ef" : v === 1 ? "#0f9d78" : v === 0 ? "#dc2626" : "#eef1f5";
      ctx.globalAlpha = !f.live ? 0.7 : 1;
      ctx.fillRect(labelW + j * cw, y + 1.5, Math.max(1, cw - 0.4), rowH - 3);
      ctx.globalAlpha = 1;
    });
  });
  ctx.textBaseline = "alphabetic"; ctx.fillStyle = "#98a2b3"; ctx.textAlign = "left";
  ctx.fillText("- " + Math.round(TL.window_s || 0) + " s", labelW, h - 3);
  ctx.textAlign = "right"; ctx.fillText("now", w, h - 3);
  setText("heat-sub", "One row per tracked container, newest on the right. Green = answering, red = not detected, grey = reader not scanning. Window " +
    Math.round(TL.window_s || 0) + " s.");
}

// ---------- drawer ----------
function selectBox(epc) {
  selectedEpc = epc;
  if (activeTab !== "ship") showTab("ship");
  renderBays(); renderDrawer();
}
function selected() { return (RF && RF.containers || []).find(c => c.epc === selectedEpc) || null; }
function renderDrawer() {
  const c = selected();
  $("dw-body").style.display = c ? "block" : "none";
  $("dw-hint").style.display = c ? "none" : "block";
  if (!c) return;
  $("dw-line").style.background = c.color; $("dw-line").textContent = c.line_name;
  setText("dw-no", c.container_no);
  setText("dw-epc", "EPC " + c.epc);
  const rows = [
    ["Status", '<span class="st ' + c.status + '">' + (ST_LABEL[c.status] || c.status) + "</span>"],
    ["Stowage", posText(c)],
    ["ISO type", esc(c.iso_type || "--")],
    ["Cargo", esc(c.cargo || "--")],
    ["Gross weight", fmt(c.weight_t, 1) + " t"],
    ["Destination", esc(c.destination || "--")],
    ["Seal", esc(c.seal || "--")],
    ["Signal", (isNum(c.rssi) ? c.rssi + " dBm " : "-- ") + sigBars(c.status === "missing" ? null : c.rssi)],
    ["Antenna / freq", (c.antenna ?? "--") + " / " + (isNum(c.freq_khz) && c.freq_khz ? (c.freq_khz / 1000).toFixed(3) + " MHz" : "--")],
    ["Read count", (c.reads || 0).toLocaleString()],
    ["Last read", fmtAgo(c.seconds_since)],
    ["First seen", c.first_seen ? new Date(c.first_seen * 1000).toLocaleString() : "--"],
  ];
  if (c.status === "missing") rows.splice(2, 0, ["Missing for", fmtClock(c.missing_for_s)]);
  $("dw-rows").innerHTML = rows.map(r => '<div class="r"><span>' + r[0] + "</span><b>" + r[1] + "</b></div>").join("");
  $("dw-track").textContent = c.tracked ? "Discharge" : "Track again";
  drawSparkline("dw-rssi", rssiHist[c.epc] || [], c.status === "missing" ? "#dc2626" : "#0f9d78");
}
function toggleTracking() { const c = selected(); if (c) setTracking(c.epc, c.tracked ? 0 : 1); }
async function setTracking(epc, tracked) {
  await fetch("/api/rfid/container/" + epc + "/tracking", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ tracked: tracked }),
  });
  toast(tracked ? "Tracking resumed" : "Marked as discharged", tracked ? "Alarms are active again for this box." : "No alarm will be raised for this container.", "good");
  loadRfid();
}
async function ackForSelected() {
  const c = selected(); if (!c || !RF.alerts) return;
  const ids = RF.alerts.filter(a => a.epc === c.epc).map(a => a.id);
  if (!ids.length) { toast("Nothing to acknowledge", "No open alert for " + c.container_no); return; }
  await fetch("/api/rfid/alerts/ack", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids: ids }) });
  loadRfid(); loadEvents();
}
async function ackAll() {
  await fetch("/api/rfid/alerts/ack", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ all: true }) });
  setSiren(false);
  toast("Alerts acknowledged", "The log keeps the full history.", "good");
  loadRfid(); loadEvents();
}

// ---------- ESP32 reboot ----------
let rebootTimer = null;
async function rebootEsp32() {
  if (rebootTimer) return;
  if (!confirm("Reboot the ESP32?\n\n\u2022 both cranes stop immediately\n" +
               "\u2022 the RFID reader restarts and re-initialises\n" +
               "\u2022 the running inventory session ends and its container records are deleted\n\n" +
               "The board is usually back in about 15 seconds.")) return;
  const btn = $("reboot-btn"), lbl = $("reboot-label");
  btn.disabled = true; btn.classList.add("busy");
  try {
    const r = await fetch("/api/esp32/reboot", { method: "POST" });
    const d = await r.json();
    toast("ESP32 rebooting", d.message || "The board is restarting.", "bad");
  } catch (e) {
    toast("Reboot sent", "No reply from the backend - the board may already be restarting.");
  }
  let left = 15;
  lbl.textContent = "Rebooting " + left + "s";
  rebootTimer = setInterval(() => {
    left--;
    lbl.textContent = left > 0 ? "Rebooting " + left + "s" : "Reboot ESP32";
    if (left <= 0) {
      clearInterval(rebootTimer); rebootTimer = null;
      btn.disabled = false; btn.classList.remove("busy");
      if (D && D.connected) toast("ESP32 back online", "The reader re-initialises and a new session starts when the inventory runs.", "good");
    }
  }, 1000);
}

// ---------- reader actions ----------
async function rfAction(action) {
  try {
    const r = await fetch("/api/rfid/" + action, { method: "POST" });
    const b = await r.json();
    if (!r.ok) toast("Reader command failed", b.error || ("HTTP " + r.status), "bad");
    else toast("Reader: " + action, "Command accepted by the ESP32.", "good");
  } catch (e) { toast("Reader command failed", String(e), "bad"); }
  loadRfid();
}
function toggleInventory() { rfAction(RF && RF.reader && RF.reader.running ? "stop" : "start"); }
async function resetRegistry() {
  if (!confirm("Delete every container, alert and scan record? The reader keeps running and will register the tags again as it sees them.")) return;
  await fetch("/api/rfid/registry/reset", { method: "POST" });
  selectedEpc = null; TL = null;
  toast("Registry cleared", "Tags will be re-registered as they are read.", "good");
  loadRfid(); loadEvents();
}

// ---------- manifest ----------
function manifestRows() {
  if (!RF) return [];
  const q = ($("mf-search").value || "").toLowerCase().trim();
  const lineSel = $("mf-line").value;
  let list = (RF.containers || []).slice();
  if (mfFilter === "present") list = list.filter(c => c.status === "present");
  else if (mfFilter === "missing") list = list.filter(c => c.status === "missing");
  else if (mfFilter === "untracked") list = list.filter(c => !c.tracked);
  if (lineSel) list = list.filter(c => c.line_code === lineSel);
  if (q) list = list.filter(c => [c.container_no, c.line_name, c.line_code, c.epc, c.cargo, c.destination,
    c.iso_type, c.seal, "bay " + c.bay].join(" ").toLowerCase().includes(q));
  const sort = $("mf-sort").value;
  const rank = { missing: 0, present: 1, unknown: 2, untracked: 3 };
  list.sort((a, b) => {
    if (sort === "status") return (rank[a.status] - rank[b.status]) || (a.slot - b.slot);
    if (sort === "line") return (a.line_name || "").localeCompare(b.line_name || "") || (a.slot - b.slot);
    if (sort === "rssi") return (b.rssi ?? -120) - (a.rssi ?? -120);
    if (sort === "reads") return (b.reads || 0) - (a.reads || 0);
    if (sort === "seen") return (a.seconds_since ?? 9e9) - (b.seconds_since ?? 9e9);
    return (a.slot ?? 999) - (b.slot ?? 999);
  });
  return list;
}
function renderManifest() {
  if (!RF) return;
  const sel = $("mf-line");
  if (sel.options.length <= 1 && (RF.lines || []).length) {
    sel.innerHTML = '<option value="">All lines</option>' +
      RF.lines.map(l => '<option value="' + l.code + '">' + esc(l.name) + "</option>").join("");
  }
  const se = RF.session || {};
  setText("mf-sub", se.active
    ? "Every tag detected in the running inventory session, with its real container identity. Click a row to edit it. The records are deleted when the inventory is stopped."
    : "No inventory session is running, so there are no container records. Start the inventory to register the tags the reader detects.");
  const list = manifestRows(), body = $("mf-body");
  if (!list.length) {
    body.innerHTML = '<tr><td colspan="11" class="empty">' + (!se.active
      ? "No inventory session running - press Start inventory on the Ship bay plan or Reader tab"
      : (RF.containers || []).length ? "No container matches this filter"
      : "No tag detected yet in this session") + "</td></tr>";
    setText("mf-count", "0 of " + ((RF.containers || []).length) + " containers");
    return;
  }
  body.innerHTML = list.map(c => '<tr class="clickable ' + (c.status === "missing" ? "row-missing" : !c.tracked ? "row-untracked" : "") +
    '" onclick="selectBox(\'' + c.epc + '\');openEditor()">' +
    '<td><b>' + esc(c.container_no) + '</b></td>' +
    '<td>' + lineChip(c) + '</td>' +
    '<td><span class="st ' + c.status + '">' + (ST_LABEL[c.status] || c.status) + '</span></td>' +
    '<td class="num">' + posText(c) + '</td>' +
    '<td>' + esc(c.cargo) + '</td>' +
    '<td class="r num">' + fmt(c.weight_t, 1) + ' t</td>' +
    '<td>' + esc(c.destination) + '</td>' +
    '<td class="r num">' + (c.status === "missing" ? '<span style="color:#dc2626">lost</span>' : (isNum(c.rssi) ? c.rssi + " dBm " : "-- ") + sigBars(c.rssi)) + '</td>' +
    '<td class="r num">' + (c.reads || 0) + '</td>' +
    '<td class="r num">' + fmtAgo(c.seconds_since) + '</td>' +
    '<td style="font-family:ui-monospace,Consolas,monospace;font-size:11px">' + esc(c.epc) + '</td></tr>').join("");
  const s = RF.stats || {};
  setText("mf-count", list.length + " of " + (s.total || 0) + " containers shown · " + (s.present || 0) +
    " on board · " + (s.missing || 0) + " missing · " + (s.untracked || 0) + " discharged");
}

// ---------- editor ----------
function openEditor() {
  const c = selected(); if (!c) return;
  const line = $("ed-line");
  line.innerHTML = (RF.lines || []).map(l => '<option value="' + l.code + '"' + (l.code === c.line_code ? " selected" : "") + ">" + esc(l.name) + "</option>").join("");
  $("cargo-list").innerHTML = (RF.cargo_types || []).map(x => '<option value="' + esc(x) + '">').join("");
  $("dest-list").innerHTML = (RF.destinations || []).map(x => '<option value="' + esc(x) + '">').join("");
  $("iso-list").innerHTML = (RF.iso_types || []).map(x => '<option value="' + esc(x) + '">').join("");
  setText("ed-epc", "EPC " + c.epc + "  ·  " + posText(c));
  $("ed-no").value = c.container_no || ""; $("ed-cargo").value = c.cargo || "";
  $("ed-weight").value = isNum(c.weight_t) ? c.weight_t : ""; $("ed-dest").value = c.destination || "";
  $("ed-iso").value = c.iso_type || ""; $("ed-seal").value = c.seal || "";
  $("ed-bay").value = c.bay; $("ed-row").value = c.row_no; $("ed-tier").value = c.tier;
  $("editor").classList.add("on");
}
function closeEditor() { $("editor").classList.remove("on"); }
async function saveEditor() {
  const c = selected(); if (!c) return;
  const body = {
    line_code: $("ed-line").value, container_no: $("ed-no").value.trim().toUpperCase(),
    cargo: $("ed-cargo").value.trim(), weight_t: $("ed-weight").value,
    destination: $("ed-dest").value.trim(), iso_type: $("ed-iso").value.trim().toUpperCase(),
    seal: $("ed-seal").value.trim(), bay: $("ed-bay").value, row_no: $("ed-row").value, tier: $("ed-tier").value,
  };
  try {
    const r = await fetch("/api/rfid/container/" + c.epc, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) throw new Error("HTTP " + r.status);
    toast("Manifest saved", body.container_no, "good");
  } catch (e) { toast("Save failed", String(e), "bad"); }
  closeEditor();
  await loadRfid();
  renderManifest();
}

// ---------- reader tab + event log ----------
function renderReader() {
  if (!RF) return;
  const rd = RF.reader || {}, cfg = RF.cfg || {};
  setText("rd-init", !rd.online ? "OFFLINE" : rd.initialized ? "READY" : "NOT READY");
  $("rd-init").style.color = !rd.online ? "#dc2626" : rd.initialized ? "#0f9d78" : "#d97706";
  setText("rd-phase", "firmware phase " + (rd.phase || "--"));
  const sweeping = rd.power_sweep_state === 1;
  setText("rd-run", sweeping ? "POWER CHECK" : rd.running ? "SCANNING" : "STOPPED");
  $("rd-run").style.color = sweeping ? "#d97706" : rd.running ? "#0f9d78" : "#64748b";
  setText("rd-uptime", "ESP32 up " + fmtClock(rd.uptime_s));
  setText("rd-power", isNum(rd.power_cdbm) && rd.power_cdbm ? (rd.power_cdbm / 100).toFixed(2) + " dBm" : "--");
  setText("rd-ant", "antenna " + (rd.antenna ?? "--"));
  const sweepLabels = {0:"Pending",1:"Applying",2:"Manual power configured",3:"Manual",4:"Cancelled",5:"Power error"};
  setText("rd-power-sweep", sweepLabels[rd.power_sweep_state] || "Unknown");
  const sweepPowerLabel = sweeping
    ? "testing " + ((rd.power_cdbm || 0) / 100).toFixed(2) + " dBm"
    : "selected " + ((rd.power_sweep_selected_cdbm || rd.power_cdbm || 0) / 100).toFixed(2) + " dBm";
  setText("rd-power-sweep-power", ((rd.power_sweep_min_cdbm || 2000) / 100).toFixed(2) + "–" +
    ((rd.power_sweep_max_cdbm || 3000) / 100).toFixed(2) + " dBm · " + sweepPowerLabel);
  setText("rd-power-sweep-tags", "Automatic sweep disabled");
  setText("rd-power-sweep-message", rd.power_sweep_message || "--");
  setText("rd-unique", rd.unique_tags ?? "--");
  setText("rd-maxtags", "reader table holds " + (rd.max_tags || 60));
  setText("rd-reads", isNum(rd.total_reads) ? rd.total_reads.toLocaleString() : "--");
  setText("rd-rate", (rd.read_rate || 0) + " reads / s");
  setText("rd-frames", isNum(rd.frames) ? rd.frames.toLocaleString() : "--");
  setText("rd-crc", rd.bad_crc ?? "--");
  setText("rd-invalid", (rd.invalid_tags ?? 0) + " invalid reports");
  setText("rd-error", rd.error || "none");
  $("rd-error").style.color = rd.error ? "#dc2626" : "";
  setText("rd-reply", rd.last_reply || "--");
  setText("rd-frame", rd.last_frame || "--");
  setText("rd-esp", cfg.esp32 || "--");
  setText("rd-missafter", (cfg.status_confirm_sec || 3) + " s continuous sensor state");
  setText("reader-sub", "IDE3700 / Moduletech UHF reader on the crane ESP32 · " + (cfg.esp32 || ""));
  const dev = D || {};
  setText("rd-motor2", dev.motor2_dir
    ? dev.motor2_dir + " · drive output " + (dev.motor2_dir === "forward" || dev.motor2_dir === "reverse" ? "ON" : "OFF")
    : "--");
  const brown = typeof dev.reset_reason === "string" && dev.reset_reason.indexOf("BROWNOUT") >= 0;
  setText("rd-reset", dev.reset_reason
    ? dev.reset_reason + (isNum(dev.boots) ? "  ·  boot #" + dev.boots : "") +
      (isNum(dev.uptime_s) ? "  ·  up " + fmtClock(dev.uptime_s) : "")
    : "--");
  $("rd-reset").style.color = brown ? "#dc2626" : "";
  $("rd-reset").style.fontWeight = brown ? "700" : "";
  renderReaderAlarms();
  renderEvents();
}
async function loadEvents() {
  try { events = await (await fetch("/api/rfid/events?limit=150", { cache: "no-store" })).json(); } catch (e) { return; }
  if (activeTab === "reader") renderEvents();
}
const EV_TITLE = { missing: "Container not detected", returned: "Container detected again", new: "Container registered",
  reader_down: "Tracking paused", reader_up: "Tracking resumed", edited: "Manifest edited",
  tracking: "Tracking changed", cleared: "Tag table cleared",
  session_start: "Inventory session started", session_end: "Inventory session ended" };
function renderEvents() {
  let list = events || [];
  if (evFilter === "alert") list = list.filter(e => e.severity === "alert");
  else if (evFilter === "unacked") list = list.filter(e => !e.ack);
  else if (evFilter === "session") {
    const id = (RF && RF.session) ? RF.session.id : null;
    list = id ? list.filter(e => e.session_id === id) : [];
  }
  const host = $("ev-list");
  if (!list.length) {
    host.innerHTML = '<div class="empty">' + (evFilter === "session" && !(RF && RF.session && RF.session.id)
      ? "No inventory session is running" : "No events match this filter") + "</div>";
    return;
  }
  host.innerHTML = list.slice(0, 120).map(e => '<div class="evt ' + (e.severity || "info") + '">' +
    '<div class="when">' + new Date(e.ts * 1000).toLocaleString() + '</div>' +
    '<div class="what"><b>' + (EV_TITLE[e.kind] || e.kind) + '</b><div class="d">' + esc(e.detail || "") + '</div></div>' +
    '<div>' + (e.ack ? '<span class="tag mute">acknowledged</span>'
      : '<button class="btn ghost sm" onclick="ackOne(' + e.id + ')">Acknowledge</button>') + '</div></div>').join("");
}
async function ackOne(id) {
  await fetch("/api/rfid/alerts/ack", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids: [id] }) });
  loadEvents(); loadRfid();
}

// ======================================================================
//  WIRING
// ======================================================================
buildTiles("tiles-dc", "dc"); buildTiles("tiles-sv", "sv"); buildTiles("tiles-road", "road"); live.total = [];
paintSoundBtn();

$("tabbar").addEventListener("click", e => { const b = e.target.closest("button[data-tab]"); if (b) showTab(b.dataset.tab); });
$("range-toggle").addEventListener("click", e => { const b = e.target.closest("button[data-range]"); if (b) loadHistory(b.dataset.range); });
$("bays").addEventListener("click", e => { const b = e.target.closest(".box[data-epc]"); if (b) selectBox(b.dataset.epc); });
$("ship-filter").addEventListener("click", e => {
  const b = e.target.closest("button[data-f]"); if (!b) return;
  shipFilter = b.dataset.f;
  document.querySelectorAll("#ship-filter button").forEach(x => x.classList.toggle("on", x === b));
  renderBays();
});
$("mf-filter").addEventListener("click", e => {
  const b = e.target.closest("button[data-f]"); if (!b) return;
  mfFilter = b.dataset.f;
  document.querySelectorAll("#mf-filter button").forEach(x => x.classList.toggle("on", x === b));
  renderManifest();
});
$("ev-filter").addEventListener("click", e => {
  const b = e.target.closest("button[data-f]"); if (!b) return;
  evFilter = b.dataset.f;
  document.querySelectorAll("#ev-filter button").forEach(x => x.classList.toggle("on", x === b));
  renderEvents();
});
document.addEventListener("keydown", e => { if (e.key === "Escape") closeEditor(); });
window.addEventListener("resize", () => {
  if (activeTab === "trends") renderHistory();
  else if (activeTab === "ship") { renderLive(); drawRadar(); drawHeat(); }
  else renderLive();
});
window.addEventListener("hashchange", () => showTab((location.hash || "#overview").slice(1)));

// sector scan: the beam runs to one side, then back again
sweepTimer = setInterval(() => {
  if (activeTab !== "ship") return;
  sweep += 0.055 * sweepDir;
  if (sweep >= 0) { sweep = 0; sweepDir = -1; }
  else if (sweep <= -Math.PI) { sweep = -Math.PI; sweepDir = 1; }
  drawRadar();
}, 55);

showTab((location.hash || "#overview").slice(1));
refresh().then(() => loadHistory(currentRange));
loadRfid(); loadEvents();
setInterval(refresh, 1000);
setInterval(loadRfid, 1000);
setInterval(()=>{if(activeTab==="rfid-settings")loadReaderPower();if(activeTab==="access")loadAccess();},1500);
setInterval(loadEvents, 10000);
setInterval(loadTimeline, 8000);
setInterval(() => loadHistory(currentRange), 15000);
</script>
</body>
</html>
"""


@app.get("/")
@app.get("/control-center")
@app.get("/rfid-settings")
@app.get("/unauthorized-access")
def dashboard():
    """Tabbed dashboard. Add ?embed=1 for a transparent page background (Cupola)."""
    page = (DASHBOARD_HTML
            .replace("{{PORT_NAME}}", html_lib.escape(PORT_NAME))
            .replace("{{CRANES}}", html_lib.escape(CRANE_ID))
            .replace("{{BERTH}}", html_lib.escape(BERTH)))
    if request.args.get("embed", "0") == "1":
        page = page.replace("<body>", '<body class="embed">', 1)
    tab = request.args.get("tab") or {"/control-center":"control-center", "/rfid-settings":"rfid-settings", "/unauthorized-access":"access"}.get(request.path)
    if tab not in ("overview", "crane1", "crane2", "road", "trends", "ship", "manifest", "reader", "rfid-settings", "access", "control-center"):
        tab = None
    if tab:
        page = page.replace("</body>", f"<script>showTab({json.dumps(tab)});</script></body>", 1)
    return Response(page, mimetype="text/html", headers={"Cache-Control":"no-store, no-cache, must-revalidate", "X-Seaport-Build":"2026-12-15-MOSFET-PWM-R5"})

