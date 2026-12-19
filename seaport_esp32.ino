#include <Arduino.h>
#include <Preferences.h>
#include <esp_arduino_version.h>
#include <Wire.h>
#include <Adafruit_INA219.h>
#include <WiFi.h>
#include <WebServer.h>
#include <esp_system.h>
#include <string.h>

// ======================================================================
//  MERGED BUILD
//  - Crane trolley and road motor are now driven as SINGLE MOSFET gates
//    with PWM speed control (no H-bridge, no reverse):
//        Crane trolley -> GPIO19   (was L298N IN3/IN4 19/18)
//        Road / truck  -> GPIO32   (was L298N IN1/IN2 14/33)
//  - Direction logic removed: trolley seek is one-directional, and the
//    road over-current response is now STOP (not reverse).
//  - Crane 2 (GPIO26/25) PWM, INA219 x3, HC-SR04, UHF RFID, Wi-Fi and the
//    web API are unchanged.
//  - Serial bench override kept from the PWM test:
//        C1 <0-100>   set crane GPIO19 PWM (0 = stop)
//        R  <0-100>   set road  GPIO32 PWM (0 = stop)
//  Requires ESP32 Arduino core 3.x (ledcAttach/ledcWrite pin API).
// ======================================================================

// ----------------------------------------------------------------------
// TYPES - these MUST stay above every function in the file.
// ----------------------------------------------------------------------
struct TagInfo {
  String epc;
  uint32_t reads;
  int8_t rssi;
  uint8_t antenna;
  uint32_t frequencyKHz;
  uint32_t lastSeenMs;
  uint32_t firstSeenMs;
};

struct AckWait {
  bool pending = false;
  bool received = false;
  uint8_t command = 0;
  uint16_t subcommand = 0;    // extended AA48 / AA49 ACKs
  uint16_t status = 0xFFFF;
  size_t payloadLen = 0;
  uint8_t payload[256];
};

enum Phase { PH_HOME, PH_RUNNING, PH_STOPPED, PH_POSITIONED };
enum DcControl { CTRL_IDLE, CTRL_SEEK, CTRL_TIMED };

// ----------------------------------------------------------------------
// WIFI
// ----------------------------------------------------------------------
const char* WIFI_SSID     = "DTS_Chennai_2.4_1st";
const char* WIFI_PASSWORD ="Chs2Pu?aL)8";

const char* AP_SSID     = "ESP32-SEAPORT";
const char* AP_PASSWORD = "seaport12345";
const uint32_t WIFI_JOIN_TIMEOUT_MS = 15000;
const uint32_t WIFI_RETRY_INTERVAL_MS = 5000;
uint32_t lastWifiRetryMs = 0;
bool wifiWasConnected = false;

// ----------------------------------------------------------------------
// POWER SENSORS
// ----------------------------------------------------------------------
const uint8_t INA_DC_ADDR = 0x40;          // Crane 1 - default
const uint8_t INA_SV_ADDR = 0x41;          // Crane 2 - A0 bridged
const uint8_t INA_ROAD_ADDR = 0x44;        // Road / truck motor
Adafruit_INA219 inaDc(INA_DC_ADDR);        // Crane 1 motor current/voltage only
Adafruit_INA219 inaSv(INA_SV_ADDR);        // Crane 2 - motor 2 supply
Adafruit_INA219 inaRoad(INA_ROAD_ADDR);    // Road / truck motor current
bool inaDcOk = false;
bool inaSvOk = false;
bool inaRoadOk = false;
const float DRIVER1_VOLTAGE_MIN_V = 10.8f;
const float DRIVER1_VOLTAGE_MAX_V = 13.2f;
const float MOTOR2_VOLTAGE_MIN_V = 4.5f;
const float MOTOR2_VOLTAGE_MAX_V = 5.5f;
const float ROAD_MOTOR_OVERCURRENT_MA = 2000.0f;
const uint32_t ROAD_CURRENT_POLL_MS = 50;

// ----------------------------------------------------------------------
// INA219 HEALTH - keeps both sensors alive without a reboot
// ----------------------------------------------------------------------
#define I2C_SDA_PIN 21
#define I2C_SCL_PIN 22
const uint32_t I2C_CLOCK_HZ = 100000;       // 100 kHz: safest for jumper wires
const unsigned long INA_RETRY_MS = 2000;
const unsigned long INA_CHECK_MS = 500;
unsigned long lastInaRetryMs = 0;
unsigned long lastInaCheckMs = 0;
uint32_t inaDcDrops = 0, inaSvDrops = 0, inaRoadDrops = 0;
uint32_t i2cBusClears = 0;
String i2cFound = "";

bool i2cPresent(uint8_t addr) {
  Wire.beginTransmission(addr);
  return Wire.endTransmission() == 0;
}

bool i2cBusClear() {
  pinMode(I2C_SDA_PIN, INPUT_PULLUP);
  pinMode(I2C_SCL_PIN, INPUT_PULLUP);
  delayMicroseconds(20);
  if (digitalRead(I2C_SDA_PIN) == HIGH && digitalRead(I2C_SCL_PIN) == HIGH) return false;
  pinMode(I2C_SCL_PIN, OUTPUT_OPEN_DRAIN);
  for (int i = 0; i < 9 && digitalRead(I2C_SDA_PIN) == LOW; i++) {
    digitalWrite(I2C_SCL_PIN, LOW);  delayMicroseconds(6);
    digitalWrite(I2C_SCL_PIN, HIGH); delayMicroseconds(6);
  }
  pinMode(I2C_SDA_PIN, OUTPUT_OPEN_DRAIN);
  digitalWrite(I2C_SDA_PIN, LOW);  delayMicroseconds(6);
  digitalWrite(I2C_SCL_PIN, HIGH); delayMicroseconds(6);
  digitalWrite(I2C_SDA_PIN, HIGH); delayMicroseconds(6);
  pinMode(I2C_SDA_PIN, INPUT_PULLUP);
  pinMode(I2C_SCL_PIN, INPUT_PULLUP);
  ++i2cBusClears;
  return true;
}

void i2cStart() {
  Wire.end();
  if (i2cBusClear()) Serial.println("[I2C] SDA/SCL was stuck low - bus cleared");
  Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);
  Wire.setClock(I2C_CLOCK_HZ);
  Wire.setTimeOut(50);
}

void i2cScan() {
  i2cFound = "";
  for (uint8_t a = 1; a < 127; a++) {
    if (i2cPresent(a)) {
      if (i2cFound.length()) i2cFound += ",";
      char b[6]; snprintf(b, sizeof(b), "0x%02X", a);
      i2cFound += b;
    }
  }
  Serial.printf("[I2C] devices found: %s\n", i2cFound.length() ? i2cFound.c_str() : "NONE");
  if (i2cFound.indexOf("0x40") >= 0 && i2cFound.indexOf("0x41") < 0)
    Serial.println("[I2C] only 0x40 answers: both INA219 may be on 0x40 - check the A0 bridge on #2");
}

void inaStart(bool fullRestart) {
  if (fullRestart) { i2cStart(); i2cScan(); }
  if (!inaDcOk && i2cPresent(INA_DC_ADDR)) {
    inaDcOk = inaDc.begin();
    if (inaDcOk) Serial.println("[INA] #1 (Crane 1, DC motor, 0x40) running");
  }
  if (!inaSvOk && i2cPresent(INA_SV_ADDR)) {
    inaSvOk = inaSv.begin();
    if (inaSvOk) Serial.println("[INA] #2 (Crane 2, motor 2, 0x41) running");
  }
  if (!inaRoadOk && i2cPresent(INA_ROAD_ADDR)) {
    inaRoadOk = inaRoad.begin();
    if (inaRoadOk) Serial.println("[INA] #3 (road / truck motor, 0x44) running");
  }
}

void inaMaintain() {
  if (inaDcOk && inaSvOk && inaRoadOk) return;
  unsigned long now = millis();
  if (now - lastInaRetryMs < INA_RETRY_MS) return;
  lastInaRetryMs = now;
  inaStart(!inaDcOk && !inaSvOk && !inaRoadOk);
}

void inaCheck() {
  if (inaDcOk && !i2cPresent(INA_DC_ADDR)) {
    inaDcOk = false; ++inaDcDrops;
    Serial.println("[INA] #1 (0x40) stopped answering - will retry");
  }
  if (inaSvOk && !i2cPresent(INA_SV_ADDR)) {
    inaSvOk = false; ++inaSvDrops;
    Serial.println("[INA] #2 (0x41) stopped answering - will retry");
  }
  if (inaRoadOk && !i2cPresent(INA_ROAD_ADDR)) {
    inaRoadOk = false; ++inaRoadDrops;
    Serial.println("[INA] #3 (0x44) stopped answering - road motor will stop");
  }
}

// ----------------------------------------------------------------------
// MOSFET DRIVES (single gate per motor, PWM speed only, NO reverse)
//   Crane 1 trolley : GPIO19   INA219 #1 / 0x40 monitors it
//   Road / truck    : GPIO32   INA219 #3 / 0x44 monitors and interlocks it
//   Add an external ~10k gate pull-down on GPIO19 and GPIO32 so the MOSFETs
//   stay off during reset/upload while the firmware cannot drive the pins.
// ----------------------------------------------------------------------
#define CRANE_PIN 19
#define ROAD_PIN  32
#define MOSFET_PWM_FREQ 20000
#define MOSFET_PWM_RES  8

int  cranePwm = 100;            // 1..100 %, applied when crane runs
int  roadPwm  = 100;            // 1..100 %, applied when road runs
bool cranePwmReady = false;
bool roadPwmReady  = false;

static inline uint32_t craneDuty() { return (cranePwm * 255UL + 50) / 100; }
static inline uint32_t roadDuty()  { return (roadPwm  * 255UL + 50) / 100; }

// MOTOR DRIVER 2 PINS (separate 5 V L298N for Crane 2)
// Driver IN5 -> GPIO 26, IN6 -> GPIO 25. Keep the enable jumper installed.
#define MOTOR2_IN5 26
#define MOTOR2_IN6 25
constexpr uint8_t MOTOR2_DEFAULT_PWM = 20;
uint8_t motor2Pwm = MOTOR2_DEFAULT_PWM;
bool motor2PwmReady = false;
Preferences motor2Prefs;
bool motor2PrefsReady = false;

// Proximity sensor is active LOW and pauses the road motor only.
#define ROAD_SENSOR_PIN 13
const unsigned long ROAD_STOP_TIME_MS = 7500UL;       // each stopped interval
const unsigned long ROAD_SENSOR_STOP_DELAY_MS = 2000UL; // detection to first stop
const unsigned long ROAD_SENSOR_RECOVERY_RUN_MS = 7500UL; // short run between the two stops

enum RoadSensorCycleStage : uint8_t {
  ROAD_CYCLE_IDLE, ROAD_CYCLE_DELAY_TO_STOP,
  ROAD_CYCLE_FIRST_STOP, ROAD_CYCLE_RECOVERY_RUN,
  ROAD_CYCLE_SECOND_STOP
};
RoadSensorCycleStage roadSensorCycleStage = ROAD_CYCLE_IDLE;
unsigned long roadSensorCycleStageMs = 0;

