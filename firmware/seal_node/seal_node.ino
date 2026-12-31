/*
 * RailRakshak smart e-seal node — Version A (student prototype)
 * Target: ESP32-WROOM-32 DevKit (Arduino core 3.x), SX1276 868 MHz LoRa (Ra-01H / RFM95W-868 — NOT the 433 MHz Ra-02), MPU-6050, DS3231
 *
 * STATUS: reference firmware written alongside the software prototype. It has NOT been
 * compiled or flashed in this repository's CI; treat pin choices and thresholds as a
 * starting point to verify on the bench (see docs/02_HARDWARE.md, "Hardware testing").
 *
 * Behaviour (mirrors backend/app/simulator.py VSeal):
 *  - Deep sleep almost always. Wakes on: seal-cable loop break, door reed change,
 *    enclosure switch, mount switch, accelerometer motion interrupt, or heartbeat timer.
 *  - Every event is written to LittleFS (append log) BEFORE transmission.
 *  - Frame on air:  <payload JSON>|<hex HMAC-SHA256(device_key, payload)>
 *    The gateway turns this into the backend envelope {"payload","sig","gw"} unchanged,
 *    so the signature is verified end-to-end by the server.
 *  - Sequence counter and tamper latch persist in NVS: they survive restarts and
 *    battery swaps; only an inspection (server-side) clears the operational state.
 *  - Authorized unlock: gateway delivers {code, valid_to, token}; the seal verifies
 *    HMAC(device_key, code|seal_uid|valid_to) offline before treating an opening as authorized.
 */
#include <Arduino.h>
#include <LittleFS.h>
#include <Preferences.h>
#include <SPI.h>
#include <Wire.h>
#include <LoRa.h>          // sandeepmistry/arduino-LoRa
#include <RTClib.h>        // adafruit/RTClib (DS3231)
#include "mbedtls/md.h"
#include "esp_sleep.h"
#include "driver/rtc_io.h"
#include "config.h"

// ----------------------------------------------------------------- pins (see pin table)
#define PIN_CABLE_LOOP    26   // RTC GPIO, loop to GND through cable; HIGH = open (cut)
#define PIN_CABLE_ADC     32   // ADC1: resistance-coded loop check (detects bypass shorting)
#define PIN_DOOR_REED     27   // RTC GPIO, reed to GND; magnet present = LOW = door closed
#define PIN_ENCLOSURE     25   // RTC GPIO, lid microswitch to GND; HIGH = lid opened
#define PIN_MOUNT         33   // RTC GPIO, mount/back-plate switch; HIGH = seal pulled off bracket
#define PIN_IMU_INT       34   // RTC GPIO (input only), MPU-6050 motion interrupt, active HIGH
#define PIN_BAT_ADC       35   // ADC1, battery divider 100k/100k
#define PIN_BAT_EN        13   // drives NPN -> P-MOSFET high-side switch for the divider (see 02_HARDWARE.md)
#define BAT_EN_ON       HIGH   // level-shifted switch: HIGH = divider on. Use LOW if GPIO drives the P-MOSFET gate directly
#define PIN_BUZZER         4   // NPN low-side driver
#define PIN_LED_RED       16
#define PIN_LED_GREEN     17
#define LORA_SCK  18
#define LORA_MISO 19
#define LORA_MOSI 23
#define LORA_NSS   5
#define LORA_RST  14
#define LORA_DIO0  2
#define I2C_SDA   21
#define I2C_SCL   22
#define MPU_ADDR 0x68

// ----------------------------------------------------------------- tuning
static const uint32_t HEARTBEAT_S = 15 * 60;       // 15 min heartbeat (adaptive in Version B)
static const float    LOOP_ADC_MIN = 1100, LOOP_ADC_MAX = 3000;  // valid band for coded loop (raw 12-bit)
static const float    LOW_BATT_PCT = 20.0;
static const int      TX_RETRIES = 3;
static const uint32_t ACK_WAIT_MS = 600;

Preferences nvs;
RTC_DS3231 rtc;
bool rtcOk = false;

