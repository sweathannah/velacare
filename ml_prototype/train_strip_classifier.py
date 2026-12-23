"""Train the small CNN that grades the protein pad (Negative / Trace / 1+ / 2+ / 3+).

Dataset: light-box photos in a folder per class; every filename starts with its STRIP BATCH ID:
    data/strips/negative/B01_0001.jpg   data/strips/1plus/B07_0042.jpg   ...

What it does:
  1. Runs strip_reader steps 1-4 on every photo (locate card, colour-correct, crop pad),
     so the model trains on exactly what the kit will see.
  2. Splits by BATCH into train / validation / test, so the test set is strips from batches
     the model has never seen.
  3. Trains a small CNN (about 25k parameters, fast on a laptop CPU or ModelArts).
  4. Picks the confidence threshold on the validation batches: the lowest confidence at which
     auto-accepted reads are still at least --target-acc accurate. Anything below it -> "confirm by eye".
  5. Reports test accuracy, per-class precision/recall, confusion matrix, and how many reads
     needed confirmation, and compares with the colour-distance baseline.
  6. Exports strip_classifier.onnx + model_config.json (ONNX -> MindSpore Lite / Ascend ATC).

    python train_strip_classifier.py --data data/synthetic --check-only
    python train_strip_classifier.py --data data/synthetic --epochs 30

Prototype only: until clinically validated, the output must not change any triage level on its own.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

from strip_card import FOLDERS, GRADES
from strip_reader import CROP_SIZE, ReaderError, baseline_probs, extract_pad, load_rgb

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
BATCH_RE = re.compile(r"^([A-Za-z0-9]+)_")


def scan_dataset(root: Path, min_per_class: int) -> list[tuple[Path, int, str]]:
    if not root.is_dir():
        sys.exit(f"Dataset error: folder '{root}' not found.")
    items, problems = [], []
    for idx, g in enumerate(GRADES):
        files = sorted(p for p in (root / FOLDERS[g]).glob("*") if p.suffix.lower() in IMG_EXT)
        if len(files) < min_per_class:
            problems.append(f"class '{g}' ({FOLDERS[g]}/) has {len(files)} images, need >= {min_per_class}")
        for p in files:
            m = BATCH_RE.match(p.name)
            if not m:
                sys.exit(f"Dataset error: '{p.name}' does not start with a batch ID like 'B07_'.")
            items.append((p, idx, m.group(1)))
    if problems:
        sys.exit("Dataset error: " + "; ".join(problems) + ". Add labelled photos before training.")
    return items


def split_by_batch(items, n_val: int, n_test: int, seed: int):
    batches = sorted({b for _, _, b in items})
    if len(batches) < n_val + n_test + 1:
        sys.exit(f"Dataset error: {len(batches)} strip batches found, need at least {n_val + n_test + 1} "
                 f"to keep validation ({n_val}) and test ({n_test}) batches unseen.")
    random.Random(seed).shuffle(batches)
    test, val, train = batches[:n_test], batches[n_test:n_test + n_val], batches[n_test + n_val:]
    pick = lambda bs: [it for it in items if it[2] in bs]  # noqa: E731
    return {"train": (sorted(train), pick(train)), "val": (sorted(val), pick(val)), "test": (sorted(test), pick(test))}


def extract_all(items, label: str):
    xs, ys, skipped = [], [], []
    for i, (p, y, _) in enumerate(items, 1):
        try:
            xs.append(extract_pad(load_rgb(p))["pad"])
            ys.append(y)
        except ReaderError as e:
            skipped.append(f"{p.name}: {e}")
        if i % 200 == 0 or i == len(items):
            print(f"  {label}: {i}/{len(items)} photos processed", end="\r")
    print()
    if skipped:
        print(f"  {len(skipped)} {label} photos skipped (pipeline could not read them), e.g. {skipped[0]}")
    return np.stack(xs), np.array(ys)


def calibrate_threshold(conf, correct, target: float) -> tuple[float, float, float]:
    """Lowest threshold whose accepted reads reach `target` accuracy -> (threshold, accuracy, coverage)."""
    order = np.argsort(-conf)
    conf, correct = conf[order], correct[order]
    acc_at_k = np.cumsum(correct) / np.arange(1, len(correct) + 1)
    ok = np.where(acc_at_k >= target)[0]
    if len(ok) == 0:
        return 1.0, float("nan"), 0.0
    k = ok.max()
    return float(conf[k]), float(acc_at_k[k]), float((k + 1) / len(conf))


def report(name, probs, y, threshold):
    pred, conf = probs.argmax(1), probs.max(1)
    n = len(GRADES)
    cm = np.zeros((n, n), int)
    for t, p in zip(y, pred):
        cm[t, p] += 1
    accepted = conf >= threshold
    per_class = {}
    for i, g in enumerate(GRADES):
        tp = cm[i, i]
        per_class[g] = {"precision": round(tp / max(1, cm[:, i].sum()), 3), "recall": round(tp / max(1, cm[i].sum()), 3),
                        "support": int(cm[i].sum())}
    out = {
        "accuracy": round(float((pred == y).mean()), 4),
        "auto_accepted_share": round(float(accepted.mean()), 4),
        "accuracy_when_auto_accepted": round(float((pred[accepted] == y[accepted]).mean()), 4) if accepted.any() else None,
        "needs_confirmation_share": round(float(1 - accepted.mean()), 4),
        "per_class": per_class, "confusion_matrix": cm.tolist(),
    }
    print(f"\n== {name} ==")
    print(f"accuracy {out['accuracy']:.1%}   auto-accepted {out['auto_accepted_share']:.1%} "
          f"(accuracy {out['accuracy_when_auto_accepted'] or 0:.1%})   confirm-by-eye {out['needs_confirmation_share']:.1%}")
    print("            " + " ".join(f"{g:>8}" for g in GRADES) + "   <- predicted")
    for i, g in enumerate(GRADES):
        print(f"  {g:>8}  " + " ".join(f"{v:>8}" for v in cm[i]) + f"   recall {per_class[g]['recall']:.2f}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/strips")
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--lr", type=float, default=3e-3)
    ap.add_argument("--val-batches", type=int, default=2)
    ap.add_argument("--test-batches", type=int, default=2)
    ap.add_argument("--target-acc", type=float, default=0.97, help="accuracy required for auto-accepted reads")
    ap.add_argument("--min-per-class", type=int, default=20)
    ap.add_argument("--check-only", action="store_true", help="validate dataset and split, then exit")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    root = Path(args.data)
    items = scan_dataset(root, args.min_per_class)
    split = split_by_batch(items, args.val_batches, args.test_batches, args.seed)
    print(f"Dataset {root}: {len(items)} photos, {len({b for *_, b in items})} strip batches")
    for k, (bs, its) in split.items():
        counts = Counter(GRADES[y] for _, y, _ in its)
        print(f"  {k:<5} batches {','.join(bs):<34} " + "  ".join(f"{g} {counts[g]}" for g in GRADES))
    if args.check_only:
        print("Dataset OK.")
        return

    import torch
    from torch import nn

    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    print("\nRunning the reader pipeline (locate -> colour-correct -> crop) on every photo...")
    data = {k: extract_all(its, k) for k, (_, its) in split.items()}

    def to_tensor(x):
        return torch.from_numpy(((x.astype(np.float32) / 255.0 - 0.5) / 0.25).transpose(0, 3, 1, 2).copy())

    tensors = {k: (to_tensor(x), torch.from_numpy(y)) for k, (x, y) in data.items()}

    def block(i, o):
        return nn.Sequential(nn.Conv2d(i, o, 3, padding=1), nn.BatchNorm2d(o), nn.ReLU(), nn.MaxPool2d(2))

    model = nn.Sequential(block(3, 16), block(16, 32), block(32, 48), nn.AdaptiveAvgPool2d(1), nn.Flatten(),
                          nn.Dropout(0.2), nn.Linear(48, len(GRADES)))
    print(f"Model: small CNN, {sum(p.numel() for p in model.parameters()):,} parameters, input {CROP_SIZE}x{CROP_SIZE}")
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, args.lr, total_steps=args.epochs * (len(tensors["train"][1]) // args.batch_size + 1))
    loss_fn = nn.CrossEntropyLoss(label_smoothing=0.05)

    def predict(x):
        model.eval()
        with torch.no_grad():
            return torch.softmax(model(x), 1).numpy()

    out = Path("runs") / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    best, best_state = -1.0, None
    xtr, ytr = tensors["train"]
    try:
        for epoch in range(1, args.epochs + 1):
            model.train()
            perm = torch.randperm(len(ytr))
            total = 0.0
            for i in range(0, len(perm), args.batch_size):
                idx = perm[i:i + args.batch_size]
                xb = xtr[idx]
                xb = xb + 0.03 * torch.randn_like(xb)          # sensor noise
                if random.random() < 0.5:
                    xb = xb.flip(3)
                opt.zero_grad()
                loss = loss_fn(model(xb), ytr[idx])
                loss.backward()
                opt.step()
                sched.step()
                total += loss.item() * len(idx)
            vp = predict(tensors["val"][0])
            vacc = float((vp.argmax(1) == data["val"][1]).mean())
            print(f"epoch {epoch:>2}/{args.epochs}  loss {total / len(ytr):.4f}  val_acc {vacc:.3f}")
            if vacc > best:
                best, best_state = vacc, {k: v.clone() for k, v in model.state_dict().items()}
    except Exception as exc:  # noqa: BLE001
        (out / "FAILED").write_text(str(exc))
        sys.exit(f"Training failed: {exc}. No valid model was saved.")
    model.load_state_dict(best_state)

    vp = predict(tensors["val"][0])
    thr, thr_acc, cov = calibrate_threshold(vp.max(1), vp.argmax(1) == data["val"][1], args.target_acc)
    print(f"\nConfidence threshold (from validation batches): {thr:.3f} -> auto-accepted reads {thr_acc:.1%} "
          f"accurate, {cov:.1%} of reads auto-accepted, the rest go to 'confirm by eye'")

    xte, yte = data["test"]
    test_cnn = report(f"TEST: small CNN on unseen batches {','.join(split['test'][0])}", predict(tensors["test"][0]), yte, thr)
    base = np.stack([baseline_probs(p) for p in xte])
    vbase = np.stack([baseline_probs(p) for p in data["val"][0]])
    bthr, *_ = calibrate_threshold(vbase.max(1), vbase.argmax(1) == data["val"][1], args.target_acc)
    test_base = report("TEST: colour-distance baseline (same batches)", base, yte, bthr)

    model.eval()
    torch.onnx.export(model, tensors["test"][0][:1], out / "strip_classifier.onnx", input_names=["pad"],
                      output_names=["logits"], dynamic_axes={"pad": {0: "n"}, "logits": {0: "n"}}, opset_version=13,
                      dynamo=False)
    torch.save(best_state, out / "strip_classifier.pt")
    config = {"classes": GRADES, "threshold": round(thr, 4), "input_size": CROP_SIZE, "normalise": {"mean": 0.5, "std": 0.25},
              "target_accuracy_when_accepted": args.target_acc, "data": str(root),
              "split_batches": {k: v[0] for k, v in split.items()}}
    (out / "model_config.json").write_text(json.dumps(config, indent=2))
    (out / "metrics.json").write_text(json.dumps({"test_cnn": test_cnn, "test_baseline": test_base,
                                                  "val_threshold": {"threshold": thr, "accuracy": thr_acc, "coverage": cov}}, indent=2))
    Path("runs/latest").write_text(str(out.resolve()))
    print(f"\nSaved to {out}/  (strip_classifier.onnx, model_config.json, metrics.json)  -> runs/latest")


if __name__ == "__main__":
    main()