unsigned long moveRunMs = 1000UL;    // one full out-and-back trip

String motorADir = "stop";             // run | stop  (kept as cw/ccw labels for API)
String motor2Dir = "stop";             // forward | reverse | stop
String motorAResumeDir = "stop";
float roadMotorVoltageV = NAN;
float roadMotorCurrentMA = NAN;
float roadMotorPowerMW = NAN;
bool roadMotorOvercurrent = false;
bool roadMotorOvercurrentLatched = false;
uint32_t roadMotorReverseTrips = 0;    // now counts over-current STOPS
unsigned long lastRoadCurrentPollMs = 0;
bool motorASensorPaused = false;
bool motorAStopScheduled = false;
bool sensorArmed = true;
bool rawSensorDetected = false;
unsigned long motorAStopStartMs = 0;
unsigned long motorAStopScheduledMs = 0;

// ----------------------------------------------------------------------
// TROLLEY POSITION SENSOR - HC-SR04 ultrasonic, mounted on the trolley
// ----------------------------------------------------------------------
// WIRING: VCC -> 5 V, GND -> GND, TRIG -> GPIO 23.
// ECHO must go through a divider: ECHO --[1k]--+--[2k]-- GND, junction to GPIO 34.
#define US_TRIG_PIN 23
#define US_ECHO_PIN 34

float usHomeCm  = 5.0;
float usFrontCm = 15.3;

const float US_TOLERANCE_CM     = 1.5;
const float US_MAX_VALID_CM     = 400.0;
const float US_MIN_VALID_CM     = 2.0;
const unsigned long US_PING_MOVING_MS = 40;
const unsigned long US_PING_IDLE_MS   = 250;
const unsigned long US_ECHO_TIMEOUT_US = 25000;
const float US_MAX_ECHO_RATE_CM_S = 300.0f;
const unsigned long US_SEEK_STALE_MS = 250;
const unsigned long US_STOP_LOOKAHEAD_MS = 80;

const unsigned long SEEK_TIMEOUT_MS = 45000;

Phase phase = PH_HOME;

unsigned long elapsedMs = 0;
unsigned long lastTickMs = 0;
unsigned long cyclesCompleted = 0;
unsigned long cycleId = 0;
String dcDir = "stop";                // run | stop

DcControl dcControl = CTRL_IDLE;
float usCm = NAN;
float usRaw[3] = {NAN, NAN, NAN};
uint8_t usIdx = 0;
bool usOk = false;
bool usControlOk = false;
float usControlCm = NAN;
float usVelocityCmPerSec = 0;
unsigned long usControlAtMs = 0;
unsigned long usLastGoodMs = 0;
uint32_t usReadings = 0, usBadEchoes = 0;
unsigned long lastPingMs = 0;
float dcTargetCm = NAN;
float lastSeekErr = NAN;
unsigned long lastSeekSampleMs = 0;
unsigned long seekStartedMs = 0;
String dcNote = "";

const unsigned long MOTOR_LINK_TIMEOUT_MS = 12000;
unsigned long lastTelemetryRequestMs = 0;

// ----------------------------------------------------------------------
// RFID READER (IDE3700 / Moduletech, UART2)
// ----------------------------------------------------------------------
static const int RFID_RX_PIN = 16;
static const int RFID_TX_PIN = 17;
static const uint32_t RFID_BAUD = 115200;
static const uint8_t  ANTENNA = 1;
static const uint16_t RFID_POWER_MIN_CDBM = 2000;  // 20.00 dBm
static const uint16_t RFID_POWER_MAX_CDBM = 3000;  // 30.00 dBm; verify reader/antenna regulatory limits
static const uint16_t RFID_POWER_STEP_CDBM = 100;  // 1.00 dBm per test
static const uint16_t RFID_POWER_DEFAULT_CDBM = 2800;
static const uint32_t RFID_POWER_DWELL_MS = 1000;
uint16_t activePowerCdbm = RFID_POWER_DEFAULT_CDBM;
uint16_t selectedPowerCdbm = RFID_POWER_DEFAULT_CDBM;
bool powerSweepComplete = false;
bool powerSweepRunning = false;
uint8_t powerSweepState = 0; // 0 pending, 1 scanning, 2 complete, 3 no tags, 4 cancelled, 5 error
uint16_t powerSweepBestTagCount = 0;
uint8_t powerSweepStepsDone = 0;
String powerSweepMessage = "Startup tag check pending";
static const uint32_t RFID_MISSING_AFTER_MS = 1000;
static const uint32_t REINIT_RETRY_MS = 6000;
static const size_t   MAX_TAGS = 60;
String powerSweepEpcs[MAX_TAGS];
size_t powerSweepEpcCount = 0;

HardwareSerial RFID(2);
WebServer server(80);

RTC_DATA_ATTR uint32_t bootCount = 0;
bool inHttpHandler = false;

const char* resetReasonText() {
  switch (esp_reset_reason()) {
    case ESP_RST_POWERON:  return "power on";
    case ESP_RST_EXT:      return "external pin";
    case ESP_RST_SW:       return "software restart";
    case ESP_RST_PANIC:    return "crash / panic";
    case ESP_RST_INT_WDT:  return "interrupt watchdog";
    case ESP_RST_TASK_WDT: return "task watchdog";
    case ESP_RST_WDT:      return "watchdog";
    case ESP_RST_BROWNOUT: return "BROWNOUT - supply voltage collapsed";
    case ESP_RST_SDIO:     return "SDIO";
    default:               return "unknown";
  }
}

TagInfo tags[MAX_TAGS];
size_t tagCount = 0;
uint32_t totalReads = 0;
uint32_t validFrames = 0;
uint32_t badCrcFrames = 0;
uint32_t invalidTags = 0;
bool rfidInitialized = false;
bool inventoryRunning = false;
bool wantInventory = true;
bool reinitRequested = false;
uint32_t lastInitAttempt = 0;
String firmwarePhase = "UNKNOWN";
String rfidError = "";
String lastReply = "";
String lastFrameHex = "";

static uint8_t rxBuf[320];
static size_t rxPos = 0;

AckWait ack;

// forward decls for inventory used before definition
bool startInventory();
bool stopInventory();

// ======================================================================
// CRANE / ROAD MOSFET DRIVE  (single pin PWM, no direction)
// ======================================================================
// ---- trolley (crane 1) : GPIO19 ----
void dcStop() { if (cranePwmReady) ledcWrite(CRANE_PIN, 0); dcDir = "stop"; }
void dcCW()   { if (cranePwmReady) ledcWrite(CRANE_PIN, craneDuty()); dcDir = "run"; }

// ---- road / truck motor : GPIO32 ----
void writeRoadMotorStop() {
  if (roadPwmReady) ledcWrite(ROAD_PIN, 0);
  motorADir = "stop";
}
void motorAStop() {
  writeRoadMotorStop();
  motorAStopScheduled = false;
  motorASensorPaused = false;
  motorAResumeDir = "stop";
  roadSensorCycleStage = ROAD_CYCLE_IDLE;
}
// No reverse on a single MOSFET: both legacy "cw"/"ccw" simply run the motor.
void motorACW()   { if (roadPwmReady) ledcWrite(ROAD_PIN, roadDuty()); motorADir = "cw"; }
void motorACCW()  { if (roadPwmReady) ledcWrite(ROAD_PIN, roadDuty()); motorADir = "ccw"; }

void updateRoadMotorCurrent() {
  unsigned long now = millis();
  if (now - lastRoadCurrentPollMs < ROAD_CURRENT_POLL_MS) return;
  lastRoadCurrentPollMs = now;

  if (!inaRoadOk) {
    roadMotorVoltageV = roadMotorCurrentMA = roadMotorPowerMW = NAN;
    roadMotorOvercurrent = false;
    if (motorADir != "stop" || motorAStopScheduled) motorAStop();
    return;
  }

  roadMotorVoltageV = inaRoad.getBusVoltage_V();
  roadMotorCurrentMA = inaRoad.getCurrent_mA();
  roadMotorPowerMW = inaRoad.getPower_mW();
  if (!isfinite(roadMotorCurrentMA)) {
    roadMotorOvercurrent = false;
    if (motorADir != "stop" || motorAStopScheduled) motorAStop();
    return;
  }

  roadMotorOvercurrent = fabsf(roadMotorCurrentMA) > ROAD_MOTOR_OVERCURRENT_MA;
  if (!roadMotorOvercurrent) {
    roadMotorOvercurrentLatched = false;
    return;
  }

  // Single MOSFET cannot reverse -> over-current now STOPS the road motor.
  if (motorADir != "stop" && !roadMotorOvercurrentLatched) {
    roadMotorOvercurrentLatched = true;
    ++roadMotorReverseTrips;
    motorAStop();
    Serial.printf("Road motor over-current %.0f mA > %.0f mA; motor STOPPED\n",
                  fabsf(roadMotorCurrentMA), ROAD_MOTOR_OVERCURRENT_MA);
  }
}

// ---- crane 2 / motor 2 (separate driver) ----
void motor2Write(uint8_t pin, uint8_t duty) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(pin, duty);
#else
  ledcWrite(pin == MOTOR2_IN5 ? 0 : 1, duty);
#endif
}
void motor2Apply() {
  if (!motor2PwmReady) return;
  motor2Write(MOTOR2_IN5, 0);
  motor2Write(MOTOR2_IN6, 0);
  uint8_t duty = (motor2Pwm * 255U + 50U) / 100U;
  if (motor2Dir == "forward") motor2Write(MOTOR2_IN5, duty);
  else if (motor2Dir == "reverse") motor2Write(MOTOR2_IN6, duty);
}
void motor2Stop() { motor2Dir = "stop"; motor2Apply(); }
void motor2Forward() { if (motor2PwmReady) { motor2Dir = "forward"; motor2Apply(); } }
void motor2Reverse() { if (motor2PwmReady) { motor2Dir = "reverse"; motor2Apply(); } }
void motor2InitPwm() {
  digitalWrite(MOTOR2_IN5, LOW); digitalWrite(MOTOR2_IN6, LOW);
  motor2PrefsReady = motor2Prefs.begin("crane2-pwm", false);
  if (motor2PrefsReady) motor2Pwm = constrain(motor2Prefs.getUChar("percent", MOTOR2_DEFAULT_PWM), 1, 100);
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  bool a = ledcAttach(MOTOR2_IN5, 1000, 8);
  bool b = ledcAttach(MOTOR2_IN6, 1000, 8);
  motor2PwmReady = a && b;
  if (!motor2PwmReady) { if (a) ledcDetach(MOTOR2_IN5); if (b) ledcDetach(MOTOR2_IN6); }
#else
  motor2PwmReady = ledcSetup(0, 1000, 8) > 0 && ledcSetup(1, 1000, 8) > 0;
  if (motor2PwmReady) { ledcAttachPin(MOTOR2_IN5, 0); ledcAttachPin(MOTOR2_IN6, 1); }
#endif
  if (!motor2PwmReady) { pinMode(MOTOR2_IN5, OUTPUT); pinMode(MOTOR2_IN6, OUTPUT); digitalWrite(MOTOR2_IN5, LOW); digitalWrite(MOTOR2_IN6, LOW); }
  motor2Stop();
  Serial.printf("[CRANE2 PWM] %u%%; ready=%d; storage=%d\n", motor2Pwm, motor2PwmReady, motor2PrefsReady);
}

