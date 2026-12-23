# MamaShield Backend — Requirements Specification

- **Feature name**: `mamashield_backend`
- **Status**: Draft v0.1 — pending user review
- **Scope**: Laptop / GitHub Python backend for the MamaShield offline pre-eclampsia screening kit (embedded firmware excluded, same repository)

---

# 1. Component Positioning

## 1.1 Core Responsibility

This component is responsible for capturing pre-eclampsia screening encounters offline, assigning a GREEN/AMBER/RED triage decision with the exact clinical reason, producing an encrypted anonymous referral QR slip, syncing encounters to Huawei Cloud when signal returns, and presenting decrypted structured records to referral doctors — enabling safe triage and referral in rural Nigerian health centres without reliable power or internet.

## 1.2 Core Inputs

1. **Health worker entry (offline CLI)**: pregnancy history, the four warning symptoms (severe headache, blurred vision, upper abdominal pain, swelling of face/hands), two blood-pressure readings, pulse, SpO2, and urine dipstick protein grade (Negative/Trace/1+/2+/3+).
2. **Doctor platform input**: signup/login credentials; a scanned or uploaded `referral_qr.png` image.
3. **Sync trigger**: connectivity-restored signal from the PHC laptop, carrying queued visit records.
4. **ML training input**: a folder of labeled urine-strip photographs (one label per protein grade class).

## 1.3 Core Outputs

1. **Triage decision**: GREEN/AMBER/RED with the exact clinical reason(s), shown to the health worker immediately after input.
2. **Referral slip**: `referral_qr.png` containing the encrypted structured visit record, plus the anonymous emergency header line (e.g., `BP: 145/95 | Protein: 2+ | RED`).
3. **Structured referral record**: displayed to the doctor on the web platform after QR decryption.
4. **Synced visit records**: persisted to the cloud database (GaussDB), together with platform user accounts.
5. **Strip classifier artifacts**: trained prototype model and evaluation metrics (pre-deployment, not for live clinical use).

## 1.4 Responsibility Boundaries

- **Not responsible for firmware or sensors**: microcontroller code, BP/SpO2/pulse measurement hardware, and dipstick chemistry belong to the embedded engineer (same repository, separate scope).
- **Not responsible for measurement truth**: the component consumes values as entered by the health worker; it cannot verify device accuracy.
- **Not a diagnostic device**: the component is a screening and triage aid; it does not diagnose, prescribe, admit, or manage treatment, and it is not a hospital EMR.
- **No patient identity management**: names, phone numbers, and addresses are never collected, stored, or transmitted — patients are identified only by an anonymous patient ID.
- **No patient-facing channels**: SMS/voice alerts, ambulance dispatch, and patient apps are out of scope.
- **No live ML triage**: the strip classifier prototype shall not influence live triage decisions until clinically validated (see 5.6).

---

# 2. Domain Terminology

**Visit**
: One screening encounter between a health worker and an identified pregnancy at a facility, containing history, symptoms, vitals, urine protein grade, and the resulting triage decision.

**Triage Level**
: The GREEN/AMBER/RED outcome assigned to a visit, where RED means emergency referral, AMBER means urgent review, and GREEN means routine care.

**Warning Symptom**
: Any of the four pre-eclampsia danger signs recorded at screening: severe headache, blurred vision, upper abdominal pain, or swelling of face/hands.

**Danger Sign**
: A warning symptom that, by protocol, forces at least AMBER on its own (severe headache, face/hand swelling) or RED (blurred vision, upper abdominal pain).
: Note: Classification thresholds are proposed defaults and must be clinically validated before field use (see 5.1.1).

**Urine Protein Grade**
: The dipstick reading from one dipped strip, taking exactly one value from Negative, Trace, 1+, 2+, or 3+.

**Emergency Header**
: The anonymous human-readable line printed on the referral slip, in the exact format `BP: 145/95 | Protein: 2+ | RED`, readable without any device.
: Note: Contains no personally identifying information.

