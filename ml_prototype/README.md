# ml_prototype/: AI urine-strip reader (Module 1)

Reading the protein pad by eye is inconsistent. The kit's light box fixes the light and camera position.
Each strip sits on a tray beside a printed card with colour-reference patches, and the reader does the rest.

```
capture.py          0  capture with LOCKED exposure + white balance            (kit camera, untested here)
strip_reader.py     1  locate the card (4 ArUco markers) and straighten it
                    2  measure the printed neutral + protein-chart patches
                    3  colour-correct the whole card from those patches
                    4  crop the protein pad
                    5  classify: small CNN (ONNX) -> Negative / Trace / 1+ / 2+ / 3+ + confidence
                       (before a model exists: colour-distance baseline vs the chart on the card)
                    6  below the confidence threshold -> "compare by eye and confirm, or repeat the test"
strip_card.py       tray-card layout and reference colours, printable template
train_strip_classifier.py   batch-split training, threshold calibration, test report, ONNX export
make_synthetic_strips.py    fake light-box photos to exercise everything before real strips exist
tests/test_reader.py        pipeline checks
```

## Run it

```bash
pip install -r requirements-train.txt           # or requirements.txt if you only read strips
python make_synthetic_strips.py --batches 12 --per-class 40      # ~2400 fake photos, ~25 min
python strip_reader.py data/synthetic/2plus/B01_005.jpg --debug debug.png    # step-by-step picture
python train_strip_classifier.py --data data/synthetic --check-only          # shows the batch split
python train_strip_classifier.py --data data/synthetic --epochs 30
python strip_reader.py data/synthetic/1plus/B05_010.jpg --model runs/latest --debug debug.png
python strip_card.py --out card_template.png    # print this for the tray
python -m pytest -q tests
```

## Data protocol (real strips)

- Dip strips in solutions of **known albumin concentration** for each grade.
- Photograph across **strip batches**, **LED brightness levels** and **ages after dipping** (e.g. 30–120 s).
- Name files `<BATCH>_<n>.jpg` inside the class folder: `data/strips/1plus/B07_0042.jpg`.
- Training, validation and test sets are **split by strip batch**, so the test score is on strips from
  batches the model has never seen. You need at least 5 batches (default: 2 for validation, 2 for test).
- Store photos in **Huawei OBS**. Train on **ModelArts** with the same command.
- Replace `PROTEIN_CHART` in `strip_card.py` with your strip brand's chart colours, and `NEUTRALS` with
  colorimeter readings of the printed card.

## Confidence threshold

The training script picks the threshold on the **validation** batches: the lowest confidence at which
auto-accepted reads are still at least 97% accurate (`--target-acc`). It saves the value in `model_config.json`.
Below it, the screen asks the health worker to compare by eye or repeat the test.
Either way the health worker confirms the grade before it reaches triage.

## To the device (Ascend 310B)

`strip_classifier.onnx` (input `pad`: 1×3×32×32) converts with either:
- Ascend NPU: `atc --model=strip_classifier.onnx --framework=5 --output=strip_classifier --soc_version=Ascend310B1`
- MindSpore Lite: `converter_lite --fmk=ONNX --modelFile=strip_classifier.onnx --outputFile=strip_classifier`

Steps 1–4 are plain OpenCV/numpy and run on the board's CPU.

## Honest status

- Synthetic data is cleaner than real strips, so expect lower accuracy and more "confirm by eye" on real photos.
- `capture.py` has not been run on the kit's camera yet.
- Nothing is clinically validated. The reader only suggests a grade.

## Risk decision (vitals + symptoms → GREEN / AMBER / RED)

This is **deliberately rules, not ML**, for now: `kit/rules/triage.py`. Every decision shows its exact clinical
reason, and there is no labelled outcome data yet. An ML risk score can later run **alongside** the rules as
an advisory signal. It should never override them.
