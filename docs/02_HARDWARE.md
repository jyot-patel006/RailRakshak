# 02 — Hardware Design

RailRakshak smart e-seal (seal node) and train gateway

> **Status of everything in this document**
>
> - **No hardware results have been measured yet.** All currents, battery lives, ranges and prices below are design
>   estimates or datasheet/typical values. Every one has to be confirmed on the bench (see §14).
> - The firmware in `firmware/seal_node/` and `firmware/train_gateway/` is **reference code**. It has not been compiled
>   or flashed in this repository. The pin tables here match that code exactly. §15 lists the places where the code
>   has to change before it will work on real hardware.
> - Standards such as IEC 60529, IEC 60068-2, IEC 61373 and EN 50155 are **targets to test against**. Nothing is
>   certified.
> - Prices marked "checked Dec 2026" were seen in Indian retailer listings on 31 Dec 2026. Everything else is an
>   estimate to verify. Full costing is in `08_COST_FEASIBILITY.md`.

---

## 1. What the hardware has to do

| Requirement (problem statement) | Hardware feature | Firmware event |
|---|---|---|
| Unique, authenticated identity | Device key used for HMAC-SHA256 signing (in NVS in Version A, ATECC608B secure element in Version B). NTAG 424 DNA tag for contactless checks | Every frame signed |
| Detect unauthorized opening | Door reed switch plus magnet; the seal cable passes through the door hasp | `DOOR_OPEN`, `DOOR_CLOSED` |
| Detect cutting or damage of the seal | Conductive tamper loop in the cable, plus a resistance-coded second loop that catches bypass jumpers | `CABLE_CUT` |
| Detect forced removal | Mount (back-plate) switch, plus a shock reading from the accelerometer | `FORCED_REMOVAL` |
| Detect opening of the seal's own case | Lid microswitch, armed or not | `ENCLOSURE_OPEN` |
| Detect seal replacement | Signed frames, a monotonic sequence counter, and the NTAG 424 DNA authenticated tag read at checkpoints | Server raises `SEAL_AUTH_FAILURE` or `SEAL_REPLACED` |
| Timestamps | DS3231 RTC (Version A) or the MCU RTC with a 32.768 kHz crystal (Version B) | `ts` field |
| Location | GNSS on the train gateway, which stamps each seal frame (`gw` annotation) | Gateway `POSITION` |
| Local alarm | Buzzer plus red LED on the seal. Buzzer and OLED on the gateway for the Guard | — |
| Remote alert | LoRa link to the gateway, then 4G/MQTT to the server | — |
| Storage during outages | LittleFS write-ahead log on the seal and a store-and-forward queue on the gateway | Backlog resent after ACK loss |
| Battery health | Gated battery divider on an ADC pin | `battery_pct`, `battery_mv`, `LOW_BATTERY` |
| Reuse after inspection | Mechanical design opens with a tool. The server-side inspection workflow clears the state | `ARMED`, `AUTH_UNLOCK` |
| Minimal structural modification | Clamp-on bracket. No welding or drilling of the wagon body | — |

---

## 2. Component evaluation

| Candidate | Selected? | Where | Reason |
|---|---|---|---|
| **ESP32 (ESP32-WROOM-32)** | **Yes, Version A** | Seal and gateway | Cheap, available everywhere in India, has hardware SHA/HMAC acceleration (mbedTLS), and supports ext1 deep-sleep wake on several RTC GPIOs. Arduino core and LittleFS are mature. Weak points: deep sleep around 10 µA at best on a bare module, much worse on a DevKit, and Wi-Fi/BT are unused here. Version B moves to a LoRa SoC. |
| ESP32-S3 / nRF52840 / STM32WL (LoRa SoC) | Yes, Version B | Seal | STM32WLE5-class SoCs (e.g. in RAK3172 or Seeed LoRa-E5 modules) combine MCU and sub-GHz radio. Stop-mode current is around 1–2 µA, they drop one SPI radio and its pins, and active current is about 5 mA instead of about 45 mA. nRF52840 plus a separate SX1262 is the alternative if BLE is wanted for phone commissioning. ESP32-S3 is only worth it if the team wants to stay on ESP-IDF. |
| **RFID / NFC module (reader side)** | **Not on the seal** | Handheld or portal | The seal does not need a reader. Officers read the seal's passive tag with an NFC phone (app) or a UHF portal. A reader IC (PN532/ST25R) on the seal would only add current draw. |
| **Passive NFC tag, NTAG 424 DNA** | **Yes** | Embedded in the seal lid | Its AES-128 "SUN" message (UID, counter, CMAC) changes on every tap, so a cloned or replayed tag fails. `backend/app/checkpoint.py` emulates this. Use an on-metal (ferrite-backed) inlay. |
| Passive UHF (RAIN) tag, e.g. NXP UCODE DNA | Yes, Version B | Seal body | NFC reads only at a few centimetres, so it is for handheld use. A fixed portal reading a passing train needs UHF. UCODE DNA adds cryptographic tag authentication. |
| **Secure ID chip (ATECC608B)** | **Version B only** | Seal | Keeps the device private and HMAC key in hardware so it cannot be read out of flash. Version A stores the key in NVS. That is acceptable for a demo but not for the field, because flash can be dumped unless flash encryption and secure boot are enabled. |
| **GPS / GNSS** | **On the gateway only** | Gateway | GNSS on every seal would cost about 25–45 mA for 30 s or more per fix, which would kill a seal battery, and wagon bodies block the sky. One receiver per train on the gateway is enough. The seal's position is the train's position at the moment the gateway receives the frame. NEO-6M for Version A, NEO-M8N or M9N (multi-GNSS, including NavIC-capable parts in Version B) for the gateway. |
| **4G / LTE (A7670 / SIM7600)** | **Gateway only** | Gateway | Cellular on each seal would need an M2M SIM per wagon and draw hundreds of mA in peaks. One LTE Cat-1 modem per train serves every seal over LoRa. The A7670C is cheap and has a 2G fallback in some variants. The SIM7600 is the Cat-4 option. |
| **LoRa (SX1276, 865–867 MHz)** | **Yes** | Seal and gateway | Long range (hundreds of metres along a rake is the target) at about 40–100 mA for a fraction of a second. It runs in India's licence-exempt 865–867 MHz band (verify current WPC notification). **Buy an 868 MHz-band SX1276 module** (e.g. Ai-Thinker Ra-01H or HopeRF RFM95W-868). The common Ra-02 is SX1278 at 433 MHz and does not suit the 866 MHz frequency in `config.h`. |
| **Reed switch** | **Yes** | Door sensing | Has no standby current and works through paint and dust. It needs a magnet on the door leaf. Weakness: a strong external magnet can hold it closed. This is mitigated because the cable is the primary sensor, and Version B adds a Hall sensor or magnetometer check. |
| Hall sensor | Version B (option) | Door sensing | A low-power omnipolar Hall switch (around 1 µA at a low sampling rate) or a magnetometer can detect a spoofing magnet by its field strength. That is better than a reed against magnet attacks but has a non-zero current. |
| **Conductive tamper cable** | **Yes** | Through the hasp | This is the primary sensor. The cable passes through the door hasp the way a conventional seal wire does, so the door cannot open without cutting the cable or unplugging it, and either one wakes the seal. Version A uses a multi-core PVC cable. Version B uses a steel-braided sensing cable. |
| **Accelerometer** | **Yes** | Seal | It supplies the shock signature for forced removal and the handling vibration features. Version A uses the MPU-6050 (GY-521), which is cheap but draws tens of µA in its low-power cycle mode. Version B uses LIS2DW12 or LIS3DH-class parts with about 1 µA wake-up detection. |
| Separate vibration sensor (SW-420 piezo/spring) | **No** | — | Gives only an on/off output with no frequency or peak information, so it cannot tell rolling-stock vibration from manual handling. The accelerometer already provides a motion interrupt. |
| **Enclosure tamper switch** | **Yes** | Lid | A microswitch closed by the lid. Opening the case is always reported and latched, even when the seal is unarmed. |
| Mount switch | Yes | Back-plate | A plunger switch pressed against the bracket. It opens if the seal body is pried off the bracket. |
| **RTC (DS3231)** | **Yes, Version A** | Seal | ±2 ppm accuracy and a coin-cell backup, so timestamps survive a battery swap. Cost: about 100 µA standby when powered from Vcc (see §8). Version B uses the MCU RTC with a 32.768 kHz crystal and time sync from the gateway's GNSS time. |
| **Flash** | **Yes** | Seal and gateway | The ESP32's 4 MB SPI flash holds a LittleFS partition for the write-ahead event log (Version A). Version B adds a 16 Mbit SPI NOR (e.g. W25Q16) if the SoC flash is too small. At about 260 bytes a frame, 1 MB holds roughly 4,000 events, many weeks at the design rate. |
| **Rechargeable battery (18650 Li-ion)** | **Yes, Version A** | Seal | 2,600 mAh, cheap, and easy to source. Weak points: Li-ion charging is unsafe below 0 °C and capacity degrades above 45 °C, and a wagon door in an Indian summer exceeds that. Acceptable for a demo. |
| LiSOCl2 primary / LiFePO4 | Yes, Version B | Seal | LiSOCl2 bobbin cells (e.g. ER26500, about 8.5 Ah) have very low self-discharge and a wide temperature range, but cannot deliver radio peaks, so they need a hybrid layer capacitor or supercapacitor. LiFePO4 is the rechargeable alternative for depot-charged fleets and is thermally safer than Li-ion. |
| **BMS** | **Yes** | Seal | Version A uses a TP4056 charger plus DW01A/FS8205 protection (over-charge, over-discharge, short circuit). Version B uses a proper fuel-gauge or protection IC with temperature-qualified charging if the cell is rechargeable, or a reverse-polarity and current-limit stage if primary. |
| **Battery level sensing** | **Yes** | Seal | A 100 k/100 k divider on GPIO35, enabled through a P-MOSFET only while sampling (GPIO13), so it draws no current in sleep. |
| **LEDs** | **Yes** | Seal and gateway | The seal has red (alarm) and green (a 20 ms healthy blink each wake). The gateway has an alarm LED. |
| **Buzzer** | **Yes** | Seal and gateway | Active piezo through an NPN driver. The seal sounds for 3 s on cable or door tamper and 5 s on removal or enclosure tamper. The gateway sounds until the Guard presses ACK. |
| **Rugged enclosure** | **Yes** | Seal and gateway | Version A uses an IP67 ABS junction box. Version B uses a PC/glass-fibre or die-cast aluminium enclosure targeting IP67/IP68, with potting and security fasteners. See §11. |