RTC_DATA_ATTR uint8_t lastMask = 0;          // previous sensor snapshot (survives deep sleep)
RTC_DATA_ATTR uint32_t authValidTo = 0;      // epoch until which an opening is authorized
RTC_DATA_ATTR uint32_t lastHeartbeat = 0;
RTC_DATA_ATTR uint32_t lastMotionWake = 0;     // rate-limits IMU wakes on a running train
static const uint32_t MOTION_HOLDOFF_S = 600;    // at most one vibration analysis per 10 min

enum : uint8_t { M_CABLE_OPEN = 1, M_DOOR_OPEN = 2, M_LID_OPEN = 4, M_UNMOUNTED = 8 };

void emit(const char *type, const String &extra = "");
void handleAuth(const String &rx);
void handleDownlink(const String &rx);
void markSynced(uint32_t seq);

// ----------------------------------------------------------------- helpers
String hmacHex(const String &msg) {
  uint8_t key[32];
  for (int i = 0; i < 32; i++) key[i] = strtoul(String(DEVICE_KEY_HEX).substring(i * 2, i * 2 + 2).c_str(), nullptr, 16);
  uint8_t out[32];
  mbedtls_md_context_t ctx;
  mbedtls_md_init(&ctx);
  mbedtls_md_setup(&ctx, mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), 1);
  mbedtls_md_hmac_starts(&ctx, key, sizeof key);
  mbedtls_md_hmac_update(&ctx, (const uint8_t *)msg.c_str(), msg.length());
  mbedtls_md_hmac_finish(&ctx, out);
  mbedtls_md_free(&ctx);
  char hex[65];
  for (int i = 0; i < 32; i++) sprintf(hex + i * 2, "%02x", out[i]);
  return String(hex);
}

bool ctEqual(const String &a, const String &b) {  // constant-time comparison of MACs
  if (a.length() != b.length()) return false;
  uint8_t d = 0;
  for (unsigned i = 0; i < a.length(); i++) d |= a[i] ^ b[i];
  return d == 0;
}

uint32_t nowEpoch() {
  if (rtcOk) return rtc.now().unixtime();
  return (uint32_t)(millis() / 1000);  // fallback: server flags clock skew
}

String isoTime(uint32_t e) {
  DateTime d(e);
  char b[24];
  snprintf(b, sizeof b, "%04d-%02d-%02dT%02d:%02d:%02dZ", d.year(), d.month(), d.day(), d.hour(), d.minute(), d.second());
  return String(b);
}

float batteryPct(int &mv) {
  digitalWrite(PIN_BAT_EN, BAT_EN_ON);
  delay(3);
  uint32_t acc = 0;
  for (int i = 0; i < 8; i++) acc += analogReadMilliVolts(PIN_BAT_ADC);
  digitalWrite(PIN_BAT_EN, !BAT_EN_ON);
  mv = (int)(acc / 8) * 2;  // divider ratio 2
  // Simple Li-ion curve 3.30 V = 0 %, 4.15 V = 100 % (calibrate per cell)
  float pct = (mv - 3300) / 8.5f;
  return constrain(pct, 0, 100);
}

uint8_t readMask(bool &loopBypassed) {
  uint8_t m = 0;
  if (digitalRead(PIN_CABLE_LOOP) == HIGH) m |= M_CABLE_OPEN;
  if (digitalRead(PIN_DOOR_REED) == HIGH) m |= M_DOOR_OPEN;
  if (digitalRead(PIN_ENCLOSURE) == HIGH) m |= M_LID_OPEN;
  if (digitalRead(PIN_MOUNT) == HIGH) m |= M_UNMOUNTED;
  int raw = analogRead(PIN_CABLE_ADC);
  loopBypassed = !(m & M_CABLE_OPEN) && (raw < LOOP_ADC_MIN || raw > LOOP_ADC_MAX);  // shorted/jumpered loop
  return m;
}

