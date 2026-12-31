# RailRakshak: presentation kit

For the presenting team at a national railway innovation challenge. Every number below comes from the project documents and is marked as an estimate or a simulation result. Do not round them up on stage; the jury will ask where they came from.

---

## 1. The 12 slides

Each slide lists what is on screen and what is said. Keep on-screen text to the headline plus at most three supporting lines.

### Slide 1: Project introduction
- **On screen:** RailRakshak logo; *Smart Seals. Secure Cargo. Safer Railways.*; team name; a photo of the seal prototype (or the rake visual from the console).
- **Say:** "RailRakshak is a reusable electronic seal that tells the railway when and where a wagon was opened, not just that it was."

### Slide 2: Problem statement
- **On screen:** *A broken seal is found hours or days later, hundreds of km away.* A three-step strip: seal cut, wagon travels on, discovered at destination.
- **Say:** Seals today are plastic, lead or mechanical. They show evidence of opening only when someone looks. Nobody can tell when or where it happened, so investigations start cold.

### Slide 3: Existing system limitations
- **On screen:** a five-row table: detection time, location, identity, authorized openings, records. Each row runs from "today" to the gap.
- **Say:** Lookalike seals can replace cut ones. Legitimate openings are recorded on paper. Records can be edited. Manual inspection costs staff time on every wagon, every time.

### Slide 4: Proposed solution
- **On screen:** architecture strip: seals → LoRa → train gateway (GNSS + 4G + Guard alarm) → control room, RPF app and Guard; RFID/NFC checkpoints underneath.
- **Say:** One electronic seal per wagon and one gateway per train. Tag checkpoints at yards give an independent second check.

### Slide 5: Key innovations
- **On screen:** five short lines:
  1. Works through outages (local alarm, signed sync).
  2. Knows authorized from unauthorized (geofence plus signed approval).
  3. Ignores running vibration.
  4. Missing seal vs missed read vs faulty reader.
  5. Tamper-evident history that survives reuse.
- **Say:** Pick two to explain in depth. Offline sync and missing-vs-missed are the most memorable.

### Slide 6: Hardware architecture
- **On screen:** block diagram of the seal: ESP32, LoRa 868 MHz, cable loop, reed, lid and mount switches, accelerometer, RTC, flash, battery. A photo or render of the enclosure on a wagon hasp.
- **Say:**
  - **Version A** is the student build, at an estimated ₹3,000 per seal.
  - **Version B** is the industrial design (secure element, NTAG 424 DNA plus UHF tag, long-life cell, IP67/IP68), at an estimated ₹9,000 at volume.
  - No welding: it fits with a clamp bracket.

### Slide 7: Software architecture
- **On screen:** FastAPI pipeline → rule engine → alerts and incidents → console, officer app and reports. Callout: *one pipeline for hardware and simulator*.
- **Say:** The demo uses the same code path real seals will use. Every message is signed, de-duplicated and written to an append-only chain.

### Slide 8: Real-time and offline monitoring
- **On screen:** two lanes. **Covered:** seal → gateway → server in seconds. **Tunnel:** seal → gateway flash → Guard buzzer now → server on reconnection, marked "synced from offline storage".
- **Say:** The Guard knows immediately even without network. The control room knows the moment coverage returns, with the original time and place.

### Slide 9: Working prototype
- **On screen:** screenshots of the dashboard rake, an alert with location accuracy, the officer app; "18 of 18 scenarios pass, automated".
- **Say:** This is where the live demo goes (section 4). Mention the simulation-measured pipeline latency of about 15 ms median, and say that it is a simulation figure.

### Slide 10: Cost and feasibility
- **On screen:** three estimate figures:
  - one 50-wagon train: about ₹12.7 lakh capex;
  - 10,000 wagons: about ₹18.7 crore over 5 years, about ₹3,700 per wagon per year;
  - break-even at about ₹3.7 crore a year for that fleet.
- **Say:** These are estimates from verified and estimated component prices. We give the break-even formula, not a savings claim. The pilot measures the inputs.

### Slide 11: Impact and scalability
- **On screen:** pilot (1–2 rakes) → division → zone. Open-source stack. Data hosted in India. Integration path with freight IT.
- **Say:** Faster interception, less manual inspection, and evidence for prosecution. It scales by adding rakes and divisions, not by redesigning anything.

### Slide 12: Conclusion
- **On screen:** *From "seal found broken" to "seal cut at 14:05, 4 km from Ramganj Mandi, RPF on the way."* Ask: a controlled pilot on one route.
- **Say:** We have working software, firmware designs and a costed plan. We are asking for a yard trial and a one-route pilot with RPF support.

---

## 2. Elevator pitch (30 seconds)