---

## 3. Passive RFID checkpoint verification vs active IoT monitoring

RailRakshak uses both layers because each covers the other's blind spots.

| | Passive RFID/NFC tag (NTAG 424 DNA, UHF) | Active IoT seal (ESP32/LoRa) |
|---|---|---|
| Power | None. It is energised by the reader's field | Battery |
| When it "knows" something | Only while a reader is within range | Continuously, waking within milliseconds of a sensor change |
| Can it raise an alarm? | **No.** A passive tag cannot detect tampering or send a remote alert by itself. It only answers when a reader interrogates it | Yes: a local buzzer immediately, then LoRa to the gateway, then 4G to the control room |
| What it proves | The tag on this wagon is the genuine seal that was assigned, and the read is fresh (counter plus CMAC) | What happened, when and where: cable cut, door opened, removal, enclosure opened |
| Failure mode | Missed reads (metal, speed, rain), reader faults | Battery, radio shadowing, electronic damage |
| Cost per wagon | About ₹100–300 a tag | About ₹3,000 (Version A) to ₹9,000 (Version B) |

How the backend combines them (`backend/app/checkpoint.py`): a missed tag read is **not** treated as a missing seal
if the active seal is still reporting over LoRa. That case is `MISSED_READ`, and the system asks for a re-scan. A seal
is declared `MISSING` only when the tag is unread, the active seal is silent, and the seal had already reported tamper
or removal. Reader faults are reported as `READER_FAULT` and never counted as evidence against a wagon.

---

## 4. Version A — student prototype seal (target ₹1,500–₹3,000 per demo unit)

This build uses DevKit-level modules on a perfboard. It is for the bench, lab demonstrations and jury demonstrations,
not for revenue service.

| # | Item | Qty | Unit ₹ | Line ₹ | Source / checked |
|---|---|---|---|---|---|
| 1 | ESP32 DevKit V1 (ESP32-WROOM-32, 30-pin) | 1 | 385 | 385 | techiesms.com ₹385 incl. GST — checked Dec 2026. Robocraze lists a WROOM-32 kit at ₹812, also checked Dec 2026 |
| 2 | LoRa module, SX1276, 868 MHz band (Ra-01H / RFM95W-868) | 1 | 650 | 650 | estimate — verify. The 433 MHz Ra-02 is ₹383 at Hubtronics (checked Dec 2026) but is the **wrong band** |
| 3 | 868 MHz antenna (spring or whip) plus u.FL/IPEX pigtail | 1 | 120 | 120 | estimate — verify |
| 4 | MPU-6050 accelerometer/gyro module (GY-521) | 1 | 199 | 199 | probots.co.in ₹199 incl. GST — checked Dec 2026 (IndiaMART lows around ₹98) |
| 5 | DS3231 RTC module (ZS-042) | 1 | 140 | 140 | atomlabindia.com ₹140 — checked Dec 2026 (range ₹75–170) |
| 6 | CR2032 coin cell (RTC backup) | 1 | 30 | 30 | estimate — verify |
| 7 | TP4056 charger with DW01A protection | 1 | 35 | 35 | indianhobbycenter.com ₹35 incl. GST — checked Dec 2026 |
| 8 | 18650 Li-ion cell, 2,600 mAh | 1 | 224 | 224 | hubtronics.in ₹189.80 + 18% GST — checked Dec 2026. Prefer a branded cell from an authorised dealer |
| 9 | 18650 holder with spring contacts | 1 | 40 | 40 | estimate — verify |
| 10 | Passives: AO3401/BSS84 P-FET, 2N7002, resistors (100 k ×2, 1 M ×6), capacitors (100 nF, 470 µF), BC547 | set | 40 | 40 | estimate — verify |
| 11 | Reed switch (normally open, alarm-grade, surface type) plus magnet | 1 | 150 | 150 | estimate — verify |
| 12 | Microswitches: lid tamper and mount plunger | 2 | 30 | 60 | estimate — verify |
| 13 | Tamper cable: 3-core shielded, 1 m, ferrules, 1 MΩ code resistor potted in the far-end ferrule | 1 | 150 | 150 | estimate — verify |
| 14 | Active piezo buzzer (3–5 V) | 1 | 30 | 30 | estimate — verify |
| 15 | LEDs red and green plus 330 Ω resistors | 2 | 5 | 10 | estimate — verify |
| 16 | NTAG 424 DNA tag (on-metal) | 1 | 200 | 200 | International listings: USD 2.5/pc at 100+ (elechouse) and €0.76–0.99 (shopnfc), checked Dec 2026. No Indian price found; on-metal price is an estimate — verify |
| 17 | IP67 ABS enclosure, about 100 × 100 × 70 mm | 1 | 120 | 120 | IndiaMART listing ₹120 (Link Electricals) — checked Dec 2026. Confirm the IP rating with the seller |
| 18 | IP68 cable glands (PG7) | 2 | 20 | 40 | estimate — verify |
| 19 | Clamp bracket (MS/SS strip, U-bolt, shear-head nuts) | 1 | 200 | 200 | estimate — verify (local fabrication) |
| 20 | Perfboard, headers, wire, conformal coating, silica gel, foam | set | 150 | 150 | estimate — verify |
| 21 | Security (pin-Torx) screws | set | 30 | 30 | estimate — verify |
| | **Total, Version A demo seal** | | | **₹3,003** | Retail, GST included where listed. Top of the ₹1,500–3,000 band |

What is inside the ₹3,003:
- Electronics core (items 1–10, 14, 15): about ₹1,903.
- Sensing (items 11–13, 16): about ₹560.
- Mechanics (items 17–21): about ₹540.