// Vibration feature extraction (on-device, ~2 s window at 200 Hz). Only summaries are sent.
struct VibFeatures { float rms_g, peak_g, dom_freq_hz, duration_s; };
void mpuWrite(uint8_t reg, uint8_t val);
void mpuInit();

VibFeatures sampleVibration(uint16_t ms) {
  mpuWrite(0x6B, 0x00);  // leave cycle mode for full-rate sampling (mpuInit restores it)
  const int N = 256;
  static float z[N];
  int n = 0;
  uint32_t t0 = millis();
  while (n < N && millis() - t0 < ms) {
    Wire.beginTransmission(MPU_ADDR); Wire.write(0x3F); Wire.endTransmission(false);
    Wire.requestFrom(MPU_ADDR, 2);
    int16_t raw = (Wire.read() << 8) | Wire.read();
    z[n++] = raw / 16384.0f - 1.0f;  // remove gravity on Z (seal mounted vertically: calibrate axis)
    delayMicroseconds(4500);
  }
  float sum = 0, peak = 0; int crossings = 0;
  for (int i = 0; i < n; i++) { sum += z[i] * z[i]; peak = max(peak, fabsf(z[i])); if (i && (z[i] > 0) != (z[i - 1] > 0)) crossings++; }
  float dur = (millis() - t0) / 1000.0f;
  mpuInit();
  return { sqrtf(sum / max(n, 1)), peak, crossings / (2.0f * dur), dur };
}

// ----------------------------------------------------------------- event log + radio
uint32_t nextSeq() {
  uint32_t s = nvs.getUInt("seq", 0) + 1;
  nvs.putUInt("seq", s);
  return s;
}

void appendLog(uint32_t seq, const String &frame) {
  File f = LittleFS.open("/events.log", FILE_APPEND);
  if (f) { f.printf("%lu\t0\t%s\n", (unsigned long)seq, frame.c_str()); f.close(); }
}

bool loraSend(const String &frame, uint32_t seq) {
  for (int a = 0; a < TX_RETRIES; a++) {
    LoRa.beginPacket(); LoRa.print(frame); LoRa.endPacket();
    LoRa.receive();
    uint32_t t0 = millis();
    while (millis() - t0 < ACK_WAIT_MS) {
      int sz = LoRa.parsePacket();
      if (sz) {
        String rx; while (LoRa.available()) rx += (char)LoRa.read();
        // ACK:<device>:<seq>   or   AUTH:<device>:<code>:<valid_to>:<token>
        if (rx == "ACK:" + String(DEVICE_ID) + ":" + String(seq)) {
          // The gateway holds downlinks for this seal and sends them right after the ACK.
          uint32_t t1 = millis();
          while (millis() - t1 < 250) {
            if (LoRa.parsePacket()) { String dl; while (LoRa.available()) dl += (char)LoRa.read(); handleDownlink(dl); }
          }
          return true;
        }
        handleDownlink(rx);
      }
    }
    delay(random(80, 300));  // collision back-off
  }
  return false;  // stays unsynced in flash; resent at next wake / by gateway pull
}

// ARM:<dev>:<epoch>:<mac> / CLEAR:<dev>:<epoch>:<mac>, mac = HMAC(key, CMD|seal_uid|epoch). Rejects replays older than 1 day.
bool verifyCommand(const String &rx, const char *cmd) {
  String pre = String(cmd) + ":" + DEVICE_ID + ":";
  if (!rx.startsWith(pre)) return false;
  int p = rx.indexOf(':', pre.length());
  uint32_t ts = rx.substring(pre.length(), p).toInt();
  String mac = rx.substring(p + 1);
  if (ts <= nvs.getUInt("cmd_ts", 0) || (rtcOk && nowEpoch() > ts + 86400)) return false;
  if (!ctEqual(hmacHex(String(cmd) + "|" + SEAL_UID + "|" + String(ts)), mac)) return false;
  nvs.putUInt("cmd_ts", ts);
  return true;
}