> When a freight wagon seal is cut today, nobody knows until someone inspects it, often hundreds of kilometres later. RailRakshak is a reusable electronic seal that detects cutting, opening and removal the moment they happen. It alarms the Guard on the train and alerts the RPF control room with the location. It keeps working in tunnels and remote sections by storing signed evidence and syncing later. We have a working console, officer app and simulator today, and we are asking for a pilot on one freight route.

## 3. Two-minute pitch

> Indian Railways moves huge volumes of freight and parcels, and the seal on each wagon is still a piece of plastic or lead. It can show that someone opened the door, but only when a person looks at it, and it can't say when or where. So theft is discovered late, the location is a guess and investigations start cold.
>
> RailRakshak replaces that seal with a small, reusable electronic one. It watches four things: the seal cable, the door, its own casing and whether it has been pulled off. Seals talk over long-range, low-power radio to a single gateway on the train. The gateway knows where the train is and forwards alerts over 4G. In a tunnel or a dead zone, the Guard still gets an alarm on the train straight away, and everything is stored with signatures and sent automatically when the network returns.
>
> Three things make it practical rather than noisy:
> - It knows the difference between a train rattling at 80 km/h and someone prying a door at a halt.
> - It knows an authorized customs check at a station from a door opened in the middle of nowhere. Openings need a signed approval from a second person.
> - At checkpoints, phones and portals read an authenticated tag on each seal, and the system tells a genuinely missing seal apart from a reader that simply missed it.
>
> Everything is recorded in a tamper-evident history that survives when a seal is reused.
>
> We have built the complete software: a control-room console, an RPF phone app, analytics and reports, and a simulator that sends signed messages through exactly the code real hardware will use. All 18 operational scenarios we were set pass automatically. We estimate the seal at about ₹3,000 for our prototype build and about ₹9,000 for an industrial unit at volume. We are asking for a yard trial and a one-route pilot.

## 4. Five-minute presentation script

| Time | Slide | Script |
|---|---|---|
| 0:00–0:30 | 1 | Introduce the team and the one-line idea. "Today a seal tells you *that*. RailRakshak tells you *when* and *where*." |
| 0:30–1:10 | 2–3 | Walk through a theft today: seal cut at night between stations, wagon runs on, discovered at the destination yard, location unknown, lookalike seal possible. Name the five gaps. |
| 1:10–1:50 | 4 | The architecture strip. Why one gateway per train: steel wagons block radio, and a SIM per wagon is expensive. Why tag checkpoints as well: independent verification when an active seal is dead or removed. |
| 1:50–2:30 | 5, 8 | Offline story: tunnel, Guard alarm now, control room on reconnection, duplicates and replays rejected. Then missing vs missed: a portal that misses a tag doesn't trigger a theft alarm if the seal is still reporting over radio. |
| 2:30–3:10 | 6 | The seal: four physical sensors plus an accelerometer, sleeps until something changes. Version A vs B. Clamp-on, no welding. Be honest: firmware is written, hardware is not yet built. |
| 3:10–3:40 | 7 | One pipeline: what the jury sees in the demo is the production path. Signed messages, append-only chain, role-based access, four-eyes approvals. |
| 3:40–4:20 | 9–10 | Prototype status: 18/18 scenarios automated, PostgreSQL and MQTT stack verified, simulation latency about 15 ms median. Costs: per-train and per-10,000-wagon estimates, break-even formula. |
| 4:20–5:00 | 11–12 | Path: yard trial (coverage map, staged attacks), one-route pilot with RPF for 3 months, Version B pre-compliance tests. The ask. |

## 5. Three-minute live demo script

**Setup before going on stage:**
- Backend and frontend running, demo database freshly reset (delete `backend/data`, restart).
- Two browser windows: the console as `control.op` on the IoT simulator, and the dashboard on a second screen. A phone with the officer app signed in as `rpf.sharma`.
- Sound on.

| Time | Action | What the jury sees | Line to say |
|---|---|---|---|
| 0:00 | Simulator: Install seal, Activate seal, Start journey | The rake turns green; the train moves on the map | "Sixteen wagons sealed, bound and armed. Each installation is a signed record." |
| 0:20 | Simulate normal movement | Results say NORMAL; no alert | "Running vibration is expected. No false alarm." |
| 0:35 | Select wagon 3: Simulate tampering (cut cable) | Wagon 3 turns red and pulses, the alarm sounds, a toast appears, an incident opens, an officer is assigned | "Cable cut. Critical alert with location, its accuracy, the nearest station and the assigned officer, in milliseconds." |
| 1:00 | Disconnect internet; wagon 6: Simulate unauthorized opening | The Guard unit panel shows a local alarm; the dashboard does not change | "We're in a tunnel. The Guard knows now; the control room can't yet." |
| 1:20 | Restore internet | Sync summary appears; wagon 6 turns red with "synced from offline storage" in its timeline | "Signed events delivered with their original time and place. Replays are rejected." |
| 1:40 | Wagon 8: Simulate seal removal; then Pass RFID checkpoint | Wagon 8 turns purple (missing); the other seals verify | "The portal didn't find wagon 8's tag, and its seal reported removal. That is a missing seal, not a missed read." |
| 2:05 | Phone: officer app, Alerts → Acknowledge → Add photo | The console alert flips to acknowledged; the photo is attached with a SHA-256 hash | "The RPF officer responds from the field. Evidence is fingerprinted." |
| 2:30 | Console: incident → Resolve → Download PDF; then Audit log → Verify integrity | PDF report; "chain intact" | "Report generated. Every step is in a hash-chained, append-only log." |
| 2:50 | Close | — | "That is the production code path, with virtual hardware." |