**Referral QR**
: The `referral_qr.png` image whose payload is the encrypted JSON of the full visit record.
: Note: Decryptable only by the doctor platform.

**Anonymous Patient ID**
: A pseudonymous code (no name, phone, or address) that links multiple visits for the same pregnancy so rising-BP trends can be computed.

**Rising BP Trend**
: A clinically significant blood-pressure increase between visits for the same Anonymous Patient ID (proposed: systolic ≥ +15 mmHg or diastolic ≥ +10 mmHg versus the most recent previous visit).

**Severe Hypertension**
: A blood pressure at or above 160 mmHg systolic or 110 mmHg diastolic (proposed threshold, pending clinical validation).

**Sync Queue**
: Visit records saved locally on the PHC laptop that are waiting to be pushed to the cloud when connectivity returns.

---

# 3. Roles and Boundaries

## 3.1 Core Roles

- **Health Worker (Primary Health Centre)**: operates the offline CLI; enters history, symptoms, and vitals; receives the triage decision and reasons; prints the referral slip; syncs queued visits when signal returns.
- **Referral Hospital Doctor**: signs up and logs in on the web platform; scans the patient's referral QR; reads the structured record and triage reasons to act on the referral.
- **State Health Officer**: oversight role; views anonymized aggregate screening statistics (Stage 2 — TBD, see 5.7).
- **Project Developer / ML Engineer (project team)**: runs the strip-classifier training script with labeled strip photos and evaluates the exported prototype model.

## 3.2 External Systems

- **Huawei Cloud — GaussDB**: stores synced visit records, scanned referral records, and platform user accounts; queried by the doctor platform.
- **ModelArts / MindSpore Lite (Stage 2)**: future deployment and conversion target for the trained strip classifier.
- **Embedded firmware (same repository)**: the microcontroller code pushed by the embedded engineer; no runtime dependency on this component.

## 3.3 Interaction Context

```plantuml
@startuml
actor "Health Worker\n(PHC, offline)" as HW
actor "Referral Doctor\n(hospital)" as DR
actor "State Health Officer\n(Stage 2, TBD)" as SHO
actor "Developer / ML Engineer" as DEV

rectangle "MamaShield Backend\n(offline triage CLI + QR engine\n+ ML prototype + doctor platform)" as MS

database "Huawei Cloud\nGaussDB" as DB
cloud "ModelArts /\nMindSpore Lite (Stage 2)" as MA

HW --> MS : enter history, symptoms, BP x2,\npulse, SpO2, urine protein
MS --> HW : GREEN/AMBER/RED + reasons\n+ referral_qr.png slip
HW --> MS : push queued visits\nwhen signal returns
DR --> MS : signup / login,\nscan referral_qr.png
MS --> DR : structured referral record
SHO --> MS : view anonymized aggregates (TBD)
DEV --> MS : labeled strip photos
MS --> MA : export prototype classifier (Stage 2)
MS --> DB : persist visits, accounts,\nscanned records
@enduml
```

---

# 4. DFX Constraints

## 4.1 Performance

1. The triage decision shall be computed and displayed within 2 seconds of complete input on a low-spec laptop.
2. `referral_qr.png` shall be generated within 5 seconds of a triage decision.
3. On the doctor platform, scan-to-record-display shall complete within 3 seconds for a valid QR on a typical hospital connection.
4. Login/signup responses shall return within 3 seconds on 3G-class connectivity.

## 4.2 Reliability

1. Triage, local persistence, and slip generation shall operate with 100% offline capability — no network dependency whatsoever.
2. A sudden power loss shall never lose a saved visit: the visit shall be durably committed locally before the slip is generated.
3. Sync shall be idempotent — re-running sync after a partial failure shall not create duplicate records.
4. Cloud platform availability target: TBD (Stage 1 hackathon: best effort; production target to be defined).

## 4.3 Security

1. The QR payload shall be protected with authenticated encryption; tampered or forged QRs shall be rejected in full, never partially displayed.
2. Platform passwords shall be stored only as salted hashes; plaintext passwords shall never be stored or logged.
3. No personally identifying information shall appear in QR payloads, the local store, the cloud database, or logs.
4. Every login and every QR scan shall be audit-logged with actor, timestamp, and visit reference.
5. Encryption key management approach: TBD (to be resolved in the design phase).

