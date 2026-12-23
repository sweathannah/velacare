# MamaShield

Offline pre-eclampsia screening kit for rural primary health centres in Nigeria, with a Huawei Cloud referral platform.

A health worker records history, warning symptoms, two BP readings, pulse, SpO2 and urine protein. The kit gives
**GREEN / AMBER / RED with the exact clinical reason**, prints a slip with an **encrypted QR**, and syncs to the
cloud when signal returns. At the referral hospital, a doctor **scans the slip** and sees the full record.

> ⚠️ Prototype. All triage thresholds are proposed defaults from standard pre-eclampsia guidance and must be
> reviewed and signed off by a qualified clinician before any field use.

## Repository layout

| Folder | What | Owner |
|---|---|---|
| [`kit/`](kit/) | Offline software for the PHC laptop/kit: triage rules, SQLite, QR slip, cloud sync | backend |
| [`cloud/`](cloud/) | Huawei Cloud web platform (FastAPI): doctor signup/login, QR scan, records, sync API | backend |
| [`ml_prototype/`](ml_prototype/) | Urine strip image classifier (MobileNet → ONNX → MindSpore Lite / Ascend) | ML |
| [`firmware/`](firmware/) | Microcontroller / sensor code | embedded |
| [`docs/`](docs/) | [Architecture](docs/architecture.md), [QR format](docs/qr_format.md), [Huawei deploy](docs/deploy_huawei_cloud.md), [CodeArts specs](docs/specs/) | all |

## Quick start (Windows PowerShell; on Linux/macOS use `source .venv/bin/activate`)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r kit/requirements.txt -r cloud/requirements.txt
```

**1. Screen a patient (offline)**
```powershell
cd kit
python rules/triage.py              # interactive: asks every question
python rules/triage.py --demo red   # pre-filled demo -> RED, prints "BP: 145/95 | Protein: 2+ | RED"
python rules/triage.py --history P-DEMO-RED
```
Saves to `kit/data/visits.db` and writes the slip to `kit/output/referral_qr.png`.

**2. Start the cloud platform** (second terminal)
```powershell
cd cloud
uvicorn app.main:app --reload
```
Open http://localhost:8000. Sign up as a doctor, then **Scan**: start the camera and hold up the slip, or
**Upload QR image** and pick `kit/output/referral_qr.png`. Any other QR is shown as plain text.

**3. Sync the kit when "signal returns"**
```powershell
cd kit
python sync/push_to_cloud.py        # "3 synced, 0 queued, 0 rejected"
```
Open **Referrals** to see the queue, RED first.

**Tests**
```powershell
cd kit;   python -m pytest -q; cd ..    # triage rules, header format, QR round-trip, tamper, PII guard
cd cloud; python -m pytest -q; cd ..    # auth, scan once / re-scan, tampered QR, sync idempotency
```

## How the pieces connect

```
sensors (firmware/) ─► kit/rules/triage.py ─► SQLite ─► kit/qr_engine/make_qr.py ─► printed slip
                                               │                                        │ patient carries it
                                               └─► kit/sync ──(signal)──► cloud /api/sync │
                                                                              ▼          ▼
                                                        RDS MySQL ◄── cloud ◄── doctor scans /scan
```
The QR carries the visit ID **and** the encrypted record, so the doctor sees the patient even if the PHC never
got signal. When the kit syncs later, records merge on `visit_id`. Details: [docs/architecture.md](docs/architecture.md).

## Roadmap

- [x] **Step 1: Core loop, local.** Triage rules (spec R1–R6, A1–A7), SQLite + BP trend, encrypted QR slip,
      sync with retry, doctor signup/login, camera + upload scanner, record page, referral queue.
- [ ] **Step 2: Deploy.** RDS for MySQL + ECS (Docker + nginx + HTTPS). See [deploy guide](docs/deploy_huawei_cloud.md).
- [ ] **Step 3: Firmware handoff.** Kit reads measurements JSON from `firmware/` instead of the keyboard.
- [ ] **Step 4: Strip model.** Photograph real strips → OBS → train on ModelArts → export to Ascend 310B.
- [ ] **Step 5: Live alerts.** DCS Redis pub/sub so RED referrals appear on hospital dashboards instantly.
- [ ] **Step 6: LLM referral note.** ModelArts Studio (MaaS) writes the note. It never sets the risk.
- [ ] **Hardening.** Per-kit keys, account approval by hospital admin, Alembic migrations, audit log view.
