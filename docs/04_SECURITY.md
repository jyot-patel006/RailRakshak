# RailRakshak — Security Architecture and Threat Model

> Every control below is labelled either **IMPLEMENTED** (working code in this repository, with file references) or
> **DESIGN-ONLY** (proposed for a controlled field pilot, not in the code). Reference firmware
> (`firmware/`) is written but **has not been compiled or flashed**, so firmware-side controls are marked
> **REFERENCE FW**.

---

## 1. Security goals

1. **Authenticity.** A message saying "seal RRS-A-0007 is intact" must really come from that seal.
2. **Freshness.** An old genuine message replayed later must not hide a theft or trigger a false alarm.
3. **Evidence integrity.** Tamper events and operator actions cannot be silently edited or deleted afterwards.
   This includes the history of seals that were later inspected and reused.
4. **Least privilege.** Each railway role can do only what its job needs. Openings require **two different people**.
5. **Fail-visible.** Losing GPS, network or a reader must show up as *uncertainty*, never as silent "all clear".

---

## 2. Cryptographic design decisions

### 2.1 Device message MAC: HMAC-SHA256 (IMPLEMENTED)

Every seal and gateway message is a JSON text `payload`, together with `sig = hex(HMAC-SHA256(device_key, payload))`.

- The server verifies the MAC over the **exact text** the device produced (`pipeline._ingest` step 1,
  `security.verify_hmac` uses `hmac.compare_digest`). Nothing is re-serialised, so a C++ firmware and a Python server
  cannot disagree about canonical JSON.
- Each device has its **own 256-bit key** (`devices.secret_hex`, generated with `os.urandom(32)` in
  `routes_ops.register_seal`). Compromising one seal does not compromise the others.

**Why HMAC-SHA256 and not digital signatures, for now?**

| Reason | Detail |
|---|---|
| Hardware acceleration | ESP32's mbedTLS uses the on-chip SHA accelerator. An HMAC over ~250 bytes costs microseconds and almost no energy, which matters for a battery seal that wakes for every event |
| Secure element support | The ATECC608B (planned for Version B) supports HMAC-SHA256 with keys that **never leave the chip**, as well as ECDSA P-256 |
| Simplicity for the prototype | Symmetric keys are easy to provision from the console ("Register seal" shows the key once) |

**Known trade-off.** With symmetric keys the server also holds every device key (`devices.secret_hex`, stored in plain
text in the prototype database). Anyone who reads that column could forge messages. That is acceptable for a student
prototype on synthetic data, **not** for a pilot.

### 2.2 Upgrade path (DESIGN-ONLY)

| Step | Change | Effect |
|---|---|---|
| 1 | **Version B: ATECC608B secure element.** The device key is generated inside the chip and locked. Firmware asks the chip to compute the MAC | The key can't be read out of a stolen seal by dumping flash |
| 2 | **ECDSA P-256 device signatures** (ATECC608B native). The server stores only the public key. The envelope gets `alg: "ES256"`, and `sig` becomes a DER/raw signature | Database theft no longer allows forging device messages |
| 3 | **Gateway countersignature.** The gateway signs `payload_hash + gw annotation + buffered` with its own key | The `gw` location and `buffered` flag become authenticated (today they are not; see T6/T10) |
| 4 | **Mutual-TLS MQTT.** Each gateway gets an X.509 client certificate (key in its secure element). Mosquitto/EMQX enforces per-gateway ACLs: publish only `railrakshak/<GW_ID>/events`, subscribe only `railrakshak/<GW_ID>/downlink` | A broker credential leak or rogue client can't inject traffic for other trains |
| 5 | **Server keys in an HSM / KMS** (`RR_JWT_SECRET`, `RR_RECORD_KEY`, authorization-token keys) | Insiders can't mint JWTs or authorization tokens |

### 2.3 Other cryptographic primitives in use