## 4.4 Maintainability

1. All backend components shall live in one repository as separated packages (triage rules, QR engine, ML prototype, cloud platform).
2. Every triage rule shall be unit-testable with tabulated input/expected-output cases.
3. All components shall emit structured logs with a consistent format.

## 4.5 Compatibility

1. Runtime shall support Python 3.10+ on Windows and Linux laptops, with no GPU required for triage/QR/sync.
2. The exported strip classifier shall be convertible to ModelArts / MindSpore Lite (Stage 2).
3. `referral_qr.png` shall be scannable by standard laptop webcams and phone cameras.
4. The cloud platform shall run on Huawei Cloud with GaussDB (Stage 1 bonus scope).

---

# 5. Core Capabilities

## 5.1 Offline Triage Assessment (Health Worker CLI)

### 5.1.1 Business Rules

1. **Mandatory complete capture**: The system shall require, for every visit: facility, anonymous patient ID, gestational age, the history flags, all four warning symptoms, two BP readings, pulse, SpO2, and a urine protein grade.
   a. Acceptance criteria: When any mandatory field is missing or blank at entry → the system shall re-prompt for that field and shall not proceed until a valid value is entered.
2. **Input range validation**: The system shall accept only: systolic 50–300 mmHg, diastolic 30–200 mmHg, pulse 20–250 bpm, SpO2 50–100%, gestational age 4–42 weeks, and urine protein from the fixed grade set (Negative/Trace/1+/2+/3+).
   a. Acceptance criteria: When a value outside its range is entered → the system shall reject it, state the valid range, and re-prompt.
3. **Two BP readings, conservative classification**: The system shall classify BP using the worse (higher) of the two readings.
   a. Acceptance criteria: When the two readings differ → the system shall classify on the higher reading.
   b. Acceptance criteria: When the two systolic readings differ by more than 10 mmHg (or the two diastolic readings by more than 10 mmHg) → the system shall display a measurement-quality warning but shall still proceed with classification.
4. **RED rules (emergency referral)**: The system shall assign RED when any one of the following fires:
   - R1 — Severe hypertension: higher reading systolic ≥160 or diastolic ≥110.
   - R2 — Blurred vision present.
   - R3 — Upper abdominal pain present.
   - R4 — Severe headache with urine protein ≥1+ (threshold pending clinical validation).
   - R5 — SpO2 below 90%.
   - R6 — Urine protein 3+.
   a. Acceptance criteria: When any RED rule fires → the system shall assign RED and list every fired rule as a reason.
5. **AMBER rules (urgent review)**: When no RED rule fires, the system shall assign AMBER when any one of the following fires:
   - A1 — Mild–moderate hypertension: higher reading systolic 140–159 or diastolic 90–109.
   - A2 — Urine protein 1+ or 2+.
   - A3 — Severe headache without qualifying proteinuria.
   - A4 — Swelling of face/hands.
   - A5 — Rising BP trend (rule 7).
   - A6 — SpO2 90–94%.
   - A7 — History flag: previous pre-eclampsia.
   a. Acceptance criteria: When any AMBER rule fires and no RED rule fires → the system shall assign AMBER and list every fired rule as a reason.
6. **GREEN rule (routine care)**: The system shall assign GREEN only when all of the following hold: higher reading systolic <140 and diastolic <90, no warning symptom, urine protein Negative or Trace, SpO2 ≥95%, no rising BP trend, and no previous-pre-eclampsia history flag.
   a. Acceptance criteria: When all GREEN conditions hold → the system shall assign GREEN with the reason "All parameters within routine range".
7. **Rising BP trend**: The system shall compare the current BP (higher reading) with the most recent previous visit for the same anonymous patient ID.
   a. Acceptance criteria: When systolic rises ≥15 mmHg or diastolic rises ≥10 mmHg versus the previous visit → the system shall add the reason "Rising BP trend" and assign at least AMBER.
   b. Acceptance criteria: When it is the patient's first visit → the system shall skip the trend rule and note "First visit — no trend data" on the record.
