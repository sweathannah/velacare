"""Vela Care urine-strip reader: photo -> protein grade + confidence. Runs offline.

Pipeline (each step is a function below):
  1. locate_card()      find the 4 ArUco markers on the tray card, warp the photo to the card frame
  2. measure_patches()  read the printed neutral + protein-chart patches
  3. colour_correct()   fit a colour-correction matrix from the patches, apply it to the card
  4. crop_pad()         cut out the protein pad
  5. classify           small CNN (ONNX, runs on the Ascend NPU via MindSpore Lite / ATC in the kit)
                        or, before a model is trained, a colour-distance baseline against the
                        chart patches printed on the same card
  6. decide             below the confidence threshold -> ask the health worker to confirm by eye

    python strip_reader.py photo.jpg                          # baseline classifier
    python strip_reader.py photo.jpg --model runs/latest      # trained CNN
    python strip_reader.py photo.jpg --debug debug.png        # step-by-step picture of the pipeline

The reader only SUGGESTS a grade. The health worker confirms it before it reaches triage.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from strip_card import (ARUCO_DICT, CARD_H, CARD_W, GRADES, MARKER_SIZE, MARKERS, PAD_BOX, PAD_INNER,
                        PATCH_BOXES, PATCH_TRUE)

DEFAULT_THRESHOLD = 0.80
CROP_SIZE = 32


class ReaderError(Exception):
    """A photo the reader cannot use. The message is shown to the health worker."""


@dataclass
class ReadResult:
    grade: str
    confidence: float
    needs_confirmation: bool
    message: str
    probabilities: dict[str, float]
    method: str
    threshold: float
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- colour maths
def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    c = np.asarray(c, float) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055) * 255.0


_TO_LIN = srgb_to_linear(np.arange(256)).astype(np.float32)                     # uint8 -> linear
_FROM_LIN = np.round(linear_to_srgb(np.linspace(0, 1, 4096))).astype(np.uint8)  # linear (12-bit) -> uint8


def srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    lin = srgb_to_linear(rgb)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = lin @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


# ---------------------------------------------------------------- 1. locate
_DETECTOR = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, ARUCO_DICT)),
                                    cv2.aruco.DetectorParameters())


def locate_card(photo_rgb: np.ndarray) -> tuple[np.ndarray, list[np.ndarray]]:
    """Return the photo warped into the canonical card frame, plus the detected marker outlines."""
    corners, ids, _ = _DETECTOR.detectMarkers(cv2.cvtColor(photo_rgb, cv2.COLOR_RGB2GRAY))
    found = {int(i): c.reshape(4, 2) for i, c in zip(ids.flatten(), corners)} if ids is not None else {}
    found = {k: v for k, v in found.items() if k in MARKERS}
    if len(found) < 3:
        raise ReaderError(f"Tray card not found ({len(found)}/4 markers visible). "
                          "Check the tray is seated and the lid is closed, then retake.")
    src, dst = [], []
    for mid, pts in found.items():
        x, y = MARKERS[mid]
        s = MARKER_SIZE
        dst += [[x, y], [x + s, y], [x + s, y + s], [x, y + s]]
        src += pts.tolist()
    H, _ = cv2.findHomography(np.float32(src), np.float32(dst), cv2.RANSAC, 3.0)
    card = cv2.warpPerspective(photo_rgb, H, (CARD_W, CARD_H), flags=cv2.INTER_AREA)
    return card, list(found.values())


# ---------------------------------------------------------------- 2-3. colour
def _inner(box, shrink=0.2):
    x, y, w, h = box
    dx, dy = int(w * shrink), int(h * shrink)
    return x + dx, y + dy, w - 2 * dx, h - 2 * dy


def measure_patches(card_rgb: np.ndarray) -> dict[str, np.ndarray]:
    out = {}
    for name, box in PATCH_BOXES.items():
        x, y, w, h = _inner(box)
        out[name] = np.median(card_rgb[y:y + h, x:x + w].reshape(-1, 3), axis=0)
    return out


def colour_correct(card_rgb: np.ndarray, measured: dict[str, np.ndarray]) -> tuple[np.ndarray, float, list[str]]:
    """Least-squares 3x3 matrix + offset in linear RGB mapping measured patch colours to their true
    printed colours. Returns (corrected card, mean residual dE, warnings)."""
    warnings = []
    names = list(PATCH_BOXES)
    meas = np.array([measured[n] for n in names])
    if meas[names.index("white")].max() >= 252:
        warnings.append("Image is over-exposed (white patch clipped). Lower the LED level.")
    if meas[names.index("dark_grey")].max() <= 6:
        warnings.append("Image is too dark. Check the LEDs.")
    A = np.hstack([srgb_to_linear(meas), np.ones((len(names), 1))])
    T = srgb_to_linear(np.array([PATCH_TRUE[n] for n in names]))
    M, *_ = np.linalg.lstsq(A, T, rcond=None)
    # Whole-card correction through lookup tables (about 10x faster: matters on the kit's small CPU)
    lin = _TO_LIN[card_rgb.reshape(-1, 3)]
    out = (lin @ M[:3].astype(np.float32) + M[3].astype(np.float32))
    corrected = _FROM_LIN[np.clip(out * (len(_FROM_LIN) - 1), 0, len(_FROM_LIN) - 1).astype(np.int32)]
    corrected = corrected.reshape(card_rgb.shape)
    fitted = linear_to_srgb(A @ M)
    residual = float(np.mean(np.linalg.norm(srgb_to_lab(fitted) - srgb_to_lab(np.array([PATCH_TRUE[n] for n in names])), axis=1)))
    if residual > 6:
        warnings.append(f"Colour correction is poor (residual dE {residual:.1f}). Check the card is clean and the lighting is even.")
    return np.clip(corrected, 0, 255).astype(np.uint8), residual, warnings


# ---------------------------------------------------------------- 4. crop
def crop_pad(card_rgb: np.ndarray) -> np.ndarray:
    x, y, w, h = PAD_INNER
    return cv2.resize(card_rgb[y:y + h, x:x + w], (CROP_SIZE, CROP_SIZE), interpolation=cv2.INTER_AREA)


def extract_pad(photo_rgb: np.ndarray) -> dict:
    """Steps 1-4. Used by training too, so the model always sees exactly what the kit sees."""
    card, markers = locate_card(photo_rgb)
    measured = measure_patches(card)
    corrected, residual, warnings = colour_correct(card, measured)
    return {"card": card, "markers": markers, "corrected": corrected, "pad": crop_pad(corrected),
            "residual": residual, "warnings": warnings}


# ---------------------------------------------------------------- 5. classify
def baseline_probs(pad_rgb: np.ndarray, temperature: float = 2.5) -> np.ndarray:
    """Distance in Lab from the pad's mean colour to each printed chart colour -> softmax."""
    lab = srgb_to_lab(pad_rgb.reshape(-1, 3).mean(0))
    refs = srgb_to_lab(np.array([PATCH_TRUE[f"chart_{g}"] for g in GRADES]))
    d = np.linalg.norm(refs - lab, axis=1)
    e = np.exp(-(d - d.min()) / temperature)
    return e / e.sum()