| Purpose | Primitive | Where | Status |
|---|---|---|---|
| User passwords | PBKDF2-HMAC-SHA512, 210,000 iterations, 16-byte random salt, constant-time compare | `security.hash_password / verify_password` | IMPLEMENTED |
| Sessions | JWT HS256, `exp` = `RR_JWT_TTL_MIN` (default 720 min), secret `RR_JWT_SECRET` | `security.create_token / decode_token` | IMPLEMENTED (dev default secret must be overridden) |
| NFC tag authentication | NTAG 424 DNA-style SUN: `cmac = HMAC-SHA256(tag_key, "seal_uid|counter")[:16]`, monotonic counter | `security.tag_cmac`, `checkpoint.verify_tag` | IMPLEMENTED (emulation; real NTAG 424 uses AES-128 CMAC) |
| Authorized opening token | `HMAC-SHA256(device_key, "code|seal_uid|valid_to_epoch")` | `services.approve_authorization`, `security.auth_message` | IMPLEMENTED (server). REFERENCE FW for the seal-side offline check (`seal_node.ino handleAuth()`) |
| Installation record | `HMAC-SHA256(RR_RECORD_KEY, canonical{seal, uid, wagon, train, by, at})` | `services.install_seal` → `seal_assignments.record_signature` | IMPLEMENTED |
| Event and audit chains | `hash = SHA-256(prev_hash + canonical(material))`, starting from `"GENESIS"` | `security.chain_hash`, `pipeline.append_event`, `common.audit` | IMPLEMENTED |
| Evidence files | SHA-256 of the uploaded bytes, stored in `investigation_records.evidence_sha256` | `routes_ops.upload_evidence` | IMPLEMENTED |

---

## 3. Threat model (STRIDE)

S = Spoofing, T = Tampering, R = Repudiation, I = Information disclosure, D = Denial of service,
E = Elevation of privilege.

