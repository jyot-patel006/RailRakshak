/*
 * RailRakshak train gateway (one per rake; loco cab or brake van / SLR)
 * Target: ESP32-WROOM-32 + SX1276 868 MHz (Ra-01H / RFM95W-868) + u-blox NEO-6M/M8N GNSS + SIMCom A7670/SIM7600 4G
 *         + SSD1306 OLED + buzzer + acknowledge button (Guard / Train Manager unit)
 *
 * STATUS: reference firmware, not compiled/flashed in this repository. Verify on the bench.
 *
 * Responsibilities
 *  1. Receive seal frames "<payload>|<sig>" over LoRa, ACK them, stamp gateway GNSS
 *     ("gw" annotation, outside the seal signature) and queue them.
 *  2. Publish its own signed POSITION messages (lat/lon/speed/progress) every 10 s while moving.
 *  3. Forward the queue to MQTT topic railrakshak/<GW_ID>/events (JSON envelope), or keep it in
 *     LittleFS while there is no cellular coverage; flush oldest-first on reconnection.
 *     Messages are marked "buffered" when delivered late. The server ignores duplicates.
 *  4. Raise LOCAL alarms for tamper events immediately: buzzer + OLED for the Guard, even offline.
 *  5. Relay downlinks from railrakshak/<GW_ID>/downlink (AUTH:/ARM: frames) to seals.
 */
#include <Arduino.h>
#include <LittleFS.h>
#include <SPI.h>
#include <Wire.h>
#include <LoRa.h>
#include <TinyGPSPlus.h>          // mikalhart/TinyGPSPlus
#define TINY_GSM_MODEM_SIM7600    // A7670 is AT-compatible for these commands; verify with your module
#include <TinyGsmClient.h>        // vshymanskyy/TinyGSM
#include <PubSubClient.h>         // knolleary/PubSubClient
#include <Adafruit_SSD1306.h>
#include "mbedtls/md.h"
#include <map>
#include "gw_config.h"

#define LORA_SCK 18
#define LORA_MISO 19
#define LORA_MOSI 23
#define LORA_NSS 5
#define LORA_RST 14
#define LORA_DIO0 2
#define GPS_RX 16      // ESP32 RX2 <- GNSS TX
#define GPS_TX 17
#define MODEM_RX 26    // ESP32 RX1 <- modem TX
#define MODEM_TX 27
#define MODEM_PWRKEY 4
#define PIN_BUZZER 25
#define PIN_ACK_BTN 32
#define PIN_LED_ALARM 33

HardwareSerial gpsSerial(2);
HardwareSerial modemSerial(1);
TinyGPSPlus gps;
TinyGsm modem(modemSerial);
TinyGsmClient gsmClient(modem);   // use TinyGsmClientSecure + broker CA for TLS (port 8883) in deployment
PubSubClient mqtt(gsmClient);
Adafruit_SSD1306 oled(128, 64, &Wire, -1);

uint32_t gwSeq = 0;
uint32_t lastPos = 0;
bool alarmActive = false;
String alarmText;
std::map<String, String> pendingDownlink;  // device id -> frame, sent right after that seal's next uplink ACK

String hmacHex(const String &msg) {
  uint8_t key[32];
  for (int i = 0; i < 32; i++) key[i] = strtoul(String(GW_KEY_HEX).substring(i * 2, i * 2 + 2).c_str(), nullptr, 16);
  uint8_t out[32];
  mbedtls_md_context_t ctx;
  mbedtls_md_init(&ctx);
  mbedtls_md_setup(&ctx, mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), 1);
  mbedtls_md_hmac_starts(&ctx, key, 32);
  mbedtls_md_hmac_update(&ctx, (const uint8_t *)msg.c_str(), msg.length());
  mbedtls_md_hmac_finish(&ctx, out);
  mbedtls_md_free(&ctx);
  char hex[65];
  for (int i = 0; i < 32; i++) sprintf(hex + i * 2, "%02x", out[i]);
  return hex;
}

String isoNow() {
  if (!gps.date.isValid() || !gps.time.isValid()) return "";
  char b[24];
  snprintf(b, sizeof b, "%04d-%02d-%02dT%02d:%02d:%02dZ", gps.date.year(), gps.date.month(), gps.date.day(),
           gps.time.hour(), gps.time.minute(), gps.time.second());
  return b;
}

String jsonEscape(const String &s) {
  String o;
  for (char c : s) { if (c == '"' || c == '\\') o += '\\'; o += c; }
  return o;
}

