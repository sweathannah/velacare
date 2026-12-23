"""The light-box tray card: geometry and reference colours shared by every step of the strip reader.

The card is printed and fixed in the tray. The dipped strip sits in the slot beside it.

    +--------------------------------------------------------------+
    | [M0]                                                  [M1]   |   M = ArUco markers: locate the card
    |      [WHT][LGR][MGR][DGR]  [NEG][TR ][1+ ][2+ ][3+ ]          |   neutral + protein-chart patches:
    |                                                              |     colour correction and a
    |      ===[ ]=====[ ]=======[PROTEIN]=====[ ]=====[ ]===        |     same-photo colour reference
    | [M2]                                                  [M3]   |
    +--------------------------------------------------------------+

    python strip_card.py --out card_template.png     # printable card (no strip)

All coordinates are in the canonical card frame (CARD_W x CARD_H pixels), which is what
strip_reader.locate_card() warps every photo into.
"""
from __future__ import annotations

import argparse

CARD_W, CARD_H = 600, 400
CARD_BG = (238, 236, 228)

ARUCO_DICT = "DICT_4X4_50"
MARKER_SIZE = 56
MARKERS = {0: (16, 16), 1: (528, 16), 2: (16, 328), 3: (528, 328)}  # id -> top-left corner

GRADES = ["Negative", "Trace", "1+", "2+", "3+"]
FOLDERS = {"Negative": "negative", "Trace": "trace", "1+": "1plus", "2+": "2plus", "3+": "3plus"}

# True printed colours (sRGB). NEUTRALS are measured with a colorimeter on the printed card.
# PROTEIN_CHART must be replaced with the colours from YOUR strip brand's printed chart.
NEUTRALS = {
    "white": (243, 243, 238),
    "light_grey": (196, 196, 192),
    "mid_grey": (128, 128, 126),
    "dark_grey": (62, 62, 62),
}
PROTEIN_CHART = {
    "Negative": (222, 218, 96),
    "Trace": (196, 208, 98),
    "1+": (160, 194, 104),
    "2+": (112, 168, 120),
    "3+": (72, 138, 132),
}

PATCH_W, PATCH_H, PATCH_Y, PATCH_X0, PATCH_GAP = 44, 50, 100, 84, 8


def _patch_boxes() -> dict[str, tuple[int, int, int, int]]:
    names = list(NEUTRALS) + [f"chart_{g}" for g in GRADES]
    boxes = {}
    for i, name in enumerate(names):
        x = PATCH_X0 + i * (PATCH_W + PATCH_GAP) + (12 if i >= len(NEUTRALS) else 0)
        boxes[name] = (x, PATCH_Y, PATCH_W, PATCH_H)
    return boxes


PATCH_BOXES = _patch_boxes()
PATCH_TRUE = {**NEUTRALS, **{f"chart_{g}": c for g, c in PROTEIN_CHART.items()}}

STRIP_BOX = (70, 228, 460, 36)          # white plastic strip
PAD_BOX = (286, 232, 28, 28)            # the protein pad
OTHER_PADS = [(118, 232), (178, 232), (386, 232), (446, 232)]  # other chemistries (ignored)
PAD_INNER = (291, 237, 18, 18)          # what the classifier sees (avoids pad edges)


def render_card(pad_rgb=None, other_pad_rgbs=None):
    """Draw the canonical card (optionally with a strip) as a PIL image."""
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (CARD_W, CARD_H), CARD_BG)
    d = ImageDraw.Draw(img)
    aruco = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, ARUCO_DICT))
    for mid, (x, y) in MARKERS.items():
        m = cv2.aruco.generateImageMarker(aruco, mid, MARKER_SIZE)
        img.paste(Image.fromarray(np.stack([m] * 3, -1)), (x, y))
    try:
        font = ImageFont.truetype("arial.ttf", 11)
    except OSError:
        font = ImageFont.load_default()
    for name, (x, y, w, h) in PATCH_BOXES.items():
        d.rectangle([x, y, x + w - 1, y + h - 1], fill=PATCH_TRUE[name])
        if name.startswith("chart_"):
            d.text((x + w / 2, y + h + 9), name[6:], fill=(70, 70, 70), font=font, anchor="mm")
    d.text((CARD_W / 2, 84), "VELA CARE  -  urine protein tray", fill=(90, 90, 90), font=font, anchor="mm")
    sx, sy, sw, sh = STRIP_BOX
    d.rectangle([sx - 2, sy - 2, sx + sw + 1, sy + sh + 1], outline=(150, 150, 150))  # slot outline
    if pad_rgb is not None:
        d.rectangle([sx, sy, sx + sw - 1, sy + sh - 1], fill=(250, 250, 247))
        for (px, py), rgb in zip(OTHER_PADS, other_pad_rgbs or [(230, 200, 150)] * 4):
            d.rectangle([px, py, px + 27, py + 27], fill=rgb)
        x, y, w, h = PAD_BOX
        d.rectangle([x, y, x + w - 1, y + h - 1], fill=tuple(int(c) for c in pad_rgb))
    return img


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="card_template.png")
    args = ap.parse_args()
    render_card().resize((CARD_W * 3, CARD_H * 3)).save(args.out)
    print(f"Printable card saved to {args.out} (print at 100%, measure the neutral patches, update NEUTRALS)")
