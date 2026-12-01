"""Derive stable glyph/payload masks from hash-verified private native captures."""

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
            raise ValueError(f"Invalid capture digest: {name}")
        with Image.open(io.BytesIO(data)) as original:
            if original.size != (1280, 720):
                raise ValueError(f"Invalid capture geometry: {name}")
            crop = original.convert("RGB").crop(spec["box"])
        rgb = np.asarray(crop).astype(np.int16)
        if spec["matcher"] == "glyph":
            ink = (rgb.min(2) >= spec.get("ink_min", 200)).astype(np.uint8)
            near = cv2.dilate(ink, np.ones((3, 3), np.uint8)) > 0
            outer = cv2.dilate(ink, np.ones((7, 7), np.uint8)) > 0
            guard = outer & ~near & (rgb.max(2) < spec.get("guard_max", 165))
            mask = np.where(ink, 255, np.where(guard, 127, 0)).astype(np.uint8)
            if ink.sum() < 12 or guard.sum() < 12:
                raise ValueError(f"Insufficient control glyph: {name}")
        else:
            payload = (((np.ptp(rgb, axis=2) >= 55) & (rgb.min(2) < 180))
                       | (rgb.max(2) < 100)).astype(np.uint8)
            mask = cv2.erode(payload, np.ones((3, 3), np.uint8)) * 255
            if np.count_nonzero(mask) < 80:
                raise ValueError(f"Insufficient item payload: {name}")
        # Background pixels are not retained, even as a tempting raw template.
        pixels = np.array(crop)
        pixels[mask == 0] = 0
        Image.fromarray(pixels).save(HERE / (name + ".png"))
        Image.fromarray(mask).save(HERE / (name + "_mask.png"))


if __name__ == "__main__":
    build()
