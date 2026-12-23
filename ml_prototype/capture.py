"""Step 0 of the strip reader: capture a light-box photo with LOCKED exposure and white balance.

Runs on the kit (Raspberry Pi camera or a USB camera on the Ascend board), not on a laptop.
Auto-exposure and auto-white-balance are switched off, so every photo of the same strip under the
same LEDs comes out the same colour. Any remaining drift is removed by colour correction against the
printed patches (strip_reader.colour_correct).

    python capture.py --out strip.jpg                     # Pi camera (picamera2)
    python capture.py --out strip.jpg --usb 0             # USB camera via OpenCV
    python capture.py --out strip.jpg --read              # capture, then read the strip immediately

Set the values once per kit with the calibration card in the tray, then keep them fixed.
NOT TESTED on hardware yet. Embedded engineer: adjust controls to the actual camera module.
"""
from __future__ import annotations

import argparse
import json
import time

LOCKED = {
    "exposure_us": 8000,        # fixed shutter time
    "analogue_gain": 1.0,       # fixed sensor gain (no auto gain)
    "colour_gains": (1.6, 1.9), # fixed red/blue white-balance gains (Pi camera)
    "settle_s": 1.0,            # let the LEDs and sensor settle after switching on
}


def capture_picamera(path: str) -> None:
    from picamera2 import Picamera2  # available on Raspberry Pi OS

    cam = Picamera2()
    cam.configure(cam.create_still_configuration(main={"size": (2028, 1520)}))
    cam.set_controls({
        "AeEnable": False, "AwbEnable": False,
        "ExposureTime": LOCKED["exposure_us"], "AnalogueGain": LOCKED["analogue_gain"],
        "ColourGains": LOCKED["colour_gains"],
    })
    cam.start()
    time.sleep(LOCKED["settle_s"])
    cam.capture_file(path)
    cam.stop()


def capture_usb(path: str, index: int) -> None:
    import cv2

    cap = cv2.VideoCapture(index)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
    cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 1)        # 1 = manual on V4L2 (driver dependent)
    cap.set(cv2.CAP_PROP_EXPOSURE, -6)
    cap.set(cv2.CAP_PROP_AUTO_WB, 0)
    cap.set(cv2.CAP_PROP_WB_TEMPERATURE, 4600)
    time.sleep(LOCKED["settle_s"])
    for _ in range(5):                            # discard frames captured before settings applied
        cap.read()
    ok, frame = cap.read()
    cap.release()
    if not ok:
        raise SystemExit("Camera did not return a frame.")
    cv2.imwrite(path, frame)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="strip.jpg")
    ap.add_argument("--usb", type=int, help="use USB camera with this index instead of the Pi camera")
    ap.add_argument("--read", action="store_true", help="run the strip reader on the captured photo")
    ap.add_argument("--model", help="trained run folder for --read")
    args = ap.parse_args()
    capture_usb(args.out, args.usb) if args.usb is not None else capture_picamera(args.out)
    print(f"Captured {args.out} with locked exposure/white balance {LOCKED}")
    if args.read:
        from dataclasses import asdict

        from strip_reader import CNNClassifier, load_rgb, read_strip
        result, _ = read_strip(load_rgb(args.out), CNNClassifier(args.model) if args.model else None)
        print(json.dumps(asdict(result), indent=2))


if __name__ == "__main__":
    main()
