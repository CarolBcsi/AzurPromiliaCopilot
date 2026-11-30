"""Rebuild only documented crops from hash-verified immutable private originals."""

import hashlib
import io
import json
import os
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
STORE = Path(os.environ.get("APC_CAPTURE_STORE", HERE.parents[2] / "state/script-assets"))


def build():
    for name, spec in json.loads((HERE / "anchors.json").read_text()).items():
        meta = json.loads((STORE / "captures" / (spec["capture"] + ".json")).read_text())
        data = (STORE / meta["original"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != meta["sha256"] or meta["sha256"] != spec["sha256"]:
            raise ValueError(f"Capture digest mismatch: {name}")
        with Image.open(io.BytesIO(data)) as original:
            if original.size != (1280, 720):
                raise ValueError(f"Capture geometry mismatch: {name}")
            left, top, right, bottom = spec["box"]
            if not (0 <= left < right <= 1280 and 0 <= top < bottom <= 720):
                raise ValueError(f"Invalid crop: {name}")
            crop = original.convert("RGB").crop(spec["box"])
            crop.save(HERE / (name + ".png"))
            rgb = np.array(crop).astype(np.int16)
            kind = spec.get("matcher")
            if kind == "glyph":
                # White glyph cores plus nearby low-ink guard pixels. Local
                # contrast survives backdrop animation without accepting white tiles.
                ink = (rgb.min(axis=2) >= 200).astype(np.uint8)
                near = cv2.dilate(ink, np.ones((3, 3), np.uint8)) > 0
                outer = cv2.dilate(ink, np.ones((7, 7), np.uint8)) > 0
                guard = outer & ~near & (rgb.max(axis=2) < 165)
                mask = np.where(ink, 255, np.where(guard, 127, 0)).astype(np.uint8)
                if ink.sum() < 12 or guard.sum() < 12:
                    raise ValueError(f"Insufficient glyph evidence: {name}")
            elif kind == "payload":
                # Exclude pale card fill, transparent bloom and antialiased edges.
                payload = (((np.ptp(rgb, axis=2) >= 55) & (rgb.min(axis=2) < 180))
                           | (rgb.max(axis=2) < 100)).astype(np.uint8)
                mask = cv2.erode(payload, np.ones((3, 3), np.uint8)) * 255
                if np.count_nonzero(mask) < 80:
                    raise ValueError(f"Insufficient icon payload: {name}")
            else:
                continue
            Image.fromarray(mask).save(HERE / (name + "_mask.png"))


if __name__ == "__main__":
    build()