8. **Highest severity wins, all reasons listed**: The system shall assign the most severe triggered level and list every fired reason across all levels.
   a. Acceptance criteria: When rules at multiple levels fire simultaneously → the system shall assign the most severe level and display the complete reason list.
9. **Exact clinical reason**: Every decision shall include a machine-readable reason code and a human-readable sentence containing the actual values, e.g., "RED — Severe hypertension: BP 165/108 (threshold ≥160/110)".
   a. Acceptance criteria: When a decision is displayed → each reason shall name the rule and show the triggering values.
10. **Persist before print**: The system shall durably save the visit locally before generating the referral slip.
    a. Acceptance criteria: When the local save fails → the system shall not generate the slip and shall show an error.
11. **Visit history lookup**: The system shall let the health worker view prior visits (BP series, levels, dates) for a given anonymous patient ID.
    a. Acceptance criteria: When the health worker requests history for an anonymous patient ID with prior visits → the system shall list them in chronological order; When no prior visit exists → the system shall show "No previous visits".
12. **Prohibition — no GREEN with warning symptoms**: The system shall never output GREEN when any warning symptom is present.
    a. Acceptance criteria: When any of the four warning symptoms is flagged → the output level shall be AMBER or RED, never GREEN.
13. **Prohibition — no manual override**: The system shall not allow the health worker to change the computed triage level.
    a. Acceptance criteria: When the triage decision is displayed → no input shall alter the assigned level or its reasons.

> **Clinical validation note**: All numeric thresholds above are proposed defaults based on standard pre-eclampsia guidance (WHO/Nigeria protocols) and must be reviewed and signed off by a qualified clinician before field deployment.

### 5.1.2 Interaction Flow

```plantuml
@startuml
actor "Health Worker" as HW
participant "MamaShield Backend\n(offline triage CLI)" as MS
HW -> MS : enter history, symptoms,\nBP x2, pulse, SpO2, urine protein
MS --> HW : validation / re-prompts (if any)
MS --> MS : compute triage level + reasons\n(incl. rising BP trend vs prior visits)
MS --> HW : GREEN/AMBER/RED with exact clinical reasons
MS --> HW : referral_qr.png saved\n+ emergency header on slip
@enduml
```

### 5.1.3 Exception Scenarios

1. **Out-of-range input**
   a. Trigger condition: A vital or field outside its valid range is entered.
   b. System behavior: The value is rejected; the valid range is stated; the field is re-prompted.
   c. User perception: "Invalid value — systolic must be between 50 and 300 mmHg."
2. **Inconsistent BP readings**
   a. Trigger condition: The two systolic (or diastolic) readings differ by more than 10 mmHg.
   b. System behavior: A measurement-quality warning is shown; classification proceeds on the higher reading.
   c. User perception: "Warning: readings differ by more than 10 mmHg — consider re-measuring. Triage used the higher reading."
3. **Local storage write failure**
   a. Trigger condition: The visit cannot be saved locally (disk error/full).
   b. System behavior: The visit is not saved; no slip is generated; the error is logged.
   c. User perception: "Could not save the visit — no slip printed. Free up space and retry."
4. **First visit (no trend data)**
   a. Trigger condition: The anonymous patient ID has no prior visit.
   b. System behavior: The trend rule is skipped; the record is annotated.
   c. User perception: Triage result shown with note "First visit — no trend data".
5. **Power loss mid-entry**
   a. Trigger condition: Power is lost before the visit is saved.
   b. System behavior: The unsaved entry is lost; all previously saved visits remain intact.
   c. User perception: On restart, prior visits are available; the interrupted entry must be re-entered.

## 5.2 Referral Slip & QR Generation

### 5.2.1 Business Rules