String gwAnnotation() {
  bool fix = gps.location.isValid() && gps.location.age() < 5000;
  String a = "{\"gateway_uid\":\"" GW_ID "\",\"fix\":" + String(fix ? "true" : "false") + ",\"speed_kmh\":" + String(gps.speed.kmph(), 1);
  if (fix) a += ",\"lat\":" + String(gps.location.lat(), 6) + ",\"lon\":" + String(gps.location.lng(), 6) + ",\"acc_m\":" + String(gps.hdop.hdop() * 5, 1);
  return a + ",\"ts\":\"" + isoNow() + "\"}";
}

// Queue = append-only file of envelopes; "/q.idx" holds the byte offset already delivered.
void enqueue(const String &env) {
  // Envelopes queued while the uplink is down are marked "buffered" (outside the signatures):
  // this only relaxes the server's freshness check; duplicates and forgeries are still rejected.
  String e = mqtt.connected() ? env : env.substring(0, env.length() - 1) + ",\"buffered\":true}";
  File f = LittleFS.open("/q.log", FILE_APPEND);
  if (f) { f.println(e); f.close(); }
}

bool cellularUp() { return modem.isNetworkConnected() && modem.isGprsConnected(); }

bool mqttUp() {
  if (mqtt.connected()) return true;
  if (!cellularUp()) {
    if (!modem.isNetworkConnected() && !modem.waitForNetwork(3000)) return false;
    if (!modem.gprsConnect(APN, "", "")) return false;
  }
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setBufferSize(1024);
  mqtt.setCallback(onDownlink);
  // cleanSession=false: the broker keeps QoS-1 downlinks queued while the train is out of coverage
  if (!mqtt.connect(GW_ID, MQTT_USER, MQTT_PASS, nullptr, 0, false, nullptr, false)) return false;
  mqtt.subscribe("railrakshak/" GW_ID "/downlink", 1);
  return true;
}

void flushQueue() {
  if (!mqttUp()) return;
  File idx = LittleFS.open("/q.idx", FILE_READ);
  size_t off = idx ? idx.parseInt() : 0;
  if (idx) idx.close();
  File f = LittleFS.open("/q.log", FILE_READ);
  if (!f) return;
  f.seek(off);
  int sent = 0;
  while (f.available() && sent < 50) {
    String env = f.readStringUntil('\n');
    env.trim();
    if (!env.length()) continue;
    if (!mqtt.publish("railrakshak/" GW_ID "/events", env.c_str())) break;
    off = f.position();
    sent++;
    mqtt.loop();
  }
  bool done = !f.available();
  f.close();
  if (done) { LittleFS.remove("/q.log"); off = 0; }   // compact once fully delivered
  File w = LittleFS.open("/q.idx", FILE_WRITE);
  w.print(off);
  w.close();
}

void onDownlink(char *topic, byte *payload, unsigned int len) {
  String msg;
  for (unsigned i = 0; i < len; i++) msg += (char)payload[i];
  // AUTH:/ARM:/CLEAR: frames are relayed verbatim (the seal verifies the MAC). Seals sleep, so the
  // frame is held until the target seal next transmits and is sent straight after its ACK.
  int a = msg.indexOf(':'), b = msg.indexOf(':', a + 1);
  if (a < 0 || b < 0) return;
  pendingDownlink[msg.substring(a + 1, b)] = msg;
}

void guardAlarm(const String &text) {
  alarmActive = true;
  alarmText = text;
  oled.clearDisplay(); oled.setTextSize(1); oled.setCursor(0, 0);
  oled.println("SEAL ALARM"); oled.println(text); oled.println(cellularUp() ? "Control room: sent" : "No network: stored");
  oled.println("Press ACK"); oled.display();
}

void onSealFrame(const String &frame, int rssi) {
  int bar = frame.lastIndexOf('|');
  if (bar < 0) return;
  String payload = frame.substring(0, bar), sig = frame.substring(bar + 1);
  // ACK first (short) so the seal can sleep; ACK only means "received by gateway".
  // Compact seal payload: {"d":"<id>","s":<seq>,...,"e":"<code>",...}
  int sp = payload.indexOf("\"s\":"), dv = payload.indexOf("\"d\":\"");
  if (sp < 0 || dv < 0) return;
  String seq = payload.substring(sp + 4, payload.indexOf(',', sp));
  String dev = payload.substring(dv + 5, payload.indexOf('"', dv + 5));
  LoRa.beginPacket(); LoRa.print("ACK:" + dev + ":" + seq); LoRa.endPacket();
  auto pend = pendingDownlink.find(dev);
  if (pend != pendingDownlink.end()) {  // seal listens 250 ms after its ACK
    delay(30);
    LoRa.beginPacket(); LoRa.print(pend->second); LoRa.endPacket();
    pendingDownlink.erase(pend);
  }
  LoRa.receive();
  String env = "{\"payload\":\"" + jsonEscape(payload) + "\",\"sig\":\"" + sig + "\",\"gw\":" + gwAnnotation() + "}";
  enqueue(env);
  // Local Guard alarm for hard tamper codes. An opening after a verified AUTH_UNLOCK is still
  // shown, but the seal suppresses its own buzzer; the server classifies it as AUTHORIZED.
  const char *codes[][2] = {{"CC", "CABLE CUT"}, {"DO", "DOOR OPEN"}, {"EO", "ENCLOSURE OPEN"}, {"FR", "SEAL REMOVED"}};
  for (auto &c : codes) {
    if (payload.indexOf(String("\"e\":\"") + c[0] + "\"") >= 0) guardAlarm(dev + " " + c[1]);
  }
}

