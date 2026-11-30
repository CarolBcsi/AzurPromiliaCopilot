"""Offline weekly profile assets; no device access or combat-engine mutation.

Rebuild with ``python -m module.weekly_remnant_profiles CAPTURE_STORE``.
The engine owner merges weekly/profiles.json and weekly/anchors.json. Anchor
names already include the weekly/ namespace and are relative to assets/combat.
"""

import argparse
import hashlib
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "combat"
WEEKLY = ASSETS / "weekly"


def load_profiles():
    """Return independent profile data, without promoting unverified stages."""
    return json.loads((WEEKLY / "profiles.json").read_text())


def load_anchors():
    return json.loads((WEEKLY / "anchors.json").read_text())


def _crop_box(spec):
    box = spec["box"]
    if (not isinstance(box, list) or len(box) != 4
            or any(type(value) is not int for value in box)
            or not (0 <= box[0] < box[2] <= 1280 and 0 <= box[1] < box[3] <= 695)):
        raise ValueError("Weekly crops must be native UI regions above the UID strip")
    return box


def _destination(root, name):
    path = Path(name)
    if (path.parts[:1] != ("weekly",) or len(path.parts) != 2
            or path.suffix or path.name in (".", "..")):
        raise ValueError("Expected a weekly/name anchor namespace")
    output = root / path.with_suffix(".png")
    if not output.resolve().is_relative_to(root.resolve()):
        raise ValueError("Crop destination escapes its asset directory")
    return output


def build_templates(store, *, destination=ASSETS, manifest=None):
    """Validate every source before writing UI crops; originals are read-only.

    ``destination`` is a combat-assets directory, not the weekly subdirectory.
    Capture metadata and manifest must agree on each full PNG's SHA-256.
    """
    store, destination = Path(store).resolve(), Path(destination).resolve()
    if destination.is_relative_to(store) or store.is_relative_to(destination):
        raise ValueError("Crop output must be separate from the private capture store")
    manifest = load_anchors() if manifest is None else manifest
    prepared = []
    sources = {}
    for name, spec in manifest.items():
        output = _destination(destination, name)
        box = _crop_box(spec)
        capture = spec["capture"]
        if not isinstance(capture, str) or Path(capture).name != capture:
            raise ValueError("Invalid capture identifier")
        if capture not in sources:
            meta = json.loads((store / "captures" / (capture + ".json")).read_text())
            original = (store / meta["original"]).resolve()
            if not original.is_relative_to(store / "originals"):
                raise ValueError("Source must be an immutable original capture")
            data = original.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if digest != meta["sha256"]:
                raise ValueError("Source checksum mismatch: " + capture)
            with Image.open(io.BytesIO(data)) as image:
                if image.format != "PNG" or image.size != (1280, 720):
                    raise ValueError("Expected a native 1280x720 PNG capture")
                sources[capture] = (digest, image.convert("RGB"))
        digest, rgb = sources[capture]
        if digest != spec["sha256"]:
            raise ValueError("Manifest checksum mismatch: " + name)
        prepared.append((output, rgb.crop(box)))
    for output, crop in prepared:
        output.parent.mkdir(parents=True, exist_ok=True)
        crop.save(output, format="PNG")
    return [str(output) for output, _ in prepared]


def load_templates():
    """Match the generic engine's ``{name: (spec, uint8_rgb)}`` contract."""
    result = {}
    for name, spec in load_anchors().items():
        box = _crop_box(spec)
        with Image.open(_destination(ASSETS, name)) as image:
            rgb = np.asarray(image.convert("RGB"))
        if rgb.shape != (box[3] - box[1], box[2] - box[0], 3):
            raise ValueError("Invalid weekly template dimensions: " + name)
        result[name] = (spec, rgb)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    args = parser.parse_args()
    for output in build_templates(args.store):
        print(output)