| # | Threat | STRIDE | What the attacker does | Implemented controls | Residual risk / design-only controls |
|---|---|---|---|---|---|
| T1 | **Seal cut** | T | Cuts the seal cable to open the door | Conductive loop + **resistance-coded** ADC check (catches a jumper wire bypass) → `CABLE_CUT` (REFERENCE FW `seal_node.ino readMask()` and `setup()`). The rule engine sends `SEAL_CABLE_CUT` CRITICAL on an armed seal (`rules.evaluate`). The local alarm fires immediately (REFERENCE FW). The tamper latch is persisted in NVS | The coded-loop thresholds need bench calibration. If an attacker destroys the seal electronics before the cut, the seal goes silent and is caught by the `SEAL_COMM_LOST` worker rule and the checkpoint `MISSING` / `NOT_VERIFIED` result |
| T2 | **Seal replacement / counterfeit seal** | S | Removes the seal and fits a look-alike, either an unregistered unit or another registered seal | Counterfeit radio messages fail HMAC → `AUTH_FAILURE` event + `SEAL_AUTH_FAILURE` CRITICAL (`pipeline._ingest` step 1). At checkpoints, a different tag UID → `SEAL_MISMATCH` + `SEAL_REPLACED` CRITICAL and seal `TAMPERED` (`checkpoint.process_pass`). Removal itself trips the mount switch → `FORCED_REMOVAL` | A counterfeit that stays **silent on radio** is caught only at the next checkpoint. The radio `AUTH_FAILURE` path raises an alert but does **not** change the seal status (see §7) |
| T3 | **Cloned NFC tag** | S | Copies the UID onto a blank tag | The SUN-style CMAC depends on the secret `tag_key`. A UID-only clone fails → `AUTH_FAILED` + `SEAL_AUTH_FAILURE` CRITICAL (`checkpoint.verify_tag`) | Phones using Web NFC read only the UID. Those reads are recorded as `auth_ok = null` ("identity matches, not authenticated") and never count as cryptographic verification (`checkpoint.manual_verification`). Real NTAG 424 tags need AES-CMAC verification (DESIGN-ONLY) |
| T4 | **Replayed radio message** | S/T | Records a genuine "intact" heartbeat and re-transmits it later to mask a theft, or replays a tamper message to cause confusion | Every message carries a monotonic `seq` persisted in NVS (REFERENCE FW) or emulated flash (simulator). `ingest_ledger` has a **unique (device_id, seq)** constraint, so an exact replay → `duplicate` with no side effects. A lower seq on a live (non-buffered) message → `rejected` + audit `REPLAY_SUSPECTED` (`pipeline._ingest` step 2). Tested: `test_http_ingestion_and_auth`, simulator `resend_last` | The `buffered` flag that relaxes the stale-seq check sits **outside** the signature, so an on-path attacker can mark a captured-but-never-delivered message as buffered and deliver it late. This cannot reuse an already accepted seq. Fix: gateway countersignature (§2.2 step 3) |
| T5 | **Replayed NFC tap** | S | Records a valid SUN message (uid, ctr, cmac) and replays it at a checkpoint | The server stores `seals.tag_counter`. A tap with `ctr <= last` is rejected as "replayed tap" → `AUTH_FAILED` (`checkpoint.verify_tag`, setting `tag_replay_check=1`) | — |
| T6 | **GPS spoofing / jamming** | S/D | Jams GNSS to hide where a theft happened, or spoofs a false location (for example "inside station" to make an opening look harmless) | Every event and alert stores `location_source` (`GPS` / `GATEWAY_GPS` / `LAST_KNOWN` / `FIXED_READER` / `MOBILE_GPS`) and `accuracy_m`. Loss of fix falls back to last-known **with its age**, never to a fake fix (`pipeline.resolve_location`). `GPS_LOST` / `GPS_RESTORED` events are logged. An authorized opening is honoured only at the **station named in the authorization** (AUTH_UNLOCK check in `pipeline._ingest`) | The gateway annotation `gw` is **not authenticated** (it sits outside the seal MAC and the gateway doesn't sign it). DESIGN-ONLY: gateway countersignature, GNSS plausibility checks (speed/jump limits along the route), multi-constellation receivers with jamming detection, and cross-checking with checkpoint reads |
| T7 | **Insider unlocking** | E/R | A railway employee "authorizes" their own opening, or opens a door and claims it was authorized | **Four-eyes rule:** the requester cannot approve their own request (`routes_ops.decide`, HTTP 403). The exception is `admin`. Tokens are bound to `code + seal_uid + valid_to` and verified with the device key (**no passwords are stored on seals**). They are time-limited, auto-`EXPIRED` by the worker (`workers.expire_authorizations`) and marked `USED` on first valid unlock. Removing a seal from a wagon requires an approved authorization code unless the user holds `authorizations.approve`. Every step is in the hash-chained `audit_logs` | Gaps (see §7): admins are exempt from four-eyes; users with `authorizations.approve` can remove seals without a code; the simulator's `authorized_unlock` lets an approver approve their own request. DESIGN-ONLY: OTP/biometric step-up for approvers, approval only from users of the destination division |
| T8 | **Database tampering** | T/R | An insider with DB access edits or deletes a tamper event to cover up a theft | `tamper_events` and `audit_logs` are **append-only**: database triggers abort any UPDATE or DELETE on both SQLite and PostgreSQL (`db_init.py`). Each row is **hash-chained** to the previous one, so an edit made with the triggers dropped breaks the chain. `GET /api/integrity/verify` recomputes both chains end-to-end and reports `first_broken_id` (`routes_admin.verify_chains`). The chain write lock is held until commit, so the chain can't fork (`common.hold_chain_lock`). Tested: `test_full_scenarios` attempts an UPDATE and expects a DB error | A DBA can drop the triggers and **rewrite the entire chain** from the edit onwards. DESIGN-ONLY: periodically anchor the chain head (e.g. daily) in an external write-once store or a signed timestamp (RFC 3161), restrict DB superuser access, replicate to an independent audit DB. Other tables (alerts, incidents, seals) are mutable by design, and their changes are recorded in `audit_logs` |
| T9 | **Stolen officer phone** | S/E | Uses an RPF officer's logged-in phone to mark seals "intact" or acknowledge alerts | JWT expiry (default 12 h). An admin can deactivate the user (`PATCH /api/users/{id}`, `active=false`), and every request re-checks `user.active` (`security.current_user`). Each verification is attributed to a user and placed in the chain. A phone "INTACT" verdict cannot clear a `TAMPERED` seal (sticky status in `pipeline._ingest`) | JWTs can't be revoked individually. Deactivating the user is the kill switch. DESIGN-ONLY: short-lived access + refresh tokens, device binding, app PIN/biometric, MDM remote wipe |
| T10 | **MQTT broker compromise** | S/T/D | Takes over the broker and injects, drops or reorders messages | **Every message is verified by its device HMAC regardless of transport** (`mqtt_bridge.py` docstring and `pipeline.ingest`). Injected forgeries are flagged, not trusted. Replays are de-duplicated. Dropped seal messages show up as silent seals (`SEAL_COMM_LOST`). The bridge supports username/password and TLS with certificate verification (`RR_MQTT_USER/PASS`, `RR_MQTT_TLS=1`) | A compromised broker can **suppress** traffic (DoS) or alter the unauthenticated `gw` / `buffered` fields. DESIGN-ONLY: mTLS, per-gateway ACLs, a gateway countersignature, and alerting on silent gateways (today the gateway going offline only flips the status) |
| T11 | Forged-message flooding | D | Sends masses of badly signed messages claiming a real device ID | Alerts are de-duplicated per seal per 10-minute window (`alerting.raise_alert`) | Each bad message still appends an `AUTH_FAILURE` row to the append-only chain (unbounded growth), and ingest endpoints have no rate limiting. DESIGN-ONLY: rate limits per source IP and gateway, and collapsing repeated failures into one counted event |
| T12 | Credential stuffing / brute force | S | Guesses passwords at `/api/auth/login` | PBKDF2 at 210k iterations makes each guess expensive. Failed logins are audited (`LOGIN_FAILED` with IP). A password policy (≥10 chars, upper, lower, digit) applies to created and changed passwords | No lockout or rate limit yet (DESIGN-ONLY). Demo users share the password `RR_DEMO_PASSWORD` (default `Rail@2026`), so change it for any shared demo |

---

## 4. Controls: implemented vs proposed for a field pilot

| Control | Status | Notes / file |
|---|---|---|
| Per-device HMAC-SHA256 message authentication | **IMPLEMENTED** | `pipeline.py`, `security.py`. REFERENCE FW `hmacHex()` in both firmware files |
| Replay / duplicate protection (`ingest_ledger` unique `(device_id, seq)`) | **IMPLEMENTED** | `models.IngestLedger`, `pipeline._ingest` step 2 |
| Persistent sequence counter and tamper latch across reboots | **IMPLEMENTED** (simulator flash). **REFERENCE FW** (NVS) | `simulator.Flash`, `seal_node.ino nextSeq()` and the NVS `latched` flag |
| Write-ahead event log on device, idempotent resync | **IMPLEMENTED** (simulated). **REFERENCE FW** | `simulator._send`, `seal_node.ino emit()`, gateway `/q.log` |
| Append-only DB triggers on `tamper_events`, `audit_logs` | **IMPLEMENTED** | `db_init.py` (SQLite and PostgreSQL variants) |
| Hash-chained events and audit log + verification endpoint | **IMPLEMENTED** | `pipeline.append_event`, `common.audit`, `GET /api/integrity/verify` |
| Signed installation records | **IMPLEMENTED** | `seal_assignments.record_signature` |
| Offline-verifiable authorization tokens + four-eyes approval + expiry | **IMPLEMENTED** (server). **REFERENCE FW** (seal check) | `services.py`, `routes_ops.decide`, `workers.expire_authorizations` |
| RBAC: 7 roles, permission checks on every endpoint | **IMPLEMENTED** | `security.ROLE_DEFS`, `require()` |
| PBKDF2-SHA512 passwords, JWT sessions | **IMPLEMENTED** | `security.py` |
| Evidence SHA-256 fingerprinting, path-traversal guard on download | **IMPLEMENTED** | `routes_ops.upload_evidence / get_evidence` |
| `simulated` flag on every synthetic row | **IMPLEMENTED** | All event, alert and incident tables |
| ESP32 **Secure Boot v2** (RSA-PSS or ECDSA signed bootloader + app) | **DESIGN-ONLY** | Burn eFuses at manufacturing. Stops a thief from flashing modified firmware that never reports tampering |
| ESP32 **flash encryption** (AES-XTS, key in eFuse) | **DESIGN-ONLY** | Protects the device key (Version A keeps it in `config.h` → flash), the event log and NVS from being read off a stolen seal |
| **Signed OTA updates** (Ed25519 or ECDSA P-256 over the image hash) | **DESIGN-ONLY** | `firmware_releases` has `sha256` and `signature` columns. The seeded rows are *placeholders* (`"ed25519:" + random hex`), and the maintenance endpoint only checks that a release row exists for the hardware version. No signature verification and no OTA transport is implemented |
| Secure element (ATECC608B) for device keys and ECDSA | **DESIGN-ONLY** (Version B) | §2.2 |
| Key management: HSM/KMS for `RR_JWT_SECRET`, `RR_RECORD_KEY`, device keys | **DESIGN-ONLY** | Today: environment variables with **dev-only defaults** (`config.JWT_SECRET`, `config.RECORD_SIGNING_KEY`). Device keys are stored in plain text in the DB |
| **Key rotation** | **DESIGN-ONLY** | Proposal: `devices.key_version` + overlapping validity. Rotate device keys via a signed downlink at depot inspection. Rotate JWT secrets with a `kid` header. Rotating `RR_RECORD_KEY` must keep old keys for verifying historical records |
| TLS on HTTPS endpoints | **DESIGN-ONLY** | Terminate at nginx (03_ARCHITECTURE.md §12). The dev server is plain HTTP |
| TLS for MQTT | **IMPLEMENTED** (client option `RR_MQTT_TLS=1`) | `mqtt_bridge.start_mqtt`. The gateway firmware uses plain 1883 (`gw_config.h`). `TinyGsmClientSecure` + 8883 is DESIGN-ONLY |
| **mTLS** MQTT with per-gateway certificates and ACLs | **DESIGN-ONLY** | §2.2 step 4 |
| Login rate limiting / lockout, ingest rate limiting | **DESIGN-ONLY** | T11, T12 |
| External anchoring of hash-chain heads | **DESIGN-ONLY** | T8 |

---

## 5. Tamper history survives authorized reset and reuse

A tampered seal can go back into service after inspection, but **what happened to it is never erased**. This is how the
code guarantees it:

1. **The tamper events themselves are immutable.** Every tamper, authorized and checkpoint event for the seal is a row
   in `tamper_events` (with `seal_id`, `wagon_id`, `train_id`). The triggers in `db_init.py` make UPDATE and DELETE fail,
   and the hash chain makes a silent rewrite detectable.
2. **Removal closes the assignment, it doesn't delete it.** `services.remove_seal` sets `seal_assignments.active = false`
   and records `removed_at`, `removed_by_id`, `removal_reason` and the `authorization_id` used. The row and its
   `record_signature` stay, so the wagon's page still lists every seal ever fitted (`GET /api/wagons/{id}` →
   `assignments`). If the seal was latched, the removal reason says "(tamper history on record)", and the audit entry
   `SEAL_REMOVED` stores `tamper_latched`.