To hit about ₹2,000, drop the NTAG tag (and demonstrate the tag with a phone and a plain tag), use IndiaMART prices for
the MPU-6050 and DS3231, and use a scrap-steel bracket.

Optional for the **low-power Version A+** build (bare ESP32-WROOM-32 module on a carrier PCB instead of the DevKit):
MCP1700-3302 or HT7333 LDO (₹40, estimate), a 1,000 µF low-ESR capacitor (₹15), and a USB-UART adapter used only for
programming. This build is the one whose battery life is estimated in §9 (scenarios A2/A3).

---

## 5. Version B — industrial seal (pilot and production)

Estimated ex-works BOM at about 10,000 units a year. Excludes GST and supplier margin. See `08_COST_FEASIBILITY.md`
for the procurement price used in scenarios (₹9,000 at volume, ₹12,000 for a 50-unit pilot batch).

| # | Item | Example part | Unit ₹ | Source / checked |
|---|---|---|---|---|
| 1 | MCU and LoRa SoC module | STM32WLE5 (RAK3172 / LoRa-E5 class), or nRF52840 + SX1262, or ESP32-S3 + SX1262 | 800 | estimate — verify |
| 2 | Secure element | Microchip ATECC608B (key storage, ECDSA P-256, HMAC) | 90 | estimate — verify |
| 3 | Accelerometer, ultra-low power | ST LIS2DW12 (about 1 µA wake-up mode) | 100 | estimate — verify |
| 4 | RTC crystal | 32.768 kHz, ±20 ppm, plus GNSS time sync from the gateway | 20 | estimate — verify |
| 5 | Event-log flash | W25Q16 SPI NOR, 16 Mbit | 40 | estimate — verify |
| 6 | Battery | ER26500 LiSOCl2, 3.6 V, about 8.5 Ah, plus HLC/supercapacitor for TX peaks. Rechargeable alternative: LiFePO4 32700, 6 Ah, plus protection | 900 | estimate — verify |
| 7 | Power | Nano-Iq buck or LDO (e.g. TPS62840 / TPS7A02), reverse-polarity FET, fuse | 80 | estimate — verify |
| 8 | Door sensor | Hermetic alarm-grade reed and magnet. Option: low-power Hall or magnetometer for magnet-spoof detection | 200 | estimate — verify |
| 9 | Tamper switches | Sealed lid and mount plunger switches (IP67) | 150 | estimate — verify |
| 10 | Sensing cable | Steel-braided multi-core sensing cable, 1.2 m, with coded or authenticated far-end ferrule | 600 | estimate — verify |
| 11 | NFC tag | NTAG 424 DNA on-metal inlay moulded into the lid | 150 | estimate — verify |
| 12 | UHF tag | NXP UCODE DNA on-metal, for fixed portals | 150 | estimate — verify |
| 13 | Enclosure | Glass-filled PC or die-cast aluminium, IP67/IP68 target, potted electronics, pin-Torx fasteners, tooling amortised | 1,200 | estimate — verify |
| 14 | PCB and assembly | 4-layer, SMT assembly, conformal coat | 500 | estimate — verify |
| 15 | Antenna | 868 MHz internal PCB/ceramic or short external stub | 150 | estimate — verify |
| 16 | Annunciators | Sealed piezo buzzer and light-piped LEDs | 80 | estimate — verify |
| 17 | Mounting kit | SS304 clamp bracket, band clamp, shear-head fasteners | 500 | estimate — verify |
| 18 | Test, programming, key provisioning, QA | — | 300 | estimate — verify |
| | **Total, Version B ex-works BOM** | | **₹6,010** | All estimates |

Version B changes compared with A:
- The secure element holds the keys.
- The radio SoC removes the separate SPI radio.
- The IMU changes from tens of µA to about 1 µA.
- The battery chemistry suits hot wagon doors.
- The frame is a compact binary frame of about 48 bytes instead of JSON (see §15).
- The enclosure targets IP67/IP68 and IK08 or better.
- A UHF tag is added for portals.

---

## 6. Hardware block diagrams

```mermaid
flowchart LR
  subgraph SEAL["Seal node (Version A)"]
    BAT["18650 Li-ion 2,600 mAh"] --> BMS["TP4056 + DW01A<br/>charge / protection"]
    BMS --> LDO["3.3 V LDO<br/>(DevKit AMS1117 or MCP1700)"]
    BMS --> PFET["P-MOSFET switch<br/>GPIO13 BAT_EN"]
    PFET --> DIV["100k/100k divider<br/>GPIO35 ADC"]
    LDO --> MCU["ESP32-WROOM-32"]
    LDO --> LORA["SX1276 868 MHz<br/>(Ra-01H / RFM95W)"]
    LDO --> IMU["MPU-6050"]
    LDO --> RTC["DS3231 + CR2032"]
    MCU <-- "SPI 18/19/23/5, RST14, DIO0 2" --> LORA
    MCU <-- "I2C 21/22" --> IMU
    MCU <-- "I2C 21/22" --> RTC
    IMU -- "INT GPIO34" --> MCU
    CABLE["Tamper cable<br/>loop GPIO26 + coded loop GPIO32"] --> MCU
    REED["Door reed GPIO27"] --> MCU
    LID["Lid switch GPIO25"] --> MCU
    MOUNT["Mount switch GPIO33"] --> MCU
    MCU --> BUZ["Buzzer GPIO4 (NPN)"]
    MCU --> LED["LED red 16 / green 17"]
    TAG["NTAG 424 DNA<br/>(passive, not wired)"]
  end
  subgraph GW["Train gateway"]
    GPWR["12.8 V LiFePO4 or loco supply<br/>DC-DC 4.0 V / 3.3 V"] --> GMCU["ESP32-WROOM-32"]
    GMCU <-- SPI --> GLORA["SX1276 868 MHz"]
    GMCU <-- "UART2 16/17" --> GNSS["NEO-6M / M8N GNSS"]
    GMCU <-- "UART1 26/27, PWRKEY 4" --> LTE["A7670C / SIM7600 4G"]
    GMCU <-- "I2C 21/22" --> OLED["SSD1306 OLED"]
    GMCU --> GBUZ["Buzzer 25, LED 33"]
    ACK["ACK button 32"] --> GMCU
  end
  LORA -. "LoRa 866 MHz, SF9/125 kHz, sync 0x5A" .-> GLORA
  LTE -. "MQTT railrakshak/GW_ID/events" .-> SRV["Central server"]
  PHONE["RPF NFC phone / UHF portal"] -. "reads" .-> TAG
```

---

## 7. Circuit description

### 7.1 Seal node

**Power.** The 18650 cell connects to the B+/B− pads of the TP4056 + DW01A module. The protected OUT+/OUT− rail
(VBAT, 3.0–4.2 V) feeds two things:

1. **The 3.3 V regulator.**
   - DevKit build: VBAT goes to the DevKit's **3V3 pin** through an external MCP1700-3302 (dropout about 180 mV at
     250 mA). Do not use VIN. The DevKit's AMS1117 has about 1 V dropout, so a 3.7 V cell on VIN gives only 2.7–3.1 V
     and causes brown-outs.
   - Version A+ build: the bare module is powered straight from the MCP1700 (Iq 1.6 µA) or HT7333 (Iq about 4 µA).
   - Fit 1,000 µF low-ESR plus 100 nF at the module. LoRa TX (about 100 mA) and ESP32 boot peaks need it.
   - Both regulators are rated 250 mA. That is enough only because Wi-Fi and BT stay off. If you enable Wi-Fi for
     debugging, use an AP2112K or ME6211 (500–600 mA).