void sendPosition() {
  bool fix = gps.location.isValid() && gps.location.age() < 5000;
  String p = "{\"device_id\":\"" GW_ID "\",\"seq\":" + String(++gwSeq) + ",\"ts\":\"" + isoNow() + "\",\"type\":\"POSITION\",\"gps_fix\":" +
             (fix ? "true" : "false") + ",\"speed_kmh\":" + String(gps.speed.kmph(), 1);
  if (fix) p += ",\"lat\":" + String(gps.location.lat(), 6) + ",\"lon\":" + String(gps.location.lng(), 6) + ",\"acc_m\":" + String(gps.hdop.hdop() * 5, 1);
  p += ",\"rssi\":" + String(modem.getSignalQuality()) + "}";
  enqueue("{\"payload\":\"" + jsonEscape(p) + "\",\"sig\":\"" + hmacHex(p) + "\"}");
  File s = LittleFS.open("/seq", FILE_WRITE); s.print(gwSeq); s.close();
}

void setup() {
  Serial.begin(115200);
  LittleFS.begin(true);
  File s = LittleFS.open("/seq", FILE_READ);
  if (s) { gwSeq = s.parseInt(); s.close(); }   // sequence survives restarts
  pinMode(PIN_BUZZER, OUTPUT); pinMode(PIN_LED_ALARM, OUTPUT); pinMode(PIN_ACK_BTN, INPUT_PULLUP);
  Wire.begin(21, 22);
  oled.begin(SSD1306_SWITCHCAPVCC, 0x3C);
  oled.clearDisplay(); oled.setTextColor(SSD1306_WHITE); oled.setCursor(0, 0); oled.println("RailRakshak GW " GW_ID); oled.display();
  gpsSerial.begin(9600, SERIAL_8N1, GPS_RX, GPS_TX);
  pinMode(MODEM_PWRKEY, OUTPUT); digitalWrite(MODEM_PWRKEY, HIGH); delay(500); digitalWrite(MODEM_PWRKEY, LOW);
  modemSerial.begin(115200, SERIAL_8N1, MODEM_RX, MODEM_TX);
  modem.restart();
  SPI.begin(LORA_SCK, LORA_MISO, LORA_MOSI, LORA_NSS);
  LoRa.setPins(LORA_NSS, LORA_RST, LORA_DIO0);
  LoRa.begin(LORA_FREQ);
  LoRa.setSpreadingFactor(9); LoRa.setSignalBandwidth(125E3); LoRa.enableCrc(); LoRa.setSyncWord(0x5A);
  LoRa.receive();
}

void loop() {
  while (gpsSerial.available()) gps.encode(gpsSerial.read());
  int sz = LoRa.parsePacket();
  if (sz) {
    String f;
    while (LoRa.available()) f += (char)LoRa.read();
    onSealFrame(f, LoRa.packetRssi());
  }
  uint32_t interval = gps.speed.kmph() > 5 ? 10000 : 60000;
  if (millis() - lastPos > interval) { sendPosition(); lastPos = millis(); }
  static uint32_t lastFlush = 0;
  if (millis() - lastFlush > 5000) { flushQueue(); lastFlush = millis(); }
  mqtt.loop();
  if (alarmActive) {
    digitalWrite(PIN_LED_ALARM, (millis() / 250) % 2);
    digitalWrite(PIN_BUZZER, (millis() / 400) % 2);
    if (digitalRead(PIN_ACK_BTN) == LOW) {   // Guard acknowledges locally; recorded as a signed gateway event
      alarmActive = false; digitalWrite(PIN_BUZZER, LOW); digitalWrite(PIN_LED_ALARM, LOW);
      String p = "{\"device_id\":\"" GW_ID "\",\"seq\":" + String(++gwSeq) + ",\"ts\":\"" + isoNow() +
                 "\",\"type\":\"GUARD_ACK\",\"detail\":\"" + jsonEscape(alarmText) + "\"}";
      enqueue("{\"payload\":\"" + jsonEscape(p) + "\",\"sig\":\"" + hmacHex(p) + "\"}");
      oled.clearDisplay(); oled.setCursor(0, 0); oled.println("Alarm acknowledged"); oled.println(alarmText); oled.display();
    }
  }
}
