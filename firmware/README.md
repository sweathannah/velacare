# firmware/: kit hardware (embedded engineer)

Microcontroller / Raspberry Pi code goes here. Suggested layout:

```
firmware/
  esp32/        # sensor reading: BP cuff, pulse oximeter (pulse + SpO2), buttons, printer
  pi/           # if a Pi / Ascend 310B board runs the strip camera + on-device model
```

## Contract with the Python side

The firmware's job is to produce **measurements**. Triage, QR and sync stay in `kit/`.
Send one JSON object per visit (over serial/USB or a file) with these fields.
Names must match `kit/rules/triage.py` → `Visit`:

```json
{
  "bp_systolic_1": 145, "bp_diastolic_1": 95,
  "bp_systolic_2": 142, "bp_diastolic_2": 93,
  "pulse_bpm": 96, "spo2_pct": 97,
  "urine_protein": "2+"
}
```

History and symptom answers come from the health worker (keypad or screen) and are added before triage.
Ranges accepted: systolic 50–300, diastolic 30–200, pulse 20–250, SpO2 50–100,
protein one of `Negative | Trace | 1+ | 2+ | 3+`.