1. **Payload completeness**: The QR payload shall contain the full structured visit record as JSON: schema version, visit ID, anonymous patient ID, facility, visit timestamp, both BP readings, pulse, SpO2, urine protein grade, the four symptom flags, history flags, triage level, the ordered reason list, and the trend note.
   a. Acceptance criteria: When a QR is generated → the payload shall contain every listed field of the visit.
2. **Anonymity (hard constraint)**: The payload shall contain no personally identifying information.
   a. Acceptance criteria: When any personally identifying field would be included → generation shall fail with an error.
3. **Authenticated encryption**: The payload shall be encrypted with authenticated encryption using a platform-shared key; only the doctor platform shall be able to decrypt it.
   a. Acceptance criteria: When a QR is generated → its raw payload shall be unreadable without the key.
   b. Acceptance criteria: When decrypted with the correct key → the exact structured record shall be returned with integrity verified.
4. **Emergency header**: The slip shall carry the plain-text anonymous header in the exact format `BP: <systolic>/<diastolic> | Protein: <grade> | <LEVEL>`.
   a. Acceptance criteria: When a RED visit has BP 145/95 and protein 2+ → the header shall read exactly `BP: 145/95 | Protein: 2+ | RED`.
5. **File output**: The slip shall be saved as `referral_qr.png` (naming/versioning for multiple slips in one session: TBD).
   a. Acceptance criteria: When slip generation completes → `referral_qr.png` shall exist and be scannable by a standard camera.
6. **Prohibition — no identifying text on the slip**: The slip shall not carry any patient-identifying text.
   a. Acceptance criteria: When a slip is printed → it shall contain only the QR, the emergency header, and non-identifying metadata (facility, date, visit ID).

### 5.2.2 Interaction Flow

```plantuml
@startuml
participant "MamaShield Backend\n(offline CLI)" as MS
actor "Health Worker" as HW
MS -> MS : pack visit record as JSON
MS -> MS : encrypt payload (authenticated encryption)
MS -> MS : compose slip (QR + emergency header)
MS --> HW : referral_qr.png saved, ready to print
@enduml
```

### 5.2.3 Exception Scenarios

1. **Encryption failure**
   a. Trigger condition: The encryption step fails (e.g., key unavailable).
   b. System behavior: No file is written; the visit remains saved locally; the error is logged.
   c. User perception: "Slip generation failed — the visit is saved; retry printing."
2. **Disk full**
   a. Trigger condition: The PNG cannot be written.
   b. System behavior: The visit stays saved; the worker may retry after freeing space.
   c. User perception: "Not enough disk space to save the slip."
3. **Oversized payload**
   a. Trigger condition: The encrypted payload exceeds a scannable QR capacity.
   b. System behavior: Generation fails with a specific error (payload-size guard).
   c. User perception: "Referral payload too large — contact support." (Mitigation to be defined in design.)

## 5.3 Doctor Account Signup & Login

### 5.3.1 Business Rules

1. **Signup**: The platform shall create a doctor account from a valid email and a password of at least 8 characters.
   a. Acceptance criteria: When a valid signup is submitted → the account shall be created and the password stored only as a salted hash.
   b. Acceptance criteria: When the email is already registered → the platform shall show "Email already registered" and shall not create a duplicate account.
2. **Login required (auth gate)**: All scan and record views shall require an authenticated session.
   a. Acceptance criteria: When an unauthenticated user opens the scan page → the platform shall redirect to the login page.
3. **Credential check**: The platform shall verify credentials and return a generic failure on mismatch.
   a. Acceptance criteria: When the email or password is wrong → the platform shall show "Invalid email or password" without revealing which field failed.
4. **Roles**: Accounts shall carry a role of doctor (scan/view) or state officer (aggregate view, Stage 2 TBD). Admin role: TBD.
   a. Acceptance criteria: Where a state-officer role is provisioned → it shall not grant QR-scan rights beyond viewing anonymized aggregates.
5. **Audit**: The platform shall log every login and logout with actor and timestamp.
   a. Acceptance criteria: When a login succeeds or fails → an audit entry shall be recorded.

### 5.3.2 Interaction Flow