2. **The battery-sense switch.** This is a P-MOSFET whose source is on VBAT. Its drain feeds 100 kΩ, then the
   **GPIO35** node (100 nF to GND), then 100 kΩ to GND. The firmware sets GPIO13 LOW to enable the divider for 3 ms and
   multiplies the reading by 2. Two ways to drive the gate:
   - **Option 1 (recommended): level-shifted driver.** 100 k from gate to VBAT, a 2N7002 from gate to GND, and its gate
     driven from GPIO13 through 1 kΩ with a 100 k pull-down. The P-FET is fully off at any VBAT and stays off in deep
     sleep when GPIO13 floats. *This makes BAT_EN active-HIGH. Invert the two `digitalWrite(PIN_BAT_EN, …)` lines in
     `batteryPct()` and the idle level in `setup()` (see §15).*
   - **Option 2 (matches the firmware as written): direct gate drive.** GPIO13 connects straight to the P-FET gate,
     with 100 k from gate to VBAT. With VBAT at 4.2 V and GPIO HIGH at 3.3 V, Vgs is −0.9 V. Choose a P-FET whose
     *minimum* |Vgs(th)| is at least 1.2 V and screen parts, or it will leak. Prefer option 1.
   - **Option 3 (simplest): no switch.** Use a 1 MΩ/1 MΩ divider with 100 nF at the ADC pin. It draws a constant
     2.1 µA and needs no firmware change, and GPIO13 is then unused.

**Tamper cable (3 wires: W1, W2, W3=GND).**
- *Continuity loop.* W1 runs from **GPIO26** through the cable and is shorted to W3 (GND) in the far-end ferrule.
  Intact means LOW. Cut or unplugged means HIGH (pull-up), which wakes the seal (ext1).
- *Coded loop (bypass detection).* W2 runs from **GPIO32** (ADC1), which has a 1 MΩ pull-up to 3V3 and 100 nF to GND.
  In the far-end ferrule a potted **1 MΩ** resistor connects W2 to W3, so the intact reading is about 1.65 V, around
  raw 1,900 on a 12-bit scale. That lies inside the firmware band `LOOP_ADC_MIN 1100 … LOOP_ADC_MAX 3000`.
  - A jumper shorting W2 to GND reads below 1,100.
  - An open W2 reads about 4,095.
  - Either one is reported as `CABLE_CUT` (`cable_ok:false`) while the digital loop still looks intact.
  - Standby cost is 1.65 µA.
  - Limitation: someone who knows the design could rebuild the 1 MΩ value. Version B randomises the value per seal and
    records it at provisioning, or puts a one-wire authenticator in the ferrule.

**Door reed: GPIO27 to GND.** A normally-open reed closes while the door magnet is near. Door closed reads LOW. Door
opened reads HIGH and wakes the seal.

**Lid switch: GPIO25 to GND.** Closed while the lid is screwed down. The lid lifted reads HIGH, which raises
`ENCLOSURE_OPEN`, always latched.

**Mount switch: GPIO33 to GND.** The plunger is pressed by the bracket. Pried off reads HIGH, which raises
`FORCED_REMOVAL` with a 300 ms shock sample.

> **Pull-ups.** The firmware enables the internal RTC pull-ups (about 45 kΩ typical) on GPIO 25, 26, 27 and 33
> before deep sleep. All four contacts are *closed* at rest on an armed seal, so each draws about 73 µA, or about
> 290 µA in total. That alone limits Version A battery life (see §9). The low-power build fits external 1 MΩ pull-ups
> to 3V3 (3.3 µA each), each with a 10 nF capacitor to GND for noise, and removes the `rtc_gpio_pullup_en()` calls
> (see §15).

**IMU.**
- MPU-6050 (GY-521) on I²C SDA 21 / SCL 22, address 0x68 (AD0 low).
- INT goes to **GPIO34**. GPIO34 is input-only with no internal pull, so configure INT as push-pull active-HIGH,
  latched.
- **Remove the GY-521 power LED.** It draws milliamps.

**RTC.**
- DS3231 on the same I²C bus.
- **Remove the ZS-042 module's power LED.**
- **Remove its charging diode/resistor** when you use a non-rechargeable CR2032. The module charges the coin cell by
  default.
- Keep only one set of I²C pull-ups (4.7–10 kΩ) on the bus. Both modules carry pull-ups.

**LoRa.**
- SX1276 module on VSPI: SCK 18, MISO 19, MOSI 23, NSS 5, RESET 14, DIO0 2. Power from 3V3.
- Never transmit without the antenna connected.
- GPIO2 and GPIO5 are ESP32 strapping pins. The SX1276 leaves DIO0 low after reset, which is compatible. On DevKits
  GPIO2 also drives the onboard LED. Remove it for current measurements.

**Annunciators.**
- Buzzer: an active piezo from 3V3 to the collector of a BC547/MMBT3904. The emitter goes to GND and the base is driven
  from **GPIO4** through 1 kΩ. Fit a flyback diode if you use a magnetic buzzer.
- LEDs: red on **GPIO16** and green on **GPIO17**, each through 330 Ω to GND.
- GPIO16/17 are free on WROOM-32. On WROVER modules they are used by PSRAM, so use WROOM.

### 7.2 ASCII schematic (seal node, Version A)

```
                    +-----------------------------+
 18650  +----------+| TP4056 + DW01A (protected)  |
 2600mAh|  B+   B- || OUT+ ==== VBAT (3.0-4.2 V)  |
        +----------++--------------+--------------+
                                   |
             +---------------------+----------------------+
             |                                            |
        [MCP1700-3302]                              P-FET (AO3401/BSS84)
          IN    OUT----+---- 3V3 rail                S=VBAT   G----100k----VBAT
          GND    |     |                                    |  G<--2N7002<--1k-- GPIO13 (opt.1)
                1000uF |                                    D
                       |                                    |
                       |                                  100k
                       |                                    +------ GPIO35 (ADC)  --||-- 100nF
                       |                                  100k
                       |                                    |
                       |                                   GND
   3V3 ---+------------+-----------+-------------+----------------+
          |            |           |             |                |
     +----+----+  +----+----+ +----+----+   +----+----+      1M pull-ups x4 (low-power build)
     | ESP32   |  | SX1276  | | MPU6050 |   | DS3231  |           |  |  |  |
     | WROOM32 |  | 868 MHz | | GY-521  |   | +CR2032 |           |  |  |  |
     +---------+  +---------+ +---------+   +---------+           |  |  |  |
  GPIO18 SCK ----> SCK          SDA<--+------->SDA                 |  |  |  |
  GPIO19 MISO <--- MISO         SCL<--+--+---->SCL                 |  |  |  |
  GPIO23 MOSI ---> MOSI               |  |                         |  |  |  |
  GPIO5  NSS ----> NSS          GPIO21 SDA, GPIO22 SCL             |  |  |  |
  GPIO14 RST ----> RESET        INT ---------> GPIO34              |  |  |  |
  GPIO2  DIO0 <--- DIO0                                            |  |  |  |
                                                                   |  |  |  |
  GPIO26 ---------------------------------------------W1 -----+----+  |  |  |
  GPIO32 --+-- 1M -- 3V3 , 100nF -- GND -------------W2 ---+  |  ~~~ cable ~~~ far-end ferrule:
           |                                               |  |       W1 ===== W3 (short)
           |                                               |  |       W2 --1M-- W3
  GND ------------------------------------------------W3 --+--+
  GPIO27 ---[ reed NO, closed by door magnet ]--- GND  ------------------+  |  |
  GPIO25 ---[ lid microswitch, closed when lid shut ]--- GND  --------------+  |
  GPIO33 ---[ mount plunger, closed on bracket ]--- GND  -----------------------+
  GPIO4  --1k--|< BC547 ; collector -- buzzer(-) ; buzzer(+) -- 3V3
  GPIO16 --330R-- LED red -- GND        GPIO17 --330R-- LED green -- GND
  [NTAG 424 DNA tag in lid: passive, no wiring]
```

### 7.3 Train gateway

- **Power.**
  - Portable Guard/Train Manager unit: 12.8 V LiFePO4 pack (4S, 6 Ah).
  - Loco-mounted unit: an isolated 110 V DC → 12 V converter rated for rolling stock (EN 50155 class as a target).
  - From 12 V, a 3 A buck set to **4.0 V** feeds the modem VBAT. Add at least 1,000 µF low-ESR next to the modem,
    because LTE/2G bursts reach about 2 A.
  - A second buck (5 V) feeds the ESP32 VIN, or a 3.3 V buck feeds 3V3.
  - Put a fuse and TVS diode on the input.
- **Modem UART levels.** Bare A7670/SIM7600 modules use **1.8 V UART**. Use a breakout board that level-shifts to
  3.3 V, or add a TXS0108E/MOSFET shifter.
