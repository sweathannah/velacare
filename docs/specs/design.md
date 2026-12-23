# MamaShield Backend — Technical Design Document

- **Feature name**: `mamashield_backend`
- **Status**: Draft v0.1 — derived from `spec.md` (Draft v0.1)
- **Scope**: Stage 1 hackathon implementation — offline triage CLI, referral QR engine, doctor web platform, offline-to-cloud sync, urine-strip classifier ML prototype
- **Deployment target**: Windows 11 laptop (Python 3.10+, CPU-only), Huawei Cloud + GaussDB (bonus scope via a swappable repository seam)

---

# 1. Overview & Goals

## 1.1 Purpose

This document translates the MamaShield Backend requirements specification (`spec.md`) into a concrete, implementable technical architecture for **Stage 1**. It resolves every TBD the spec defers to the design phase (encryption scheme, key management, QR capacity strategy, sync envelope metadata, slip file naming, session timeout, persistence layer) with pragmatic, hackathon-scale decisions, while keeping a clean seam for the production GaussDB deployment.

## 1.2 Stage 1 Goals

1. A health worker can run a fully offline interactive CLI that captures a complete screening visit, validates every field, and computes a GREEN/AMBER/RED triage decision with exact clinical reason codes and messages.
2. The visit is durably committed to local storage **before** a referral slip (`referral_qr.png`) is generated; the slip carries an authenticated-encrypted QR payload plus a plain-text emergency header.
3. A doctor can sign up, log in, and upload/scan the referral QR on a web platform; the platform decodes → decrypts → validates → displays the structured record, persists it exactly once, and shows prior visits for the same anonymous patient ID.
4. Queued visits sync oldest-first to the cloud platform when connectivity returns, with visit-ID idempotency, per-record ack status, retry with backoff, and zero local data deletion.
5. An ML engineer can train a 5-class urine-strip classifier prototype on CPU from a folder-per-class dataset and export an ONNX artifact convertible to ModelArts / MindSpore Lite (Stage 2).

## 1.3 Requirements vs. Existing Code (Greenfield Assessment)

The repository is currently **empty** (0 source files; only `spec.md` and tooling folders exist). There is no existing code to extend, refactor, or integrate against. Every capability in the spec is therefore **new development**:

| Spec Capability | Existing Code | Disposition |
|---|---|---|
| 5.1 Offline triage CLI | None | New package `mamashield.triage` + CLI entry point |
| 5.2 Referral slip & QR generation | None | New package `mamashield.qr` |
| 5.3 Doctor signup & login | None | New package `mamashield.platform` |
| 5.4 QR scan & record display | None | New package `mamashield.platform` (scan service + repositories) |
| 5.5 Offline-to-cloud sync | None | New packages `mamashield.sync` (client) + `mamashield.platform` (server endpoint) |
| 5.6 Urine-strip classifier prototype | None | New package `mamashield.ml` |
| 5.7 State Health Officer view | None | **Out of scope** — Stage 2, TBD (see §14) |

Design constraint from spec §1.4/§4.4: the embedded firmware lives in the *same repository* but is a separate scope with **no runtime dependency** on this component. A `firmware/` placeholder directory is reserved; nothing in this design imports or executes it.

## 1.4 Out of Scope (Stage 1)

- State Health Officer surveillance dashboard (spec §5.7 — Stage 2 TBD).
- Live clinical use of the strip classifier (spec §5.6.1.5 — prototype only, never wired into triage).
- Patient-facing channels (SMS/voice/ambulance/patient apps), patient identity management, EMR functions.
- Production key management (Huawei Cloud KMS), TLS termination, rate limiting, horizontal scaling — noted as production paths in §8 and §14.
- Actual MindSpore Lite conversion (Stage 2) — Stage 1 delivers an ONNX artifact that is *convertible*.

## 1.5 Key Design Assumptions (resolved spec TBDs — user should review)

| # | Spec TBD | Stage 1 Resolution |
|---|---|---|
| A1 | Encryption key management (§4.3.5) | 32-byte AES key from a gitignored key file or env var, shared between laptop and platform; production path = Huawei Cloud KMS (§8.2) |
| A2 | Slip naming/versioning (§5.2.1.5) | Every slip written as `referral_qr_<visit-id-prefix>.png` **and** the latest slip also copied to `referral_qr.png`, so the spec's acceptance path always exists |
| A3 | Session timeout (§5.3.3.3) | 12-hour absolute expiry, configurable via `MAMASHIELD_SESSION_TTL_HOURS` |
| A4 | Sync client metadata (§6.4.2) | `{facility_id, submitted_at, client_version, batch_id}` (§9.2) |
| A5 | Min images per ML class (§5.6.1.2) | Default 15 per class, CLI-overridable (`--min-per-class`) |
| A6 | Cloud DB availability target (§4.2.4) | Best effort; scan flow degrades gracefully to "display without cloud persist" (§6.4.4) |
| A7 | Trend baseline | "Most recent previous visit" = prior visit with the greatest `visit_timestamp` for the same anonymous patient ID; trend compares **higher readings** of both visits |
| A8 | Pulse | Captured and stored (spec §6.1.9) but no triage rule consumes it in Stage 1 — documented in the rule table (§6.1.5) |

---

# 2. Architecture Overview

## 2.1 Context View

Two deployment sites share one codebase and one repository:

- **PHC laptop (offline, low-spec, Windows 11)** — runs the triage CLI, the local SQLite store, the QR slip generator, and the sync client. Zero network dependency for triage/persist/slip (spec §4.2.1).
- **Cloud platform (Huawei Cloud, Stage 1 hackathon: same laptop)** — runs the FastAPI doctor platform backed by a repository seam: SQLite by default, GaussDB when `MAMASHIELD_DATABASE_URL` points at a PostgreSQL-compatible GaussDB instance.

```plantuml
@startuml
rectangle "PHC Laptop (offline)" {
  [Triage CLI\n(argparse + prompt loop)] as CLI
  [Triage Engine\n(pure functions)] as ENG
  [Local Visit Store\n(SQLite, WAL)] as DB1
  [QR Slip Engine\n(qrcode + AES-GCM)] as QR
  [Sync Client\n(httpx)] as SYNC
}
rectangle "Cloud Platform (FastAPI)" {
  [Auth Service\n(sessions, PBKDF2)] as AUTH
  [Scan Service\n(decode→decrypt→validate)] as SCAN
  [Sync Endpoint\n(idempotent upsert)] as SYNCEP
  [Repositories\n(SQLAlchemy → SQLite | GaussDB)] as REPO
}
database "SQLite\nmamashield_local.db" as LDB
database "SQLite platform.db\n(→ GaussDB in production)" as CDB
actor "Health Worker" as HW
actor "Referral Doctor" as DR

HW --> CLI : enter visit data
CLI --> ENG : VisitInput + prior BP
ENG --> CLI : TriageResult (level + reasons)
CLI --> DB1 : durable save (before slip)
CLI --> QR : generate slip
HW --> SYNC : run sync (signal returned)
SYNC --> SYNCEP : POST queued visits (oldest first)
DR --> AUTH : signup / login
DR --> SCAN : upload referral_qr.png
SCAN --> REPO : insert_if_absent(visit)
REPO --> CDB
DB1 --> LDB
@enduml
```

**Key architectural rules**