```plantuml
@startuml
actor "Referral Doctor" as DR
participant "MamaShield Platform\n(web)" as MS
DR -> MS : signup (email, password)
MS --> DR : account created
DR -> MS : login (email, password)
MS --> DR : authenticated session
DR -> MS : open scan page
MS --> DR : scan page (session required)
@enduml
```

### 5.3.3 Exception Scenarios

1. **Invalid credentials**
   a. Trigger condition: Wrong email or password at login.
   b. System behavior: Session is not created; the attempt is audit-logged.
   c. User perception: "Invalid email or password."
2. **Duplicate signup**
   a. Trigger condition: Signup with an already-registered email.
   b. System behavior: No new account is created.
   c. User perception: "Email already registered."
3. **Expired session**
   a. Trigger condition: The session expires (timeout policy TBD).
   b. System behavior: Further requests are refused; the user is redirected to login.
   c. User perception: "Your session has expired — please log in again."

## 5.4 QR Scan & Referral Record Display

### 5.4.1 Business Rules

1. **Scan input**: The doctor shall be able to scan or upload `referral_qr.png` on the platform page.
   a. Acceptance criteria: When a valid QR image is submitted → the platform shall process it without any other manual data entry.
2. **Decode → decrypt → validate → display**: The platform shall decode the QR image, decrypt the payload with the platform key, validate it against the record schema, and display the structured record.
   a. Acceptance criteria: When a valid referral QR is scanned → the full structured record shall be displayed within 3 seconds.
3. **Record template contents**: The displayed template shall show: color-coded triage-level banner, the reason list, both BP readings, pulse, SpO2, urine protein grade, the four symptom flags, history flags, facility, visit timestamp, trend note, anonymous patient ID, and visit ID.
   a. Acceptance criteria: When a record is displayed → every listed field shall be visible in the template.
4. **Cloud persistence on first scan**: The platform shall persist the scanned record to GaussDB on first successful scan.
   a. Acceptance criteria: When a QR is scanned for the first time → exactly one cloud record shall exist for that visit ID afterwards.
5. **Duplicate scan handling**: Re-scanning an already-registered visit shall display the existing record without creating a duplicate.
   a. Acceptance criteria: When the same QR is scanned again → the platform shall show the same single record and log the scan.
6. **Synced-record match**: When the scanned visit ID matches an already-synced record, the platform shall display one merged record and may show prior visits for the same anonymous patient ID.
   a. Acceptance criteria: When a visit was synced before the scan → the platform shall display one record (no duplicate) and offer the visit history for that anonymous patient ID.
7. **Prohibition — no partial display**: The platform shall never display partially decrypted or unvalidated data.
   a. Acceptance criteria: When decryption or validation fails → no record fields shall be shown.

### 5.4.2 Interaction Flow

```plantuml
@startuml
actor "Referral Doctor" as DR
participant "MamaShield Platform\n(web)" as MS
database "GaussDB\n(Huawei Cloud)" as DB
DR -> MS : scan / upload referral_qr.png
MS -> MS : decode + decrypt + validate
MS -> DB : persist record (first scan only)
MS --> DR : structured record template\n(level, reasons, vitals, trend)
MS --> DR : prior visits for the same\nanonymous patient ID (if any)
@enduml
```

### 5.4.3 Exception Scenarios

1. **Unreadable QR image**
   a. Trigger condition: The uploaded image contains no decodable QR (blur, glare, crop).
   b. System behavior: Processing stops; nothing is persisted; the event is logged.
   c. User perception: "Could not read the QR code — please retake the scan."
2. **Decryption failure (tampered or foreign QR)**
   a. Trigger condition: The payload fails authenticated decryption or schema validation.
   b. System behavior: The QR is rejected in full; the attempt is audit-logged; nothing is displayed or persisted.
   c. User perception: "Invalid referral QR."
3. **Cloud database unavailable**
   a. Trigger condition: GaussDB is unreachable during a scan.
   b. System behavior: The decrypted record may be displayed from the QR payload, but persistence is deferred; no data is lost.
   c. User perception: Record shown with notice "Cloud save pending — the record is safe on the slip." (Exact fallback policy: design phase.)