void handleDownlink(const String &rx) {
  if (rx.startsWith("AUTH:" + String(DEVICE_ID) + ":")) handleAuth(rx);
  else if (verifyCommand(rx, "ARM")) nvs.putBool("install_ok", true);            // after a signed installation
  else if (verifyCommand(rx, "CLEAR")) { nvs.putBool("latched", false); nvs.putBool("armed", false); nvs.putBool("install_ok", false); }  // after inspection
}

void handleAuth(const String &rx) {
  // AUTH:<dev>:<code>:<valid_to_epoch>:<token>
  int p1 = rx.indexOf(':', 5), p2 = rx.indexOf(':', p1 + 1), p3 = rx.indexOf(':', p2 + 1);
  String code = rx.substring(p1 + 1, p2);
  uint32_t validTo = rx.substring(p2 + 1, p3).toInt();
  String token = rx.substring(p3 + 1);
  String expect = hmacHex(code + "|" + String(SEAL_UID) + "|" + String(validTo));
  if (ctEqual(expect, token) && validTo > nowEpoch()) {
    authValidTo = validTo;
    nvs.putString("auth_code", code);
    nvs.putString("auth_tok", token);
    emit("AUTH_UNLOCK", "\"ac\":\"" + code + "\",\"at\":\"" + token + "\"");
  }
}

// Compact payload (pipeline.expand_compact on the server) keeps every frame < 255 bytes:
// {"d":id,"s":seq,"t":epoch,"e":code,"b":pct,"m":mV,"f":flags[,"x":{...}]}  + "|" + 64-hex HMAC
const char *typeCode(const char *type) {
  static const char *map[][2] = {{"HEARTBEAT", "HB"}, {"CABLE_CUT", "CC"}, {"DOOR_OPEN", "DO"}, {"DOOR_CLOSED", "DC"},
    {"ENCLOSURE_OPEN", "EO"}, {"FORCED_REMOVAL", "FR"}, {"VIBRATION_ANOMALY", "VA"}, {"LOW_BATTERY", "LB"},
    {"BOOT", "BT"}, {"ARMED", "AR"}, {"AUTH_UNLOCK", "AU"}, {"SEAL_INSTALLED", "SI"}};
  for (auto &e : map) if (!strcmp(e[0], type)) return e[1];
  return type;
}

void emit(const char *type, const String &extra) {
  int mv; float pct = batteryPct(mv);
  bool bypass; uint8_t m = readMask(bypass);
  uint8_t flags = ((m & M_CABLE_OPEN) || bypass ? 1 : 0) | ((m & M_DOOR_OPEN) ? 2 : 0) | ((m & M_LID_OPEN) ? 4 : 0) |
                  (nvs.getBool("latched", false) ? 8 : 0);
  uint32_t seq = nvs.getUInt("seq", 0) + 1;   // committed only once the frame is known to fit
  String p = String("{\"d\":\"" DEVICE_ID "\",\"s\":") + String(seq) + ",\"t\":" + String(nowEpoch()) + ",\"e\":\"" +
             typeCode(type) + "\",\"b\":" + String(pct, 0) + ",\"m\":" + String(mv) + ",\"f\":" + String(flags) +
             (extra.length() ? ",\"x\":{" + extra + "}" : "") + "}";
  String frame = p + "|" + hmacHex(p);
  if (frame.length() > 255) {  // never transmit a truncated frame: fall back to the event without extras
    if (extra.length()) emit(type, "");
    return;
  }
  nvs.putUInt("seq", seq);
  appendLog(seq, frame);       // write-ahead: flash first
  bool ok = loraSend(frame, seq);
  if (ok) markSynced(seq);
}

void markSynced(uint32_t seq) { nvs.putUInt("acked", seq); }  // compact: highest contiguous ACKed seq

void resendBacklog() {
  uint32_t acked = nvs.getUInt("acked", 0);
  File f = LittleFS.open("/events.log", FILE_READ);
  if (!f) return;
  while (f.available()) {
    String line = f.readStringUntil('\n');
    int t1 = line.indexOf('\t'), t2 = line.indexOf('\t', t1 + 1);
    uint32_t seq = line.substring(0, t1).toInt();
    if (seq > acked) { if (loraSend(line.substring(t2 + 1), seq)) markSynced(seq); else break; }
  }
  f.close();
}

