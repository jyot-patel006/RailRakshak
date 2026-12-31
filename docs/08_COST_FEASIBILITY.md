# 08 — Cost and Feasibility

RailRakshak smart e-seal and cargo-theft detection system

> **How to read this document**
>
> - All figures are in Indian rupees (₹). 1 lakh = 1,00,000 and 1 crore = 100 lakh.
> - Prices marked **"checked Dec 2026"** were seen in Indian (or, where stated, international) retailer listings on
>   31 Dec 2026. Retail prices change often. Everything else is an **estimate — verify** through quotations.
> - **No theft-loss or savings figures are assumed.** The ROI section (§9) is a formula with clearly labelled
>   hypothetical inputs. Real inputs must come from RPF, the commercial department and claims data.
> - No hardware has been built or measured yet. Hardware details and the battery-life estimate are in
>   `02_HARDWARE.md`.

---

## 1. Summary of key numbers (estimates)

| Item | Estimate |
|---|---|
| Version A seal (student prototype, retail parts) | **₹3,003** per demo unit |
| Version B seal, ex-works BOM at volume | ₹6,010 |
| Version B seal, procurement price used in scenarios (BOM + GST 18% + about 25% supplier margin) | **₹9,000** at volume (10,000 or more). ₹12,000 for a 50-unit pilot batch. ₹8,000 at national volume |
| Prototype train gateway (Version A parts) | **₹9,078** |
| Industrial train gateway (procurement) | **₹45,000** |
| Demo kit (1 seal and 1 gateway, laptop server) | ₹12,081 |
| One 50-wagon train, field pilot (Version B pilot batch), capex | **₹12.66 lakh**. 5-year TCO ₹20.56 lakh |
| 10,000 wagons, capex | **₹13.18 crore**. Opex ₹1.07 crore a year. **5-year TCO ₹18.66 crore** (about ₹3,733 per wagon per year) |
| Nationwide (assumed 3 lakh wagons — verify), 5-year TCO | about ₹446 crore |

---

## 2. Component and subsystem costs

### 2.1 Seal — Version A (student prototype)

The full line-item BOM is in `02_HARDWARE.md` §4. By group:

| Group | Contents | ₹ |
|---|---|---|
| MCU | ESP32 DevKit V1 | 385 |
| Communication module | SX1276 868 MHz LoRa and antenna | 770 |
| Sensors | MPU-6050, reed and magnet, 2 microswitches, tamper cable with coded loop | 559 |
| RTC | DS3231 and CR2032 | 170 |
| Battery and power | 18650 2,600 mAh, holder, TP4056 + DW01A, passives | 339 |
| Annunciators | Buzzer and LEDs | 40 |
| Passive tag | NTAG 424 DNA (on-metal) | 200 |
| Enclosure and mounting | IP67 ABS box, glands, bracket, screws, perfboard and consumables | 540 |
| **Total** | | **₹3,003** |

### 2.2 Seal — Version B (industrial)

The line-item BOM is in `02_HARDWARE.md` §5. By group (ex-works, at about 10,000 units a year, all estimates):

| Group | ₹ |
|---|---|
| MCU and LoRa SoC (STM32WL class) | 800 |
| Secure element (ATECC608B) | 90 |
| Sensors (LIS2DW12, reed and magnet, sealed tamper switches, steel-braided sensing cable) | 1,050 |
| RTC crystal and flash | 60 |
| Battery (LiSOCl2 ER26500 plus HLC, or LiFePO4) | 900 |
| Power electronics | 80 |
| Passive tags (NTAG 424 DNA and UCODE DNA) | 300 |
| Enclosure (IP67/IP68 target) and antenna | 1,350 |
| PCB, assembly and annunciators | 580 |
| SS mounting kit | 500 |
| Test, provisioning and QA | 300 |
| **Ex-works BOM** | **₹6,010** |
| × 1.18 GST × about 1.25 supplier margin and warranty | about ₹8,865, **rounded to ₹9,000** |

### 2.3 Prices actually checked (Dec 2026)