**If something fails:** say what happened and move on. Restore internet if a step looks frozen. Have screenshots of each step on a backup slide.

## 6. Hardware demonstration strategy

1. **With a Version A unit built:** mount the seal on a demo hasp (a door mock-up made of plywood and a steel strip) with a magnet on the door leaf. Cut the cable with side cutters on stage; the gateway buzzer sounds and the console alerts. Then open the door to show the reed switch, and lift the lid to show the enclosure tamper.
2. **Without hardware:** say so plainly. Show the simulator and `tools/device_emulator.py`, which signs messages exactly as the firmware does and posts them over HTTP. Show that a replay is rejected and a forged message is flagged.
3. **Never** present simulated numbers as hardware measurements. Keep the "Measured in simulation" and "Field targets" tables from `07_TESTING.md` on a backup slide.
4. Bring a spare 18650 cell, a USB power bank, a pre-flashed spare ESP32, and the console on a laptop with no internet dependency other than map tiles. Pre-load the map area, or accept a blank map.

## 7. Thirty expected jury questions

**Technical: sensing and detection**

1. **Can't a thief just cut the cable and replace the seal with a similar one?** Cutting opens the loop and raises an alarm immediately. A replacement seal cannot sign messages with the original device key, so its first message fails verification. At the next checkpoint its tag UID and cryptographic code don't match the assignment, which raises a "seal replaced" alarm.
2. **What if they bridge the cable before cutting it?** The loop has a resistor at the far end, measured by the ADC. A short or jumper reads outside the valid band and is reported as a cut.
3. **What about just opening the door without touching the seal?** The door has a reed switch and magnet. Opening while armed is a tamper event, judged by station geofence and authorization.
4. **Won't normal running vibration cause false alarms?** Vibration alone never raises a tamper alarm. While the train is moving it is classified as normal. Only handling-like vibration while stationary outside a station becomes "suspicious" (orange), and still not "tampered". The thresholds are placeholders until field data exists.
5. **How fast is detection?** The seal wakes on the switch change itself, not by polling. In simulation the server turns a signed event into an alert in about 15 ms median. The field target is under 30 s to the control room at p95 where there is coverage. That has not been measured yet.
6. **What if GPS is jammed or unavailable?** The seal has no GPS; the gateway does. Without a fix, alerts carry the last known position, its age and source, and the nearest station, marked as such. A sudden loss of fix across many trains in one area is itself a signal worth investigating.
7. **Can someone spoof the reed switch with a magnet?** Yes, a strong external magnet can hold a reed closed. Version B adds a magnetometer or Hall sensor option to detect field strength out of range. The cable loop and lid switch still independently detect the usual attack.

**Communication and power**

8. **Why LoRa and not 4G on every seal?** Steel wagons block signals, a SIM per wagon costs monthly fees and needs KYC, and 4G modems draw far more power. One gateway per rake shares those costs.
9. **Does LoRa work along a whole rake of steel wagons?** It is designed for kilometres in open terrain, but the steel and wagon gaps make it uncertain. That is the first thing the yard trial measures. The fallback is a gateway at each end (loco and brake van).
10. **What happens in tunnels?** Events are written to flash before transmission. The gateway queues them and alarms the Guard locally. Everything syncs on reconnection; duplicates are ignored and replays rejected.
11. **How long does the battery last?** All estimates:
    - about 10 days on an unmodified DevKit, enough for a demo;
    - about 9 months on a bare module with the low-power changes;
    - Version B has a 5-year design target; the arithmetic gives more, but we don't quote it.
    These have not been measured; the test plan profiles current first.
12. **Is 865–867 MHz legal to use?** It is a licence-exempt band in India for low-power devices. We will verify the current WPC notification and equipment requirements before the pilot.

**Security**

