"""
Sea_port - Crane 1 (trolley) + Crane 2 (DC motor) + RFID container tracking
=========================================================================

Modular package entrypoint:
  - seaport/config.py     : hardware, vessel, and polling configuration
  - seaport/state.py      : Flask app instance and shared thread-safe state
  - seaport/db.py         : SQLite schema, telemetry logging, and counters
  - seaport/rfid.py       : container registry, ISO 6346 IDs, and bay plan
  - seaport/telemetry.py  : ESP32 polling loop, cycle accounting, and access eval
  - seaport/routes_api.py : REST API endpoints (/api/*)
  - seaport/widgets.py    : Cupola360 HUD widgets (/widget/*) and /display
  - seaport/dashboard.py  : main tabbed SCADA dashboard (/)

Run:  python updated_app_seaport.py
"""

import threading

from seaport import app
from seaport.config import (
    BAY_COUNT,
    ESP32_BASE_URL,
    MOVE_RUN_S,
    PRELOAD_COUNT,
    RFID_STATUS_CONFIRM_SEC,
    ROW_COUNT,
    TIER_COUNT,
    VESSEL_NAME,
    VOYAGE_NO,
)
from seaport.portguard import pg_alarm_loop, pg_camera_loop
from seaport.telemetry import poll_loop


if __name__ == "__main__":
    threading.Thread(target=pg_alarm_loop, daemon=True).start()
    threading.Thread(target=pg_camera_loop, daemon=True).start()
    threading.Thread(target=poll_loop, daemon=True).start()
    print("")
    print("==================================================")
    print(" Sea_port - cranes + RFID container tracking")
    print("==================================================")
    print(" Dashboard      : http://localhost:5003")
    print(" PortGuard      : http://localhost:5003/portguard")
    print(" DLT Widgets    : http://localhost:5003/portguard/widgets")
    print("   tabs         : #overview #crane1 #crane2 #road #trends")
    print("                  #ship #manifest #reader #control-center")
    print(" Build          : 2026-12-15-MOSFET-PWM-R5")
    print(" Control Center : http://localhost:5003/control-center")
    print(" RFID Settings  : http://localhost:5003/rfid-settings")
    print(" Access         : http://localhost:5003/unauthorized-access")
    print(" Display        : http://localhost:5003/display")
    print(" Sensor widget  : http://localhost:5003/widget/sensors")
    print(" Control widget : http://localhost:5003/widget/control?motor=dc")
    print("                  http://localhost:5003/widget/control?motor=motor2")
    print(" ESP32          :", ESP32_BASE_URL)
    print(f" Move cycle     : clockwise only, {MOVE_RUN_S}s per out-and-back trip")
    print(
        f" Containers     : {VESSEL_NAME} {VOYAGE_NO} - "
        f"{BAY_COUNT}x{ROW_COUNT}x{TIER_COUNT} = "
        f"{BAY_COUNT * ROW_COUNT * TIER_COUNT} slots "
        f"({PRELOAD_COUNT} pre-loaded, "
        f"{BAY_COUNT * ROW_COUNT * TIER_COUNT - PRELOAD_COUNT} free for tags)"
    )
    print(f" Status confirm : after {RFID_STATUS_CONFIRM_SEC:.0f}s of continuous sensor state")
    print("==================================================")
    print("")
    app.run(host="0.0.0.0", port=5003, threaded=True, use_reloader=False)