class CNNClassifier:
    """Loads a trained run folder (strip_classifier.onnx + model_config.json) with ONNX Runtime."""

    def __init__(self, run_dir: str | Path):
        import onnxruntime as ort
        run_dir = Path(run_dir)
        if run_dir.name == "latest" and not run_dir.is_dir():
            run_dir = Path(run_dir.read_text().strip())
        self.config = json.loads((run_dir / "model_config.json").read_text())
        self.session = ort.InferenceSession(str(run_dir / "strip_classifier.onnx"), providers=["CPUExecutionProvider"])
        self.threshold = float(self.config["threshold"])

    def probs(self, pad_rgb: np.ndarray) -> np.ndarray:
        x = (pad_rgb.astype(np.float32) / 255.0 - 0.5) / 0.25
        logits = self.session.run(None, {"pad": x.transpose(2, 0, 1)[None]})[0][0]
        e = np.exp(logits - logits.max())
        return e / e.sum()


# ---------------------------------------------------------------- 6. decide
def read_strip(photo_rgb: np.ndarray, model: CNNClassifier | None = None,
               threshold: float | None = None) -> tuple[ReadResult, dict]:
    steps = extract_pad(photo_rgb)
    if model is not None:
        p, method, thr = model.probs(steps["pad"]), "cnn", threshold or model.threshold
    else:
        p, method, thr = baseline_probs(steps["pad"]), "colour-baseline", threshold or DEFAULT_THRESHOLD
    i = int(np.argmax(p))
    conf = float(p[i])
    low = conf < thr or bool(steps["warnings"])
    if low:
        msg = (f"Not sure ({conf:.0%}). Compare the pad with the chart by eye and confirm, "
               "or repeat the test with a new strip.")
    else:
        msg = f"Reads {GRADES[i]} ({conf:.0%}). Health worker: confirm to use this result."
    result = ReadResult(GRADES[i], round(conf, 4), low, msg, {g: round(float(v), 4) for g, v in zip(GRADES, p)},
                        method, thr, steps["warnings"])
    return result, steps