void localAlarm(int ms) {
  digitalWrite(PIN_LED_RED, HIGH);
  for (int i = 0; i < ms / 200; i++) { digitalWrite(PIN_BUZZER, i % 2); delay(200); }
  digitalWrite(PIN_BUZZER, LOW); digitalWrite(PIN_LED_RED, LOW);
}

void mpuWrite(uint8_t reg, uint8_t val) { Wire.beginTransmission(MPU_ADDR); Wire.write(reg); Wire.write(val); Wire.endTransmission(); }

// MPU-6050 low-power motion detection: wake, ±2 g, high-pass filter, motion threshold, latched INT active-high.
void mpuInit() {
  mpuWrite(0x6B, 0x00);   // PWR_MGMT_1: wake, internal oscillator
  mpuWrite(0x1C, 0x01);   // ACCEL_CONFIG: ±2 g, DHPF 5 Hz (removes gravity for motion detection)
  mpuWrite(0x1F, 20);     // MOT_THR: 20 × 2 mg = 40 mg (calibrate on wagon)
  mpuWrite(0x20, 40);     // MOT_DUR: 40 ms
  mpuWrite(0x37, 0x20);   // INT_PIN_CFG: active high, push-pull, latch until cleared
  mpuWrite(0x38, 0x40);   // INT_ENABLE: motion interrupt
  mpuWrite(0x6C, 0x07);   // PWR_MGMT_2: gyro standby (accelerometer only)
  mpuWrite(0x6B, 0x20);   // PWR_MGMT_1: CYCLE mode — accel wakes at LP_WAKE_CTRL rate (1.25 Hz default)
}