- **Modem PWRKEY.** On most breakouts it goes through an inverting transistor. The firmware pulses GPIO4 HIGH for
  500 ms to power on. Check your board.
- **Antennas.** 868 MHz fibreglass whip (about 3 dBi) mounted outside the metal body, LTE antenna, and an active GNSS
  patch with sky view. Use bulkhead SMA connectors.

---

## 8. Pin-to-pin connection tables (match the firmware)

### 8.1 Seal node (`firmware/seal_node/seal_node.ino`)

| ESP32 pin | Firmware name | Direction | Connects to | Electrical notes |
|---|---|---|---|---|
| GPIO26 (RTC) | `PIN_CABLE_LOOP` | In | Cable W1, shorted to W3/GND at the far end | Pull-up. LOW = intact, HIGH = cut/open, ext1 wake |
| GPIO32 (ADC1_CH4) | `PIN_CABLE_ADC` | In (ADC) | Cable W2, 1 MΩ to W3 at the far end. 1 MΩ pull-up to 3V3 and 100 nF to GND locally | Valid raw band 1,100–3,000 |
| GPIO27 (RTC) | `PIN_DOOR_REED` | In | Reed switch to GND | LOW = magnet present = door closed. HIGH = open, wake |
| GPIO25 (RTC) | `PIN_ENCLOSURE` | In | Lid microswitch to GND | HIGH = lid opened, wake, always latched |
| GPIO33 (RTC) | `PIN_MOUNT` | In | Mount plunger switch to GND | HIGH = pulled off the bracket, wake |
| GPIO34 (RTC, input-only) | `PIN_IMU_INT` | In | MPU-6050 INT | Active HIGH, push-pull, no internal pull available |
| GPIO35 (ADC1_CH7, input-only) | `PIN_BAT_ADC` | In (ADC) | Divider midpoint (100 k/100 k from switched VBAT) plus 100 nF | `mv = reading × 2` |
| GPIO13 | `PIN_BAT_EN` | Out | P-FET gate (option 2) or 2N7002 gate (option 1) | Firmware: LOW = divider on. Option 1 needs the logic inverted |
| GPIO4 | `PIN_BUZZER` | Out | 1 kΩ to NPN base, buzzer on collector | HIGH = sound |
| GPIO16 | `PIN_LED_RED` | Out | 330 Ω, red LED, GND | Alarm |
| GPIO17 | `PIN_LED_GREEN` | Out | 330 Ω, green LED, GND | 20 ms healthy blink |
| GPIO18 | `LORA_SCK` | Out | SX1276 SCK | VSPI |
| GPIO19 | `LORA_MISO` | In | SX1276 MISO | |
| GPIO23 | `LORA_MOSI` | Out | SX1276 MOSI | |
| GPIO5 | `LORA_NSS` | Out | SX1276 NSS | Strapping pin |
| GPIO14 | `LORA_RST` | Out | SX1276 RESET | |
| GPIO2 | `LORA_DIO0` | In | SX1276 DIO0 (TxDone/RxDone) | Strapping pin. Remove the DevKit LED |
| GPIO21 | `I2C_SDA` | I/O | MPU-6050 SDA, DS3231 SDA | One set of 4.7–10 kΩ pull-ups |
| GPIO22 | `I2C_SCL` | Out | MPU-6050 SCL, DS3231 SCL | |
| 3V3 | — | Power | SX1276 VCC, MPU-6050 VCC, DS3231 VCC, pull-ups | From MCP1700. 1,000 µF bulk |
| GND | — | Power | All modules, cable W3, switch commons | Star ground near the LDO |

Radio settings (from firmware): 866 MHz (`LORA_FREQ 866E6`), SF9, BW 125 kHz, CRC on, sync word 0x5A, TX power
14 dBm, 3 retries, 600 ms ACK window, random 80–300 ms back-off.

### 8.2 Train gateway (`firmware/train_gateway/train_gateway.ino`)

| ESP32 pin | Firmware name | Direction | Connects to | Notes |
|---|---|---|---|---|
| GPIO18 | `LORA_SCK` | Out | SX1276 SCK | Same radio settings as the seal (SF9/125 kHz/0x5A) |
| GPIO19 | `LORA_MISO` | In | SX1276 MISO | |
| GPIO23 | `LORA_MOSI` | Out | SX1276 MOSI | |
| GPIO5 | `LORA_NSS` | Out | SX1276 NSS | |
| GPIO14 | `LORA_RST` | Out | SX1276 RESET | |
| GPIO2 | `LORA_DIO0` | In | SX1276 DIO0 | |
| GPIO16 | `GPS_RX` (UART2 RX) | In | GNSS **TX** | 9600 baud NMEA |
| GPIO17 | `GPS_TX` (UART2 TX) | Out | GNSS **RX** | Optional (UBX configuration) |
| GPIO26 | `MODEM_RX` (UART1 RX) | In | Modem **TXD** (level-shifted to 3.3 V) | 115200 baud |
| GPIO27 | `MODEM_TX` (UART1 TX) | Out | Modem **RXD** (level-shifted) | |
| GPIO4 | `MODEM_PWRKEY` | Out | Modem PWRKEY (via breakout transistor) | 500 ms HIGH pulse at boot |
| GPIO25 | `PIN_BUZZER` | Out | NPN driver, buzzer | Toggles every 400 ms while the alarm is active |
| GPIO32 | `PIN_ACK_BTN` | In | Push button to GND | `INPUT_PULLUP`. LOW = Guard acknowledges |
| GPIO33 | `PIN_LED_ALARM` | Out | 330 Ω LED, or a transistor for a beacon | Flashes every 250 ms |
| GPIO21 | SDA | I/O | SSD1306 OLED SDA | I²C address 0x3C, 128 × 64 |
| GPIO22 | SCL | Out | SSD1306 OLED SCL | |
| 3V3 / 5V | — | Power | ESP32, SX1276, GNSS, OLED | GNSS module about 45 mA |
| 4.0 V | — | Power | Modem VBAT | 3 A buck, at least 1,000 µF |

The gateway must use a WROOM-32, not a WROVER: GPIO16/17 carry PSRAM on WROVER modules.

---

## 9. Power supply design, battery capacity and life estimates

### 9.1 Assumptions (all ESTIMATES; measure in §14.2)

| Parameter | Value used | Basis |
|---|---|---|
| Usable capacity, 18650 2,600 mAh | 2,080 mAh (80%) | Cut-off near 3.3 V, temperature and ageing derating |
| ESP32 awake (CPU, no Wi-Fi/BT) | 45 mA | Datasheet typical range 30–50 mA |
| SX1276 TX at +14 dBm (PA_BOOST) | +50 mA | Datasheet: 87 mA at +17 dBm. 50 mA assumed at +14 |
| SX1276 RX (ACK window) | +11 mA | Datasheet typical |
| Boot, init and flash write per wake | 0.40 s (JSON firmware), 0.25 s (optimised) | Arduino wake from deep sleep plus LittleFS mount |
| ACK wait | 0.30 s | ACK frame about 18 bytes, which is about 185 ms on air, plus gateway turnaround |
| LoRa time on air, SF9/125 kHz/CR 4/5, 8-symbol preamble, CRC | 255 B: **1,250 ms**. 48 B: **308 ms**. 18 B: 185 ms | Semtech airtime formula |
| Heartbeats a day | 96 (every 15 min, `HEARTBEAT_S`) | Firmware |
| Door, tamper and authorization events a day | 6 | Assumption (seal, open, close, re-arm at the two ends) |
| IMU wakes a day | 48, each with a 2.0 s sample at 200 Hz. 10% pass the pre-filter and transmit | Assumes a rate limit on IMU wakes while the train is running (see §15). Without one the seal would wake continuously in transit |
| Retries | 10% of transmissions need 1 retry | Assumption |

**Sleep-current budget (µA):**

