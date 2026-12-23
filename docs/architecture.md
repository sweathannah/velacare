# Architecture

```
 PRIMARY HEALTH CENTRE (offline)                          HUAWEI CLOUD
 ┌───────────────────────────────┐                        ┌────────────────────────────────────┐
 │ firmware/  sensors: BP, SpO2, │                        │ ECS: cloud/ (FastAPI)              │
 │            pulse, strip camera│                        │   /api/sync  <- kits (X-Kit-Key)   │
 │      │ measurements JSON      │                        │   /signup /login  doctors          │
 │      v                        │   sync when signal     │   /scan -> /api/scan -> /visits/id │
 │ kit/rules/triage.py           │ ─────────────────────> │   /dashboard  referral queue       │
 │   GREEN/AMBER/RED + reasons   │   (kit/sync)           │        │                           │
 │   SQLite (visits.db)          │                        │        v                           │
 │ kit/qr_engine/make_qr.py      │                        │ RDS for MySQL (or GaussDB)         │
 │   encrypted QR slip ──────────┼── patient carries ──┐  │ DCS Redis: live RED alerts (next)  │
 └───────────────────────────────┘     the slip        │  │ OBS: strip photos for training     │
                                                       │  │ ModelArts: train strip model       │
 REFERRAL HOSPITAL                                     │  │ ModelArts Studio: LLM referral note│
 ┌───────────────────────────────┐                     │  └────────────────────────────────────┘
 │ doctor's phone/laptop browser │ <───────────────────┘
 │ camera scans QR -> record     │  works even if the kit has NOT synced yet:
 └───────────────────────────────┘  the QR itself carries the encrypted record
```

## Why the QR carries the record and not only an ID

You described "scan an ID, then look it up in the database." That breaks when the PHC never got signal: the
patient arrives before the data does. So the QR carries **both**:
- `visit_id`: the cloud looks it up. If the kit already synced, the doctor sees the synced record plus history.
- The encrypted record itself: if the kit has not synced, the platform still shows everything and saves it.
  When the kit syncs later, the same `visit_id` is merged, never duplicated.

## Huawei services map

| Service | Role | Status |
|---|---|---|
| ECS | Hosts `cloud/` (Docker) | ready to deploy, see `deploy_huawei_cloud.md` |
| RDS for MySQL | Users, visits, scan audit log | supported via `DATABASE_URL` |
| GaussDB | Alternative DB (PostgreSQL-compatible) | supported via `DATABASE_URL` (driver note in deploy doc) |
| DCS Redis | Push RED referrals to hospital dashboards instantly | next |
| OBS | Strip photos for retraining | next |
| ModelArts | Train strip classifier (`ml_prototype/`) | script ready, needs real photos |
| ModelArts Studio (MaaS) | LLM writes referral note, never sets risk | placeholder on record page |
| MindSpore Lite + Ascend 310B | Strip model offline on the kit | export path documented |
| CodeArts | Requirements/design (`docs/specs/`), pipeline | specs imported |