// ---- crane 1 / road MOSFET PWM init ----
void craneInitPwm() {
  pinMode(CRANE_PIN, OUTPUT); digitalWrite(CRANE_PIN, LOW);
  cranePwmReady = ledcAttach(CRANE_PIN, MOSFET_PWM_FREQ, MOSFET_PWM_RES);
  if (cranePwmReady) ledcWrite(CRANE_PIN, 0);
  else { pinMode(CRANE_PIN, OUTPUT); digitalWrite(CRANE_PIN, LOW); }
  Serial.printf("[CRANE MOSFET] GPIO%d PWM %d Hz; ready=%d\n", CRANE_PIN, MOSFET_PWM_FREQ, cranePwmReady);
}
void roadInitPwm() {
  pinMode(ROAD_PIN, OUTPUT); digitalWrite(ROAD_PIN, LOW);
  roadPwmReady = ledcAttach(ROAD_PIN, MOSFET_PWM_FREQ, MOSFET_PWM_RES);
  if (roadPwmReady) ledcWrite(ROAD_PIN, 0);
  else { pinMode(ROAD_PIN, OUTPUT); digitalWrite(ROAD_PIN, LOW); }
  Serial.printf("[ROAD MOSFET] GPIO%d PWM %d Hz; ready=%d\n", ROAD_PIN, MOSFET_PWM_FREQ, roadPwmReady);
}

void updateRoadMotorSensor() {
  const unsigned long now = millis();
  const bool detected = digitalRead(ROAD_SENSOR_PIN) == LOW;
  const bool newDetection = detected && !rawSensorDetected;
  rawSensorDetected = detected;

  if (roadSensorCycleStage == ROAD_CYCLE_DELAY_TO_STOP &&
      now - roadSensorCycleStageMs >= ROAD_SENSOR_STOP_DELAY_MS) {
    writeRoadMotorStop();
    motorASensorPaused = true;
    motorAStopStartMs = now;
    roadSensorCycleStage = ROAD_CYCLE_FIRST_STOP;
    roadSensorCycleStageMs = now;
    Serial.println("Road motor stopped 2000 ms after object detection; stopped for 7500 ms");
  }

  if (roadSensorCycleStage == ROAD_CYCLE_FIRST_STOP &&
      now - roadSensorCycleStageMs >= ROAD_STOP_TIME_MS) {
    if (!inaRoadOk || !isfinite(roadMotorCurrentMA) || roadMotorOvercurrent) {
      writeRoadMotorStop();
      motorAResumeDir = "stop";
      motorASensorPaused = false;
      roadSensorCycleStage = ROAD_CYCLE_IDLE;
      Serial.println("Road motor remains stopped: INA219 unavailable or current unsafe");
    } else if (motorAResumeDir == "cw") {
      motorACW();
      motorASensorPaused = false;
      roadSensorCycleStage = ROAD_CYCLE_RECOVERY_RUN;
      roadSensorCycleStageMs = now;
      Serial.println("Road motor resumed for 7500 ms after first 7500 ms stop");
    } else if (motorAResumeDir == "ccw") {
      motorACCW();
      motorASensorPaused = false;
      roadSensorCycleStage = ROAD_CYCLE_RECOVERY_RUN;
      roadSensorCycleStageMs = now;
      Serial.println("Road motor resumed for 7500 ms after first 7500 ms stop");
    } else {
      motorASensorPaused = false;
      roadSensorCycleStage = ROAD_CYCLE_IDLE;
      Serial.println("Road motor remains stopped: saved direction is unavailable");
    }
  }

  if (roadSensorCycleStage == ROAD_CYCLE_RECOVERY_RUN &&
      now - roadSensorCycleStageMs >= ROAD_SENSOR_RECOVERY_RUN_MS) {
    writeRoadMotorStop();
    motorASensorPaused = true;
    motorAStopStartMs = now;
    roadSensorCycleStage = ROAD_CYCLE_SECOND_STOP;
    roadSensorCycleStageMs = now;
    Serial.println("Road motor stopped after 7500 ms recovery run; stopped for another 7500 ms");
  }

  if (roadSensorCycleStage == ROAD_CYCLE_SECOND_STOP &&
      now - roadSensorCycleStageMs >= ROAD_STOP_TIME_MS) {
    if (!inaRoadOk || !isfinite(roadMotorCurrentMA) || roadMotorOvercurrent) {
      writeRoadMotorStop();
      motorAResumeDir = "stop";
      Serial.println("Road motor remains stopped after cycle: INA219 unavailable or current unsafe");
    } else if (motorAResumeDir == "cw") {
      motorACW();
      Serial.println("Road motor resumed after second 7500 ms stop");
    } else if (motorAResumeDir == "ccw") {
      motorACCW();
      Serial.println("Road motor resumed after second 7500 ms stop");
    } else {
      writeRoadMotorStop();
      Serial.println("Road motor remains stopped: saved direction is unavailable");
    }
    motorAResumeDir = "stop";
    motorASensorPaused = false;
    roadSensorCycleStage = ROAD_CYCLE_IDLE;
    lastTelemetryRequestMs = now;
  }

  // Re-arm immediately after the sensor clears and the timed motor cycle ends.
  // INPUT_PULLUP makes a disconnected sensor read HIGH (no detection).
  if (roadSensorCycleStage == ROAD_CYCLE_IDLE && !detected && !sensorArmed) {
    sensorArmed = true;
    Serial.println("Road proximity sensor cleared; detection re-armed");
  }

  if (newDetection && sensorArmed &&
      roadSensorCycleStage == ROAD_CYCLE_IDLE && motorADir != "stop") {
    motorASensorPaused = false;
    motorAResumeDir = motorADir;
    motorAStopScheduled = true;
    roadSensorCycleStage = ROAD_CYCLE_DELAY_TO_STOP;
    roadSensorCycleStageMs = now;
    sensorArmed = false;
    Serial.println("OBJECT DETECTED");
    Serial.println("Road motor will stop in 2000 ms");
  }
}

// ======================================================================
// TROLLEY DISTANCE (HC-SR04)
// ======================================================================
float usPosPct(float cm) {
  if (isnan(cm)) return NAN;
  float p = (usHomeCm - cm) / (usHomeCm - usFrontCm) * 100.0f;
  return constrain(p, 0.0f, 100.0f);
}

float usPctToCm(float pct) {
  pct = constrain(pct, 0.0f, 100.0f);
  return usHomeCm + (usFrontCm - usHomeCm) * pct / 100.0f;
}

float usMedian3() {
  float a = usRaw[0], b = usRaw[1], c = usRaw[2];
  if (isnan(a) || isnan(b) || isnan(c)) {
    for (int i = 0; i < 3; ++i) if (!isnan(usRaw[i])) return usRaw[i];
    return NAN;
  }
  return max(min(a, b), min(max(a, b), c));
}

