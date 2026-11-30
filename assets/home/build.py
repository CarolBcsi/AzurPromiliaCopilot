"""Build traceable, account-free UI crops from immutable native captures."""

import argparse
import hashlib
import io
import json
from pathlib import Path

from PIL import Image

DEST = Path(__file__).resolve().parent
HUB = "home_hub_1796057030083"
HARVEST = "home_collect_1_1796057089749"
UPGRADE = "home_upgrade_1796057184357"
ORDERS = "orders_ready_1796057274664"
SPECS = {
    "menu_home": ("menu_after_event_1796057000193", (334, 635, 416, 688)),
    "hub_title": (HUB, (39, 24, 165, 55)),
    "hub_orders": (HUB, (923, 649, 1006, 673)),
    "hub_farm": (HUB, (713, 648, 796, 674)),
    "hub_close": (HUB, (1220, 20, 1255, 54)),
    "basket_building": (HUB, (298, 408, 340, 451)),
    "basket_ranch": (HUB, (1045, 526, 1088, 569)),
    "harvest_title": (HARVEST, (589, 190, 693, 215)),
    "harvest_building": (HARVEST, (609, 239, 674, 254)),
    "harvest_production_quantity": (HARVEST, (254, 335, 322, 351)),
    "harvest_cooking_quantity": (HARVEST, (270, 468, 309, 486)),
    "harvest_close": (HARVEST, (1211, 110, 1252, 152)),
    "upgrade_title": (UPGRADE, (571, 254, 709, 276)),
    "upgrade_rewards": (UPGRADE, (590, 424, 688, 444)),
    "orders_title": (ORDERS, (39, 24, 165, 55)),
    "orders_limit": (ORDERS, (757, 63, 840, 83)),
    "orders_close": (ORDERS, (1220, 20, 1255, 54)),
    "orders_board": (ORDERS, (390, 625, 1260, 663)),
}


def build(store):
    manifest = {}
    for name, (capture, box) in SPECS.items():
        meta = json.loads((store / "captures" / (capture + ".json")).read_text())
        data = (store / meta["original"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != meta["sha256"]:
            raise ValueError(f"Source checksum mismatch: {name}")
        with Image.open(io.BytesIO(data)) as original:
            if original.size != (1280, 720):
                raise ValueError("Expected native 1280x720")
            original.convert("RGB").crop(box).save(DEST / (name + ".png"))
        manifest[name] = {"capture": capture, "sha256": meta["sha256"], "box": list(box)}
    (DEST / "anchors.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    build(parser.parse_args().store)
