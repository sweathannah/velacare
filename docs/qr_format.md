# Referral QR format v1 (`MS1.`)

Implemented identically in `kit/qr_engine/crypto.py` and `cloud/app/qr_codec.py`.

```
QR text = "MS1." + base64url_nopad( nonce(12 bytes) || AES-256-GCM(key, plaintext, aad="MS1") )
plaintext = compact JSON array (18 items, below)
key = MAMASHIELD_QR_KEY (32 random bytes, base64url), the same on every kit and the cloud
```

| # | Field | Encoding |
|---|-------|----------|
| 0 | schema_version | `1` |
| 1 | visit_id | UUID without dashes |
| 2 | anonymous_patient_id | string |
| 3 | facility | string |
| 4 | visit_timestamp | ISO local time |
| 5 | gestational_age_weeks | int |
| 6 | history | bits: 1=previous pre-eclampsia, 2=chronic hypertension, 4=diabetes |
| 7–10 | bp_systolic_1, bp_diastolic_1, bp_systolic_2, bp_diastolic_2 | int |
| 11 | pulse_bpm | int |
| 12 | spo2_pct | int |
| 13 | urine_protein | 0..4 = Negative, Trace, 1+, 2+, 3+ |
| 14 | symptoms | bits: 1=severe headache, 2=blurred vision, 4=upper abdominal pain, 8=face/hand swelling |
| 15 | triage_level | `G` / `A` / `R` |
| 16 | reason codes | `"R2,A1,A2"` in order (text is rebuilt from code and values) |
| 17 | trend_note | 0=none, 1=first visit, 2=rising BP trend |

**Why compact?** The full JSON with Fernet made a ~650-character QR (version ~25), too dense for a thermal printer.
This format comes to about 250 characters.
**Why AES-GCM?** It is authenticated: change one byte and decryption fails, so the platform rejects the whole QR.
**No PII:** the kit refuses to encode any field outside the whitelist, and the cloud schema forbids extra fields.

**Plain text on the slip (not encrypted):** `BP: 145/95 | Protein: 2+ | RED`, readable with no device.

**Later (production):** use a key per facility or kit with a key ID in the prefix (`MS2.<kid>.`), so one lost kit
does not expose every slip.
