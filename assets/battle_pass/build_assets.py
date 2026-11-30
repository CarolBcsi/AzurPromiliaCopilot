"""Reproduce UI-only crops from checksum-verified private immutable captures."""

import argparse
import hashlib
import io
import json
from pathlib import Path

from PIL import Image

DEST = Path(__file__).resolve().parent


def build(store):
    for name, spec in json.loads((DEST / "anchors.json").read_text()).items():
        meta = json.loads((store / "captures" / (spec["capture"] + ".json")).read_text())
        data = (store / meta["original"]).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != meta["sha256"] or digest != spec["sha256"]:
            raise ValueError(f"Source checksum mismatch: {name}")
        with Image.open(io.BytesIO(data)) as original:
            if original.size != (1280, 720):
                raise ValueError("Expected native 1280x720 capture")
            left, top, right, bottom = spec["box"]
            if not (0 <= left < right <= 1280 and 0 <= top < bottom <= 720):
                raise ValueError("Crop must be inside the native frame")
            if left < 230 and bottom > 695:
                raise ValueError("Crop must exclude the private account footer")
            original.convert("RGB").crop(spec["box"]).save(DEST / (name + ".png"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    build(parser.parse_args().store)