| Contributor | A1 DevKit as-is | A2 bare module, firmware as written | A3 bare module plus fixes in §15 | B (STM32WL class) |
|---|---|---|---|---|
| MCU deep sleep with RTC GPIO wake | (in board total) | 15 | 15 | 1.5 |
| DevKit penalty (USB-UART bridge, power LED, regulator) | **about 8,000 total** (community-reported range 1–12 mA; measure your board) | — | — | — |
| SX1276 sleep | — | 1 | 1 | (in SoC) |
| Accelerometer motion detect | — | 70 (MPU-6050 at 20 Hz cycle) | 20 (MPU-6050 at 5 Hz cycle) | 1 (LIS2DW12) |
| RTC | — | 100 (DS3231 Vcc standby) | 0 from main cell (DS3231 Vcc switched; coin cell keeps time) | (in SoC) |
| Tamper pull-ups (4 closed contacts) | — | **293** (4 × 73 µA, internal about 45 kΩ) | 13.2 (4 × 1 MΩ) | 3 (4 × 4.7 MΩ with RC filter) |
| Coded loop divider | — | 1.65 | 1.65 | 0.5 |
| LDO Iq | — | 1.6 | 1.6 | 0.1 |
| Protection IC / charger leakage | — | 5 | 5 | 1 |
| **Total sleep** | **about 8,000 µA** | **about 487 µA** | **about 57.5 µA** | **about 8 µA** |

### 9.2 Arithmetic (one heartbeat transmission)

Version A, current JSON frame (255 bytes):

```
boot/init      0.40 s × 45 mA          = 18.0 mA·s
TX             1.25 s × (45+50) mA     = 118.8 mA·s
ACK wait       0.30 s × (45+11) mA     = 16.8 mA·s
-------------------------------------------------
per transmission                       = 153.6 mA·s = 0.0427 mAh
```

Version A, compact 48-byte frame: 0.25×45 + 0.308×95 + 0.30×56 = **57.3 mA·s** (0.0159 mAh).

IMU wake (no transmission): 0.40×45 + 2.0×45 = **108 mA·s**.

Daily transmissions = 96 heartbeats + 6 events + 48 × 0.1 IMU reports = **106.8**.

### 9.3 Results (ESTIMATES)

| Scenario | Active mAh/day | Sleep mAh/day | Total mAh/day | Average current | Estimated life on 2,080 mAh |
|---|---|---|---|---|---|
| A1 DevKit as-is | 6.5 | 192 | 198 | 8.3 mA | **about 10 days** |
| A2 bare module, firmware as written (JSON, internal pull-ups, DS3231 on Vcc) | 6.5 | 11.7 | 18.2 | 0.76 mA | **about 4 months** |
| A3 bare module plus hardware/firmware fixes, JSON frames | 6.5 | 1.4 | 7.9 | 0.33 mA | about 9 months |
| A3 plus compact 48-byte frames | 3.3 | 1.4 | 4.6 | 0.19 mA | **about 15 months** |
| A3 compact, 2 × 18650 in parallel (4,160 mAh) | 3.3 | 1.4 | 4.6 | 0.19 mA | about 2.5 years |
| B STM32WL, LiSOCl2 ER26500 (about 6 Ah usable), 96 heartbeats a day | 0.76 | 0.19 | 0.95 | 40 µA | computed over 15 years. **Design target 5 years** |

Interpretation:
- The **DevKit is fine for a jury demonstration** (charge it overnight) but not for a journey of more than a week.
- Battery life on Version A is set mainly by the **pull-ups, the DS3231 and the JSON frame length**, not by the radio.
  Fixing those three changes about 4 months into about 15 months.
- Version B's computed figure is far beyond any realistic limit. The real limits will be:
  - cell passivation and self-discharge at 60–70 °C wagon-skin temperatures;
  - seal and gasket ageing;
  - the extra IMU wakes on real routes.

  We therefore quote a **5-year design target (at least 1 year for the pilot)**, not the computed figure.
- At 96 heartbeats a day, 50 seals each sending about 107 transmissions keep the channel busy:
  - 255-byte frames: 50 × 107 × 1.25 s = 6,690 s a day, about 7.7% channel occupancy. That is high for unslotted
    ALOHA and will cause collisions.
  - 48-byte frames: about 1.9%.

  This is another reason to adopt the compact frame. An adaptive heartbeat in Version B (30 min while stationary
  inside a station, 15 min otherwise) roughly halves it again.

### 9.4 Charging and replacement

The Version A cell is charged through a sealed external port: an IP67 USB-C panel connector with a cap, or pogo pins
on the back-plate. That way charging does not require opening the lid. Opening the lid is always a tamper event and
needs an inspection record.

Version B primary cells are replaced at a depot under an inspection work order.

---

## 10. Sensor operating logic

| Sensor | Normal (armed) | Trigger | Seal action (firmware) | Server classification (`backend/app/rules.py`) |
|---|---|---|---|---|
| Cable loop (GPIO26) | LOW | HIGH (cut or unplugged) | Wake. `CABLE_CUT`. If not authorized: latch and 3 s alarm | `SEAL_CABLE_CUT`, CRITICAL. AUTHORIZED if an authorized opening is active |
| Coded loop (GPIO32) | Raw 1,100–3,000 | Out of band while the digital loop is LOW (bypass jumper) | Checked on every wake. `CABLE_CUT` with `cable_ok:false` | As above |
| Door reed (GPIO27) | LOW | HIGH | Wake. `DOOR_OPEN`. Latch and alarm if not authorized. `DOOR_CLOSED` is reported at the next wake | `UNAUTHORIZED_OPENING` HIGH inside a station geofence, `UNAUTHORIZED_OPENING_OUTSIDE_STATION` CRITICAL outside |
| Lid switch (GPIO25) | LOW | HIGH | Wake. `ENCLOSURE_OPEN`. **Always** latched, 5 s alarm, armed or not | `ENCLOSURE_TAMPER`, CRITICAL |
| Mount switch (GPIO33) | LOW | HIGH | Wake. 300 ms shock sample. `FORCED_REMOVAL` with `shock_g`. 5 s alarm | `FORCED_REMOVAL`, CRITICAL |
| Accelerometer (GPIO34 INT) | Quiet | Motion interrupt | 2 s sample. Report only if the dominant frequency is 1–15 Hz and the peak is at least 0.2 g (`VIBRATION_ANOMALY` with features) | See below |
| Battery (GPIO35) | Above 20% | Below 20% (`LOW_BATT_PCT`) | Heartbeat becomes `LOW_BATTERY` | `LOW_BATTERY`, LOW: schedule service |
| Heartbeat timer | Every 15 min | — | `HEARTBEAT` and backlog resend | Silence while the gateway is online raises `SEAL_COMM_LOST` |

**Why vibration alone is never treated as theft.** A moving freight wagon vibrates all the time:
- wheel–rail impacts;
- bogie hunting;
- coupler slack runs during braking;
- shunting impacts in yards.

Loading and shunting at stations also produce handling-like signals. If vibration were enough to declare tamper, every
train would raise thousands of false alarms and operators would learn to ignore the system. So vibration is a **soft
signal**, and only the physical sensors (cable, reed, lid, mount) are hard signals. The server rule (`rules.py`)
handles vibration in this order:

1. If the train is moving (gateway speed at or above `stationary_speed_kmh`, default 5 km/h), the result is
   **NORMAL**, with no alert.
2. If the train is halted inside a station geofence, the result is **INFO** (loading or shunting), with no alert.
3. If the train is halted outside a station and the features match a manual-handling signature, the result is
   **SUSPICIOUS**, a MEDIUM alert asking the Guard to observe. The signature is a dominant frequency of 1–15 Hz, a
   peak of 0.2–3 g, and a duration of at least 20 s.
4. Otherwise the result is NORMAL.

The seal's local pre-filter (1–15 Hz, peak at least 0.2 g) only saves radio energy. The decision is made on the
server, where the train's speed and position are known. Thresholds are placeholders to be calibrated with field
recordings.

---

## 11. Enclosure design