1. **The triage engine is a pure, side-effect-free function** — `evaluate_triage(visit, prior_bp) -> TriageResult`. No I/O, no clock reads, no DB. This makes every rule unit-testable with tabulated cases (spec §4.4.2) and guarantees the 2-second decision budget (§4.1.1) trivially (sub-millisecond evaluation).
2. **Persist-before-print is enforced by ordering in the CLI controller**, not by convention: the slip generator is only invoked after `LocalVisitStore.save_visit()` returns successfully (spec §5.1.1.10).
3. **One canonical visit record schema** (§5.3) is used everywhere — local store, QR payload (compacted), sync wire format, cloud store, and doctor display. All transformations (compact/expand, encrypt/decrypt) are lossless round-trips verified by tests.
4. **The repository seam** (`mamashield.platform.repositories`) is the only place that touches the cloud database. Stage 1 ships a SQLAlchemy implementation that runs on SQLite and switches to GaussDB purely by connection URL (§13.3).
5. **The ML prototype is fully isolated** in `mamashield.ml` — nothing in the triage/QR/sync path imports it, enforcing the "no live clinical use" prohibition (spec §5.6.1.5) structurally.

## 2.2 Data Flow Summary

1. **Triage**: CLI prompt loop → validated `VisitInput` → engine (with prior BP from local store) → `TriageResult` → durable save → QR slip generation → display decision + reasons to worker.
2. **Slip**: canonical record → compact JSON (short keys, omit false flags) → zlib → AES-256-GCM → `MSQR1.` envelope → QR PNG + emergency header text.
3. **Scan**: doctor uploads PNG → decoder chain (pyzbar → OpenCV fallback) → envelope check → AES-GCM decrypt (fail = full rejection) → decompress → expand → pydantic schema validation → dedup upsert → display + prior visits.
4. **Sync**: CLI `sync` command → oldest-first queued batches → `POST /api/v1/sync/visits` (facility API key) → per-visit ack (`new` / `already_registered` / `rejected`) → local status update → status report to worker.

---

# 3. Technology Choices

| # | Concern | Choice | Rationale (Stage 1) |
|---|---|---|---|
| 1 | Language / runtime | **Python 3.10+** (stdlib `dataclasses`, `match`, `X \| Y` unions) | Spec §4.5.1 mandates Python 3.10+ on Windows/Linux, no GPU |
| 2 | Web framework | **FastAPI + Pydantic v2 + Uvicorn** | Automatic request validation with typed schemas (`extra="forbid"` enforces the no-PII/no-unknown-fields constraint at the boundary), free OpenAPI docs for the hackathon demo, async not required but available. Flask would need manual validation layers; FastAPI's pydantic integration directly serves spec §4.3.3. Runs fine on a low-spec laptop for tens of users |
| 3 | CLI framework | **argparse (stdlib) + hand-rolled interactive prompt loop** | The health-worker flow is a *data-entry wizard* with mandatory re-prompts (spec §5.1.1.1), not a command-style CLI. Typer/Click add dependencies but don't model re-prompt loops. Zero-dependency = robust on an offline laptop; `input()` + validator functions are trivially unit-testable |
| 4 | Local storage (PHC laptop) | **SQLite (stdlib `sqlite3`), WAL journal + `synchronous=FULL`** | Zero config/install, single file, cross-platform. WAL + FULL fsyncs on commit → a committed visit survives sudden power loss (spec §4.2.2). `sync_status` column doubles as the sync queue (spec §5.5) — no separate queue mechanism needed |
| 5 | Cloud persistence | **SQLAlchemy 2.0 Core behind a repository pattern**; default `sqlite:///platform.db`, swap to `postgresql+psycopg2://…` for GaussDB | GaussDB is PostgreSQL-compatible; SQLAlchemy gives the swap for free at the URL level. The repository interfaces keep SQL out of services so the hackathon runs with zero cloud credentials (spec §4.5.4 "Stage 1 bonus scope") |
| 6 | QR generation | **`qrcode[pil]`** (pure Python + Pillow) | Reliable, controls error-correction level and version; encodes arbitrary byte/text payloads; no native build issues on Windows |
| 7 | QR decoding | **Decoder chain: `pyzbar` first, `opencv-python` `QRCodeDetector` fallback** | pyzbar is the most robust decoder for printed/worn slips but requires the **zbar DLL on Windows** (`pip install pyzbar` does *not* ship `libzbar-64.dll` — install the zbar Windows build or drop the DLL on PATH). OpenCV is pure-pip and covers demo scans when zbar is absent. The chain (§6.2.4) makes the DLL optional, not fatal |
| 8 | Authenticated encryption | **AES-256-GCM via `cryptography`** (raw `hazmat` primitives) | AEAD gives tamper rejection in a single step (spec §4.3.1). Raw GCM has only 28 bytes overhead (12-byte nonce + 16-byte tag) vs Fernet's ~57 bytes + base64 wrapper — critical for QR capacity. `cryptography` ships Windows wheels |
| 9 | QR payload compaction | **Short key map + omit false flags + zlib before encryption + base64url text envelope** | Keeps the QR ≤ version 15 / ECC L (520-byte guard, §6.2.3). ASCII text envelope decodes identically across pyzbar/cv2/phone cameras (decoder-robustness beats raw-binary's 33% size saving, which we don't need) |
| 10 | Password hashing | **PBKDF2-HMAC-SHA256 via stdlib `hashlib`** (per-user 16-byte salt, configurable iterations, default 390,000) | Zero native dependencies (bcrypt/argon2 wheel risk on offline Windows), OWASP-approved, well within the 3-second login budget (§4.1.4). Format string allows algorithm/iteration upgrades without migration lock-in |
| 11 | Session management | **Server-side sessions** (random token in `HttpOnly` cookie, DB-backed, 12h TTL) | Simpler than JWT for Stage 1: instant revocation on logout, no token refresh logic, expiry enforced by one DB check. JWT's statelessness buys nothing for a single-node platform |
| 12 | Sync HTTP client | **`httpx`** | Sync-capable client with clean timeouts; also powers API tests via `TestClient` |
| 13 | ML training | **PyTorch + torchvision (CPU wheels), MobileNetV3-small transfer learning → ONNX export** | Pretrained ImageNet backbone converges on small datasets; MobileNetV3-small trains in minutes on CPU. ONNX is the accepted input to the MindSpore Lite converter and ModelArts (spec §4.5.2). Metrics computed manually from the confusion matrix — no scikit-learn dependency |
| 14 | Templating (doctor UI) | **Jinja2** (server-rendered pages) | Minimal demo UI (login/signup/scan/record) with no JS build chain; color-coded triage banner is trivial server-side |
| 15 | Logging | **stdlib `logging` + JSON-lines formatter** | One shared formatter for CLI and platform satisfies "structured logs, consistent format" (spec §4.4.3) with zero dependencies |
| 16 | Testing | **pytest** (+ `pytest` parametrization for tabulated triage cases) | Spec §4.4.2 requires tabulated rule cases; pytest parametrize is the direct implementation |
| 17 | Config | **Environment variables + `.env` (optional `python-dotenv`), typed `Settings` dataclass** | 12-factor style; every Stage 1 default works offline with no config file at all |

