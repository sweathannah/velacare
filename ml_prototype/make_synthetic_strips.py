"""Generate SYNTHETIC light-box photos (tray card + dipped strip) to exercise the whole pipeline
before real strips are photographed. Never use a model trained on this data clinically.

It mimics the variation the real protocol must cover:
  - strip batch      : each batch has its own small pad-colour offset (manufacturing variation)
  - LED brightness   : 4 levels
  - age after dipping: 30-120 s (colour keeps developing, so later reads are slightly darker)
  - white balance    : small per-photo colour cast (in real use exposure/WB are locked, this is the residue)
  - placement        : small shift / rotation / perspective of the tray, blur, sensor noise, JPEG

Output: <out>/<class>/<batch>_<n>.jpg + <out>/manifest.csv
Filenames start with the batch ID, because training splits by batch.

    python make_synthetic_strips.py --batches 12 --per-class 40
"""
from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path

import cv2
import numpy as np

from strip_card import CARD_H, CARD_W, FOLDERS, GRADES, PROTEIN_CHART, render_card

PHOTO_W, PHOTO_H = 1024, 768
LED_LEVELS = [0.7, 0.85, 1.0, 1.15]


def pad_colour(grade: str, batch_offset: np.ndarray, age_s: float, rnd: random.Random) -> np.ndarray:
    base = np.array(PROTEIN_CHART[grade], float)
    develop = 1.0 - 0.0007 * (age_s - 60)                 # +-4% darker/lighter around the 60 s read time
    noise = np.array([rnd.gauss(0, 4) for _ in range(3)])  # dipping/soak variation
    return np.clip(base * develop + batch_offset + noise, 0, 255)


def simulate_photo(card_rgb: np.ndarray, led: float, rnd: random.Random) -> np.ndarray:
    # place the card in the light box with a slightly different pose each time
    scale = rnd.uniform(1.25, 1.4)
    cw, ch = CARD_W * scale, CARD_H * scale
    cx = PHOTO_W / 2 + rnd.uniform(-40, 40)
    cy = PHOTO_H / 2 + rnd.uniform(-30, 30)
    ang = np.deg2rad(rnd.uniform(-5, 5))
    corners = np.array([[-cw / 2, -ch / 2], [cw / 2, -ch / 2], [cw / 2, ch / 2], [-cw / 2, ch / 2]])
    rot = np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]])
    dst = (corners @ rot.T + [cx, cy] + np.array([[rnd.uniform(-8, 8), rnd.uniform(-8, 8)] for _ in range(4)]))
    src = np.float32([[0, 0], [CARD_W, 0], [CARD_W, CARD_H], [0, CARD_H]])
    H = cv2.getPerspectiveTransform(src, np.float32(dst))
    bg = np.full((PHOTO_H, PHOTO_W, 3), (205, 205, 200), np.uint8)
    photo = cv2.warpPerspective(card_rgb, H, (PHOTO_W, PHOTO_H), dst=bg, borderMode=cv2.BORDER_TRANSPARENT)

    # lighting: LED level, colour cast, vignetting, sensor gamma
    lin = (photo / 255.0) ** 2.2
    cast = np.array([rnd.uniform(0.9, 1.1), 1.0, rnd.uniform(0.88, 1.1)])
    yy, xx = np.mgrid[0:PHOTO_H, 0:PHOTO_W]
    r2 = ((xx - PHOTO_W / 2) / PHOTO_W) ** 2 + ((yy - PHOTO_H / 2) / PHOTO_H) ** 2
    vignette = (1 - 0.35 * r2)[..., None]
    lin = lin * led * cast * vignette
    out = np.clip(lin, 0, 1) ** (1 / rnd.uniform(2.0, 2.4)) * 255

    out = cv2.GaussianBlur(out.astype(np.float32), (0, 0), rnd.uniform(0.3, 1.1))
    out += np.random.default_rng(rnd.randrange(1 << 30)).normal(0, rnd.uniform(1.5, 4), out.shape)
    return np.clip(out, 0, 255).astype(np.uint8)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/synthetic")
    ap.add_argument("--batches", type=int, default=12)
    ap.add_argument("--per-class", type=int, default=40, help="photos per class per batch")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    rnd = random.Random(args.seed)
    out = Path(args.out)
    rows = []
    for b in range(1, args.batches + 1):
        batch = f"B{b:02d}"
        offset = np.array([rnd.gauss(0, 5), rnd.gauss(0, 5), rnd.gauss(0, 6)])
        for grade in GRADES:
            folder = out / FOLDERS[grade]
            folder.mkdir(parents=True, exist_ok=True)
            for n in range(args.per_class):
                led, age = rnd.choice(LED_LEVELS), rnd.uniform(30, 120)
                others = [tuple(rnd.randint(120, 240) for _ in range(3)) for _ in range(4)]
                card = np.array(render_card(pad_colour(grade, offset, age, rnd), others))
                photo = simulate_photo(card, led, rnd)
                path = folder / f"{batch}_{n:03d}.jpg"
                cv2.imwrite(str(path), cv2.cvtColor(photo, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, rnd.randint(80, 95)])
                rows.append([str(path.relative_to(out)), grade, batch, led, round(age)])
        print(f"  batch {batch} done")
    with open(out / "manifest.csv", "w", newline="") as f:
        csv.writer(f).writerows([["file", "grade", "batch", "led_level", "age_s"], *rows])
    print(f"Wrote {len(rows)} synthetic photos to {out}/ (+ manifest.csv)")


if __name__ == "__main__":
    main()