void pingUltrasonic() {
  digitalWrite(US_TRIG_PIN, LOW);
  delayMicroseconds(3);
  digitalWrite(US_TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(US_TRIG_PIN, LOW);

  unsigned long us = pulseIn(US_ECHO_PIN, HIGH, US_ECHO_TIMEOUT_US);
  ++usReadings;
  if (us == 0) { ++usBadEchoes; return; }
  float cm = us / 58.0f;
  if (cm < US_MIN_VALID_CM || cm > US_MAX_VALID_CM) { ++usBadEchoes; return; }

  unsigned long now = millis();
  if (usControlOk) {
    unsigned long dt = now - usControlAtMs;
    float maxStep = 2.0f + US_MAX_ECHO_RATE_CM_S * dt / 1000.0f;
    if (fabsf(cm - usControlCm) > maxStep) {
      ++usBadEchoes;
      return;
    }
  }

  usRaw[usIdx] = cm;
  usIdx = (usIdx + 1) % 3;
  float m = usMedian3();
  if (!isnan(m)) {
    now = millis();
    if (usControlOk) {
      unsigned long dt = now - usControlAtMs;
      if (dt > 0 && dt <= 500) {
        float velocity = (m - usControlCm) * 1000.0f / dt;
        usVelocityCmPerSec = 0.5f * usVelocityCmPerSec + 0.5f * velocity;
      } else {
        usVelocityCmPerSec = 0;
      }
    } else {
      usVelocityCmPerSec = 0;
    }
    usCm = m;
    usOk = true;
    usControlCm = m;
    usControlAtMs = now;
    usLastGoodMs = now;
    usControlOk = true;
  }
}

void updateUltrasonic() {
  unsigned long now = millis();
  if (usOk && now - usLastGoodMs > US_SEEK_STALE_MS) usOk = false;
  unsigned long every = (phase == PH_RUNNING) ? US_PING_MOVING_MS : US_PING_IDLE_MS;
  if (now - lastPingMs < every) return;
  lastPingMs = now;
  pingUltrasonic();
}

bool inFirstHalf() { return elapsedMs * 2 < moveRunMs; }

const char* phaseName() {
  if (phase == PH_RUNNING) {
    if (dcControl == CTRL_SEEK) return "outbound";
    return inFirstHalf() ? "outbound" : "return";
  }
  if (phase == PH_STOPPED) return "stopped";
  if (phase == PH_POSITIONED) return "positioned";
  return "home";
}

float trolleyPosPct() {
  if (usOk && !isnan(usCm)) return usPosPct(usCm);
  if (moveRunMs == 0 || elapsedMs == 0) return 0;
  float half = moveRunMs / 2.0;
  float pos = (elapsedMs <= half) ? elapsedMs / half : (moveRunMs - elapsedMs) / half;
  return constrain(pos, 0.0, 1.0) * 100.0;
}

void stopSeek(const char *why, bool reachedTarget) {
  dcStop();
  phase = reachedTarget
      ? (fabsf(dcTargetCm - usHomeCm) <= US_TOLERANCE_CM ? PH_HOME : PH_POSITIONED)
      : PH_STOPPED;
  dcControl = CTRL_IDLE;
  elapsedMs = 0;
  dcNote = why;
  Serial.print("Trolley stopped: ");
  Serial.println(why);
}

void updateSeek() {
  if (dcControl != CTRL_SEEK || phase != PH_RUNNING) return;
  unsigned long now = millis();

  if (now - seekStartedMs > SEEK_TIMEOUT_MS) {
    stopSeek("timed out before reaching the target", false);
    ++cyclesCompleted;
    return;
  }
  if (!usControlOk || isnan(usControlCm) ||
      now - usLastGoodMs > US_SEEK_STALE_MS) {
    if (now - seekStartedMs > US_SEEK_STALE_MS)
      stopSeek("HC-SR04 reading became stale", false);
    return;
  }
  if (usControlAtMs == lastSeekSampleMs) return;
  lastSeekSampleMs = usControlAtMs;

  float err = usControlCm - dcTargetCm;
  float predictedCm = usControlCm +
      usVelocityCmPerSec * (US_STOP_LOOKAHEAD_MS / 1000.0f);
  if (fabsf(err) <= US_TOLERANCE_CM ||
      (fabsf(predictedCm - dcTargetCm) <= US_TOLERANCE_CM &&
       fabsf(predictedCm - dcTargetCm) < fabsf(err))) {
    stopSeek("target reached (sensor lag compensated)", true);
    ++cyclesCompleted;
    return;
  }
  bool crossedTarget = !isnan(lastSeekErr) &&
      ((lastSeekErr < 0 && err >= 0) || (lastSeekErr > 0 && err <= 0));
  if (crossedTarget) {
    stopSeek("target reached (crossed between sensor readings)", true);
    ++cyclesCompleted;
    return;
  }
  lastSeekErr = err;
}

void updateMoveCycle() {
  unsigned long now = millis();
  unsigned long dt = now - lastTickMs;
  lastTickMs = now;
  if (phase != PH_RUNNING) return;

  if (dcControl == CTRL_SEEK) return;

  elapsedMs += dt;
  if (elapsedMs >= moveRunMs) {
    dcStop();
    elapsedMs = 0;
    cyclesCompleted++;
    phase = PH_HOME;
    dcControl = CTRL_IDLE;
    dcNote = "timed trip complete";
    Serial.println("Move cycle complete - trolley home");
  }
}

// ======================================================================
// RFID READER
// ======================================================================
uint16_t crc16Vendor(const uint8_t *data, size_t n) {
  uint16_t crc = 0xFFFF;
  for (size_t i = 1; i < n; ++i) {
    uint8_t value = data[i];
    for (int bit = 7; bit >= 0; --bit) {
      uint16_t top = crc >> 15;
      crc = (uint16_t)((crc << 1) | ((value >> bit) & 1));
      if (top) crc ^= 0x1021;
    }
  }
  return crc;
}

String toHex(const uint8_t *data, size_t len) {
  String text;
  text.reserve(len * 3);
  const char *hex = "0123456789ABCDEF";
  for (size_t i = 0; i < len; ++i) {
    if (i) text += ' ';
    text += hex[data[i] >> 4];
    text += hex[data[i] & 0x0F];
  }
  return text;
}

String statusHex(uint16_t status) {
  char out[9];
  snprintf(out, sizeof(out), "0x%04X", status);
  return String(out);
}

bool sendCommand(uint8_t code, const uint8_t *data, size_t len, const char *description) {
  if (len > 255) return false;
  uint8_t frame[262];
  frame[0] = 0xFF;
  frame[1] = (uint8_t)len;
  frame[2] = code;
  if (len) memcpy(frame + 3, data, len);
  uint16_t crc = crc16Vendor(frame, len + 3);
  frame[len + 3] = crc >> 8;
  frame[len + 4] = crc & 0xFF;
  Serial.print("TX ");
  Serial.print(description);
  Serial.print(": ");
  Serial.println(toHex(frame, len + 5));
  return RFID.write(frame, len + 5) == len + 5;
}

bool sendExtended(uint16_t subcmd, const uint8_t *subdata, size_t sublen, const char *description) {
  if (sublen > 239) return false;
  uint8_t payload[255];
  const uint8_t marker[] = {'M','o','d','u','l','e','t','e','c','h'};
  memcpy(payload, marker, sizeof(marker));
  payload[10] = subcmd >> 8;
  payload[11] = subcmd & 0xFF;
  if (sublen) memcpy(payload + 12, subdata, sublen);
  uint8_t subcrc = (uint8_t)(payload[10] + payload[11]);
  for (size_t i = 0; i < sublen; ++i) subcrc += subdata[i];
  payload[12 + sublen] = subcrc;
  payload[13 + sublen] = 0xBB;
  return sendCommand(0xAA, payload, 14 + sublen, description);
}

bool decodeTag(const uint8_t *p, size_t n) {
  if (n < 3) return false;
  size_t pos = 0;
  uint16_t flags = ((uint16_t)p[0] << 8) | p[1];
  pos = 2;
  auto canTake = [&](size_t bytes) -> bool { return bytes <= n - pos; };
  uint8_t count = 1, antenna = 0;
  int8_t rssi = 0;
  uint32_t frequency = 0;
  if (flags & 0x0001) {
    if (!canTake(1)) return false;
    count = p[pos++];
    if (count == 0) count = 1;
  }
  if (flags & 0x0002) {
    if (!canTake(1)) return false;
    rssi = (int8_t)p[pos++];
  }
  if (flags & 0x0004) {
    if (!canTake(1)) return false;
    antenna = p[pos++];
  }
  if (flags & 0x0008) {
    if (!canTake(3)) return false;
    frequency = ((uint32_t)p[pos] << 16) | ((uint32_t)p[pos + 1] << 8) | p[pos + 2];
    pos += 3;
  }
  if (flags & 0x0010) { if (!canTake(4)) return false; pos += 4; }
  if (flags & 0x0020) { if (!canTake(2)) return false; pos += 2; }
  if (flags & 0x0040) { if (!canTake(1)) return false; pos += 1; }
  if (flags & 0x0080) {
    if (!canTake(2)) return false;
    uint16_t bits = ((uint16_t)p[pos] << 8) | p[pos + 1];
    pos += 2;
    size_t bytes = (bits + 7) / 8;
    if (!canTake(bytes)) return false;
    pos += bytes;
  }
  if (!canTake(1)) return false;
  uint8_t blockLen = p[pos++];
  if (blockLen < 4 || blockLen > 70 || !canTake(blockLen)) return false;
  uint16_t pc = ((uint16_t)p[pos] << 8) | p[pos + 1];
  size_t epcBytes = ((pc >> 11) & 0x1F) * 2;
  if (epcBytes == 0 || epcBytes > (size_t)blockLen - 4) return false;

  const uint8_t *epcRaw = p + pos + 2;
  String epc;
  epc.reserve(epcBytes * 2);
  const char *hex = "0123456789ABCDEF";
  for (size_t i = 0; i < epcBytes; ++i) {
    epc += hex[epcRaw[i] >> 4];
    epc += hex[epcRaw[i] & 0x0F];
  }

  if (powerSweepRunning) {
    bool alreadyCounted = false;
    for (size_t i = 0; i < powerSweepEpcCount; ++i) {
      if (powerSweepEpcs[i] == epc) { alreadyCounted = true; break; }
    }
    if (!alreadyCounted && powerSweepEpcCount < MAX_TAGS)
      powerSweepEpcs[powerSweepEpcCount++] = epc;
  }

  uint32_t now = millis();
  totalReads += count;
  for (size_t i = 0; i < tagCount; ++i) {
    if (tags[i].epc == epc) {
      tags[i].reads += count;
      tags[i].lastSeenMs = now;
      tags[i].rssi = rssi;
      tags[i].antenna = antenna;
      tags[i].frequencyKHz = frequency;
      return true;
    }
  }
  if (tagCount >= MAX_TAGS) {
    rfidError = "Tag table full (60 unique EPCs)";
    return true;
  }
  tags[tagCount].epc = epc;
  tags[tagCount].reads = count;
  tags[tagCount].rssi = rssi;
  tags[tagCount].antenna = antenna;
  tags[tagCount].frequencyKHz = frequency;
  tags[tagCount].firstSeenMs = now;
  tags[tagCount].lastSeenMs = now;
  ++tagCount;
  Serial.printf("NEW TAG %s | RSSI %d | Antenna %u | Frequency %lu kHz\n",
                epc.c_str(), (int)rssi, (unsigned)antenna, (unsigned long)frequency);
  return true;
}

void handleFrame(const uint8_t *frame, size_t n) {
  ++validFrames;
  uint8_t code = frame[2];
  uint16_t status = ((uint16_t)frame[3] << 8) | frame[4];
  const uint8_t *payload = frame + 5;
  size_t payloadLen = n - 7;
  lastFrameHex = toHex(frame, n);
  lastReply = "cmd " + statusHex(code) + " status " + statusHex(status);

  bool isExtendedAck = (payloadLen >= 12 && memcmp(payload, "Moduletech", 10) == 0);
  uint16_t subcmd = isExtendedAck ? ((uint16_t)payload[10] << 8) | payload[11] : 0;

  if (ack.pending && !ack.received && code == ack.command &&
      (ack.subcommand == 0 || (isExtendedAck && subcmd == ack.subcommand))) {
    ack.status = status;
    ack.payloadLen = min(payloadLen, sizeof(ack.payload));
    memcpy(ack.payload, payload, ack.payloadLen);
    ack.received = true;
  }

  if (code != 0xAA) return;
  if (isExtendedAck) {
    if (subcmd == 0xAA48) inventoryRunning = status == 0;
    if (subcmd == 0xAA49) inventoryRunning = false;
    Serial.printf("RX extended 0x%04X status 0x%04X\n", subcmd, status);
    if (status) rfidError = "Extended command failed: " + statusHex(status);
    return;
  }
  if (status) {
    inventoryRunning = false;
    rfidError = "Inventory error: " + statusHex(status);
    Serial.println(rfidError);
    return;
  }
  if (payloadLen >= 4 && memcmp(payload, "XTSJ", 4) == 0) return;
  if (!decodeTag(payload, payloadLen)) ++invalidTags;
}

void pollRFID() {
  int processed = 0;
  while (RFID.available() && processed++ < 512) {
    uint8_t b = (uint8_t)RFID.read();
    if (rxPos == 0 && b != 0xFF) continue;
    if (rxPos >= sizeof(rxBuf)) rxPos = 0;
    rxBuf[rxPos++] = b;
    if (rxPos < 2) continue;
    size_t expected = (size_t)rxBuf[1] + 7;
    if (expected > sizeof(rxBuf)) { rxPos = 0; continue; }
    if (rxPos == expected) {
      uint16_t crc = crc16Vendor(rxBuf, expected - 2);
      uint16_t supplied = ((uint16_t)rxBuf[expected - 2] << 8) | rxBuf[expected - 1];
      if (crc == supplied) handleFrame(rxBuf, expected);
      else { ++badCrcFrames; Serial.println("RX CRC error"); }
      rxPos = 0;
    }
  }
}

// Keeps the cranes and the HTTP API alive while the reader setup waits for ACKs.
void pumpBackground() {
  updateUltrasonic();
  updateMoveCycle();
  updateSeek();
  if (!inHttpHandler) server.handleClient();
}

bool waitCommand(const char *title, uint8_t code,
                 const uint8_t *data, size_t n, uint8_t expected,
                 uint16_t expectedSub = 0, uint32_t timeoutMs = 2500,
                 bool isExtended = false) {
  ack.pending = true;
  ack.received = false;
  ack.command = expected;
  ack.subcommand = expectedSub;
  ack.status = 0xFFFF;
  ack.payloadLen = 0;
  bool sent = isExtended ? sendExtended(expectedSub, data, n, title)
                         : sendCommand(code, data, n, title);
  if (!sent) {
    ack.pending = false;
    rfidError = String(title) + " UART write failed";
    return false;
  }
  uint32_t start = millis();
  while (!ack.received && (uint32_t)(millis() - start) < timeoutMs) {
    pollRFID();
    pumpBackground();
    delay(1);
  }
  ack.pending = false;
  if (!ack.received) {
    rfidError = String(title) + " timed out";
    Serial.println(rfidError);
    return false;
  }
  if (ack.status != 0) {
    rfidError = String(title) + " failed: " + statusHex(ack.status);
    Serial.println(rfidError);
    return false;
  }
  return true;
}

bool setAndVerifyReaderPower(uint16_t powerCdbm) {
  uint8_t setPower[] = {0x03, ANTENNA,
       (uint8_t)(powerCdbm >> 8), (uint8_t)powerCdbm,
       (uint8_t)(powerCdbm >> 8), (uint8_t)powerCdbm};
  if (!waitCommand("SET ANTENNA POWER 0x91", 0x91, setPower, sizeof(setPower), 0x91)) return false;
  uint8_t getPower[] = {0x03};
  if (!waitCommand("READ BACK ANTENNA POWER 0x61", 0x61, getPower, sizeof(getPower), 0x61)) return false;
  if (ack.payloadLen < 6 || ack.payload[0] != 0x03 || (ack.payloadLen - 1) % 5 != 0) {
    rfidError = "Invalid power read-back format";
    Serial.println(rfidError);
    return false;
  }
  for (size_t i = 1; i + 4 < ack.payloadLen; i += 5) {
    const uint8_t ant = ack.payload[i];
    const uint16_t readPower = ((uint16_t)ack.payload[i + 1] << 8) | ack.payload[i + 2];
    const uint16_t writePower = ((uint16_t)ack.payload[i + 3] << 8) | ack.payload[i + 4];
    if (ant == ANTENNA && readPower == powerCdbm && writePower == powerCdbm) {
      activePowerCdbm = powerCdbm;
      return true;
    }
  }
  rfidError = "Power verification mismatch at " + String(powerCdbm) + " centi-dBm";
  Serial.println(rfidError);
  return false;
}

void runRfidPowerSweep() {
  if (powerSweepComplete || !rfidInitialized || !wantInventory) return;
  powerSweepState = 1;
  powerSweepMessage = "Testing RFID power from 20.00 to 30.00 dBm";
  powerSweepBestTagCount = 0;
  powerSweepStepsDone = 0;
  bool anyPowerAccepted = false;
  bool anyTagFound = false;
  uint16_t bestPower = RFID_POWER_MAX_CDBM;

  Serial.println("RFID startup tag check: sweeping 20.00-30.00 dBm in 1.00 dBm steps");
  for (uint16_t candidate = RFID_POWER_MIN_CDBM;
       candidate <= RFID_POWER_MAX_CDBM;
       candidate += RFID_POWER_STEP_CDBM) {
    if (!wantInventory) {
      if (inventoryRunning) stopInventory();
      powerSweepRunning = false;
      powerSweepState = 4;
      powerSweepMessage = "Startup power check cancelled by Stop";
      Serial.println("RFID startup power sweep cancelled");
      return;
    }
    if (!setAndVerifyReaderPower(candidate)) {
      Serial.printf("RFID POWER TEST %.2f dBm: power setting not accepted (%s)\n",
                    candidate / 100.0f, rfidError.c_str());
      continue;
    }
    anyPowerAccepted = true;
    powerSweepEpcCount = 0;
    powerSweepRunning = true;
    if (!startInventory()) {
      powerSweepRunning = false;
      rfidError = "Could not start inventory during power sweep";
      Serial.printf("RFID POWER TEST %.2f dBm: inventory start failed\n", candidate / 100.0f);
      continue;
    }
    const uint32_t dwellStart = millis();
    while ((uint32_t)(millis() - dwellStart) < RFID_POWER_DWELL_MS && wantInventory) {
      pollRFID();
      pumpBackground();
      updateRoadMotorCurrent();
      updateRoadMotorSensor();
      delay(1);
    }
    powerSweepRunning = false;
    const uint16_t found = (uint16_t)powerSweepEpcCount;
    const bool stopped = stopInventory();
    ++powerSweepStepsDone;
    Serial.printf("RFID POWER TEST %.2f dBm: %u unique tag(s) found\n",
                  candidate / 100.0f, (unsigned)found);
    if (found > powerSweepBestTagCount) {
      powerSweepBestTagCount = found;
      bestPower = candidate;
      anyTagFound = found > 0;
    }
    if (!stopped) {
      Serial.printf("RFID power-test stop acknowledgement failed at %.2f dBm\n", candidate / 100.0f);
    }
    if (!wantInventory) {
      powerSweepState = 4;
      powerSweepMessage = "Startup power check cancelled by Stop";
      Serial.println("RFID startup power sweep cancelled");
      return;
    }
  }

  powerSweepRunning = false;
  if (!anyPowerAccepted) {
    powerSweepState = 5;
    powerSweepMessage = "No power setting in the sweep was accepted by the reader";
    Serial.println("RFID startup power sweep failed: no setting accepted");
    powerSweepComplete = true;
    return;
  }
  if (!anyTagFound) bestPower = RFID_POWER_MAX_CDBM;
  if (!setAndVerifyReaderPower(bestPower)) {
    powerSweepState = 5;
    powerSweepMessage = "Could not apply the selected startup power";
    powerSweepComplete = true;
    return;
  }
  selectedPowerCdbm = bestPower;
  // Discard calibration-window tag timestamps; normal tracking begins after this sweep.
  for (size_t i = 0; i < tagCount; ++i) tags[i].epc = "";
  tagCount = 0;
  totalReads = 0;
  powerSweepComplete = true;
  powerSweepState = anyTagFound ? 2 : 3;
  if (anyTagFound) {
    powerSweepMessage = String(powerSweepBestTagCount) + " unique tag(s) found; selected " +
                        String(bestPower / 100.0f, 2) + " dBm";
    Serial.printf("RFID startup check complete: %u unique tag(s) observed; selected %.2f dBm. Starting normal inventory.\n",
                  (unsigned)powerSweepBestTagCount, bestPower / 100.0f);
  } else {
    powerSweepMessage = "No tags found from 20-30 dBm; selected 30.00 dBm and continuing scan";
    Serial.println("RFID startup check found no tags from 20-30 dBm; selected 30.00 dBm and will continue normal inventory");
  }
}

bool initializeReader() {
  rfidInitialized = false;
  inventoryRunning = false;
  firmwarePhase = "UNKNOWN";
  rfidError = "";
  lastInitAttempt = millis();
  rxPos = 0;
  while (RFID.available()) RFID.read();

  if (!waitCommand("GET RUN PHASE 0x0C", 0x0C, nullptr, 0, 0x0C)) return false;
  if (ack.payloadLen != 1 || (ack.payload[0] != 0x11 && ack.payload[0] != 0x12)) {
    rfidError = "Unexpected firmware phase payload";
    Serial.println(rfidError);
    return false;
  }
  uint8_t ph = ack.payload[0];
  firmwarePhase = ph == 0x11 ? "BOOT" : "APP";
  Serial.print("Reader phase: "); Serial.println(firmwarePhase);
  if (ph == 0x11) {
    if (!waitCommand("BOOT APP FIRMWARE 0x04", 0x04, nullptr, 0, 0x04, 0, 4000)) return false;
    delay(300);
    if (!waitCommand("VERIFY APP PHASE", 0x0C, nullptr, 0, 0x0C)) return false;
    if (ack.payloadLen != 1 || ack.payload[0] != 0x12) {
      rfidError = "Reader did not enter APP firmware";
      return false;
    }
    firmwarePhase = "APP";
  }

  uint8_t selectAnt[] = {0x02, ANTENNA, ANTENNA};
  if (!waitCommand("SELECT INVENTORY ANTENNA 0x91", 0x91, selectAnt, sizeof(selectAnt), 0x91)) return false;

  const uint16_t initialPower = powerSweepComplete ? selectedPowerCdbm : RFID_POWER_DEFAULT_CDBM;
  if (!setAndVerifyReaderPower(initialPower)) return false;
  rfidInitialized = true;
  Serial.printf("VERIFIED: antenna %u power = %.2f dBm\n",
                (unsigned)ANTENNA, activePowerCdbm / 100.0f);
  return true;
}

bool startInventory() {
  if (!rfidInitialized) return false;
  const uint8_t opts[] = {0x00, 0xBF, 0x00, 0x80, 0x03};
  return waitCommand("START AA48", 0xAA, opts, sizeof(opts), 0xAA, 0xAA48, 3500, true);
}

bool stopInventory() {
  if (!rfidInitialized || !inventoryRunning) return true;
  return waitCommand("STOP AA49", 0xAA, nullptr, 0, 0xAA, 0xAA49, 3500, true);
}

bool tagPresent(const TagInfo &t, uint32_t now) {
  return inventoryRunning && (uint32_t)(now - t.lastSeenMs) < RFID_MISSING_AFTER_MS;
}

size_t activeCount() {
  size_t n = 0;
  uint32_t now = millis();
  for (size_t i = 0; i < tagCount; ++i) if (tagPresent(tags[i], now)) ++n;
  return n;
}

// ======================================================================
// JSON
// ======================================================================
String jnum(float v, int dec, bool ok) {
  if (!ok || isnan(v) || isinf(v)) return "null";
  return String(v, dec);
}

String jesc(const String &in) {
  String out;
  out.reserve(in.length() + 8);
  for (size_t i = 0; i < in.length(); ++i) {
    char c = in[i];
    if (c == '"' || c == '\\') { out += '\\'; out += c; }
    else if ((uint8_t)c >= 32) out += c;
  }
  return out;
}

const char* dcControlName() {
  if (dcControl == CTRL_SEEK) return "seeking";
  if (dcControl == CTRL_TIMED) return "timed";
  return "idle";
}

String dcStatusJson() {
  float left = (phase == PH_HOME || phase == PH_POSITIONED)
      ? 0 : (moveRunMs - elapsedMs) / 1000.0;
  String j;
  j += "\"dc_pwm_percent\":" + String(cranePwm) + ",";
  j += "\"dc_pwm_ready\":" + String(cranePwmReady ? "true" : "false") + ",";
  j += "\"us_cm\":" + jnum(usCm, 1, usOk) + ",";
  j += "\"us_ok\":" + String(usOk ? "true" : "false") + ",";
  j += "\"us_pos_pct\":" + jnum(usPosPct(usCm), 1, usOk) + ",";
  j += "\"us_home_cm\":" + String(usHomeCm, 1) + ",";
  j += "\"us_front_cm\":" + String(usFrontCm, 1) + ",";
  j += "\"us_tolerance_cm\":" + String(US_TOLERANCE_CM, 1) + ",";
  j += "\"us_readings\":" + String(usReadings) + ",";
  j += "\"us_bad_echoes\":" + String(usBadEchoes) + ",";
  j += "\"dc_control\":\"" + String(dcControlName()) + "\",";
  j += "\"dc_target_cm\":" + jnum(dcTargetCm, 1, !isnan(dcTargetCm)) + ",";
  j += "\"dc_target_pos\":" + jnum(usPosPct(dcTargetCm), 1, !isnan(dcTargetCm)) + ",";
  j += "\"dc_note\":\"" + jesc(dcNote) + "\",";
  j += "\"dc_state\":\"" + dcDir + "\",";
  j += "\"dc_phase\":\"" + String(phaseName()) + "\",";
  j += "\"dc_pos_pct\":" + String(trolleyPosPct(), 1) + ",";
  j += "\"dc_elapsed_s\":" + String(elapsedMs / 1000.0, 1) + ",";
  j += "\"dc_left_s\":" + String(left, 1) + ",";
  j += "\"dc_cycles\":" + String(cyclesCompleted) + ",";
  j += "\"dc_cycle_id\":" + String(cycleId) + ",";
  j += "\"move_run_s\":" + String(moveRunMs / 1000.0, 1);
  return j;
}

String motor2StatusJson() {
  return "\"motor2_dir\":\"" + motor2Dir + "\",\"motor2_enabled\":" +
         String(motor2Dir == "stop" ? 0 : 1) +
         ",\"motor2_pwm_percent\":" + String(motor2Pwm) +
         ",\"motor2_output_percent\":" + String(motor2Dir == "stop" ? 0 : motor2Pwm) +
         ",\"motor2_pwm_ready\":" + String(motor2PwmReady ? "true" : "false");
}

String rfidJson() {
  String s;
  s.reserve(900 + tagCount * 170);
  uint32_t now = millis();
  s += "{\"initialized\":";        s += rfidInitialized ? "true" : "false";
  s += ",\"running\":";            s += inventoryRunning ? "true" : "false";
  s += ",\"requested_running\":";  s += wantInventory ? "true" : "false";
  s += ",\"phase\":\"";            s += firmwarePhase; s += '"';
  s += ",\"power_cdbm\":";         s += (rfidInitialized ? activePowerCdbm : 0);
  s += ",\"power_sweep_state\":"; s += powerSweepState;
  s += ",\"power_sweep_tags\":"; s += powerSweepBestTagCount;
  s += ",\"power_sweep_steps\":"; s += powerSweepStepsDone;
  s += ",\"power_sweep_selected_cdbm\":"; s += selectedPowerCdbm;
  s += ",\"power_sweep_min_cdbm\":"; s += RFID_POWER_MIN_CDBM;
  s += ",\"power_sweep_max_cdbm\":"; s += RFID_POWER_MAX_CDBM;
  s += ",\"power_sweep_message\":\""; s += jesc(powerSweepMessage); s += '\"';
  s += ",\"antenna\":";            s += ANTENNA;
  s += ",\"unique_tags\":";        s += tagCount;
  s += ",\"present_tags\":";       s += activeCount();
  s += ",\"max_tags\":";           s += MAX_TAGS;
  s += ",\"total_reads\":";        s += totalReads;
  s += ",\"frames\":";             s += validFrames;
  s += ",\"bad_crc\":";            s += badCrcFrames;
  s += ",\"invalid_tags\":";       s += invalidTags;
  s += ",\"missing_after_ms\":";   s += RFID_MISSING_AFTER_MS;
  s += ",\"uptime_s\":";           s += (now / 1000);
  s += ",\"error\":\"";            s += jesc(rfidError); s += '"';
  s += ",\"last_reply\":\"";       s += jesc(lastReply); s += '"';
  s += ",\"last_frame\":\"";       s += jesc(lastFrameHex); s += '"';
  s += ",\"tags\":[";
  for (size_t i = 0; i < tagCount; ++i) {
    const TagInfo &t = tags[i];
    if (i) s += ',';
    s += "{\"epc\":\"";             s += t.epc;
    s += "\",\"reads\":";           s += t.reads;
    s += ",\"rssi\":";              s += (int)t.rssi;
    s += ",\"antenna\":";           s += t.antenna;
    s += ",\"frequency_khz\":";     s += t.frequencyKHz;
    s += ",\"present\":";           s += tagPresent(t, now) ? "true" : "false";
    s += ",\"last_seen_seconds\":"; s += String((now - t.lastSeenMs) / 1000.0, 1);
    s += ",\"age_seconds\":";       s += String((now - t.firstSeenMs) / 1000.0, 1);
    s += '}';
  }
  s += "]}";
  return s;
}

// ======================================================================
// HTTP HANDLERS
// ======================================================================
void handleIndex() {
  String j = "{\"device\":\"Sea_port ESP32 - cranes + RFID\",\"ui\":\"use app.py on the PC\",";
  j += "\"endpoints\":[\"/sensors\",\"/dc?action=move|stop|set_pwm\",\"/motorA?action=cw|ccw|stop|set_pwm\",\"/motor2?action=move|stop|status|set_pwm\",";
  j += "\"/rfid\",\"/rfid?action=start|stop|clear|reinit\",\"/rfid/export.csv\",\"/reboot\"],";
  j += "\"ip\":\"" + (WiFi.getMode() == WIFI_AP ? WiFi.softAPIP().toString() : WiFi.localIP().toString()) + "\",";
  j += "\"mac\":\"" + WiFi.macAddress() + "\"}";
  server.send(200, "application/json", j);
}

void handleSensors() {
  lastTelemetryRequestMs = millis();
  float dcV = NAN, dcI = NAN, dcP = NAN, svV = NAN, svI = NAN, svP = NAN;
  inaCheck();
  if (inaDcOk) { dcV = inaDc.getBusVoltage_V(); dcI = inaDc.getCurrent_mA(); dcP = inaDc.getPower_mW(); }
  if (inaSvOk) { svV = inaSv.getBusVoltage_V(); svI = inaSv.getCurrent_mA(); svP = inaSv.getPower_mW(); }

  String json = "{";
  json += "\"dc_voltage\":"    + jnum(dcV, 2, inaDcOk) + ",";
  json += "\"dc_current_mA\":" + jnum(dcI, 2, inaDcOk) + ",";
  json += "\"dc_power_mW\":"   + jnum(dcP, 2, inaDcOk) + ",";
  json += "\"sv_voltage\":"    + jnum(svV, 2, inaSvOk) + ",";
  json += "\"sv_current_mA\":" + jnum(svI, 2, inaSvOk) + ",";
  json += "\"sv_power_mW\":"   + jnum(svP, 2, inaSvOk) + ",";
  json += "\"road_voltage\":" + jnum(roadMotorVoltageV, 2, inaRoadOk) + ",";
  json += "\"road_current_mA\":" + jnum(roadMotorCurrentMA, 2, inaRoadOk) + ",";
  json += "\"road_power_mW\":" + jnum(roadMotorPowerMW, 2, inaRoadOk) + ",";
  json += "\"road_current_threshold_mA\":" + String(ROAD_MOTOR_OVERCURRENT_MA, 0) + ",";
  json += "\"road_overcurrent\":" + String(roadMotorOvercurrent ? "true" : "false") + ",";
  json += "\"road_overcurrent_latched\":" + String(roadMotorOvercurrentLatched ? "true" : "false") + ",";
  json += "\"road_reverse_trips\":" + String(roadMotorReverseTrips) + ",";
  json += "\"ina_dc_ok\":" + String(inaDcOk ? "true" : "false") + ",";
  json += "\"ina_sv_ok\":" + String(inaSvOk ? "true" : "false") + ",";
  json += "\"ina_road_ok\":" + String(inaRoadOk ? "true" : "false") + ",";
  json += "\"i2c_found\":\"" + i2cFound + "\",";
  json += "\"ina_dc_drops\":" + String(inaDcDrops) + ",";
  json += "\"ina_sv_drops\":" + String(inaSvDrops) + ",";
  json += "\"ina_road_drops\":" + String(inaRoadDrops) + ",";
  json += "\"i2c_bus_clears\":" + String(i2cBusClears) + ",";
  json += "\"road_sensor_detected\":" + String(rawSensorDetected ? "true" : "false") + ",";
  json += "\"road_motor_sensor_paused\":" + String(motorASensorPaused ? "true" : "false") + ",";
  unsigned long roadPauseElapsedMs = millis() - motorAStopStartMs;
  float roadPauseRemainingS = motorASensorPaused && roadPauseElapsedMs < ROAD_STOP_TIME_MS
      ? (ROAD_STOP_TIME_MS - roadPauseElapsedMs) / 1000.0f : 0.0f;
  json += "\"road_motor_pause_remaining_s\":" + String(roadPauseRemainingS, 2) + ",";
  json += "\"motorA_dir\":\"" + motorADir + "\",";
  json += "\"motorA_pwm_percent\":" + String(roadPwm) + ",";
  json += "\"road_pwm_ready\":" + String(roadPwmReady ? "true" : "false") + ",";
  json += motor2StatusJson() + ",";
  json += dcStatusJson() + ",";
  json += "\"reset_reason\":\"" + String(resetReasonText()) + "\",";
  json += "\"boots\":" + String(bootCount) + ",";
  json += "\"uptime_s\":" + String(millis() / 1000) + ",";
  json += "\"rfid\":" + rfidJson();
  json += "}";
  server.send(200, "application/json", json);
}

void startSeek(float targetCm, const char *what) {
  dcTargetCm = constrain(targetCm, min(usHomeCm, usFrontCm), max(usHomeCm, usFrontCm));
  dcControl = CTRL_SEEK;
  phase = PH_RUNNING;
  elapsedMs = 0;
  cycleId++;
  seekStartedMs = millis();
  lastSeekErr = NAN;
  usVelocityCmPerSec = 0;
  lastSeekSampleMs = 0;
  lastTickMs = millis();
  dcNote = "";
  lastPingMs = 0;
  dcCW();
  Serial.printf("Trolley %s -> %.1f cm (now %.1f cm)\n", what, dcTargetCm,
                usOk ? usCm : -1.0f);
}

// Crane INA219 sensors are telemetry only for the low-voltage demo.
void handleDc() {
  String action = server.hasArg("action") ? server.arg("action") : String("");

  if (action == "set_pwm") {
    String raw = server.hasArg("percent") ? server.arg("percent") : String("");
    bool valid = raw.length() > 0 && raw.length() <= 3;
    for (unsigned int i = 0; i < raw.length(); ++i) if (raw[i] < '0' || raw[i] > '9') valid = false;
    long value = raw.toInt();
    if (!valid || value < 1 || value > 100) { server.send(400, "application/json", "{\"error\":\"PWM must be an integer from 1 to 100\"}"); return; }
    if (!cranePwmReady) { server.send(503, "application/json", "{\"error\":\"crane PWM unavailable\"}"); return; }
    cranePwm = value;
    if (dcDir != "stop") dcCW();   // re-apply to a running trolley
    Serial.printf("[CRANE PWM] Set to %d%%\n", cranePwm);
    server.send(200, "application/json", "{" + dcStatusJson() + "}");
    return;
  }

  if (action == "goto" || action == "home") {
    if (phase == PH_RUNNING) {
      server.send(409, "application/json",
                  "{\"error\":\"trolley already moving\"," + dcStatusJson() + "}");
      return;
    }
    float target;
    if (action == "home") {
      target = usHomeCm;
    } else if (server.hasArg("cm")) {
      target = server.arg("cm").toFloat();
    } else if (server.hasArg("pos")) {
      target = usPctToCm(server.arg("pos").toFloat());
    } else {
      server.send(400, "application/json",
                  "{\"error\":\"goto needs cm=<distance> or pos=<0-100>\"}");
      return;
    }
    float minTargetCm = min(usHomeCm, usFrontCm);
    float maxTargetCm = max(usHomeCm, usFrontCm);
    if (!isfinite(target) || target < minTargetCm || target > maxTargetCm) {
      server.send(400, "application/json",
                  "{\"error\":\"target must be within the calibrated home/front range\"," +
                  dcStatusJson() + "}");
      return;
    }
    if (!usOk || !usControlOk || isnan(usControlCm) ||
        millis() - usLastGoodMs > US_SEEK_STALE_MS) {
      server.send(409, "application/json",
                  "{\"error\":\"waiting for a fresh ultrasonic reading\"," +
                  dcStatusJson() + "}");
      return;
    }
    if (usOk && usControlOk &&
        millis() - usLastGoodMs <= US_SEEK_STALE_MS &&
        fabsf(usControlCm - target) <= US_TOLERANCE_CM) {
      dcTargetCm = target;
      dcNote = "already there";
      server.send(200, "application/json", "{" + dcStatusJson() + "}");
      return;
    }
    startSeek(target, action == "home" ? "home" : "goto");
    server.send(200, "application/json", "{" + dcStatusJson() + "}");
    return;
  }

  if (action == "move") {
    if (phase == PH_RUNNING) {
      server.send(409, "application/json", "{\"error\":\"cycle already running\"," + dcStatusJson() + "}");
      return;
    }
    if (phase == PH_STOPPED) {
      Serial.println("Move cycle resumed");
    } else {
      if (server.hasArg("run_s")) {
        float v = server.arg("run_s").toFloat();
        if (v >= 1 && v <= 1800) moveRunMs = (unsigned long)(v * 1000);
      }
      elapsedMs = 0;
      cycleId++;
      Serial.println("Move cycle started");
    }
    lastTickMs = millis();
    phase = PH_RUNNING;
    dcControl = CTRL_TIMED;
    dcNote = "";
    dcCW();
  } else if (action == "stop") {
    dcStop();
    if (phase == PH_RUNNING) {
      phase = (dcControl == CTRL_SEEK || elapsedMs > 0) ? PH_STOPPED : PH_HOME;
      dcNote = "emergency stop";
      Serial.println("Trolley STOPPED by the operator");
    }
    dcControl = CTRL_IDLE;
  } else if (action == "calibrate") {
    String at = server.hasArg("at") ? server.arg("at") : String("");
    if (phase == PH_RUNNING) {
      server.send(409, "application/json",
                  "{\"error\":\"stop the trolley before calibrating its position\"}");
      return;
    }
    if (!usOk || !usControlOk || isnan(usControlCm) ||
        millis() - usLastGoodMs > US_SEEK_STALE_MS) {
      server.send(409, "application/json", "{\"error\":\"no distance reading yet\"}");
      return;
    }
    if (at == "home") usHomeCm = usControlCm;
    else if (at == "front") usFrontCm = usControlCm;
    else {
      server.send(400, "application/json", "{\"error\":\"at must be home or front\"}");
      return;
    }
    dcNote = "calibrated " + at + " at " + String(usControlCm, 1) + " cm";
    Serial.println(dcNote);
    server.send(200, "application/json", "{" + dcStatusJson() + "}");
    return;
  } else {
    server.send(400, "application/json",
                "{\"error\":\"action must be goto, home, move, stop, set_pwm or calibrate\"}");
    return;
  }
  server.send(200, "application/json", "{" + dcStatusJson() + "}");
}

// /motorA?action=cw|ccw|stop|set_pwm (road / truck motor, single MOSFET PWM)
void handleMotorA() {
  String action = server.hasArg("action") ? server.arg("action") : String("");

  if (action == "set_pwm") {
    String raw = server.hasArg("percent") ? server.arg("percent") : String("");
    bool valid = raw.length() > 0 && raw.length() <= 3;
    for (unsigned int i = 0; i < raw.length(); ++i) if (raw[i] < '0' || raw[i] > '9') valid = false;
    long value = raw.toInt();
    if (!valid || value < 1 || value > 100) { server.send(400, "application/json", "{\"error\":\"PWM must be an integer from 1 to 100\"}"); return; }
    if (!roadPwmReady) { server.send(503, "application/json", "{\"error\":\"road PWM unavailable\"}"); return; }
    roadPwm = value;
    if (motorADir != "stop") motorACW();  // re-apply to a running motor
    Serial.printf("[ROAD PWM] Set to %d%%\n", roadPwm);
    server.send(200, "application/json", "{\"motorA_dir\":\"" + motorADir + "\",\"motorA_pwm_percent\":" + String(roadPwm) + "}");
    return;
  }

  if ((action == "cw" || action == "ccw") && !roadPwmReady) {
    server.send(503, "application/json",
                "{\"error\":\"road motor blocked: PWM output unavailable\"}");
    return;
  }
  if ((action == "cw" || action == "ccw") && !inaRoadOk) {
    server.send(503, "application/json",
                "{\"error\":\"road motor blocked: INA219 #3 at 0x44 is unavailable\"}");
    return;
  }
  if ((action == "cw" || action == "ccw") && !isfinite(roadMotorCurrentMA)) {
    server.send(503, "application/json",
                "{\"error\":\"road motor blocked: waiting for a valid INA219 #3 current reading\"}");
    return;
  }
  if ((action == "cw" || action == "ccw") && roadMotorOvercurrent) {
    server.send(409, "application/json",
                "{\"error\":\"road motor blocked: current is above the 2000 mA stop threshold\"}");
    return;
  }
  if (roadSensorCycleStage != ROAD_CYCLE_IDLE && (action == "cw" || action == "ccw")) {
    server.send(409, "application/json",
                "{\"error\":\"road motor automatic sensor cycle is active; wait for the cycle to finish\"}");
    return;
  }
  if (action == "cw")        motorACW();
  else if (action == "ccw")  motorACCW();
  else if (action == "stop") motorAStop();
  else {
    server.send(400, "application/json",
                "{\"error\":\"road motor action must be cw, ccw, stop or set_pwm\"}");
    return;
  }
  lastTelemetryRequestMs = millis();
  server.send(200, "application/json", "{\"motorA_dir\":\"" + motorADir + "\",\"motorA_pwm_percent\":" + String(roadPwm) + "}");
}

// /motor2?action=move|forward|reverse|stop|status|set_pwm&percent=20
void handleMotor2() {
  String action = server.hasArg("action") ? server.arg("action") : String("");
  if (action == "status") { server.send(200, "application/json", "{" + motor2StatusJson() + "}"); return; }
  if (action == "set_pwm") {
    String raw = server.arg("percent");
    bool valid = raw.length() > 0 && raw.length() <= 3;
    for (unsigned int i = 0; i < raw.length(); ++i) if (raw[i] < '0' || raw[i] > '9') valid = false;
    long value = raw.toInt();
    if (!valid || value < 1 || value > 100) { server.send(400, "application/json", "{\"error\":\"PWM must be an integer from 1 to 100\"}"); return; }
    if (!motor2PwmReady || !motor2PrefsReady) { server.send(503, "application/json", "{\"error\":\"PWM or persistent storage unavailable\"}"); return; }
    if (value != motor2Pwm && motor2Prefs.putUChar("percent", value) != 1) { server.send(500, "application/json", "{\"error\":\"PWM save failed\"}"); return; }
    motor2Pwm = value; motor2Apply();
    Serial.printf("[CRANE2 PWM] Set to %u%%\n", motor2Pwm);
    server.send(200, "application/json", "{" + motor2StatusJson() + "}"); return;
  }
  if (action == "move") action = "forward";
  if (action != "forward" && action != "reverse" && action != "stop") {
    server.send(400, "application/json",
                "{\"error\":\"action must be move, forward, reverse or stop\"}");
    return;
  }
  if ((action == "forward" && motor2Dir == "reverse") ||
      (action == "reverse" && motor2Dir == "forward")) {
    server.send(409, "application/json",
                "{\"error\":\"stop motor 2 before changing direction\"}");
    return;
  }
  if (action != "stop" && !motor2PwmReady) { server.send(503, "application/json", "{\"error\":\"PWM unavailable\"}"); return; }
  if (action == "forward") motor2Forward();
  else if (action == "reverse") motor2Reverse();
  else if (action == "stop") motor2Stop();
  lastTelemetryRequestMs = millis();
  server.send(200, "application/json", "{" + motor2StatusJson() + "}");
}

void handleRfid() {
  String action = server.hasArg("action") ? server.arg("action") : String("");
  if (action.length()) {
    if (action == "start")       wantInventory = true;
    else if (action == "stop")   wantInventory = false;
    else if (action == "clear") {
      tagCount = 0; totalReads = 0;
      for (size_t i = 0; i < MAX_TAGS; ++i) tags[i].epc = "";
    } else if (action == "reinit") reinitRequested = true;
    else {
      server.send(400, "application/json",
                  "{\"error\":\"action must be start, stop, clear or reinit\"}");
      return;
    }
    Serial.println("RFID action -> " + action);
  }
  server.send(200, "application/json", rfidJson());
}

void exportCsv() {
  server.setContentLength(CONTENT_LENGTH_UNKNOWN);
  server.send(200, "text/csv", "");
  server.sendContent("EPC,Status,Reads,RSSI_dBm,Antenna,Frequency_kHz,Seconds_Since_Last_Read\r\n");
  uint32_t now = millis();
  for (size_t i = 0; i < tagCount; ++i) {
    TagInfo &t = tags[i];
    server.sendContent(t.epc + "," + (tagPresent(t, now) ? "PRESENT" : "MISSING") + "," +
      String(t.reads) + "," + String(t.rssi) + "," + String(t.antenna) + "," +
      String(t.frequencyKHz) + "," + String((now - t.lastSeenMs) / 1000) + "\r\n");
  }
  server.sendContent("");
}

void handleReboot() {
  Serial.println("Reboot requested from the dashboard");
  inHttpHandler = true;
  dcStop();
  motorAStop();
  motor2Stop();
  dcControl = CTRL_IDLE;
  phase = PH_HOME;
  elapsedMs = 0;
  stopInventory();
  server.send(200, "application/json",
              "{\"ok\":true,\"message\":\"ESP32 restarting\",\"uptime_s\":" + String(millis() / 1000) + "}");
  server.client().flush();
  delay(250);
  ESP.restart();
}

void handleNotFound() {
  server.send(404, "application/json", "{\"error\":\"not found\"}");
}

// ======================================================================
// SERIAL BENCH OVERRIDE  (from the MOSFET PWM test)
//   C1 <0-100>  crane GPIO19 PWM   (0 = stop)
//   R  <0-100>  road  GPIO32 PWM   (0 = stop)
// ======================================================================
void handlePwmSerial() {
  if (!Serial.available()) return;
  String cmd = Serial.readStringUntil('\n');
  cmd.trim();
  cmd.toUpperCase();
  if (cmd.length() == 0) return;

  if (cmd.startsWith("C1 ")) {
    int v = constrain(cmd.substring(3).toInt(), 0, 100);
    if (v == 0) { dcStop(); phase = PH_STOPPED; dcControl = CTRL_IDLE; }
    else { cranePwm = v; dcCW(); }
    Serial.printf("[SERIAL] Crane GPIO%d PWM=%d%% duty=%lu readback=%lu\n",
                  CRANE_PIN, (v > 0 ? cranePwm : 0),
                  (unsigned long)(v > 0 ? craneDuty() : 0),
                  (unsigned long)ledcRead(CRANE_PIN));
  } else if (cmd.startsWith("R ")) {
    int v = constrain(cmd.substring(2).toInt(), 0, 100);
    if (v == 0) { motorAStop(); }
    else { roadPwm = v; motorACW(); lastTelemetryRequestMs = millis(); }
    Serial.printf("[SERIAL] Road GPIO%d PWM=%d%% duty=%lu readback=%lu\n",
                  ROAD_PIN, (v > 0 ? roadPwm : 0),
                  (unsigned long)(v > 0 ? roadDuty() : 0),
                  (unsigned long)ledcRead(ROAD_PIN));
  } else {
    Serial.println("Serial: C1 <0-100> | R <0-100>");
  }
}

// ======================================================================
// WIFI
// ======================================================================
void setupWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.setSleep(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Connecting to WiFi");
  uint32_t started = millis();
  while (WiFi.status() != WL_CONNECTED && (uint32_t)(millis() - started) < WIFI_JOIN_TIMEOUT_MS) {
    delay(300);
    Serial.print('.');
  }
  Serial.println();
  if (WiFi.status() == WL_CONNECTED) {
    wifiWasConnected = true;
    Serial.print("Connected. IP address: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("Wi-Fi join failed; starting fallback access point");
    WiFi.disconnect(true);
    WiFi.mode(WIFI_AP);
    WiFi.softAP(AP_SSID, AP_PASSWORD);
    Serial.print("AP IP: "); Serial.println(WiFi.softAPIP());
    Serial.printf("AP name: %s | password: %s\n", AP_SSID, AP_PASSWORD);
    lastWifiRetryMs = millis();
  }
  Serial.print("ESP32 Wi-Fi MAC: "); Serial.println(WiFi.macAddress());
}

void maintainWifi() {
  if (WiFi.status() == WL_CONNECTED) {
    if (!wifiWasConnected) {
      Serial.print("Wi-Fi reconnected. IP address: ");
      Serial.println(WiFi.localIP());
    }
    wifiWasConnected = true;
    return;
  }

  if (wifiWasConnected) {
    Serial.println("Wi-Fi connection lost; retrying");
    wifiWasConnected = false;
  }

  uint32_t now = millis();
  if ((uint32_t)(now - lastWifiRetryMs) < WIFI_RETRY_INTERVAL_MS) return;
  lastWifiRetryMs = now;

  wifi_mode_t mode = WiFi.getMode();
  if (mode == WIFI_AP) {
    WiFi.mode(WIFI_AP_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  } else {
    WiFi.reconnect();
  }
  Serial.println("Retrying router Wi-Fi connection");
}

// ======================================================================
// SETUP / LOOP
// ======================================================================
void setup() {
  // Park both MOSFET gates LOW before anything else. Firmware cannot hold a
  // GPIO during reset/upload, so external ~10k pull-downs on GPIO19 and GPIO32
  // are required to keep the motors off then.
  pinMode(CRANE_PIN, INPUT_PULLDOWN);
  pinMode(ROAD_PIN, INPUT_PULLDOWN);
  delayMicroseconds(10);
  pinMode(CRANE_PIN, OUTPUT); digitalWrite(CRANE_PIN, LOW);
  pinMode(ROAD_PIN, OUTPUT);  digitalWrite(ROAD_PIN, LOW);

  Serial.begin(115200);
  delay(400);
  bootCount++;
  Serial.println("\n--- Sea_port ESP32: Crane 1 + Crane 2 + UHF RFID container tracking (MOSFET PWM) ---");
  Serial.printf("Boot #%lu, last reset: %s\n", (unsigned long)bootCount, resetReasonText());
  if (esp_reset_reason() == ESP_RST_BROWNOUT)
    Serial.println("*** BROWNOUT RESET - check motor stall current, motor supply capacity,\n"
                   "*** and common grounding with the ESP32.");

  Serial.println("Motor reset protection: GPIO19/32 driven LOW at setup; external 10k pull-downs on the MOSFET gates are required during reset/upload.");

  // ---- power sensors ----
  if (esp_reset_reason() == ESP_RST_POWERON || esp_reset_reason() == ESP_RST_BROWNOUT) delay(300);
  inaStart(true);
  if (!inaDcOk) Serial.println("[INA] #1 (Crane 1, 0x40) NOT found - retrying every 2 s");
  if (!inaSvOk) Serial.println("[INA] #2 (Crane 2, 0x41) NOT found - retrying every 2 s");
  if (!inaRoadOk) Serial.println("[INA] #3 (road motor, 0x44) NOT found - road motor will remain disabled");

  lastTelemetryRequestMs = millis();

  // ---- MOSFET drives: crane (GPIO19) + road (GPIO32), crane 2 on its own driver ----
  craneInitPwm();
  roadInitPwm();
  pinMode(MOTOR2_IN5, OUTPUT);
  pinMode(MOTOR2_IN6, OUTPUT);
  motor2InitPwm();
  pinMode(ROAD_SENSOR_PIN, INPUT_PULLUP);
  rawSensorDetected = false;
  dcStop();
  motorAStop();
  motor2Stop();
  Serial.printf("Crane 1 trolley MOSFET: GPIO%d PWM (default %d%%)\n", CRANE_PIN, cranePwm);
  Serial.printf("Road / truck MOSFET: GPIO%d PWM (default %d%%)\n", ROAD_PIN, roadPwm);
  Serial.printf("Crane 2 driver: IN5 GPIO %d, IN6 GPIO %d, enable jumper installed (PWM)\n",
                MOTOR2_IN5, MOTOR2_IN6);
  Serial.printf("Road proximity sensor: active LOW on GPIO %d (INPUT_PULLUP); detection -> 2000 ms -> stop 7500 ms -> run 7500 ms -> stop 7500 ms -> resume; re-arm when clear\n",
                ROAD_SENSOR_PIN);

  // ---- trolley distance sensor ----
  pinMode(US_TRIG_PIN, OUTPUT);
  digitalWrite(US_TRIG_PIN, LOW);
  pinMode(US_ECHO_PIN, INPUT);
  for (int i = 0; i < 5; ++i) { pingUltrasonic(); delay(60); }
  Serial.printf("HC-SR04 on TRIG %d / ECHO %d - home %.1f cm, front %.1f cm, now %s\n",
                US_TRIG_PIN, US_ECHO_PIN, usHomeCm, usFrontCm,
                usOk ? String(usCm, 1).c_str() : "no echo");
  Serial.printf("Road motor current interlock: INA219 #3 at 0x44, STOP above %.0f mA\n",
                ROAD_MOTOR_OVERCURRENT_MA);

  // ---- rfid reader ----
  RFID.setRxBufferSize(4096);
  RFID.begin(RFID_BAUD, SERIAL_8N1, RFID_RX_PIN, RFID_TX_PIN);

  Serial.println("RFID UART2 ready on RX 16 / TX 17 @ 115200");

  setupWifi();

  server.on("/", HTTP_GET, handleIndex);
  server.on("/sensors", HTTP_GET, handleSensors);
  server.on("/dc", HTTP_GET, handleDc);
  server.on("/motorA", HTTP_GET, handleMotorA);
  server.on("/motor2", HTTP_GET, handleMotor2);
  server.on("/rfid", HTTP_GET, handleRfid);
  server.on("/rfid", HTTP_POST, handleRfid);
  server.on("/rfid/export.csv", HTTP_GET, exportCsv);
  server.on("/reboot", HTTP_GET, handleReboot);
  server.on("/reboot", HTTP_POST, handleReboot);
  server.onNotFound(handleNotFound);
  server.begin();
  Serial.println("HTTP server started on port 80 (JSON only - dashboard is app.py)");
  Serial.println("Serial bench override: 'C1 <0-100>' crane GPIO19, 'R <0-100>' road GPIO32");

  lastTickMs = millis();
  lastInitAttempt = millis() - REINIT_RETRY_MS;
}

void loop() {
  handlePwmSerial();
  maintainWifi();
  pollRFID();
  server.handleClient();
  inaMaintain();
  if (millis() - lastInaCheckMs >= INA_CHECK_MS) {
    lastInaCheckMs = millis();
    inaCheck();
  }
  updateRoadMotorCurrent();
  updateUltrasonic();
  updateRoadMotorSensor();
  updateMoveCycle();
  updateSeek();

  // Stop the road motor if the dashboard link is lost. Crane 2 runs until
  // its explicit Stop command, matching the Move/Stop hoist control.
  if ((motorADir != "stop" || motorAStopScheduled) &&
      (uint32_t)(millis() - lastTelemetryRequestMs) > MOTOR_LINK_TIMEOUT_MS)
    motorAStop();

  if (reinitRequested) {
    reinitRequested = false;
    stopInventory();
    rfidInitialized = false;
    inventoryRunning = false;
    lastInitAttempt = millis() - REINIT_RETRY_MS;
  }
  if (!rfidInitialized && (uint32_t)(millis() - lastInitAttempt) >= REINIT_RETRY_MS) {
    if (initializeReader()) Serial.println("RFID initialization successful");
    else                    Serial.println("RFID initialization failed; retry in 6 s");
  }
  if (rfidInitialized && wantInventory && !powerSweepComplete) {
    runRfidPowerSweep();
  }
  if (rfidInitialized && wantInventory && powerSweepComplete && !inventoryRunning) {
    if (!startInventory()) {
      Serial.println("Inventory start failed; scheduling re-initialization");
      rfidInitialized = false;
      lastInitAttempt = millis();
    }
  } else if (rfidInitialized && !wantInventory && inventoryRunning) {
    if (!stopInventory()) {
      rfidInitialized = false;
      inventoryRunning = false;
      lastInitAttempt = millis();
    }
  }
  delay(2);
}