**Explicitly rejected for Stage 1** (with reasons, per the "no alternatives without a choice" rule): Flask (manual validation), Typer (wrong interaction model for a wizard), Fernet (payload overhead), JWT (revocation complexity), scikit-learn for ML metrics (heavy dep for a 5×5 confusion matrix), Django (orders of magnitude more than needed), any message broker (no async integration requirement in spec).

---

# 4. Package & Directory Structure

One repository, separated packages per spec §4.4.1:

```
mamashield_backend/
├── pyproject.toml                # project metadata, extras: platform, ml, dev
├── README.md
├── .env.example                  # documented env vars (no secrets committed)
├── .gitignore                    # keys/, data/, logs/, ml_data/, ml_artifacts/
├── mamashield/
│   ├── __init__.py               # __version__
│   ├── config.py                 # Settings dataclass + load_settings()
│   ├── logging_setup.py          # JSON-lines formatter + setup_logging()
│   ├── errors.py                 # shared exception hierarchy
│   ├── triage/                   # Capability 5.1 — pure logic, zero I/O
│   │   ├── __init__.py
│   │   ├── models.py             # VisitInput, TriageResult, enums, reason codes
│   │   ├── rules.py              # thresholds + rule table (single source of truth)
│   │   ├── engine.py             # evaluate_triage(), higher_reading(), compute_trend()
│   │   └── prompts.py            # CLI validators + prompt loop (pure, testable)
│   ├── qr/                       # Capability 5.2 — payload, crypto, slip, decode
│   │   ├── __init__.py
│   │   ├── crypto.py             # AES-256-GCM encrypt/decrypt, key loading
│   │   ├── payload.py            # compact map, zlib pack/unpack, round-trip
│   │   ├── generate.py           # QR text envelope, PNG slip, emergency header
│   │   └── decode.py             # decoder chain (pyzbar → cv2), envelope verify
│   ├── storage/                  # Local PHC-laptop persistence
│   │   ├── __init__.py
│   │   ├── schema.sql            # local SQLite DDL
│   │   └── local_store.py        # LocalVisitStore (WAL, durable save, queue ops)
│   ├── sync/                     # Capability 5.5 — client side
│   │   ├── __init__.py
│   │   ├── protocol.py           # SyncRequest/SyncAck types (shared wire contract)
│   │   └── client.py             # SyncClient: batches, backoff, status updates
│   ├── platform/                 # Capabilities 5.3 + 5.4 + sync server
│   │   ├── __init__.py
│   │   ├── app.py                # create_app() FastAPI factory, static pages
│   │   ├── auth.py               # AuthService: signup/login/logout, PBKDF2
│   │   ├── scan.py               # ScanService: decode→decrypt→validate→dedup
│   │   ├── routers/
│   │   │   ├── auth_routes.py    # /api/v1/auth/*
│   │   │   ├── scan_routes.py    # /api/v1/scan
│   │   │   ├── record_routes.py  # /api/v1/visits/*, /api/v1/patients/*
│   │   │   └── sync_routes.py    # /api/v1/sync/visits
│   │   ├── repositories/
│   │   │   ├── base.py           # Protocol interfaces (the GaussDB seam)
│   │   │   └── sqlalchemy_impl.py # one implementation → SQLite or GaussDB
│   │   ├── models_db.py          # SQLAlchemy table definitions (cloud store)
│   │   └── templates/            # Jinja2: login, signup, scan, record pages
│   ├── ml/                       # Capability 5.6 — isolated prototype
│   │   ├── __init__.py
│   │   ├── dataset.py           # folder validation, ImageFolder, split
│   │   ├── train.py             # transfer-learning training loop (CPU)
│   │   ├── evaluate.py          # confusion matrix → accuracy/P/R/F1
│   │   └── export_onnx.py       # ONNX artifact writer
│   └── cli.py                    # argparse entry: new-visit, history, sync,
│                                  # sync-status, genkey  (python -m mamashield.cli)
├── tests/
│   ├── conftest.py               # fixtures: tmp stores, key, TestClient
│   ├── test_triage_rules.py      # tabulated rule cases (spec §4.4.2)
│   ├── test_prompts_validation.py
│   ├── test_payload_roundtrip.py
│   ├── test_crypto.py            # encrypt/decrypt + tamper rejection
│   ├── test_qr_roundtrip.py      # generate PNG → decode → validate
│   ├── test_local_store.py       # durability, queue, history
│   ├── test_auth.py              # signup/login/audit
│   ├── test_scan_service.py      # dedup, merge, no-partial-display
│   ├── test_sync_idempotency.py
│   └── test_api.py               # endpoint contract tests
├── firmware/                     # reserved for embedded engineer (out of scope)
├── data/                         # runtime SQLite DBs (gitignored)
├── keys/                         # qr.key (gitignored, generated)
├── logs/                         # JSON-lines logs (gitignored)
├── ml_data/                      # strip dataset (gitignored): train/<class>/*.jpg
└── ml_artifacts/                 # model.onnx, metrics.json (gitignored)
```

**Dependency extras** (kept out of the base install so the offline laptop stays light):

- base: `qrcode[pil]`, `cryptography`, `Pillow`
- `platform`: `fastapi`, `uvicorn`, `pydantic>=2`, `sqlalchemy>=2`, `jinja2`, `httpx`, `python-multipart` (multipart upload), `pyzbar` (optional, documented), `opencv-python` (decode fallback)
- `ml`: `torch`, `torchvision` (CPU wheels)
- `dev`: `pytest`

---

# 5. Data Model

## 5.1 Design Goals

1. **One canonical visit record** (§5.4) is the single source of truth; every other representation
   (SQLite rows, compact QR payload, sync wire JSON) is a lossless projection of it.
2. **Durability before slip**: the local store must survive sudden power loss after `COMMIT`
   (spec §4.2.2) — achieved with WAL + `synchronous=FULL`, no schema-level gymnastics needed.
3. **Deduplication by construction**: `visit_id` is the PRIMARY KEY in both the local store and the
   cloud store, so idempotent sync and duplicate-scan handling (spec §5.4.1.4–5, §5.5.1.3) reduce to
   a single `INSERT ... ON CONFLICT DO NOTHING` + row-count check.
4. **No PII anywhere**: the schema simply has no name/phone/address columns; the pydantic
   canonical model uses `extra="forbid"` so an unknown (potentially identifying) field is rejected
   at every boundary (spec §4.3.3, §5.2.1.2).
5. **GaussDB-compatible by default**: cloud DDL uses portable types (TEXT/INTEGER) and no
   SQLite-only features, so the same schema runs on GaussDB unchanged.

## 5.2 Local Store (PHC Laptop — SQLite)

File: `data/mamashield_local.db`. Opened with `sqlite3.connect(..., isolation_level=None)`
(explicit transactions), pragmas applied at init:

```sql
PRAGMA journal_mode = WAL;   -- readers never block the writer; crash-safe by design
PRAGMA synchronous  = FULL; -- fsync on every commit -> committed visit survives power loss
PRAGMA foreign_keys  = ON;
```

### 5.2.1 DDL

