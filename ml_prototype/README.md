# ml_prototype/: AI models

## 1. Urine strip reader (image → Negative / Trace / 1+ / 2+ / 3+)

```bash
pip install -r requirements.txt                       # torch etc. (big, so only on the training machine)
python make_synthetic_strips.py --per-class 120       # FAKE data, only to test the pipeline
python train_strip_classifier.py --data data/synthetic --check-only
python train_strip_classifier.py --data data/synthetic --epochs 5
```

**Real data:** photograph dipped strips under the kit's own camera and light, sorted into
`data/strips/{negative,trace,1plus,2plus,3plus}/`. Aim for 200+ per class, from several strip
batches and lighting conditions, with labels confirmed by a lab reading. Store photos in **Huawei OBS**.

**To the device (Ascend 310B):** the script exports `strip_classifier.onnx`, then
- Ascend NPU: `atc --model=strip_classifier.onnx --framework=5 --output=strip_classifier --soc_version=Ascend310B1` (gives `.om`)
- MindSpore Lite: `converter_lite --fmk=ONNX --modelFile=strip_classifier.onnx --outputFile=strip_classifier` (gives `.ms`)

**Training on ModelArts:** create a PyTorch training job, point code to this folder and data to the OBS bucket,
and use the same command line.

Until it is clinically validated, the model only **suggests** a grade. The health worker confirms it, and the
confirmed grade feeds triage.

## 2. Risk decision (vitals + symptoms → GREEN / AMBER / RED)

This is **deliberately rules, not ML**, for now: `kit/rules/triage.py`. Reasons:
- Every decision must show its exact clinical reason (a clinician can audit "BP 165/108 ≥ 160/110").
- There is no labelled outcome data yet. A model trained on synthetic data would only re-learn our own rules
  while looking "accurate".
- The pitch says it plainly: *"LLM writes the referral note. Never sets the risk."*

Later, once real visits with outcomes are on the cloud (RDS), an ML risk score can run **alongside** the rules
as an advisory signal ("model estimates high risk"). It should never override them.