# ---------------------------------------------------------------- debug picture
def debug_panel(photo_rgb: np.ndarray, steps: dict, result: ReadResult) -> np.ndarray:
    """One image showing every step. Good for slides and for checking a bad read."""
    from PIL import Image, ImageDraw, ImageFont

    def font(size, bold=False):
        for n in (("arialbd.ttf" if bold else "arial.ttf"), "DejaVuSans.ttf"):
            try:
                return ImageFont.truetype(n, size)
            except OSError:
                pass
        return ImageFont.load_default()

    TW, TH = 480, 320
    shown = photo_rgb.copy()
    for m in steps["markers"]:
        cv2.polylines(shown, [m.astype(np.int32)], True, (40, 220, 120), 4)
    tiles = [("1  Photo, tray markers found", shown), ("2  Card located and straightened", steps["card"]),
             ("3  Colour-corrected with the printed patches", steps["corrected"].copy())]
    c = tiles[2][1]
    for name, (x, y, w, h) in PATCH_BOXES.items():
        cv2.rectangle(c, (x, y), (x + w, y + h), (40, 160, 255), 1)
    x, y, w, h = PAD_BOX
    cv2.rectangle(c, (x - 3, y - 3), (x + w + 3, y + h + 3), (255, 60, 60), 2)

    canvas = Image.new("RGB", (TW * 2 + 30, (TH + 40) * 2 + 20), (246, 242, 233))
    d = ImageDraw.Draw(canvas)
    for k, (title, img) in enumerate(tiles):
        cx, cy = 10 + (k % 2) * (TW + 10), 10 + (k // 2) * (TH + 40)
        im = Image.fromarray(img)
        im.thumbnail((TW, TH))
        canvas.paste(im, (cx + (TW - im.width) // 2, cy + 30 + (TH - im.height) // 2))
        d.text((cx, cy + 6), title, fill=(18, 53, 36), font=font(17, True))

    cx, cy = 10 + TW + 10, 10 + TH + 40
    d.text((cx, cy + 6), "4  Protein pad, 5  classifier, 6  decision", fill=(18, 53, 36), font=font(17, True))
    pad = Image.fromarray(steps["pad"]).resize((120, 120), Image.NEAREST)
    canvas.paste(pad, (cx, cy + 40))
    colour = (200, 120, 0) if result.needs_confirmation else (44, 122, 75)
    d.rounded_rectangle([cx + 135, cy + 40, cx + TW, cy + 100], 12, fill=colour)
    verdict = "CONFIRM BY EYE" if result.needs_confirmation else "ACCEPTED"
    d.text((cx + 150, cy + 50), f"{result.grade}  ·  {result.confidence:.0%}", fill="white", font=font(24, True))
    d.text((cx + 150, cy + 80), f"{verdict}  (threshold {result.threshold:.0%}, {result.method})", fill="white", font=font(13))
    by = cy + 120
    for g in GRADES:
        v = result.probabilities[g]
        d.text((cx + 135, by + 52), g, fill=(60, 60, 60), font=font(14))
        d.rectangle([cx + 210, by + 54, cx + 210 + int(200 * v), by + 66], fill=(26, 67, 59))
        d.text((cx + 215 + int(200 * v), by + 51), f"{v:.0%}", fill=(60, 60, 60), font=font(13))
        by += 24
    d.text((cx, cy + 172), f"colour fit dE {steps['residual']:.1f}", fill=(95, 108, 101), font=font(13))
    for i, w in enumerate(result.warnings[:2]):
        d.text((cx, cy + TH + 12 - 18 * (len(result.warnings[:2]) - i)), "! " + w[:70], fill=(180, 35, 24), font=font(12))
    return np.array(canvas)


def load_rgb(path: str | Path) -> np.ndarray:
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise ReaderError(f"Could not open image {path}")
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


def main() -> None:
    ap = argparse.ArgumentParser(description="Read a urine protein strip from a light-box photo")
    ap.add_argument("photo")
    ap.add_argument("--model", help="trained run folder (or runs/latest); default: colour baseline")
    ap.add_argument("--threshold", type=float, help="override the confidence threshold")
    ap.add_argument("--debug", help="save a step-by-step debug image here")
    args = ap.parse_args()
    photo = load_rgb(args.photo)
    model = CNNClassifier(args.model) if args.model else None
    try:
        result, steps = read_strip(photo, model, args.threshold)
    except ReaderError as e:
        print(json.dumps({"error": str(e)}, indent=2))
        raise SystemExit(2)
    print(json.dumps(asdict(result), indent=2))
    if args.debug:
        cv2.imwrite(args.debug, cv2.cvtColor(debug_panel(photo, steps, result), cv2.COLOR_RGB2BGR))
        print(f"Debug image: {args.debug}")


if __name__ == "__main__":
    main()