3. **Inspection clears the current state only.** `services.inspect_seal` (allowed only from `INSPECTION`) writes a
   `maintenance_records` row. If the seal was latched, the note says *"prior tamper latch cleared after inspection"*.
   The function then sets `status = AVAILABLE`, `tamper_latched = false` and `reuse_count + 1`, and writes audit
   `SEAL_INSPECTED`. A seal that fails inspection or exceeds `max_reuse_cycles` (default 200) is `RETIRED`.
4. **Alerts and incidents stay.** The alerts and incidents raised against the seal keep their `seal_id` and are not
   modified by the reuse workflow.
5. **History is visible after reuse.** `GET /api/seals/{id}` returns `tamper_history: true` whenever any TAMPER-class
   event exists for that seal (`routes_ops.get_seal`), plus its full assignment and maintenance history. The scenario
   test asserts this after a cut → complete journey → inspect → AVAILABLE cycle (`test_full_scenarios`, step S18).
6. **On the device (REFERENCE FW).** The NVS tamper latch survives reboots and battery swaps and is reported in every
   `BOOT` message. A `BOOT` with `tamper_latched=true` is classified TAMPER. The firmware has **no command yet** to clear
   the latch after inspection (§7).

---

## 6. Role-based access control

Seven roles, defined in `security.ROLE_DEFS` and seeded into `roles.permissions`:

