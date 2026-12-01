"""Subset a local Noto Sans CJK collection; requires fontTools only when rebuilding."""
import argparse
import json
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    text = "".join((root / name).read_text() for name in ("app.js", "index.html", "manifest.webmanifest"))
    text += (root.parent / "dashboard.py").read_text()
    for name in ("setup.html", "setup-renderer.js", "updates.js"):
        text += (root.parent / "app" / name).read_text()
    stages = root.parent / "module/config/routine/native_auto_stages.json"
    text += json.dumps(json.loads(stages.read_text()), ensure_ascii=False)
    font = TTFont(args.source, fontNumber=2)
    options = subset.Options()
    options.flavor = "woff"
    worker = subset.Subsetter(options=options)
    worker.populate(text=text)
    worker.subset(font)
    font.flavor = "woff"
    font.save(root / "console-sc.woff")