| Aspect | Version A | Version B (target) |
|---|---|---|
| Body | IP67 ABS junction box, about 100 × 100 × 70 mm | Glass-filled polycarbonate (UV-stabilised) or die-cast aluminium, about 110 × 70 × 40 mm |
| Ingress | Gasketed lid, IP68 cable glands, silica gel | IP67/IP68 target (IEC 60529), potted electronics, Gore-type vent membrane against condensation |
| Impact | — | IK08–IK10 target (IEC 62262) |
| Fasteners | Pin-Torx screws reached only from inside the lid | One-way or shear-head fasteners. Lid screws hidden under the NFC label |
| Tamper | Lid microswitch, mount plunger through the base | Same, plus a conductive mesh or foil in the lid (break = tamper) |
| Antenna | External 868 MHz stub through a gland | Internal antenna in a plastic window, or a short external stub. **Do not put the antenna inside a sealed metal box** |
| Tag | NTAG sticker on the outside of the lid | NTAG 424 DNA and UCODE DNA moulded in, behind a ferrite layer |
| Temperature | Not rated. Avoid direct sun in demos | −20 to +70 °C operating target (door skin in direct sun). Verify with IEC 60068-2-1/-2 |
| Colour and labelling | Yellow lid, seal ID and QR code | Railway yellow, laser-etched ID, QR code matching the NFC UID |

---

## 12. Physical attachment (minimal structural modification)

Principles:
- No welding.
- No drilling of the wagon body or door.
- Use the existing seal or padlock hasp hole for the cable.
- Clamp the body to an existing rigid member next to the hasp.

All mounting hardware is removable at a depot.

**Common mounting kit**
1. **Clamp bracket.** A 3 mm SS304 (Version B) or MS galvanised (Version A) angle bracket carries the seal back-plate.
   It is held by a U-bolt or band clamp around an existing door stop, stanchion or locking-rod guide on the *fixed*
   body side of the door. Shear-head nuts mean the bracket cannot be loosened without a grinder, and grinding causes
   vibration and shock that the seal records.
2. **Seal body** slides onto the bracket rails and is fixed from inside the lid. The mount-switch plunger presses on
   the bracket.
3. **Tamper cable** runs from the seal, through the door hasp/handle hole where the conventional seal wire would go,
   and back into the seal's cable socket (keyed, locking).