| Permission | admin | dso | rpf | station_master | guard | maintenance | control_room |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| `view` | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| `alerts.ack` | ✔ | ✔ | ✔ | | ✔ | | ✔ |
| `alerts.assign` | ✔ | ✔ | | | | | ✔ |
| `incidents.manage` | ✔ | ✔ | ✔ | | | | ✔ |
| `authorizations.request` | ✔ | ✔ | ✔ | ✔ | | | |
| `authorizations.approve` | ✔ | ✔ | | ✔ | | | |
| `seals.install` / `seals.remove` | ✔ | ✔ | ✔ | ✔ | | | |
| `seals.manage` | ✔ | ✔ | | | | ✔ | |
| `seals.inspect` | ✔ | | | | | ✔ | |
| `checkpoint.verify` | ✔ | ✔ | ✔ | ✔ | ✔ | | ✔ |
| `devices.view` | ✔ | ✔ | ✔ | ✔ | | ✔ | ✔ |
| `devices.manage`, `firmware` | ✔ | | | | | ✔ | |
| `reports` | ✔ | ✔ | | | | ✔ | ✔ |
| `analytics` | ✔ | ✔ | | | | | ✔ |
| `simulator` | ✔ | ✔ | | | | | ✔ |
| `users.view` | ✔ | ✔ | | | | | |
| `audit.view` | ✔ | ✔ | | | | | |
| `users.manage`, `settings.manage` | ✔ (only via `*`) | | | | | | |