13. **How do you stop someone forging alerts or hiding real ones?** Each seal signs every message with its own key. The server rejects bad signatures (and treats them as a counterfeit alarm), replays and stale sequence numbers. Accepted events go into a hash-chained, append-only table.
14. **Could an insider delete the record of a tampering?** Database triggers block edits and deletes on the event and audit tables, and the hash chain exposes any change to past rows. The *Verify integrity* button checks both chains from the beginning.
15. **How are authorized openings controlled?** A Station Master or DSO approves a request; the requester cannot approve their own. The approval becomes a token bound to one seal, one station and a time window. The seal checks it with its own key, so it works offline.
16. **Why HMAC and not public-key signatures?** It is fast and hardware-accelerated on the ESP32, and supported by the ATECC608B secure element. Version B moves to ECDSA keys held in the secure element, with mutual-TLS MQTT. Passwords use PBKDF2-SHA512.
17. **What if a phone with the officer app is stolen?** Sessions expire, accounts can be deactivated immediately, and every action is logged with the user. Removing a seal still needs an approved authorization code.

**Operations**

18. **Who installs and arms the seal, and how long does it take?** The commercial or RPF staff who seal wagons today. Fit the clamp, loop the cable, close the door, tap or scan to bind it to the wagon, and it arms itself. It should take about as long as a conventional seal plus one scan; to be timed in the yard trial.
19. **What happens at the destination?** An approved de-sealing marks the opening as authorized. The seal is removed and goes to inspection, then back into service or retired.
20. **How does RPF receive alerts?** On the control-room console with an audible alarm, on the officer app, and by SMS or e-mail (simulated in the prototype). Unacknowledged alerts escalate automatically to the DSO and then the administrator.
21. **Does it replace manual inspection?** It reduces it to exceptions. Portals and phones verify seals at checkpoints, and staff inspect where the system flags a problem.
22. **What about parcel vans and containers?** The same seal fits a VPU or SLR door hasp. Containers need a door-bar or twist-lock mount, listed as a variant.

**Cost and scale**

23. **How much does it cost?** Estimates:
    - about ₹3,000 per Version A seal;
    - about ₹9,000 per Version B seal at volume;
    - about ₹45,000 per industrial gateway;
    - about ₹12.7 lakh capex for a 50-wagon train in a pilot batch.
24. **What does a fleet cost over five years?** For 10,000 wagons, about ₹18.7 crore total cost of ownership, or about ₹3,700 per wagon per year. That includes connectivity, maintenance and replacements. All estimates.
25. **What is the return on investment?** We don't claim a number. Break-even for 10,000 wagons needs about ₹3.7 crore a year of avoided losses, inspection effort and claims. The pilot measures those inputs; the system already records officer-entered losses and cargo verified intact.
26. **How does it scale nationally?** It is a horizontal backend on PostgreSQL. Gateways connect over MQTT, and divisions are added without redesign. The upper-bound nationwide estimate is in the cost document; the fleet size there still needs to be verified.

**Feasibility and honesty**

27. **What have you actually built?** The complete software: 16 console pages, the officer app, a simulator, analytics and reports, Docker deployment with PostgreSQL and MQTT, and reference firmware. Hardware is designed and costed, not yet built.
28. **What is the biggest risk?** Radio coverage across a full rake and enclosure survival under railway vibration and weather. Both are first in the test plan.
29. **Why would RDSO or a zonal railway adopt this?** It fits existing roles and processes and needs no structural modification. It is open source with data hosted in India. The approval path starts with a yard trial and a one-route pilot.
30. **How is this different from GPS container trackers?** Trackers say where a box is. RailRakshak says whether the seal is intact, who authorized an opening, and keeps evidence that can't be edited. It covers every wagon at the cost of one gateway per train.

## 8. Project poster content (A1, portrait)

- **Top band:** RailRakshak. *Smart Seals. Secure Cargo. Safer Railways.* Team and institution.
- **Left column, "The problem":** the three-step strip (cut → travels on → found late) and a five-row "today vs gap" table.
- **Centre, the main visual:** a large rake of wagons drawn as in the console, one wagon red with a callout: "Cable cut 14:05 · 4.2 km from Ramganj Mandi · ±12 m GNSS · RPF Kota assigned". Below it, the architecture strip.
- **Right column, "How it works":** four sensors, an offline lane with a tunnel icon, a checkpoint lane, and a mini lifecycle (install → arm → monitor → open or alarm → inspect → reuse).
- **Bottom left, "Built and tested":** 18/18 scenarios automated; PostgreSQL + MQTT stack verified; simulation latency about 15 ms median, labelled *simulation*.
- **Bottom centre, "Cost (estimates)":** ₹3,000 prototype seal; ₹9,000 industrial seal at volume; about ₹3,700 per wagon per year over 5 years for 10,000 wagons.
- **Bottom right, "Next":** yard trial → one-route pilot → Version B pre-compliance. QR code to the repository or demo video.
- **Footer:** "Prototype on synthetic data. Hardware figures are design estimates."