4. **Duplicate concurrent scans**
   a. Trigger condition: Two doctors scan the same visit at nearly the same time.
   b. System behavior: Exactly one cloud record is created; both scans are audit-logged.
   c. User perception: Both see the same single record.

## 5.5 Offline-to-Cloud Sync (PHC Laptop → Huawei Cloud)

### 5.5.1 Business Rules

1. **Offline-first**: No triage or slip-generation function shall require connectivity.
   a. Acceptance criteria: While the laptop is fully offline → triage, local persistence, and slip generation shall all succeed.
2. **Sync trigger and order**: When connectivity is detected, the system shall push all queued visits in chronological order.
   a. Acceptance criteria: When signal returns after N queued visits → the visits shall be pushed oldest-first.
3. **Idempotency**: The visit ID shall be the unique key; the server shall deduplicate.
   a. Acceptance criteria: When a visit is uploaded twice → the server shall respond "already registered" and the client shall mark it synced without creating a duplicate.
4. **Status visibility**: The system shall show the worker the queued and synced counts and per-record status.
   a. Acceptance criteria: When sync completes → the worker shall see "X synced, Y queued".
5. **No data loss, no deletion**: Failed or rejected records shall remain in the local store; sync shall never delete local records.
   a. Acceptance criteria: When a sync attempt fails → all unsynced records shall remain queued for retry.
6. **Rejection handling**: A server-side validation rejection shall flag the record locally with the reason and surface it to the worker.
   a. Acceptance criteria: When the server rejects a record → the record status shall become "rejected" with the server's reason; it shall not be silently dropped.

### 5.5.2 Interaction Flow

```plantuml
@startuml
actor "Health Worker" as HW
participant "MamaShield Backend\n(offline CLI)" as MS
participant "MamaShield Platform\n(cloud)" as PL
HW -> MS : signal returns / run sync
MS -> PL : push queued visits (oldest first)
PL --> MS : per-visit ack (new / already registered / rejected)
MS --> HW : sync status (X synced, Y queued, Z rejected)
@enduml
```

### 5.5.3 Exception Scenarios

1. **Connection drops mid-sync**
   a. Trigger condition: Connectivity is lost during upload.
   b. System behavior: Sync resumes later from the first unacknowledged record; no duplicates are created.
   c. User perception: "Sync interrupted — will resume when signal returns."
2. **Server unreachable**
   a. Trigger condition: The cloud platform is down.
   b. System behavior: All records stay queued; retry with backoff.
   c. User perception: "Cloud unreachable — N visits remain queued."
3. **Server rejects a record**
   a. Trigger condition: A record fails server-side validation.
   b. System behavior: The record is flagged "rejected" with the reason; other records continue to sync.
   c. User perception: "1 record rejected: [reason] — please review."

## 5.6 Urine Strip Classifier Training (ML Prototype)

### 5.6.1 Business Rules

1. **Classes**: The classifier shall be trained to distinguish the five urine protein grades: Negative, Trace, 1+, 2+, 3+ (an additional "Invalid" class: TBD).
   a. Acceptance criteria: When training completes → the model shall accept a strip photo and output one of the defined classes.
2. **Training input**: The training script shall accept a labeled image dataset in a conventional folder-per-class layout (minimum images per class: TBD).
   a. Acceptance criteria: When a correctly structured dataset is provided → training shall start without manual configuration.
3. **Evaluation metrics**: The script shall report overall accuracy and per-class precision/recall on a held-out split.
   a. Acceptance criteria: When training completes → the metrics report shall be printed/saved.
4. **Export for conversion**: The trained model shall be saved in a format convertible to ModelArts / MindSpore Lite.
   a. Acceptance criteria: When training completes → a model artifact shall exist that can be submitted for conversion.
5. **Prohibition — no live clinical use**: The prototype shall not be used for live triage decisions.
   a. Acceptance criteria: While the classifier is not clinically validated → its output shall not alter any triage level or reason.