Device ingestion endpoints (`/api/ingest/*`) take **no user session**. They are authenticated per message by the device
HMAC. `seals.inspect` is granted but not checked by any endpoint: `POST /api/seals/{id}/inspect` requires
`seals.manage`.

---

## 7. Security findings from the code review, and their status

These came out of the documentation review. Most have since been fixed in code; the Status column says which, and open items stay on the pilot hardening backlog.

| # | Finding | Location | Suggested fix | Status |
|---|---|---|---|---|
| F1 | Admins are exempt from the four-eyes rule | `routes_ops.decide` | Apply four-eyes to all roles, or require a second admin | **Fixed:** the four-eyes rule applies to every role (`routes_ops.decide`); test `test_authorization_rules` |
| F2 | Users with `authorizations.approve` (DSO, Station Master) can remove a seal with **no** authorization code | `routes_ops.remove` | Always require an APPROVED authorization approved by someone else | **Fixed:** removal always needs an APPROVED, unexpired authorization, and each authorization removes at most one seal. Journey completion de-seals the whole rake through `services.complete_journey` |
| F3 | The simulator's `authorized_unlock` creates and approves the authorization as the **same user** when that user can approve, bypassing four-eyes | `simulator._do`, action `authorized_unlock` | Demo-only path. Label it, or approve as a second seeded user | **Fixed:** the simulator picks a different user with approval rights (not the requester and not admin), named in the audit log |
| F4 | Rejecting an authorization does not check that it is still `PENDING`, so an APPROVED or USED one can be flipped to REJECTED | `routes_ops.decide` (reject branch) | Allow rejection only from PENDING | **Fixed:** rejection is allowed only from PENDING |
| F5 | An `AUTH_FAILURE` (bad MAC) raises a CRITICAL alert but does not change the seal status or latch, so the wagon stays green on the map | `pipeline._ingest` step 1 | Mark the seal SUSPICIOUS (not TAMPERED, to resist DoS) | **Fixed:** the seal is marked SUSPICIOUS (orange). Repeat bad-MAC frames within 60 s are counted on the existing alert instead of appended to the chain (flood control) |
| F6 | The authorization token is compared with `==` instead of a constant-time compare (server and firmware) | `pipeline._ingest` (AUTH_UNLOCK check), `seal_node.ino handleAuth()` | `hmac.compare_digest` / constant-time memcmp | **Fixed:** `hmac.compare_digest` on the server; `ctEqual()` in the firmware |
| F7 | `buffered` and `gw` sit outside every signature | `pipeline._ingest`, gateway `enqueue()` / `gwAnnotation()` | Gateway countersignature | Open: Version B gateway countersignature (see `03_ARCHITECTURE.md` §15 item 5) |
| F8 | Device keys are stored in plain text and returned once by `POST /api/seals` | `routes_ops.register_seal` | Encrypt at rest (KMS) or switch to ECDSA public keys | Open: KMS or ECDSA (Version B) |
| F9 | WebSocket `/ws` checks only the JWT signature: no active-user or permission check. The token travels in the query string (it may appear in proxy logs) | `main.ws` | Check `user.active` and `view`. Use a short-lived WS ticket | **Partly fixed:** `/ws` now checks the user exists, is active and has `view`. The token is still passed in the query string; a short-lived WebSocket ticket is pilot work |
| F10 | `GET /api/incidents/{id}/report.pdf` (permission `view`) has a side effect: it moves a RESOLVED incident to REPORTED | `routes_analytics.incident_report` | Make it a POST requiring `incidents.manage` | **Fixed:** only users with `incidents.manage` advance the workflow; viewers can download without changing state |
| F11 | Some live-bus messages are published **before** the transaction commits (`raise_alert`, checkpoint events, worker), so a rolled-back alert could briefly appear on dashboards | `alerting.raise_alert`, `checkpoint.process_pass`, `workers.check_offline` / `escalate` | Collect publishes and emit them after commit, as `pipeline.ingest` already does | **Fixed:** `common.publish` / `after_commit` defer messages until commit and drop them on rollback |
| F12 | Downlinks exist for `ARM` and `AUTH` (`mqtt_bridge.send_downlink`), but the `ARM:<device>` frame is **unauthenticated**, so anyone with an 868 MHz radio can send it. There is still no latch-clear / `DISARM` downlink, so a seal's NVS tamper latch and `armed` flag are never reset after inspection on real hardware | `mqtt_bridge.send_downlink`, `services.install_seal`, `seal_node.ino loraSend()` | MAC every downlink with the device key and a counter. Add a signed `DISARM`/`RESET` frame issued by `inspect_seal` | **Fixed:** ARM and CLEAR are HMAC-signed with an epoch (replay-checked on the seal). CLEAR is issued by `inspect_seal` and resets the NVS latch and arm state |
| F13 | The seal firmware's `emit()` consumes a sequence number and then silently drops any frame over 255 bytes, **before** the write-ahead log, so the event leaves no trace on the device | `seal_node.ino emit()` | Check the length before `nextSeq()`, and log an oversize marker event instead | **Fixed:** length is checked before the sequence number is committed; an oversize event is resent without its extras |
