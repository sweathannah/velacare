"""Starter MobileNetV3 urine-protein strip classifier (Negative / Trace / 1+ / 2+ / 3+).

Dataset layout (folder per class):
    data/strips/negative/*.jpg  trace/  1plus/  2plus/  3plus/

    python train_strip_classifier.py --data data/synthetic --check-only   # validate dataset only (no torch needed)
    python train_strip_classifier.py --data data/strips --epochs 15

Outputs in runs/<timestamp>/:
    strip_classifier.pt      PyTorch weights
    strip_classifier.onnx    for MindSpore Lite (converter_lite) or Ascend ATC (.om for the 310B)
    labels.json, metrics.json

Prototype only: its output must NOT change any triage level until clinically validated (spec 5.6 rule 5).
Runs on a laptop CPU, or on ModelArts (PyTorch training job) with the same command.
"""
import argparse
import json
import random
import sys
from datetime import datetime
from pathlib import Path

CLASSES = ["negative", "trace", "1plus", "2plus", "3plus"]
DISPLAY = {"negative": "Negative", "trace": "Trace", "1plus": "1+", "2plus": "2+", "3plus": "3+"}
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def scan_dataset(root: Path, min_per_class: int) -> dict[str, list[Path]]:
    if not root.is_dir():
        sys.exit(f"Dataset error: folder '{root}' not found.")
    files = {c: sorted(p for p in (root / c).glob("*") if p.suffix.lower() in IMG_EXT) for c in CLASSES}
    problems = [f"class '{DISPLAY[c]}' ({c}/) has {len(v)} images, need >= {min_per_class}"
                for c, v in files.items() if len(v) < min_per_class]
    if problems:
        sys.exit("Dataset error: " + "; ".join(problems) + ". Add labeled photos before training.")
    for c, v in files.items():
        print(f"  {DISPLAY[c]:<9} {len(v)} images")
    return files


def split(files, val_frac, seed):
    rnd = random.Random(seed)
    train, val = [], []
    for idx, c in enumerate(CLASSES):  # stratified split
        items = [(p, idx) for p in files[c]]
        rnd.shuffle(items)
        n_val = max(1, int(len(items) * val_frac))
        val += items[:n_val]
        train += items[n_val:]
    return train, val


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/strips")
    ap.add_argument("--epochs", type=int, default=10)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--val-frac", type=float, default=0.2)
    ap.add_argument("--min-per-class", type=int, default=20)
    ap.add_argument("--no-pretrained", action="store_true", help="skip ImageNet weights (offline machines)")
    ap.add_argument("--check-only", action="store_true", help="validate the dataset and exit")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    print(f"Dataset: {args.data}")
    files = scan_dataset(Path(args.data), args.min_per_class)
    if args.check_only:
        print("Dataset OK.")
        return

    import torch
    from PIL import Image
    from torch import nn
    from torch.utils.data import DataLoader, Dataset
    from torchvision import models, transforms

    torch.manual_seed(args.seed)
    train_items, val_items = split(files, args.val_frac, args.seed)
    norm = transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
    # No hue jitter: colour IS the signal. Brightness/contrast mimic different lighting.
    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(224, scale=(0.7, 1.0)), transforms.RandomRotation(15),
        transforms.ColorJitter(brightness=0.25, contrast=0.2), transforms.ToTensor(), norm])
    val_tf = transforms.Compose([transforms.Resize(256), transforms.CenterCrop(224), transforms.ToTensor(), norm])

    class Strips(Dataset):
        def __init__(self, items, tf):
            self.items, self.tf = items, tf

        def __len__(self):
            return len(self.items)

        def __getitem__(self, i):
            path, label = self.items[i]
            return self.tf(Image.open(path).convert("RGB")), label

    train_dl = DataLoader(Strips(train_items, train_tf), batch_size=args.batch, shuffle=True)
    val_dl = DataLoader(Strips(val_items, val_tf), batch_size=args.batch)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    weights = None if args.no_pretrained else models.MobileNet_V3_Small_Weights.IMAGENET1K_V1
    model = models.mobilenet_v3_small(weights=weights)
    model.classifier[-1] = nn.Linear(model.classifier[-1].in_features, len(CLASSES))
    model.to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, args.epochs)
    loss_fn = nn.CrossEntropyLoss()

    def evaluate():
        model.eval()
        conf = [[0] * len(CLASSES) for _ in CLASSES]
        with torch.no_grad():
            for x, y in val_dl:
                pred = model(x.to(device)).argmax(1).cpu()
                for t, p in zip(y.tolist(), pred.tolist()):
                    conf[t][p] += 1
        return conf

    out = Path("runs") / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    best_acc = -1.0
    try:
        for epoch in range(1, args.epochs + 1):
            model.train()
            total = 0.0
            for x, y in train_dl:
                opt.zero_grad()
                loss = loss_fn(model(x.to(device)), y.to(device))
                loss.backward()
                opt.step()
                total += loss.item() * len(y)
            sched.step()
            conf = evaluate()
            acc = sum(conf[i][i] for i in range(len(CLASSES))) / max(1, sum(map(sum, conf)))
            print(f"epoch {epoch:>2}/{args.epochs}  loss {total / len(train_items):.4f}  val_acc {acc:.3f}")
            if acc > best_acc:
                best_acc = acc
                torch.save(model.state_dict(), out / "strip_classifier.pt")
    except Exception as exc:  # noqa: BLE001
        (out / "FAILED").write_text(str(exc))
        sys.exit(f"Training failed: {exc}. No valid model was saved.")

    model.load_state_dict(torch.load(out / "strip_classifier.pt", map_location=device))
    conf = evaluate()
    per_class = {}
    for i, c in enumerate(CLASSES):
        tp = conf[i][i]
        prec = tp / max(1, sum(conf[r][i] for r in range(len(CLASSES))))
        rec = tp / max(1, sum(conf[i]))
        per_class[DISPLAY[c]] = {"precision": round(prec, 3), "recall": round(rec, 3), "support": sum(conf[i])}
    metrics = {"val_accuracy": round(best_acc, 4), "per_class": per_class, "confusion_matrix": conf,
               "classes": [DISPLAY[c] for c in CLASSES], "data": str(args.data)}
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2))
    (out / "labels.json").write_text(json.dumps([DISPLAY[c] for c in CLASSES]))
    print(json.dumps(per_class, indent=2))

    model.eval().cpu()
    torch.onnx.export(model, torch.randn(1, 3, 224, 224), out / "strip_classifier.onnx",
                      input_names=["image"], output_names=["logits"], opset_version=13)
    print(f"\nSaved to {out}/ (pt, onnx, labels.json, metrics.json)")


if __name__ == "__main__":
    main()