// ----------------------------------------------------------------- main
void setup() {
  // External 1 MΩ pull-ups to 3V3 on all four tamper lines: internal ~45 kΩ pull-ups would waste ~290 µA while armed.
  pinMode(PIN_CABLE_LOOP, INPUT); pinMode(PIN_DOOR_REED, INPUT);
  pinMode(PIN_ENCLOSURE, INPUT); pinMode(PIN_MOUNT, INPUT);
  pinMode(PIN_IMU_INT, INPUT); pinMode(PIN_BAT_EN, OUTPUT); digitalWrite(PIN_BAT_EN, !BAT_EN_ON);
  pinMode(PIN_BUZZER, OUTPUT); pinMode(PIN_LED_RED, OUTPUT); pinMode(PIN_LED_GREEN, OUTPUT);
  analogReadResolution(12);
  Wire.begin(I2C_SDA, I2C_SCL);
  mpuInit();
  rtcOk = rtc.begin();
  nvs.begin("rrseal", false);
  LittleFS.begin(true);
  SPI.begin(LORA_SCK, LORA_MISO, LORA_MOSI, LORA_NSS);
  LoRa.setPins(LORA_NSS, LORA_RST, LORA_DIO0);
  if (LoRa.begin(LORA_FREQ)) {           // 865-867 MHz licence-exempt band in India — verify current WPC rules
    LoRa.setSpreadingFactor(9); LoRa.setSignalBandwidth(125E3); LoRa.setTxPower(14); LoRa.enableCrc();
    LoRa.setSyncWord(0x5A);
  }

  esp_sleep_wakeup_cause_t cause = esp_sleep_get_wakeup_cause();
  bool latched = nvs.getBool("latched", false);
  bool armed = nvs.getBool("armed", false);
  bool bypass; uint8_t m = readMask(bypass);
  bool authorized = authValidTo > nowEpoch();

  if (cause == ESP_SLEEP_WAKEUP_UNDEFINED) {   // power-on / reset
    emit("BOOT", String("\"rr\":") + String((int)esp_reset_reason()));  // tamper latch travels in flag bit 3
    resendBacklog();
  }
  // Physical change detection (edge = new bits vs previous snapshot)
  uint8_t rising = m & ~lastMask;
  if (armed) {
    if ((rising & M_CABLE_OPEN) || bypass) { emit("CABLE_CUT"); if (!authorized) { latched = true; localAlarm(3000); } }
    if (rising & M_DOOR_OPEN) { emit("DOOR_OPEN"); if (!authorized) { latched = true; localAlarm(3000); } }
    if ((lastMask & M_DOOR_OPEN) && !(m & M_DOOR_OPEN)) emit("DOOR_CLOSED");
    if (rising & M_UNMOUNTED) {
      VibFeatures v = sampleVibration(300);
      emit("FORCED_REMOVAL", "\"sg\":" + String(v.peak_g, 1));
      if (!authorized) { latched = true; localAlarm(5000); }
    }
  }
  if (rising & M_LID_OPEN) { emit("ENCLOSURE_OPEN"); latched = true; localAlarm(5000); }  // always, armed or not
  if (cause == ESP_SLEEP_WAKEUP_EXT1 && (esp_sleep_get_ext1_wakeup_status() & (1ULL << PIN_IMU_INT)) && armed) {
    lastMotionWake = nowEpoch();
    VibFeatures v = sampleVibration(2000);
    // Local pre-filter: only handling-like signatures are reported; the server decides with train speed.
    if (v.dom_freq_hz >= 1 && v.dom_freq_hz <= 15 && v.peak_g >= 0.2f) {
      emit("VIBRATION_ANOMALY", "\"v\":[" + String(v.rms_g, 2) + "," + String(v.peak_g, 2) + "," +
                                String(v.dom_freq_hz, 1) + "," + String(v.duration_s, 1) + "]");
    }
  }
  if (cause == ESP_SLEEP_WAKEUP_TIMER || nowEpoch() - lastHeartbeat >= HEARTBEAT_S) {
    int mv; float pct = batteryPct(mv);
    emit(pct < LOW_BATT_PCT ? "LOW_BATTERY" : "HEARTBEAT");
    lastHeartbeat = nowEpoch();
    resendBacklog();
  }
  nvs.putBool("latched", latched);
  lastMask = m;
  digitalWrite(PIN_LED_GREEN, !latched); delay(20); digitalWrite(PIN_LED_GREEN, LOW);

  // Arm on first boot after installation (installer closes door + cable, then holds lid button)
  if (!armed && !(m & (M_CABLE_OPEN | M_DOOR_OPEN)) && nvs.getBool("install_ok", false)) {
    nvs.putBool("armed", true); emit("ARMED");
  }

  // ---- deep sleep: wake on any tamper line going HIGH, IMU interrupt, or heartbeat timer
  LoRa.sleep();
  // IMU wake is suppressed for MOTION_HOLDOFF_S after a motion wake so a running train cannot keep the seal awake;
  // the next heartbeat timer re-enables it. Hard tamper lines are always armed.
  uint64_t mask = (nowEpoch() - lastMotionWake >= MOTION_HOLDOFF_S) ? (1ULL << PIN_IMU_INT) : 0;
  if (!(m & M_CABLE_OPEN)) mask |= 1ULL << PIN_CABLE_LOOP;
  if (!(m & M_DOOR_OPEN)) mask |= 1ULL << PIN_DOOR_REED;
  if (!(m & M_LID_OPEN)) mask |= 1ULL << PIN_ENCLOSURE;
  if (!(m & M_UNMOUNTED)) mask |= 1ULL << PIN_MOUNT;
  for (int pin : {PIN_CABLE_LOOP, PIN_DOOR_REED, PIN_ENCLOSURE, PIN_MOUNT}) {
    rtc_gpio_pullup_dis((gpio_num_t)pin); rtc_gpio_pulldown_dis((gpio_num_t)pin);  // external pull-ups
  }
  esp_sleep_enable_ext1_wakeup(mask, ESP_EXT1_WAKEUP_ANY_HIGH);
  // Door closes again (reed back LOW) is caught at the next heartbeat or other wake.
  esp_sleep_enable_timer_wakeup((uint64_t)HEARTBEAT_S * 1000000ULL);
  esp_deep_sleep_start();
}

void loop() {}
