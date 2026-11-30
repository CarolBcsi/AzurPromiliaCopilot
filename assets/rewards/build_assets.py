"""Reproduce small, non-account UI crops; never modify private full captures."""

import argparse
import hashlib
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image


DEST = Path(__file__).resolve().parent


def build(store):
    for name, spec in json.loads((DEST / "anchors.json").read_text()).items():
        meta = json.loads((store / "captures" / (spec["capture"] + ".json")).read_text())
        data = (store / meta["original"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != meta["sha256"] or meta["sha256"] != spec["sha256"]:
            raise ValueError(f"Source checksum mismatch: {name}")
        with Image.open(io.BytesIO(data)) as original:
            if original.size != (1280, 720):
                raise ValueError("Expected native 1280x720 capture")
            crop = original.convert("RGB").crop(spec["box"])
            if spec.get("kind") == "white_tick_mask":
                samples = []
                for box in spec["sample_boxes"]:
                    rgb = np.asarray(original.convert("RGB").crop(box), dtype=np.int16)
                    samples.append((rgb.min(axis=2) > 190) & (np.ptp(rgb, axis=2) < 40))
                votes = np.sum(samples, axis=0)
                # Shared tick strokes only; exclude reward artwork and digit labels.
                mask = np.where(votes == 0, 127, 0).astype(np.uint8)
                mask[votes == len(samples)] = 255
                crop = Image.fromarray(mask)
        if spec.get("kind") == "green_mask":
            r, g, b = np.asarray(crop, dtype=np.int16).transpose(2, 0, 1)
            crop = Image.fromarray(((g > r + 35) & (g > b + 10) & (g > 150)).astype(np.uint8) * 255)
        crop.save(DEST / (name + ".png"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    build(parser.parse_args().store)