```sql
CREATE TABLE IF NOT EXISTS visits (
    visit_id               TEXT PRIMARY KEY,      -- uuid4().hex, system-generated
    anonymous_patient_id   TEXT NOT NULL,         -- pseudonymous, links visits for trends
    facility               TEXT NOT NULL,
    visit_timestamp        TEXT NOT NULL,         -- ISO 8601 local time, e.g. 2026-12-23T09:41:00
    gestational_age_weeks  INTEGER NOT NULL CHECK (gestational_age_weeks BETWEEN 4 AND 42),
    previous_pre_eclampsia INTEGER NOT NULL CHECK (previous_pre_eclampsia IN (0, 1)),
    chronic_hypertension   INTEGER NOT NULL CHECK (chronic_hypertension   IN (0, 1)),
    diabetes               INTEGER NOT NULL CHECK (diabetes               IN (0, 1)),
    bp_systolic_1          INTEGER NOT NULL CHECK (bp_systolic_1 BETWEEN 50 AND 300),
    bp_systolic_2          INTEGER NOT NULL CHECK (bp_systolic_2 BETWEEN 50 AND 300),
    bp_diastolic_1         INTEGER NOT NULL CHECK (bp_diastolic_1 BETWEEN 30 AND 200),
    bp_diastolic_2         INTEGER NOT NULL CHECK (bp_diastolic_2 BETWEEN 30 AND 200),
    pulse_bpm              INTEGER NOT NULL CHECK (pulse_bpm BETWEEN 20 AND 250),
    spo2_pct               INTEGER NOT NULL CHECK (spo2_pct BETWEEN 50 AND 100),
    urine_protein          TEXT NOT NULL CHECK (urine_protein IN ('Negative','Trace','1+','2+','3+')),
    severe_headache        INTEGER NOT NULL CHECK (severe_headache      IN (0, 1)),
    blurred_vision         INTEGER NOT NULL CHECK (blurred_vision       IN (0, 1)),
    upper_abdominal_pain   INTEGER NOT NULL CHECK (upper_abdominal_pain IN (0, 1)),
    face_hand_swelling     INTEGER NOT NULL CHECK (face_hand_swelling   IN (0, 1)),
    triage_level           TEXT NOT NULL CHECK (triage_level IN ('GREEN','AMBER','RED')),
    triage_reasons_json    TEXT NOT NULL,         -- JSON: [{"code":"R1","message":"..."}]
    trend_note             TEXT,                 -- 'Rising BP trend' | 'First visit — no trend data' | NULL
    sync_status            TEXT NOT NULL DEFAULT 'queued'
                           CHECK (sync_status IN ('queued','synced','rejected')),
    sync_reject_reason     TEXT,                 -- server reason, set when rejected
    sync_attempted_at      TEXT,                 -- last sync attempt (ISO 8601)
    created_at             TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_visits_patient ON visits (anonymous_patient_id, visit_timestamp);
CREATE INDEX IF NOT EXISTS idx_visits_queue   ON visits (sync_status, visit_timestamp);
```

### 5.2.2 Design Notes

- `sync_status` **is** the sync queue (spec §2 "Sync Queue") — no separate queue table; the
  `idx_visits_queue` index serves the oldest-first pending query directly.
- `triage_reasons_json` stores the ordered reason list as JSON; the engine's `TriageResult`
  is serialized into it at save time, preserving rule-evaluation order.
- The two CHECK-constraint layers (SQLite + pydantic) mean corrupt or out-of-range data cannot
  enter the store even if a code path bypasses CLI validation.
- One row per visit; history lookup (spec §5.1.1.11) is `SELECT ... WHERE anonymous_patient_id = ?
  ORDER BY visit_timestamp` on the covering patient index.

## 5.3 Cloud Store (Platform — SQLite default, GaussDB in production)

Managed by SQLAlchemy 2.0 Core (`mamashield/platform/models_db.py`); DDL shown for reference.
Connection: `MAMASHIELD_DATABASE_URL` (default `sqlite:///data/platform.db`).

```sql
CREATE TABLE platform_users (
    user_id       TEXT PRIMARY KEY,      -- uuid4().hex
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,         -- 'pbkdf2_sha256$<iters>$<salt_b64>$<hash_b64>'
    role          TEXT NOT NULL CHECK (role IN ('doctor','state_officer')),
    created_at    TEXT NOT NULL
);

CREATE TABLE sessions (
    session_id  TEXT PRIMARY KEY,        -- secrets.token_urlsafe(32)
    user_id     TEXT NOT NULL REFERENCES platform_users (user_id),
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL            -- created_at + SESSION_TTL (default 12h)
);

CREATE TABLE cloud_visits (
    visit_id             TEXT PRIMARY KEY,   -- THE dedup key (spec §5.5.1.3, §5.4.1.4)
    payload_json         TEXT NOT NULL,      -- canonical visit record JSON (§5.4)
    anonymous_patient_id TEXT NOT NULL,
    facility             TEXT NOT NULL,
    triage_level         TEXT NOT NULL,
    visit_timestamp      TEXT NOT NULL,
    source               TEXT NOT NULL CHECK (source IN ('sync','scan')),
    created_at           TEXT NOT NULL
);

CREATE INDEX idx_cloud_visits_patient ON cloud_visits (anonymous_patient_id, visit_timestamp);

CREATE TABLE audit_log (
    audit_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        TEXT NOT NULL,             -- ISO 8601 UTC
    actor_id  TEXT,                      -- user_id; NULL for facility-key sync calls
    action    TEXT NOT NULL,             -- enumerated (§8.5)
    visit_id  TEXT,                      -- visit reference when applicable
    detail    TEXT,                      -- JSON string; never secrets or PII
    success   INTEGER NOT NULL           -- 1 = success, 0 = failure
);
```

**Merge rule (spec §5.4.1.6)**: a visit synced before it is scanned resolves to the *same*
`cloud_visits` row — the scan finds `visit_id` already present, displays the stored record, and
does not insert. `source` records which channel first registered the visit; it is informational
only. Prior visits for the display template come from `idx_cloud_visits_patient`.

## 5.4 Canonical Visit Record (JSON Schema)

This is the contract shared by the local store, the QR payload (compacted), the sync wire format,
and the doctor display. Pydantic model `VisitRecord` (v2, `extra="forbid"`) validates it at every
boundary. Field names match spec §6.1 exactly.

| Field | Type | Constraints |
|---|---|---|
| `schema_version` | `int` | fixed `1` |
| `visit_id` | `str` | uuid4 hex, unique, system-generated |
| `anonymous_patient_id` | `str` | non-empty; no PII by convention (facility-scoped code) |
| `facility` | `str` | non-empty |
| `visit_timestamp` | `str` | ISO 8601 local time |
| `gestational_age_weeks` | `int` | 4–42 |
| `history` | `object` | `previous_pre_eclampsia`, `chronic_hypertension`, `diabetes` — all required bools |
| `bp_systolic_1`, `bp_systolic_2` | `int` | each 50–300 |
| `bp_diastolic_1`, `bp_diastolic_2` | `int` | each 30–200 |
| `pulse_bpm` | `int` | 20–250 |
| `spo2_pct` | `int` | 50–100 |
| `urine_protein` | `str` | one of `Negative, Trace, 1+, 2+, 3+` |
| `symptoms` | `object` | `severe_headache`, `blurred_vision`, `upper_abdominal_pain`, `face_hand_swelling` — all required bools |
| `triage_level` | `str` | `GREEN \| AMBER \| RED` |
| `triage_reasons` | `array` | ≥1 entry of `{"code": str, "message": str}` in evaluation order |
| `trend_note` | `str \| null` | `Rising BP trend` \| `First visit — no trend data` \| absent |
| `sync_status` | `str` | `queued \| synced \| rejected` — local/sync only; **excluded from QR payload** |