### 5.6.2 Interaction Flow

```plantuml
@startuml
actor "Developer / ML Engineer" as DEV
participant "MamaShield Backend\n(strip classifier trainer)" as MS
DEV -> MS : provide labeled strip photo dataset
MS --> DEV : training progress
MS --> DEV : accuracy + per-class metrics
MS --> DEV : saved model artifact\n(ready for ModelArts / MindSpore Lite)
@enduml
```

### 5.6.3 Exception Scenarios

1. **Missing or insufficient dataset**
   a. Trigger condition: The dataset folder is missing, empty, or a class has too few images.
   b. System behavior: Training refuses to start; the specific problem is stated.
   c. User perception: "Dataset error: class '2+' has 0 images — add labeled photos before training."
2. **Training failure**
   a. Trigger condition: Training crashes (corrupt image, resource exhaustion).
   b. System behavior: No model artifact is marked valid; the error is logged.
   c. User perception: "Training failed: [reason]. No model was saved."

## 5.7 State Health Officer Surveillance View (Stage 2 — TBD)

### 5.7.1 Business Rules

1. **Anonymized aggregates (TBD)**: Where the state-officer role is provisioned, the platform shall provide anonymized aggregate statistics (visits by triage level, by facility, by time period) with no patient-level records.
   a. Acceptance criteria: When a state officer views the dashboard → only aggregate counts shall be visible; no individual visit records shall be accessible.

### 5.7.2 Interaction Flow

TBD — awaiting user confirmation of the Stage 2 scope.

### 5.7.3 Exception Scenarios

TBD — awaiting user confirmation of the Stage 2 scope.

---

# 6. Data Constraints

## 6.1 Visit

1. **visit_id**: Unique across the system; system-generated; required.
2. **anonymous_patient_id**: Required; pseudonymous; links visits for trend tracking; contains no personal identifiers.
3. **facility**: Required; the name/code of the primary health centre.
4. **visit_timestamp**: Required; the local date and time of the screening.
5. **gestational_age_weeks**: Required; integer 4–42.
6. **history flags**: `previous_pre_eclampsia`, `chronic_hypertension`, `diabetes` — each required, boolean.
7. **bp_systolic_1 / bp_systolic_2**: Both required; each 50–300 mmHg.
8. **bp_diastolic_1 / bp_diastolic_2**: Both required; each 30–200 mmHg.
9. **pulse_bpm**: Required; 20–250.
10. **spo2_pct**: Required; 50–100.
11. **urine_protein**: Required; exactly one of Negative, Trace, 1+, 2+, 3+.
12. **symptoms**: `severe_headache`, `blurred_vision`, `upper_abdominal_pain`, `face_hand_swelling` — all four required, boolean.
13. **triage_level**: Required; exactly one of GREEN, AMBER, RED.
14. **triage_reasons**: Required; at least one entry; each entry carries a reason code and human-readable text with actual values.
15. **trend_note**: Optional; "Rising BP trend" or "First visit — no trend data".
16. **sync_status**: Required; one of queued, synced, rejected.

## 6.2 Referral QR Payload

1. **schema_version**: Required; identifies the payload format version.
2. **encrypted_payload**: Required; authenticated-encrypted JSON of all Visit fields; shall contain no personally identifying information (verifiable: no free-text patient fields exist in the payload schema).
3. **emergency_header**: Derived, not encrypted; exact format `BP: <systolic>/<diastolic> | Protein: <grade> | <LEVEL>`; contains no personal identifiers.

## 6.3 Platform User Account

1. **email**: Unique; valid email format; required.
2. **password**: Minimum 8 characters; stored only as a salted hash; never in plaintext or logs.
3. **role**: Required; one of doctor, state_officer (admin: TBD).
4. **created_at**: Required; account creation timestamp.

## 6.4 Sync Envelope

1. **visit records**: Each carries the full Visit fields (6.1); visit_id is the deduplication key on the server.
2. **client metadata**: Facility identifier and submission timestamp; TBD pending design.
