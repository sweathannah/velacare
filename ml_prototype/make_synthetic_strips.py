"""Generate FAKE urine-strip pad photos so the training pipeline can be tested end to end
before real dipped strips are photographed.

Never use a model trained on this data clinically. It only proves the code runs.

    python make_synthetic_strips.py --out data/synthetic --per-class 120
"""
import argparse
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

# Approximate protein-pad colours (tetrabromophenol blue): yellow -> green -> blue-green.
# Replace with colours measured from your actual strip brand's chart.
PAD_RGB = {
    "negative": (226, 222, 92),
    "trace": (196, 214, 96),
    "1plus": (156, 196, 102),
    "2plus": (108, 170, 120),
    "3plus": (64, 140, 132),
}


def jitter(rgb, amount):
    return tuple(max(0, min(255, int(c + random.uniform(-amount, amount)))) for c in rgb)


def make_image(rgb, size=224):
    bg = jitter((235, 232, 225), 25)  # paper/table background
    img = Image.new("RGB", (size, size), bg)
    d = ImageDraw.Draw(img)
    # the white strip
    sx = random.randint(70, 100)
    d.rectangle([sx, 0, sx + 46, size], fill=jitter((248, 248, 245), 8))
    # the protein pad, plus a neighbouring pad of another chemistry
    py = random.randint(70, 120)
    d.rectangle([sx + 4, py, sx + 42, py + 38], fill=jitter(rgb, 10))
    d.rectangle([sx + 4, py - 50, sx + 42, py - 12], fill=jitter((230, 200, 150), 20))
    # lighting: brightness tint + blur + noise
    tint = random.uniform(0.75, 1.15)
    img = img.point(lambda p: max(0, min(255, int(p * tint))))
    img = img.rotate(random.uniform(-12, 12), fillcolor=bg).filter(ImageFilter.GaussianBlur(random.uniform(0, 1.4)))
    noise = Image.effect_noise((size, size), random.uniform(5, 20)).convert("RGB")
    return Image.blend(img, noise, 0.06)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/synthetic")
    ap.add_argument("--per-class", type=int, default=120)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    random.seed(args.seed)
    for label, rgb in PAD_RGB.items():
        folder = Path(args.out) / label
        folder.mkdir(parents=True, exist_ok=True)
        for i in range(args.per_class):
            make_image(rgb).save(folder / f"{label}_{i:04d}.jpg", quality=90)
    print(f"Wrote {args.per_class * len(PAD_RGB)} synthetic images to {args.out}/<class>/")


if __name__ == "__main__":
    main()