Example:

```json
{
  "schema_version": 1,
  "visit_id": "3f9c2a1b8e7d4f0a9c2b1d0e5f6a7b8c",
  "anonymous_patient_id": "PHC1-000123",
  "facility": "Gwarzo PHC",
  "visit_timestamp": "2026-12-23T09:41:00",
  "gestational_age_weeks": 32,
  "history": {"previous_pre_eclampsia": false, "chronic_hypertension": true, "diabetes": false},
  "bp_systolic_1": 142, "bp_systolic_2": 145,
  "bp_diastolic_1": 94, "bp_diastolic_2": 96,
  "pulse_bpm": 88, "spo2_pct": 97,
  "urine_protein": "2+",
  "symptoms": {"severe_headache": true, "blurred_vision": false,
               "upper_abdominal_pain": false, "face_hand_swelling": false},
  "triage_level": "RED",
  "triage_reasons": [
    {"code": "R4", "message": "Severe headache with urine protein 2+ (threshold ≥1+)"},
    {"code": "A1", "message": "Mild–moderate hypertension: BP 145/96"},
    {"code": "A2", "message": "Urine protein 2+"}
  ],
  "trend_note": null,
  "sync_status": "queued"
}
```

## 5.5 QR Payload Envelope (Compaction + Encryption)

### 5.5.1 Compact Key Map

The canonical record is projected to a compact dict before compression — short keys, false flags
omitted, enums as small ints. This projection is a pure, reversible function
(`qr.payload.to_compact` / `from_compact`) covered by round-trip tests.

| Canonical field | Compact key | Encoding | Omitted when |
|---|---|---|---|
| `schema_version` | `v` | int | never |
| `visit_id` | `i` | hex string | never |
| `anonymous_patient_id` | `p` | string | never |
| `facility` | `f` | string | never |
| `visit_timestamp` | `t` | ISO 8601 string | never |
| `gestational_age_weeks` | `g` | int | never |
| history flags (true only) | `hx` | array of `"pe"`, `"cht"`, `"dm"` | all false |
| `bp_systolic_1/2` | `s1`, `s2` | int | never |
| `bp_diastolic_1/2` | `d1`, `d2` | int | never |
| `pulse_bpm` | `pr` | int | never |
| `spo2_pct` | `o` | int | never |
| `urine_protein` | `u` | int 0–4 (Neg=0, Trace=1, 1+=2, 2+=3, 3+=4) | never |
| symptoms (true only) | `sy` | array of `"h"`, `"v"`, `"a"`, `"s"` | all false |
| `triage_level` | `lv` | `"G"` \| `"A"` \| `"R"` | never |
| `triage_reasons` | `rs` | array of `[code, message]` pairs | never |
| `trend_note` | `tn` | string | null/absent |
| `sync_status` | — | **not carried in QR** (local-only) | always |

### 5.5.2 Envelope Format

```
qr_text      = "MSQR1." + base64url_no_pad( nonce || ciphertext_and_tag )
plaintext    = zlib.compress( json_bytes(compact_dict, separators=(",", ":")) )
nonce        = 12 random bytes (os.urandom) — AES-GCM standard nonce size
ciphertext_and_tag = AES-256-GCM(key, nonce, plaintext)   # tag appended, 16 bytes
key          = 32 bytes (§8.2)
```

- The `"MSQR1."` ASCII prefix gives an instant magic + version check before any decryption
  attempt; a future key rollout becomes `"MSQR2."` with no migration of old slips required.
- The payload is **ASCII text** (base64url charset), which every decoder (pyzbar, OpenCV, phone
  cameras) returns verbatim — raw binary payloads are mangled by some decoders' UTF-8 handling.

### 5.5.3 Size Budget and Payload-Size Guard

QR capacity, byte mode, error-correction **L**: version 10 = 271 B, version 13 = 425 B,
**version 15 = 520 B** (the Stage 1 cap). Budget walk for a typical worst-ish record:

| Stage | Size (bytes) |
|---|---|
| Compact JSON (many reasons, long messages) | ~450–650 |
| zlib compressed (~55–65% ratio on repetitive JSON) | ~200–300 |
| + nonce(12) + tag(16) | +28 |
| base64url expansion (×4/3) + `"MSQR1."` | ~300–440 chars |

**Guard behavior** (spec §5.2.3.3): `generate_slip` computes `len(qr_text)` and raises
`PayloadTooLargeError` **before** any PNG is written if it exceeds `MAMASHIELD_QR_MAX_BYTES`
(default **520** = version 15 / ECC L). The CLI shows "Referral payload too large — contact
support." The visit remains saved locally. Mitigation knob documented: raising the env var to
858 admits version 20 if a future schema ever needs it; lowering ECC is never required.

## 5.6 Domain Object Model

```plantuml
@startuml
class VisitInput  <<dataclass, frozen>> { +validate() }
class TriageResult <<dataclass, frozen>> { level, reasons, trend_note, warnings }
class VisitRecord  <<pydantic, canonical>>
class LocalVisitStore { save_visit(); pending_visits(); mark_synced() }
class SyncClient { run() }
class AuthService { signup(); login(); user_for_session() }
class ScanService { process_scan() }
class VisitRepository <<Protocol>> { insert_if_absent(); get(); list_by_patient() }
class UserRepository <<Protocol>> { insert(); by_email() }
class SessionRepository <<Protocol>> { insert(); get(); delete() }
class AuditRepository <<Protocol>> { record() }

VisitInput ..> TriageResult : evaluate_triage()
VisitRecord o-- TriageResult : triage_level + reasons embedded
LocalVisitStore *-- VisitRecord : persists
SyncClient ..> LocalVisitStore : queue read + ack apply
SyncClient ..> VisitRepository : POST /api/v1/sync/visits
ScanService ..> VisitRepository : dedup upsert
ScanService ..> AuditRepository : scan audit
AuthService ..> UserRepository : credential check
AuthService ..> SessionRepository : session create/verify
AuthService ..> AuditRepository : login audit
@enduml
```

---

# 6. Module Design per Capability

## 6.1 Offline Triage Assessment (spec §5.1)

**Responsibilities**: interactive mandatory-complete capture with range validation; pure rule
evaluation; rising-BP trend vs prior visit; visit history lookup; persist-before-print ordering.

### 6.1.1 Triage Domain Models (`triage/models.py`)