| Part | Price seen | Source |
|---|---|---|
| ESP32 DevKit V1 (DOIT) | ₹385 incl. GST | [techiesms.com](https://techiesms.com/product/esp32-development-board-doit-devkit-v1/) |
| ESP32 WROOM-32 dev kit | ₹812 | [robocraze.com](https://robocraze.com/products/smartelex-esp32-wroom-32-development-kit) |
| Ra-02 SX1278 **433 MHz** (wrong band, reference only) | ₹383 | [hubtronics.in](https://hubtronics.in/wireless-modules/ra-02-lora-module) |
| NEO-6M GPS module | ₹269 (listing describes the unit as refurbished; buy new for the field) | [robocraze.com](https://robocraze.com/products/neo-6m-gps-module) |
| A7670C 4G development board with antenna | ₹1,794 incl. GST | [robocraze.com](https://robocraze.com/products/sim-a7670c-4g-lte-development-board-with-4g-antenna) |
| A7670C-LASS bare module | ₹610.17 + GST | [hubtronics.in](https://hubtronics.in/wireless-modules/a7670c-lass) |
| MPU-6050 (GY-521) | ₹199 incl. GST | [probots.co.in](https://probots.co.in/mpu6050-6dof-imu-sensor-module-gyroscope-accelerometer-gy521.html) |
| DS3231 RTC module | ₹140 | [atomlabindia.com](https://atomlabindia.com/shop/page/7) |
| TP4056 with protection | ₹35 incl. GST | [indianhobbycenter.com](https://www.indianhobbycenter.com/products/micro-usb-tp4056-with-current-protection-1a-li-ion-lithium-battery-charging-module-type-b-copy) |
| 18650 2,600 mAh cell (generic) | ₹189.80 + 18% GST | [hubtronics.in](https://hubtronics.in/18650-2600mAh?tag=India) |
| NTAG 424 DNA (international; no Indian listing found) | USD 2.5/pc at 100+ (PVC card). €0.76–0.99 (PET tag) | [elechouse.com](https://www.elechouse.com/product/ntag424-dna-13-56mhz-white-pvc-nfc-card-42x26mm/), [shopnfc.com](https://shopnfc.com/en/nfc-hard-tags/553-nfc-garment-tags-ntag424-dna-in-flexible-pet-25mm.html) |
| IP67 ABS box, 100 × 100 × 70 mm | ₹120 | [IndiaMART listing](https://m.indiamart.com/impcat/waterproof-junction-box.html) |

Not found or not checked (estimates):
- SX1276 868 MHz modules (Ra-01H / RFM95W);
- antennas;
- reed switches;
- SSD1306 OLED;
- LiFePO4 packs;
- every Version B part;
- every infrastructure item below.

### 2.4 Train gateway

**Prototype gateway (Version A parts):**

| Item | ₹ | Source / checked |
|---|---|---|
| ESP32 DevKit V1 | 385 | techiesms — checked Dec 2026 |
| SX1276 868 MHz module | 650 | estimate — verify |
| NEO-6M GNSS | 269 | robocraze — checked Dec 2026 |
| A7670C 4G development board with antenna | 1,794 | robocraze — checked Dec 2026 |
| SSD1306 0.96" OLED | 200 | estimate — verify |
| Buzzer, ACK button, alarm LED | 80 | estimate — verify |
| 868 MHz fibreglass antenna (external) | 400 | estimate — verify |
| External LTE antenna | 300 | estimate — verify |
| Active GNSS antenna | 300 | estimate — verify |
| IP65 enclosure | 600 | estimate — verify |
| 12.8 V 6 Ah LiFePO4 pack | 3,000 | estimate — verify |
| DC-DC bucks (4.0 V/3 A for the modem, plus 3.3 V/5 V) | 250 | estimate — verify |
| Fuse, TVS diode, bulk capacitors | 150 | estimate — verify |
| Wiring, connectors, glands | 400 | estimate — verify |
| Mounting | 300 | estimate — verify |
| **Total** | **₹9,078** | |

Estimated runtime of the portable unit: about 1 W average (ESP32 with the radio receiving, GNSS, modem idle, OLED).
A 77 Wh pack at 85% converter efficiency gives about **65 hours**. This is an estimate, not measured.

**Industrial gateway: ₹45,000 (estimate).** It includes:
- an EN 50155-class isolated DC-DC converter (as a target) for 110 V loco supply, or a rugged battery and charger for
  a portable unit;
- an industrial LTE Cat-1/Cat-4 module;
- multi-GNSS with NavIC capability;
- a die-cast IP65 or better enclosure;
- external antennas;
- a TPM/secure element for gateway keys.

### 2.5 Field infrastructure and user equipment (estimates — verify)

| Item | Unit ₹ | Basis |
|---|---|---|
| Handheld reader: NFC Android phone with the RPF officer app | 15,000 | A mid-range phone with NFC reads NTAG 424 DNA directly |
| Handheld reader, rugged option: rugged Android handheld with NFC and UHF | 75,000 | Needed for UHF sweeps of a rake. Not used in the base case |
| **Fixed station scanning portal** | **8,00,000** | Covers a 4-port industrial UHF reader, 4–8 antennas on poles or a gantry, a wheel/axle trigger sensor, an edge PC with UPS, cabling, civil work and installation. **NFC cannot be read from a passing train (a few cm range), so portals use UHF tags** |
| **Control-room kit** (each divisional security control room) | **75,000** | Rugged 10" Android tablet (about ₹50,000), desk or wall mount (₹5,000), 1 kVA online UPS (₹12,000), accessories and data plan (₹8,000). Uses the web dashboard. An existing PC and display can be used instead |
| Installation, per seal | 300 | 2 staff for about 20 min (bracket, cable, magnet, provisioning), at depot rates |
| Installation, per gateway | 3,000 | Antenna mounting, power wiring, commissioning |
| Staff training, per person | 2,000 | 1-day course with trainer, material and app practice (RPF, commercial, Train Managers, C&W staff) |
| Application security audit (CERT-In-empanelled auditor) | 3–20 lakh | Depends on scope |

### 2.6 Server infrastructure: cloud vs on-premises (estimates)

| Option | Fits | Estimate |
|---|---|---|
| Developer laptop (current prototype: FastAPI, SQLite or PostgreSQL, MQTT broker) | Demo | ₹0 |
| Cloud, MeitY-empanelled provider, India region: 2 small app VMs, managed PostgreSQL, MQTT broker, backups | One-train pilot | about ₹8,000 a month |
| As above, scaled | 100 trains | about ₹25,000 a month |
| As above, high availability across 2 zones | 10,000 wagons | about ₹40,000 a month |
| On-premises / Indian Railways' own cloud (RailCloud — verify availability) in a railway data centre | Nationwide | ₹3 crore setup (servers, storage, DR site, licences) plus ₹1 crore a year operations |

Cloud is cheaper and faster for pilots. National scale and data-sovereignty policy favour a railway-owned or
government cloud (see §10.3).

### 2.7 Data connectivity

The M2M SIM is per **gateway**. Seals use LoRa and need no SIM.

Estimated traffic per gateway per day:
- Position messages: about 5,000 (every 10 s while moving, every 60 s while stopped) × about 450 bytes with protocol
  overhead ≈ 2.3 MB.
- Seal events: 50 seals × about 107 messages × about 450 bytes ≈ 2.4 MB.
- Total: about **5 MB a day, about 150 MB a month**.

| Item | Estimate |
|---|---|
| M2M data plan, about 150 MB–1 GB a month | **₹200 per gateway per month** (estimate — verify with operators. Bulk M2M tariffs are negotiated) |
| SIM procurement and KYC | Organisation KYC through the M2M service provider (§10.3) |

### 2.8 Maintenance and replacement assumptions (used in the scenarios)

| Item | Rate assumed | Notes |
|---|---|---|
| Seal replacement (loss, vandalism, damage) | 3% of the seal fleet value a year | Hypothetical. Track real figures in the pilot |
| Seal battery service | 10% of seals within 5 years at ₹1,200 each | Version B design target is 5 years (`02_HARDWARE.md` §9) |
| Version A battery recharge | At a depot, every few weeks to months depending on the build | Labour only. Not used in the volume scenarios |
| Gateway maintenance | 5% of gateway value a year | |
| Portal AMC | 8% of portal value a year, plus ₹2,000 a month power and network | |
| Handheld replacement | 20% a year | Phones have a short life |
| Control-room kit | 10% a year | |
| Software maintenance and 24×7 support | ₹24 lakh a year (100 trains), ₹36 lakh a year (10,000 wagons), ₹3 crore a year (nationwide) | 2–3 engineers at pilot scale, a national team at full scale |
| Refresher training | 20% of the initial training cost a year | Staff turnover |

---

## 3. Scenario assumptions

| Assumption | Value |
|---|---|
| Seals per wagon | **1** (base case, matching the architecture diagram). Sensitivity with 2 a wagon (covered wagons with doors on both sides) in §6 |
| Wagons per train (rake) | 50 |
| Gateways | 1 per rake plus 10% spares |
| Spare seals | 10% (pilot), 5% (volume) |
| Fleet size for nationwide | **"Order of 3 lakh wagons — verify."** We could not find the current total wagon holding in this research pass. Official sources to check are the *Indian Railways Annual Report & Accounts* ([2023-24 PDF](https://indianrailways.gov.in/railwayboard/uploads/directorate/stat_econ/2025/Indian%20Railways%20Annual%20Report%20%20Accounts%202023-24%20-English.pdf)) and the Year Book. For scale, the Ministry reported record production of 41,929 wagons in FY 2024-25 ([DD News](https://ddnews.gov.in/en/indian-railways-sets-new-record-with-production-of-41929-wagons-to-boost-cargo-capacity/)) |
| Wagons that actually need seals | Not every wagon. Open bulk wagons (BOXN etc.) are generally not door-sealed. The nationwide figure is therefore an **upper bound**. A realistic programme covers covered wagons, parcel vans, SLRs and containers. Scale linearly: about one third of the 3-lakh cost for each 1 lakh sealed wagons |
| Divisions (control rooms) | Nationwide: about 70 divisions plus 17 zones = 87 kits (verify the current count) |

---

## 4. Scenario totals

### 4.1 One demo unit

| Item | ₹ |
|---|---|
| Version A seal | 3,003 |
| Prototype gateway | 9,078 |
| Server (laptop), dashboard, NFC phone (team's own) | 0 |
| Development SIM (prepaid data) | about 300 a month |
| **Demo kit total** | **₹12,081** (plus about ₹300 a month) |

A three-wagon demo (3 seals and 1 gateway) costs about ₹18,087.

### 4.2 One train with 50 wagons (controlled field pilot, Version B pilot batch at ₹12,000 a seal)

| Capex item | Qty | ₹ |
|---|---|---|
| Seals (50 + 10% spares) | 55 | 6,60,000 |
| Seal installation | 50 | 15,000 |
| Industrial gateways (1 + 1 spare) | 2 | 90,000 |
| Gateway installation | 2 | 6,000 |
| NFC handheld phones | 4 | 60,000 |
| Fixed portal | 0 | 0 (handheld checks at origin and destination) |
| Control-room kit | 1 | 75,000 |
| Security audit | 1 | 3,00,000 |
| Training (30 staff) | 30 | 60,000 |
| **Capex total** | | **₹12,66,000** |

| Opex item (a year) | ₹ |
|---|---|
| M2M SIMs (2 × ₹200 × 12) | 4,800 |
| Cloud | 96,000 |
| Seal replacement (3%) | 19,800 |
| Gateway maintenance (5%) | 4,500 |
| Handheld replacement (20%) | 12,000 |
| Control-room kit (10%) | 7,500 |
| Refresher training | 12,000 |
| **Opex a year** | **₹1,56,600** |

**5-year TCO: ₹20.56 lakh.** Software support is assumed to be provided by the pilot team.

The same train with **Version A** student-built hardware is ₹1.65 lakh of seals plus ₹18,156 for 2 prototype
gateways. That is suitable only for a supervised technical trial, not unattended service.

### 4.3 100 trains (5,000 wagons, Version B at ₹9,000)

| Capex item | Qty | ₹ |
|---|---|---|
| Seals (+5%) | 5,250 | 4,72,50,000 |
| Seal installation | 5,000 | 15,00,000 |
| Gateways | 110 | 49,50,000 |
| Gateway installation | 110 | 3,30,000 |
| Handhelds | 50 | 7,50,000 |
| Fixed portals | 10 | 80,00,000 |
| Control-room kits | 5 | 3,75,000 |
| Security audit | — | 5,00,000 |
| Training | 300 | 6,00,000 |
| **Capex total** | | **₹6.43 crore** |
| **Opex a year** (SIM 2.64 L, cloud 3.0 L, seal replacement 14.18 L, gateway 2.48 L, portal AMC 6.4 L, portal power 2.4 L, handhelds 1.5 L, control room 0.38 L, software 24 L, training 1.2 L) | | **₹58.2 lakh** |
| Battery service over 5 years | | ₹6.3 lakh |
| **5-year TCO** | | **₹9.40 crore** (₹3,759 per wagon per year) |

### 4.4 10,000 wagons (Version B at ₹9,000)

| Capex item | Qty | ₹ |
|---|---|---|
| Seals (+5%) | 10,500 | 9,45,00,000 |
| Seal installation | 10,000 | 30,00,000 |
| Gateways | 220 | 99,00,000 |
| Gateway installation | 220 | 6,60,000 |
| Handhelds | 100 | 15,00,000 |
| Fixed portals | 25 | 2,00,00,000 |
| Control-room kits | 10 | 7,50,000 |
| Security audit | — | 5,00,000 |
| Training | 500 | 10,00,000 |
| **Capex total** | | **₹13.18 crore** |

| Opex item (a year) | ₹ |
|---|---|
| M2M SIMs (220 × ₹200 × 12) | 5,28,000 |
| Cloud (HA) | 4,80,000 |
| Seal replacement (3%) | 28,35,000 |
| Gateway maintenance (5%) | 4,95,000 |
| Portal AMC (8%) | 16,00,000 |
| Portal power and network | 6,00,000 |
| Handheld replacement | 3,00,000 |
| Control-room kits | 75,000 |
| Software maintenance and support | 36,00,000 |
| Refresher training | 2,00,000 |
| **Opex a year** | **₹1.07 crore** |

Battery service over 5 years: ₹12.6 lakh.

**5-year TCO = 13.18 + 5 × 1.071 + 0.126 = ₹18.66 crore**, which is about **₹18,664 per wagon over 5 years, or
₹3,733 per wagon per year**.

Seal hardware (₹9.45 crore) is about half the TCO. Portals (₹2 crore capex plus AMC) are the next biggest item, so
deciding where to install them matters.

### 4.5 Nationwide (upper bound: 3 lakh wagons — verify; Version B at ₹8,000)

| Item | ₹ |
|---|---|
| Seals (3,15,000) | 252 crore |
| Seal installation | 9 crore |
| Gateways (6,600) and installation | 31.7 crore |
| Handhelds (2,000) | 3 crore |
| Fixed portals (500 major yards and interchanges) | 40 crore |
| Control-room kits (87) | 0.65 crore |
| Data centre / RailCloud setup | 3 crore |
| Audit and training (10,000 staff) | 2.2 crore |
| **Capex total** | **about ₹341.5 crore** |
| **Opex a year** (SIMs 1.58 Cr, DC operations 1 Cr, seal replacement 7.56 Cr, gateway 1.49 Cr, portal AMC 3.2 Cr, portal power 1.2 Cr, handhelds 0.6 Cr, software 3 Cr, other 0.47 Cr) | **about ₹20.1 crore** |
| Battery service over 5 years | 3.78 crore |
| **5-year TCO** | **about ₹446 crore** (about ₹2,972 per wagon per year) |

Phasing is essential: pilot, then a corridor, then a zone, then national (§11).

---

## 5. Reuse cycles and cost per sealing operation

The e-seal is **reusable**. After an authorized opening and inspection it is re-armed for the next journey.

```
Cost per sealed journey = (TCO per wagon over N years) / (journeys per wagon per year × N)
```

| Journeys per wagon per year (J) — **hypothetical, measure from FOIS/operating data** | Seal hardware only (₹9,000 over 5 years) | Full TCO (₹18,664 per wagon over 5 years) |
|---|---|---|
| J = 25 | ₹72 per journey | ₹149 per journey |
| J = 50 | ₹36 per journey | ₹75 per journey |
| J = 75 | ₹24 per journey | ₹50 per journey |

Compare this with the conventional sealing cost per journey, **C_conv**. C_conv includes the cost of the lead or
plastic seal, the sealing staff time, the paper records, and the manual verification at each checkpoint. **We did not
find a sourced value for C_conv. It is left as an input.** The e-seal does not remove every manual check, because
RPF physical verification after an alert is still needed. The comparison is therefore about verification effort and
evidence quality, not just consumable cost.

---

## 6. Sensitivity

| Change | Effect on the 10,000-wagon 5-year TCO |
|---|---|
| 2 seals per wagon (covered wagons with doors on both sides) | Adds about ₹11.3 crore, so TCO about **₹30 crore** |
| Seal price ₹12,000 instead of ₹9,000 | Adds about ₹3.6 crore (capex plus replacement) |
| Seal price ₹7,000 | Saves about ₹2.4 crore |
| No fixed portals (handheld checks only) | Saves about ₹3.1 crore (capex plus AMC plus power) |
| Seal replacement rate 6% instead of 3% | Adds about ₹1.4 crore |
| M2M tariff ₹500 a month instead of ₹200 | Adds about ₹0.4 crore |

---

## 7. Operational costs not in the hardware totals

These are listed so they are not forgotten. They are not quantified here.
- Staff time for responding to alerts (RPF escort or post response), which may also be redirected from routine
  patrolling.
- False-alarm handling. This depends heavily on the vibration thresholds being calibrated (`02_HARDWARE.md` §10).
- Depot handling of seals between journeys: return logistics when the destination and origin differ.
- Spares logistics between divisions.

---

## 8. Replacement and end-of-life

| Item | Expected life (design target, unverified) | End-of-life action |
|---|---|---|
| Version B seal electronics and enclosure | 5 years or more | Refurbish (gasket, battery) or recycle under the E-Waste (Management) Rules |
| LiSOCl2 / Li-ion cells | 5 years / 2–3 years | Return to an authorised battery recycler (Battery Waste Management Rules) |
| Gateway | 5–7 years | Replace the modem at a network sunset (2G/3G fallback) |
| Handheld phone | 3 years | Replace |
| Portal reader | 7–10 years | AMC |

---

## 9. ROI and break-even framework (formula only)

No loss or savings values are assumed. All inputs are **hypothetical variables** to be filled with real data from
RPF crime records, the commercial claims and Railway Claims Tribunal data, and the pilot itself.

The dashboard already records officer-entered values for each resolved incident: the **loss in ₹** and the **cargo
verified intact in ₹** (`frontend/src/pages/IncidentDetail.tsx`). The UI states that RailRakshak never estimates them
itself. The pilot will produce real inputs.

**Inputs (hypothetical, per year, for the protected fleet):**

| Symbol | Meaning |
|---|---|
| L₀ | Baseline annual value of theft and pilferage losses on the protected wagons (₹) |
| r | Fraction of those losses prevented or recovered because of earlier detection (0–1) |
| K₀ | Baseline annual compensation paid on claims for these consignments (₹) |
| k | Fraction of claims avoided or successfully contested with seal evidence (0–1) |
| H | Staff-hours of manual seal verification and investigation saved per year |
| w | Loaded cost per staff-hour (₹) |
| D | Value of reduced detention or delay (wagon-hours × cost per wagon-hour) |
| C_conv × J × W | Conventional seal consumable cost avoided (if seals are actually dropped) |
| TCO₅ | 5-year total cost of ownership from §4 |

**Annual benefit**

```
B = r·L₀ + k·K₀ + H·w + D + C_conv·J·W
```

**Break-even condition (5 years, undiscounted)**

```
5·B ≥ TCO₅
⇒ B_required = TCO₅ / 5
```

**With discounting** (rate d, for example the government's prescribed rate):

```
NPV = Σ_{t=1..5} B / (1+d)^t − Capex − Σ_{t=1..5} Opex / (1+d)^t
```

**Required annual benefit for each scenario** (this follows from the costs, not from any loss assumption):

| Scenario | TCO₅ | B_required a year | Per protected wagon a year |
|---|---|---|---|
| One train (50 wagons) | ₹20.56 lakh | ₹4.11 lakh | ₹8,222 |
| 100 trains (5,000 wagons) | ₹9.40 crore | ₹1.88 crore | ₹3,759 |
| 10,000 wagons | ₹18.66 crore | ₹3.73 crore | ₹3,733 |
| Nationwide (3 lakh, upper bound) | ₹446 crore | ₹89.2 crore | ₹2,972 |

**How to use it.** Once RPF and commercial data give L₀ and K₀ for a target corridor, check whether the expected
r·L₀ + k·K₀ + H·w is at least the per-wagon figure above. If not, target the system at higher-value or higher-risk
flows only: parcel vans, containers with high-value cargo, and known pilferage sections. That raises the benefit per
protected wagon. The pilot should be designed to measure r, k and H rather than assume them.

---

## 10. Feasibility analysis

### 10.1 Technical feasibility

| Area | Assessment |
|---|---|
| Tamper detection | **High.** Simple physical sensors (loop, reed, switches) are well understood. The software prototype already runs the rule engine, signature checks, offline buffering and de-duplication in simulation |
| Radio along a rake | **Medium, unverified.** About 700 m along a steel rake with multipath is plausible at SF9 (link budget about 143 dB) but must be surveyed (`02_HARDWARE.md` §14.3). Repeaters or dual gateways are the fallback |
| Battery life | **Medium.** Version A (DevKit) lasts days to weeks. The optimised Version A lasts months. Version B is designed for years, but this is unmeasured. Frame compaction and pull-up fixes are prerequisites |
| Firmware maturity | **Low today.** Reference code is not compiled. There are 10 known issues (`02_HARDWARE.md` §15), including the 255-byte LoRa limit and the uninitialised IMU |
| Portals at speed | **Medium.** UHF reads of metal-mounted tags on moving wagons are proven technology in general, but read rate at speed must be measured. NFC cannot be read at portals |
| Security | **Medium-high.** Signed frames, monotonic counters and authenticated tags are in the design. The Version A key sits in flash, which is not field-grade, so Version B adds the ATECC608B |

### 10.2 Operational feasibility

- **Gateway pairing.** Wagons are re-marshalled between rakes, while gateways travel with the loco or Train Manager.
  The system has to pair seals to a gateway dynamically from the train consist (FOIS/rake data), and it must tolerate
  seals on trains without a gateway. Those seals buffer events in flash and checkpoints verify them.
- **Seal logistics.** Seals have to be removed at the destination and returned or reused. A seal pool for each
  terminal is needed.
- **Response.** Alerts help only if RPF can respond. Use the alert routing (Guard, then control room, then nearest RPF
  post) and target routes where response is possible.
- **Training.** The staff who need training are commercial staff (sealing and authorization), RPF (verification and
  incident workflow), Train Managers (local alarm and ACK) and C&W staff (mounting).
- **Commercial integration.** Long-term, sealing authorizations should come from the commercial system's loading
  records rather than manual entry.

### 10.3 Regulatory feasibility (verify every item with current notifications)

| Topic | Position |
|---|---|
| **Radio spectrum** | 865–867 MHz is licence-exempt in India for low-power devices under a WPC notification (originally G.S.R. 564(E), 2005, as amended), with limits on transmit power, EIRP and channel bandwidth. Verify the current limits and any duty-cycle conditions. The seal transmits at 14 dBm on a 125 kHz channel at 866 MHz, intended to be well inside the limits |
| **Equipment type approval** | Wireless products sold in or imported into India need **WPC Equipment Type Approval (ETA)** through the Saral Sanchar portal (self-declaration route for licence-exempt bands — verify) |
| **Telecom equipment testing** | The 4G gateway may fall under **TEC MTCTE** (Mandatory Testing and Certification of Telecom Equipment). Using pre-certified modules helps (verify) |
| **M2M SIMs** | M2M SIMs are issued against **organisation KYC**, not individual KYC. DoT's M2M guidelines (13-digit M2M numbering, M2M service-provider registration) apply. Indian Railways or its system integrator would register as the M2M service provider or buy through one (verify current DoT rules) |
| **Batteries** | Li-ion cells and packs are under **BIS Compulsory Registration (IS 16046)**. Buy registered cells. Transport rules for lithium cells apply to spares logistics |
| **RDSO approval path** | Items fitted to rolling stock normally need an RDSO specification and vendor approval. Suggested route: (1) a technical trial on one rake under a zonal railway with RDSO observation; (2) firm up the RDSO specification from the trial results; (3) vendor registration and type testing (IEC 61373, EN 50155, IP tests); (4) limited-quantity orders, then regular procurement. Indian Railways' startup and innovation channel (the Innovation Policy portal — verify current scheme) is a possible entry point for a student or startup team |
| **Data localisation and cybersecurity** | Host in India: a MeitY-empanelled cloud or a railway data centre. **CERT-In directions (2022)** require logs to be kept for 180 days in India and incidents to be reported within the prescribed time. The **DPDP Act 2023** applies to staff personal data (officer names, phone numbers, locations): use purpose limitation and retention rules. A security audit by a CERT-In-empanelled auditor is required before production |
| **Evidence** | For seal event logs and evidence files to be usable in proceedings, the chain of custody and electronic-record certification (Bharatiya Sakshya Adhiniyam, 2023 — consult legal) have to be designed in. The system already stores a SHA-256 hash for each evidence file |

---

## 11. Risks and mitigations

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| 1 | LoRa coverage gaps along long rakes or inside metal | Medium | High | Yard survey, SF adaptation, repeaters or dual gateways, flash buffering with resend |
| 2 | Battery life well below estimate | Medium | High | Measure early (PPK2). Apply the pull-up and frame fixes. Use Version B chemistry. Adaptive heartbeat |
| 3 | False alarms from vibration or handling | Medium | High (alert fatigue) | Vibration is a soft signal only. Speed and geofence gating. Calibrate on instrumented rakes |
| 4 | Physical defeat (magnet on the reed, loop bypass, cloning) | Medium | High | Cable as the primary sensor. Coded loop, randomised in Version B. Hall/magnetometer option. Secure element. Red-team tests |
| 5 | Heat, dust and monsoon damage | Medium | Medium | IP67/IP68 design, potting, IEC 60068 pre-compliance, UV-stable materials |
| 6 | Gateway–seal pairing errors due to re-marshalling | High | Medium | Dynamic pairing from consist data. Server-side tolerance of unknown gateways. Checkpoint verification |
| 7 | Seal loss and theft of the seal itself | Medium | Medium | Low-value-looking design. Registry plus `SEAL_MISSING` workflow. Replacement budget of 3% a year |
| 8 | Key compromise | Low–Medium | High | ATECC608B in Version B. Per-device keys. Rotation. Flash encryption and secure boot on any ESP32 build |
| 9 | Regulatory delays (RDSO, ETA, MTCTE) | Medium | Medium | Use pre-certified modules. Engage RDSO early. Phase the pilot |
| 10 | Cost overruns at small volumes | High (pilot) | Low–Medium | Pilot-batch pricing (₹12,000) already assumed. Volume pricing only from 10,000 units |
| 11 | Response capacity (an alert with no RPF available) | Medium | High | Prioritised routing, Guard alert, focus on corridors with response capacity |
| 12 | Vendor lock-in or module end-of-life | Medium | Medium | Open protocol (signed JSON/CBOR over MQTT). Second-source the LoRa SoC and modem |
| 13 | ROI not demonstrated | Medium | High | Pilot designed to measure r, k and H. Target high-value flows first |

---

## 12. Recommended phasing

| Phase | Scope | Indicative cost (estimate) | Exit criteria |
|---|---|---|---|
| 0. Lab | 3–5 Version A seals, 1 prototype gateway, simulator | under ₹50,000 | Bench tests in `02_HARDWARE.md` §14.1–14.2 pass. Firmware issues fixed |
| 1. Yard trial | 1 rake, Version A+ or early Version B, stationary and short runs | ₹3–5 lakh | Coverage survey passes. No missed staged tamper |
| 2. Controlled pilot | 1 train of 50 wagons, Version B pilot batch, RPF escort | ₹12.7 lakh capex (§4.2) | Pilot targets in `07_TESTING.md` met over at least 3 months |
| 3. Corridor | About 100 trains, portals at key yards | ₹6.4 crore capex (§4.3) | Measured r, k and H support break-even |
| 4. Zonal and national | Phased by flow value | §4.4–4.5 | RDSO specification and procurement in place |

---

## 13. Sources used in this document

- Retail prices (all checked Dec 2026): see the table in §2.3, with links.
- Wagon production FY 2024-25 (41,929 wagons): [DD News](https://ddnews.gov.in/en/indian-railways-sets-new-record-with-production-of-41929-wagons-to-boost-cargo-capacity/).
- Fleet totals to verify: [Indian Railways Annual Report & Accounts 2023-24](https://indianrailways.gov.in/railwayboard/uploads/directorate/stat_econ/2025/Indian%20Railways%20Annual%20Report%20%20Accounts%202023-24%20-English.pdf).
- All other figures are the authors' engineering estimates and are marked as such.
