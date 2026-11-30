"""Offline only: reproduce the icon edge masks from an immutable capture store."""

import argparse
import hashlib
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image

DEST = Path(__file__).resolve().parent


def verified_image(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Checksum mismatch: {path}")
    return Image.open(io.BytesIO(data)).convert("L")


def build(store):
    for name, spec in json.loads((DEST / "anchors.json").read_text()).items():
        meta = json.loads((store / "captures" / (spec["capture"] + ".json")).read_text())
        original = verified_image(store / meta["original"], meta["sha256"])
        x, y, w, h = spec["xywh"]
        crop = original.crop((x, y, x + w, y + h))
        if "template" in spec:
            folder = store / "templates" / spec["template"]
            ref = json.loads((folder / "manifest.json").read_text())
            tx, ty, _, _ = ref["box_xywh"]
            tile = verified_image(folder / ref["image"], ref["sha256"])
            tile = tile.crop((x - tx, y - ty, x - tx + w, y - ty + h))
            if ref["source_sha256"] != meta["sha256"] or tile.tobytes() != crop.tobytes():
                raise ValueError(f"Template provenance mismatch: {name}")
            crop = tile

        # Each bit records a light-to-dark edge spanning two pixels. No scene
        # pixels, player text, minimap contents or full captures are exported.
        lum = np.asarray(crop, dtype=np.int16)
        mask = np.zeros((h, w), dtype=np.uint8)
        for bit, (dy, dx) in enumerate(((-2, 0), (2, 0), (0, -2), (0, 2))):
            inside = lum[2:-2, 2:-2]
            outside = lum[2 + dy:h - 2 + dy, 2 + dx:w - 2 + dx]
            mask[2:-2, 2:-2] |= (
                (inside >= spec["ink"]) & (inside - outside >= 32)
            ).astype(np.uint8) << bit
        Image.fromarray(mask).save(DEST / (name + ".png"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    build(parser.parse_args().store)