4. **Door magnet** sits on the moving door leaf opposite the reed. It is held by a small clamp on the door's edge
   stiffener or by structural adhesive (VHB/epoxy) on a cleaned spot. Keep the gap at 10 mm or less in the closed
   position (verify with the chosen reed's pull-in distance).

| Rolling stock | Where the seal goes | Notes |
|---|---|---|
| **BCN / BCNA / BCNHL covered wagons** (sliding doors, both sides) | Body clamped to the door-stop/stanchion beside the door locking handle. Cable through the handle hasp. Magnet on the door leaf | Doors on both sides: **1 seal per door** for Version A. A two-channel Version B seal (2 cables, 2 reeds) can cover both doors on one side. The cost model uses 1 seal per wagon as the base case and shows 2 per wagon as a sensitivity |
| **BOXN open wagons** | Generally not door-sealed: bulk loads, open top. Where a commodity requires it, clamp to the side-door latch area with the cable through the latch | Low priority. Theft from open wagons is not prevented by a door seal. Vibration and halt monitoring still applies |
| **VPU / VPH parcel vans** | Clamp to the door frame next to the padlock hasp. Cable through the hasp | Several doors per van. Each sealed door needs a channel |
| **SLR (luggage compartment)** | Clamp to the luggage-door frame. Cable through the hasp | Guard is often in the adjacent compartment, so the local buzzer is useful |
| **Brake van** | Usually carries the **gateway** (portable Guard unit) rather than seals | Mount the 868 MHz antenna outside, magnetic or clamp base |
| **Containers (ISO, on BLC flats)** | Seal body clamped to the right-hand door's locking bar near the cam keeper (the ISO 17712 bolt-seal position). Cable through the locking-handle hasp | ISO 18185 (electronic container seals) is a useful reference for behaviour. **We do not claim conformance** |

---

## 13. Assembly instructions (Version A)

1. **Inspect the parts.** Check the LoRa module is the 868 MHz band (look for an "868/915" marking or an SX1276
   label). Confirm the 18650 voltage is between 3.6 and 4.2 V.
2. **Prepare the modules.**
   - Desolder the power LEDs on the GY-521 and DS3231.
   - Remove the DS3231 charging resistor/diode if you use a CR2032.
   - On the DevKit, remove the GPIO2 LED.
3. **Flash a test sketch** to the ESP32 (I²C scanner plus GPIO echo) *before* soldering it in.
4. **Build the power section.**
   - TP4056 + DW01A module, then the MCP1700 with a 1,000 µF capacitor, then the 3V3 rail.
   - Battery divider with P-FET (option 1 or 2 in §7.1) on GPIO35/GPIO13.
   - With the battery fitted, check that 3V3 is between 3.25 and 3.35 V.
5. **Mount the LoRa module.**
   - Wire the SPI and control pins as in table 8.1.
   - Fit the u.FL pigtail to a bulkhead SMA or the gland.
   - **Never power the radio without the antenna.**
6. **Wire the I²C bus.** MPU-6050 and DS3231 on SDA 21 / SCL 22, keeping one set of pull-ups. MPU INT to GPIO34.
7. **Wire the tamper inputs.**
   - Cable socket W1 to GPIO26 and W2 to GPIO32 (1 MΩ pull-up and 100 nF), W3 to GND.
   - Reed to GPIO27, lid switch to GPIO25, mount switch to GPIO33.
   - Low-power build: add 1 MΩ pull-ups and 10 nF on each.
8. **Wire the annunciators.** Buzzer driver on GPIO4, red LED on 16, green LED on 17.
9. **Make the cable.**
   - In the far-end ferrule, short W1 to W3 and fit 1 MΩ between W2 and W3.
   - Pot it in epoxy and crimp.
   - Measure: W1–W3 should be under 1 Ω and W2–W3 should be 1 MΩ ±5%.
10. **Provision the seal.**
    - In the console (Smart seals → Register seal), create the device and copy `DEVICE_ID`, `SEAL_UID` and
      `DEVICE_KEY_HEX` into `config.h`. Never commit real keys.
    - Write and configure the NTAG 424 DNA keys with the provisioning tool.
11. **Compile and flash** `seal_node.ino`. Libraries: arduino-LoRa (sandeepmistry), RTClib (Adafruit). Use ESP32
    Arduino core 3.x. Apply the fixes in §15 first.
12. **Enclose.**
    - Fix the board on standoffs and add silica gel.
    - Pass the cable through the gland.
    - Seat the lid switch and mount plunger.
    - Conformal-coat the board, except the connectors and the RF section.
13. **Close the lid, then run the bench tests** in §14.1. The first boot happens with the lid open, so the bench
    `ENCLOSURE_OPEN` is expected. It is cleared through the server inspection workflow.
14. **Fit to the wagon.**
    - Clamp the bracket and slide the seal on.
    - Pass the cable through the hasp and lock it into the socket.
    - Fix the magnet on the door.
15. **Arm.**
    - The installer records the installation in the app. The server sends `ARM` through the gateway.
    - The seal arms only with the door closed and the cable intact. The server ignores an arming attempt that shows a
      cable open or door not closed.
    - Confirm that the `ARMED` event appears on the dashboard.

---

## 14. Hardware testing procedure

All results go into a test log and later into `docs/measured_simulation_results.md`, kept separate from the simulator
figures. **None of these tests has been run yet.**

### 14.1 Bench tests for each sensor

| Test | Method | Pass criterion (target) |
|---|---|---|
| Cable cut | Unplug or cut the cable on an armed seal | `CABLE_CUT` in seal flash within 1 s of the trip (logic analyser on GPIO26 vs the flash write). Buzzer for 3 s |
| Loop bypass | Jumper W1–W3 at the socket and cut beyond it. Then short W2–W3 | Coded loop out of band, so `cable_ok:false` |
| Door | Move the magnet away and back, sweeping 0–30 mm | `DOOR_OPEN` on opening. Record the pull-in and drop-out distance. `DOOR_CLOSED` at the next wake |
| Magnet spoof | Hold a strong magnet near the reed, then open the door | Record the result honestly. The cable is the primary sensor, and this is a known reed limitation |
| Lid | Open the lid (armed and unarmed) | `ENCLOSURE_OPEN` latched in both cases |
| Removal | Pry the body off the bracket | `FORCED_REMOVAL` with `shock_g` |
| IMU | Shaker at 2, 5, 10, 30, 60 Hz and 0.1–2 g, plus hand prying | Features match the shaker within ±10%. The pre-filter passes 1–15 Hz bursts |
| Battery sense | Bench supply at 3.3, 3.7 and 4.2 V | `battery_mv` within ±50 mV after calibration |
| RTC | 7-day drift against GNSS time | Under 2 s/week |
| Write-ahead log | Remove gateway power, generate 50 events, restore it | All 50 events arrive in order. Server shows no duplicates |
| Signature | Corrupt one byte over the air with a test gateway | Server rejects with `SEAL_AUTH_FAILURE` |

### 14.2 Current measurement

- **Instruments.** A power profiler (Nordic PPK2, Joulescope or Otii) or a µCurrent with an oscilloscope, inserted at
  the battery terminal.
- **Measure deep-sleep current** in each state: armed and intact, door open, lid open.
  - Target A3: under 60 µA.
  - Target B: under 10 µA.
- **Capture the charge per wake** for a heartbeat, a tamper event and an IMU wake. Compare with §9.2.
- **Recompute life** with the measured values. Run a **30-day soak** on one cell with heartbeats only, and log
  `battery_mv`.

### 14.3 LoRa range and coverage

- **Static yard survey.**
  - Gateway at the loco position, then at the brake-van position.
  - Seals on every wagon position of a parked rake (about 700 m for 58 BCN wagons).
  - Log RSSI and SNR from 100 frames for each position.
- **Inside vs outside the metal body.** Test the seal on the door exterior (normal), the gateway inside the brake van
  with its antenna inside, and the antenna outside. Record path loss. Expect large losses inside a closed steel body.
- **Running test.** Repeat at 30, 60 and 90 km/h, with curves, cuttings, tunnels and bridges.
- **Pass target.** At least 99% packet delivery after retries for every wagon position, with SNR margin of 5 dB or
  more at SF9.
- **Fallbacks.** If the target is not met:
  - SF10/SF11 for far wagons;
  - a mid-rake repeater;
  - a gateway at both ends;
  - seal-to-seal relay in Version B.
- **Regulatory.** Keep transmit power and bandwidth within the WPC licence-exempt limits for 865–867 MHz (verify the
  current notification).

### 14.4 Environmental tests (recommended targets, not certification)

| Standard (target to test against) | Test | Applies to |
|---|---|---|
| IEC 60529 | IP67 (immersion 1 m for 30 min) and IP68 (as agreed), IPX5/6 water jets (wagon washing, monsoon) | Seal, gateway enclosure |
| IEC 60068-2-1 / -2-2 | Cold (−20 °C) and dry heat (+70 °C, plus a solar-load check) | Seal, gateway |
| IEC 60068-2-14 | Change of temperature (thermal cycling) | Seal |
| IEC 60068-2-30 / -2-78 | Damp heat, cyclic and steady state | Seal, gateway |
| IEC 60068-2-11 / -2-52 | Salt mist (coastal routes) | Seal hardware, bracket |
| IEC 60068-2-6 / -2-27 / -2-64 | Sinusoidal vibration, shock, random vibration (bench pre-tests) | Seal, gateway |
| **IEC 61373** | Rolling-stock shock and vibration. The door-mounted seal is body-mounted (Category 1, Class B as a starting assumption; confirm with RDSO) | Seal, gateway |
| **EN 50155** | Electronic equipment on rolling stock: supply variations, temperature class, EMC references | Loco-powered gateway, and the seal as guidance |
| EN 50121-3-2 | Rolling-stock EMC | Gateway (and the seal radio) |
| IEC 62262 | IK impact rating | Enclosure |

Pre-compliance testing at an NABL-accredited lab is recommended before an RDSO-supervised trial. **No certification is
claimed for any part of RailRakshak.**

---

## 15. Firmware review findings and their status

These were found while cross-checking the firmware for this document. The *Status* column records what has been changed in the code since. All fixes are still unverified on hardware.

| # | Issue | Where | Recommended fix | Status |
|---|---|---|---|---|
| 1 | **LoRa frame length.** SX127x packets are at most 255 bytes. A heartbeat JSON frame plus `|` and a 64-character HMAC is about 255 bytes (it overflows once `seq` reaches 4 digits or `battery_pct` hits 100). `VIBRATION_ANOMALY`, `AUTH_UNLOCK` and `BOOT` frames are well over the limit | `emit()` | Compact binary or CBOR payload with short keys and a 16-byte truncated HMAC: about 48 bytes and 308 ms on air instead of 1.25 s. Also listed in `03_ARCHITECTURE.md` §15 | **Fixed:** compact JSON payload with short keys (`{"d","s","t","e","b","m","f","x"}`), expanded by `pipeline.expand_compact` after the signature check. Worst case (6-digit sequence, 100% battery): heartbeat 142 bytes, vibration 173, boot 155, `AUTH_UNLOCK` 244 bytes including the full 64-hex HMAC. `emit()` refuses to send anything over 255 bytes. A binary format would cut airtime further and is still worth doing for Version B |
| 2 | **Radio band.** The firmware header names "Ra-02", which is an SX1278 433 MHz module, but `LORA_FREQ` is 866 MHz | BOM | Use an SX1276 868 MHz module (Ra-01H / RFM95W-868). The pinout is the same | **Fixed:** header comments, BOM and the firmware README now name an 868 MHz SX1276 module |
| 3 | **Pull-up current.** `rtc_gpio_pullup_en()` on four contacts that are closed at rest costs about 290 µA | Deep-sleep section | External 1 MΩ pull-ups with 10 nF, and drop the internal pull-ups (or use normally-open contacts at rest) | **Fixed:** internal pull-ups disabled; firmware expects external 1 MΩ pull-ups |
| 4 | **MPU-6050 never initialised.** It powers up asleep (PWR_MGMT_1), and no motion interrupt is configured, so GPIO34 never wakes the seal and `sampleVibration()` reads zeros | `setup()` | Write PWR_MGMT_1 to wake the device, set MOT_THR/MOT_DUR, INT_PIN_CFG (active-high, latched), INT_ENABLE (MOT_EN), and accel-only cycle mode before sleep | **Fixed:** `mpuInit()` configures wake, high-pass filter, MOT_THR/MOT_DUR, latched active-high interrupt and accelerometer cycle mode; `sampleVibration()` leaves cycle mode and restores it |
| 5 | **IMU wakes in transit.** A moving train would trigger the motion interrupt constantly | Wake logic | Rate-limit (for example, mask the IMU wake for 10 min after a wake), or let the gateway send a "train moving" flag in the ACK so the seal masks the IMU while moving | **Fixed:** IMU wake masked for 10 min (`MOTION_HOLDOFF_S`) after each motion wake; hard tamper lines always stay armed |
| 6 | **BAT_EN polarity** depends on the gate-drive circuit (§7.1). GPIO13 is not held in deep sleep | `batteryPct()`, `setup()` | With option 1, invert the logic. In all options, an external resistor defines the off state | **Fixed:** polarity set by `BAT_EN_ON` (default HIGH for the level-shifted switch) |
| 7 | **DS3231 standby current** (about 100 µA from Vcc) | Hardware | Switch the DS3231 Vcc and keep time on the coin cell, or use the ESP32 RTC with gateway time sync | Open: a hardware choice |
| 8 | **Tamper latch is never cleared** on the device (`latched` in NVS) | NVS | Add an authenticated `CLEAR:<dev>:<token>` downlink issued after the server-side inspection | Open |
| 9 | **No downlink publisher** on the backend, so `ARM` and `AUTH` never reach real seals | Backend | See `03_ARCHITECTURE.md` §15 | **Fixed:** `mqtt_bridge.send_downlink` publishes `ARM:` after a signed installation and `AUTH:` after an approval to `railrakshak/<gateway>/downlink` (QoS 1). Inactive when MQTT is disabled |
| 10 | **First boot with the lid open** latches `ENCLOSURE_OPEN` | Provisioning | Expected. Document it in the installation procedure and clear it through inspection | Open: procedure note |

None of these affected the software demo, which uses the simulator. Items 1, 2, 4 and 5 would have blocked a working hardware seal; they are now addressed in code but must be confirmed on the bench (§14).