```python
class TriageLevel(str, Enum):
    GREEN = "GREEN"; AMBER = "AMBER"; RED = "RED"

class UrineProtein(str, Enum):
    NEGATIVE = "Negative"; TRACE = "Trace"; P1 = "1+"; P2 = "2+"; P3 = "3+"

class ReasonCode(str, Enum):
    R1 = "R1"   # severe hypertension
    R2 = "R2"   # blurred vision
    R3 = "R3"   # upper abdominal pain
    R4 = "R4"   # severe headache + protein >= 1+
    R5 = "R5"   # SpO2 < 90
    R6 = "R6"   # protein 3+
    A1 = "A1"   # mild-moderate hypertension
    A2 = "A2"   # protein 1+ / 2+
    A3 = "A3"   # severe headache without qualifying proteinuria
    A4 = "A4"   # face/hand swelling
    A5 = "A5"   # rising BP trend
    A6 = "A6"   # SpO2 90-94
    A7 = "A7"   # history: previous pre-eclampsia
    G1 = "G1"   # all parameters within routine range

@dataclass(frozen=True)
class VisitInput:
    visit_id: str
    anonymous_patient_id: str
    facility: str
    visit_timestamp: datetime          # local time, captured at entry
    gestational_age_weeks: int         # 4-42
    previous_pre_eclampsia: bool
    chronic_hypertension: bool
    diabetes: bool
    bp_systolic_1: int                 # 50-300
    bp_systolic_2: int                 # 50-300
    bp_diastolic_1: int                # 30-200
    bp_diastolic_2: int                # 30-200
    pulse_bpm: int                     # 20-250
    spo2_pct: int                      # 50-100
    urine_protein: UrineProtein
    severe_headache: bool
    blurred_vision: bool
    upper_abdominal_pain: bool
    face_hand_swelling: bool

@dataclass(frozen=True)
class PriorBpReading:                  # from the most recent prior visit
    visit_id: str
    visit_timestamp: datetime
    systolic: int                      # that visit's higher systolic
    diastolic: int                     # that visit's higher diastolic

@dataclass(frozen=True)
class TriageReason:
    code: ReasonCode
    message: str                       # human-readable, contains the actual values

@dataclass(frozen=True)
class TriageResult:
    level: TriageLevel
    reasons: tuple[TriageReason, ...]  # every fired reason, evaluation order
    trend_note: str | None            # 'Rising BP trend' | 'First visit — no trend data' | None
    measurement_warnings: tuple[str, ...]
    higher_systolic: int
    higher_diastolic: int
```

### 6.1.2 Thresholds (`triage/rules.py`) — Single Source of Truth

All numeric thresholds live here as named constants (never inline in the engine), so clinical
sign-off (spec §5.1.1 note) and any future recalibration touch exactly one file:

```python
SEVERE_SYSTOLIC: int = 160            # R1
SEVERE_DIASTOLIC: int = 110           # R1
MILD_SYSTOLIC: int = 140              # A1 lower bound
MILD_DIASTOLIC: int = 90              # A1 lower bound
TREND_SYSTOLIC_DELTA: int = 15        # A5
TREND_DIASTOLIC_DELTA: int = 10       # A5
SPO2_RED_BELOW: int = 90              # R5
SPO2_AMBER_BELOW: int = 95            # A6 (90-94 band)
PROTEIN_RED: UrineProtein = UrineProtein.P3           # R6
PROTEIN_AMBER: frozenset = frozenset({P1, P2})        # A2
PROTEIN_R4_MIN: UrineProtein = UrineProtein.P1        # R4 threshold >= 1+
BP_READING_DELTA_WARNING: int = 10   # quality warning band
```

### 6.1.3 Rule Engine (`triage/engine.py`) — Pure Functions

```python
def higher_reading(visit: VisitInput) -> tuple[int, int]:
    """Conservative classification input: (max(s1, s2), max(d1, d2))."""

def reading_quality_warnings(visit: VisitInput) -> tuple[str, ...]:
    """Warning when |s1-s2| > 10 or |d1-d2| > 10; classification still proceeds."""

def compute_trend(current: tuple[int, int], prior: PriorBpReading) -> bool:
    """Rising when current systolic - prior systolic >= 15
    OR current diastolic - prior diastolic >= 10."""

def evaluate_triage(visit: VisitInput, prior: PriorBpReading | None) -> TriageResult:
    """Pure: no I/O, no clock, no store access. Deterministic."""
```

**Evaluation order** (deterministic; implements spec rules 3–9 and 12):

1. `hs, hd = higher_reading(visit)` — the worse (higher) of the two readings (rule 3).
2. `warnings = reading_quality_warnings(visit)` — informational only, shown to the worker,
   not persisted as triage reasons.
3. **Trend pre-pass** (rule 7): if `prior is None` → `trend_note = "First visit — no trend
   data"`, no A5. Otherwise `rising = compute_trend((hs, hd), prior)`; if rising → append the
   **A5** reason (always listed, even when RED fires — rule 7a "add the reason") and set
   `trend_note = "Rising BP trend"`.
4. **RED rules R1→R6 in order** — each evaluated on the higher reading; fired reasons appended.
5. **AMBER rules A1→A7 in order** (A5 already resolved in step 3; A3's condition explicitly
   excludes the R4 case: `severe_headache AND urine_protein < PROTEIN_R4_MIN`).
   All AMBER conditions are evaluated regardless of RED outcome so that rule 8's
   "complete reason list across all levels" holds; **level assignment** is what RED gates.
6. **Level**: RED if any R* fired; else AMBER if any A* fired; else GREEN with the single
   reason **G1** "All parameters within routine range" (rule 6).
7. **Defensive invariants** (raise `InternalAssertionError` — protects rule 12 and GREEN
   conditions against future rule edits breaking the construction):
   `level == GREEN` implies no symptom flag, `hs < 140`, `hd < 90`, protein in {Negative,
   Trace}, `spo2 ≥ 95`, no prior-PE flag, no rising trend. Any symptom flag implies
   `level != GREEN`.

**Rule table** (conditions + exact reason message templates, satisfying rule 9's
"reason names the rule and shows the triggering values"):

| Code | Condition (higher reading unless noted) | Reason message template |
|---|---|---|
| R1 | `hs ≥ 160 OR hd ≥ 110` | `Severe hypertension: BP {hs}/{hd} (threshold ≥160/110)` |
| R2 | `blurred_vision` | `Blurred vision present` |
| R3 | `upper_abdominal_pain` | `Upper abdominal pain present` |
| R4 | `severe_headache AND protein ≥ 1+` | `Severe headache with urine protein {u} (threshold ≥1+)` |
| R5 | `spo2 < 90` | `SpO2 {spo2}% below 90%` |
| R6 | `protein == 3+` | `Urine protein 3+` |
| A1 | `140 ≤ hs ≤ 159 OR 90 ≤ hd ≤ 109` | `Mild–moderate hypertension: BP {hs}/{hd}` |
| A2 | `protein ∈ {1+, 2+}` | `Urine protein {u}` |
| A3 | `severe_headache AND protein < 1+` | `Severe headache without qualifying proteinuria` |
| A4 | `face_hand_swelling` | `Swelling of face/hands` |
| A5 | rising trend (step 3) | `Rising BP trend: {hs}/{hd} vs {prior_s}/{prior_d} on {prior_date}` |
| A6 | `90 ≤ spo2 ≤ 94` | `SpO2 {spo2}% (90–94%)` |
| A7 | `previous_pre_eclampsia` | `History: previous pre-eclampsia` |
| G1 | all GREEN conditions hold (rule 6) | `All parameters within routine range` |

**Documented non-firing fields** (for clinical review, not bugs): `chronic_hypertension` and
`diabetes` history flags are captured and stored but no Stage 1 rule consumes them — spec
rule 6 excludes only `previous_pre_eclampsia` from GREEN. `pulse_bpm` is captured and stored
but no Stage 1 rule consumes it. The CLI displays the decision as `LEVEL — first reason`
(e.g. `RED — Severe hypertension: BP 165/108 (threshold ≥160/110)`), then all remaining
reasons, warnings, and the trend note.

### 6.1.4 Prompt Loop & Validators (`triage/prompts.py`)

Pure, individually-testable validators + a thin interactive wrapper (spec §5.1.1.1–2):

```python
def parse_int_in_range(raw: str, lo: int, hi: int) -> int      # raises PromptValidationError
def parse_bool(raw: str) -> bool                              # y/n/yes/no
def parse_protein_grade(raw: str) -> UrineProtein             # 5 fixed options
def parse_nonempty(raw: str) -> str

def prompt_int_in_range(label: str, lo: int, hi: int, unit: str = "") -> int
def prompt_visit(settings: Settings) -> VisitInput            # full mandatory-complete wizard
```

Behavior: blank or invalid input → re-prompt with the valid range stated, e.g.
`Invalid value — systolic must be between 50 and 300 mmHg.` The wizard never advances past a
missing mandatory field (rule 1). `visit_id` is generated (`uuid4().hex`) at wizard start;
`visit_timestamp` defaults to now (editable).

### 6.1.5 CLI Controller Flow (`cli.py`, subcommand `new-visit`)

```plantuml
@startuml
actor HW as "Health Worker"
participant CLI as "cli.py (controller)"
participant ENG as "triage.engine"
participant ST as "LocalVisitStore"
participant QR as "qr.generate"

HW -> CLI : enter fields (re-prompts until valid)
CLI -> ST : most_recent_higher_bp(pid)
ST --> CLI : PriorBpReading | None
CLI -> ENG : evaluate_triage(VisitInput, prior)
ENG --> CLI : TriageResult
CLI -> ST : save_visit(record)   # durable commit
alt save fails
  CLI --> HW : "Could not save the visit — no slip printed. Free up space and retry."
else save ok
  CLI -> QR : generate_slip(record, key)
  QR --> CLI : SlipOutput (referral_qr.png)
  CLI --> HW : LEVEL + all reasons + warnings + slip path
end
@enduml
```

`history --patient-id PID` lists prior visits chronologically (BP series, levels, dates) or
prints `No previous visits` (spec §5.1.1.11). **No manual override input exists anywhere in
the CLI** — the computed level is never editable (rule 13, enforced by absence of any such code
path).

## 6.2 Referral Slip & QR Generation (spec §5.2)

**Responsibilities**: compact the canonical record; authenticated encryption; QR PNG + emergency
header composition; payload-size guard; reverse path (decode → decrypt → validate).

### 6.2.1 Crypto (`qr/crypto.py`)

```python
def load_key(settings: Settings) -> bytes
    # 32 bytes: env MAMASHIELD_QR_KEY (base64) wins, else keys/qr.key file
def generate_key_file(path: Path) -> None      # os.urandom(32); refusable overwrite
def encrypt(plaintext: bytes, key: bytes) -> bytes
    # returns nonce(12) || AES-256-GCM ciphertext || tag(16)
def decrypt(blob: bytes, key: bytes) -> bytes  # raises cryptography InvalidTag
```

### 6.2.2 Payload Projection (`qr/payload.py`)

```python
def to_compact(record: VisitRecord) -> dict[str, Any]     # §5.5.1 key map, false flags omitted
def from_compact(compact: dict[str, Any]) -> VisitRecord  # raises pydantic.ValidationError
def pack(record: VisitRecord) -> bytes                   # zlib(json_bytes(to_compact))
def unpack(blob: bytes) -> VisitRecord                   # decompress -> from_compact
```

`from_compact` re-validates through the pydantic `VisitRecord` model — a tampered-but-decryptable
payload (possible only with the key) still cannot produce an out-of-range or partial record.

### 6.2.3 Slip Generation (`qr/generate.py`)

```python
def build_qr_text(record: VisitRecord, key: bytes, max_bytes: int = 520) -> str
    # "MSQR1." + base64url(encrypt(pack(record)))
    # raises PayloadTooLargeError when len(qr_text) > max_bytes  (§5.5.3 guard)

def emergency_header(record: VisitRecord) -> str
    # exact spec format: "BP: 145/95 | Protein: 2+ | RED"

def generate_slip(record: VisitRecord, key: bytes, out_dir: Path,
                  max_bytes: int = 520) -> SlipOutput
    # SlipOutput(qr_path, archive_path, header, qr_text_len)
```

- QR: `qrcode` library, error correction **L**, `box_size=10`, `border=4` (spec quiet zone),
  version auto-capped by the guard.
- Slip canvas (PIL): emergency header in large plain text above the QR; footer with facility,
  date, and short visit ID — **no patient-identifying text** (rule 6, enforced by the fact that
  no identifying field exists in `VisitRecord`).
- **File naming (resolves spec §5.2.1.5 TBD)**: every slip is written to
  `referral_qr_<first-8-of-visit-id>.png` (unique archive) **and** copied to `referral_qr.png`
  (latest), so the spec's acceptance path "referral_qr.png shall exist" always holds while
  multiple slips in one session never overwrite each other's archives.
- Generation failure (key missing, disk full, oversized payload) → no file written, visit stays
  saved, error logged and shown as `Slip generation failed — the visit is saved; retry
  printing.` (spec §5.2.3).

### 6.2.4 Decoder Chain (`qr/decode.py`)

```python
def decode_qr_text(image_bytes: bytes) -> str
    # chain: pyzbar (if importable AND zbar DLL present) -> cv2.QRCodeDetector
    # raises QrDecodeError when no QR is found by any decoder

def decode_and_validate(image_bytes: bytes, key: bytes) -> VisitRecord
    # decode -> require "MSQR1." prefix -> b64decode -> decrypt -> unpack
    # any failure at any step -> ReferralQrError (all-or-nothing, rule 7)
```

**Windows caveat (documented in README + §13)**: `pip install pyzbar` does not ship the zbar
shared library; the zbar 64-bit Windows installer (or `libzbar-64.dll` on PATH) is required.
The chain probes pyzbar at import time and silently falls back to OpenCV's `QRCodeDetector`
(pure pip install) — the DLL is an *enhancement*, never a hard dependency. Decoding a
`referral_qr.png` generated by this system needs no zbar at all.

## 6.3 Doctor Account Signup & Login (spec §5.3)

**Responsibilities**: account creation with salted-hash storage; credential verification with
generic failure; session lifecycle; audit of every auth event.

```python
class AuthService:
    def __init__(self, users: UserRepository, sessions: SessionRepository,
                 audit: AuditRepository, settings: Settings) -> None
    def signup(self, email: str, password: str, role: Role = Role.DOCTOR) -> User
        # raises WeakPasswordError (len < 8), EmailAlreadyRegisteredError
    def login(self, email: str, password: str) -> Session
        # raises InvalidCredentialsError (generic — never reveals which field failed)
    def logout(self, session_id: str) -> None
    def user_for_session(self, session_id: str) -> User | None   # None = expired/unknown
```

- **Password hashing**: PBKDF2-HMAC-SHA256 (`hashlib.pbkdf2_hmac`), 16-byte per-user random
  salt, iterations from settings (default 390,000), stored as
  `pbkdf2_sha256$390000$<salt_b64>$<hash_b64>`; verification via `hmac.compare_digest`.
  Plaintext passwords never stored or logged (spec §4.3.2).
- **Sessions**: `secrets.token_urlsafe(32)` token in an `HttpOnly`, `SameSite=Lax` cookie
  (`ms_session`); server-side row in `sessions` with `expires_at = now + 12h`
  (assumption A3). Every protected route resolves the user through `user_for_session`;
  unauthenticated browser access redirects to `/login` (auth gate, rule 2).
- **Roles**: `doctor` (scan/view) and `state_officer` (Stage 2 aggregate view; provisionable in
  the schema now, no route uses it yet). Admin: out of scope (spec TBD).
- **Audit**: `SIGNUP`, `LOGIN_SUCCESS`, `LOGIN_FAILURE`, `LOGOUT` rows via `AuditRepository`
  with actor + timestamp (rule 5).

## 6.4 QR Scan & Referral Record Display (spec §5.4)

**Responsibilities**: decode → decrypt → validate → dedup-persist → display; prior-visit view;
all-or-nothing rejection; cloud-unavailable fallback.

```python
@dataclass(frozen=True)
class ScanOutcome:
    record: VisitRecord          # the single merged record
    first_scan: bool             # True when this scan registered the visit
    prior_visits: tuple[VisitRecord, ...]
    cloud_save_pending: bool     # True only in the DB-unavailable fallback

class ScanService:
    def __init__(self, visits: VisitRepository, audit: AuditRepository,
                 key: bytes) -> None
    def process_scan(self, image_bytes: bytes, actor: User) -> ScanOutcome
        # raises QrDecodeError, ReferralQrError, CloudUnavailableError
```

**Flow** (sequence for spec §5.4.2):

1. `decode_qr_text` → failure: audit `QR_SCAN_UNREADABLE` (success=0), raise `QrDecodeError`
   → user sees `Could not read the QR code — please retake the scan.` Nothing persisted.
2. `decode_and_validate` → failure: audit `QR_SCAN_REJECTED` (success=0), raise
   `ReferralQrError` → user sees `Invalid referral QR.` **No record fields are shown** —
   the function returns a complete `VisitRecord` or raises; there is no partial state
   (rule 7 prohibition, enforced by the type signature).
3. `first_scan = visits.insert_if_absent(record, source="scan")` — atomic
   `INSERT ... ON CONFLICT (visit_id) DO NOTHING`; two concurrent scans of the same visit
   produce exactly one row (spec §5.4.3.4), both get the same subsequent display.
4. `record = visits.get(visit_id)` — the **single merged record**; if the visit was already
   synced (source `sync`), the scan displays the existing row without duplicating (rule 6).
5. `prior_visits = visits.list_by_patient(pid, before=visit_timestamp)` (rule 6 history offer).
6. Audit `QR_SCAN_SUCCESS` with visit reference.
7. Return `ScanOutcome`.

**Cloud-unavailable fallback (resolves spec §5.4.3.3)**: steps 3–5 are wrapped; on repository
connection failure the service returns the record decrypted from the QR payload with
`cloud_save_pending=True` — the UI shows the record plus
`Cloud save pending — the record is safe on the slip.` No data is lost (the slip and the PHC
local store still hold it); the audit row records the deferred persist (success=0).

## 6.5 Offline-to-Cloud Sync (spec §5.5)

**Responsibilities**: oldest-first push of queued visits; per-visit idempotent acks; retry with
backoff; status visibility; zero local deletion.

### 6.5.1 Wire Contract (`sync/protocol.py` — shared by client and server)

```python
@dataclass(frozen=True)
class SyncVisitAck:
    visit_id: str
    status: Literal["new", "already_registered", "rejected"]
    reason: str | None               # server validation reason when rejected

@dataclass(frozen=True)
class SyncRequest:                    # resolves spec §6.4.2 client metadata TBD (A4)
    facility_id: str
    submitted_at: str                # ISO 8601 UTC
    client_version: str
    batch_id: str                    # uuid4 — for tracing one push attempt
    visits: list[dict[str, Any]]     # canonical visit JSON, 1..100 entries
```

### 6.5.2 Client (`sync/client.py`)

```python
@dataclass(frozen=True)
class SyncReport:
    synced: int                      # new + already_registered (both end 'synced' locally)
    already_registered: int
    rejected: int
    queued_remaining: int
    aborted_reason: str | None        # e.g. 'Cloud unreachable — N visits remain queued.'

class SyncClient:
    def __init__(self, base_url: str, api_key: str, batch_size: int = 50,
                 max_attempts: int = 5, timeout_s: float = 10.0) -> None
    def run(self, store: LocalVisitStore) -> SyncReport
```

**Algorithm**:

1. `pending = store.pending_visits()` — `sync_status='queued'` ordered by `visit_timestamp`
   ASC (oldest-first, rule 2).
2. Chunk into batches of `batch_size`; for each batch, `POST /api/v1/sync/visits` with
   `Authorization: Bearer <facility_api_key>` (Stage 1 shared secret, assumption A4).
3. Apply per-visit acks: `new` or `already_registered` → `store.mark_synced(visit_id)`
   (rule 3 idempotency — a duplicate upload still ends `synced`, never a duplicate row);
   `rejected` → `store.mark_rejected(visit_id, reason)` (rule 6 — flagged, surfaced, kept).
4. Network error or HTTP 5xx → exponential backoff **2s, 4s, 8s, 16s, 32s** for the batch
   (max 5 attempts), then abort the run: remaining records stay `queued`, nothing is deleted
   (rule 5). The CLI prints `Cloud unreachable — N visits remain queued.`
5. Connection loss mid-run is safe by construction: only acked records are marked; the
   unacked record is re-sent next run and deduplicated server-side (spec §5.5.3.1).
6. CLI prints the final `X synced, Y queued, Z rejected` line (rule 4); `sync-status`
   subcommand shows the same counts without pushing.

### 6.5.3 Server Endpoint (see §7 for the HTTP contract)

Per visit in the batch, independently: validate against pydantic `VisitRecord` → invalid ⇒
ack `rejected` with a reason code; valid ⇒ `insert_if_absent(source="sync")` ⇒ ack `new` or
`already_registered`. One bad record never blocks the batch (spec §5.5.3.3). Facility API key
checked once per request.

## 6.6 Urine Strip Classifier Prototype (spec §5.6) — Module View

Isolated in `mamashield.ml`; **no other package imports it and it imports none of them**
(structural enforcement of the "no live clinical use" prohibition — the triage engine has no
code path that can reach a model). Full training pipeline, metrics, and export design: §10.

```python
# ml/dataset.py
def load_dataset(data_dir: Path, min_per_class: int = 15,
                 val_split: float = 0.2) -> tuple[Dataset, Dataset, dict[str, int]]
    # raises DatasetError with the specific problem (missing folder, empty class, ...)

# ml/train.py
def train(data_dir: Path, epochs: int = 10, batch_size: int = 16,
          lr: float = 3e-4, out_dir: Path = ...) -> TrainReport

# ml/evaluate.py
def evaluate(model: nn.Module, loader: DataLoader) -> MetricsReport
    # accuracy + per-class precision/recall/F1 from the confusion matrix (no sklearn)

# ml/export_onnx.py
def export_onnx(model: nn.Module, out_path: Path) -> None
```

<!-- __CONTINUE__ -->


