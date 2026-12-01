"""Private, write-once game screenshots and pixel-coordinate templates."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import zlib

from PIL import Image


PROJECT = Path(__file__).resolve().parents[1]
DEFAULT_ROOT = PROJECT / "state" / "script-assets"
PACKAGE = "com.manjuu.promilia"
FRAME = (1280, 720)
IEND = bytes.fromhex("0000000049454e44ae426082")


class AssetError(ValueError):
    pass


def asset_name(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", value):
        raise AssetError("name must be 1-128 ASCII letters, digits, dots, underscores or "
                         "hyphens, starting with a letter or digit")
    return value


def private_dir(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    mode = path.lstat().st_mode
    if not stat.S_ISDIR(mode) or mode & 0o077:
        raise AssetError(f"expected a private directory (mode 0700): {path}")
    return path


def library(path):
    path = Path(path).absolute()
    resolved = path.resolve()
    if resolved.is_relative_to(PROJECT) and PROJECT / "state" not in resolved.parents:
        raise AssetError("in-project asset roots must be below the ignored state/ directory")
    return private_dir(path)


def unused(path):
    if os.path.lexists(path):
        raise AssetError(f"name already exists: {path}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(record):
    return (json.dumps(record, sort_keys=True, indent=2) + "\n").encode()


def read_regular(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise AssetError(f"expected a regular file: {path}")
        return f.read()


def seal(f, data):
    f.write(data)
    f.flush()
    os.fchmod(f.fileno(), 0o400)
    os.fsync(f.fileno())


def publish_file(path, data, *, deduplicate=False):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".stage-") as tmp:
        seal(tmp, data)
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            if not deduplicate:
                raise AssetError(f"name already exists: {path}") from None
            if read_regular(path) != data:
                raise AssetError(f"content-addressed original differs: {path}") from None


def check_png_end(raw):
    # Pillow can finish decoding pixels before the zlib end marker or checksum.
    stream = zlib.decompressobj()
    # Upper bound: 16-bit RGBA plus filter bytes for all seven interlace passes.
    remaining = FRAME[1] * (8 * FRAME[0] + 7)
    view = memoryview(raw)
    pos = 8
    while pos + 12 <= len(raw):
        length = int.from_bytes(view[pos:pos+4], "big")
        kind = view[pos+4:pos+8]
        end = pos + 12 + length
        if kind == b"IDAT":
            remaining -= len(stream.decompress(view[pos+8:end-4], remaining + 1))
            if remaining < 0:
                raise AssetError("oversized PNG pixel stream")
        elif kind == b"IEND":
            if stream.eof and end == len(raw) and view[pos:] == IEND:
                return
            break
        pos = end
    raise AssetError("incomplete PNG stream or data after IEND")


@contextmanager
def open_frame(raw):
    try:
        if not raw.endswith(IEND):
            raise AssetError("missing final PNG IEND")
        with Image.open(io.BytesIO(raw), formats=("PNG",)) as probe:
            if probe.size != FRAME or probe.n_frames != 1:
                raise AssetError("expected one 1280x720 PNG frame")
            # verify() checks chunk CRCs but does not decode the pixel stream.
            probe.verify()
        check_png_end(raw)
        frame = Image.open(io.BytesIO(raw), formats=("PNG",))
        try:
            frame.load()
        except Exception:
            frame.close()
            raise
    except (OSError, ValueError, SyntaxError, zlib.error, Image.DecompressionBombError) as exc:
        raise AssetError(f"invalid screenshot PNG: {exc}") from exc
    with frame:
        yield frame


def adb(serial, *args):
    try:
        return subprocess.run(["adb", "-s", serial, *args], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
                              timeout=15).stdout
    except (subprocess.SubprocessError, OSError) as exc:
        raise AssetError(f"adb {args[0]} failed for {serial}: {exc}") from exc


def display_state(serial):
    report = adb(serial, "shell", "dumpsys", "window", "displays").decode("utf-8", "replace")
    parts = re.split(r"(?m)^\s*Display: mDisplayId=(\d+)\b", report)
    displays = [body for ident, body in zip(parts[1::2], parts[2::2]) if ident == "0"]
    if len(displays) != 1:
        raise AssetError("missing or ambiguous default display")
    body = displays[0]
    focus = re.findall(r"(?m)^\s*mCurrentFocus=([^\n]*)", body)
    if len(focus) != 1 or not re.fullmatch(
        r"Window\{\S+ u\d+ " + re.escape(PACKAGE) + r"/[^\s}]+\}", focus[0].strip()
    ):
        raise AssetError(f"expected {PACKAGE} as the focused window on display 0")

    rotations = {"0": 0, "1": 1, "2": 2, "3": 3, "ROTATION_0": 0,
                 "ROTATION_90": 1, "ROTATION_180": 2, "ROTATION_270": 3}
    # Android 13 also prints per-window configurations containing mRotation=undefined.
    display_rotations = re.findall(
        r"(?m)^[ \t]*mRotation=(\S+)[ \t]+mDeferredRotationPauseCount=\d+\b", body)
    values = {rotations.get(v) for v in display_rotations}
    if len(values) != 1 or None in values:
        raise AssetError("missing or ambiguous default-display rotation")
    return focus[0].strip(), values.pop()


def package_version(serial):
    report = adb(serial, "shell", "dumpsys", "package", PACKAGE).decode("utf-8", "replace")
    # Only the installed Packages section; dumps can also list hidden system packages.
    section = re.search(r"(?ms)^Packages:[ \t]*\n(.*?)(?=^\S|\Z)", report)
    blocks = re.split(r"(?m)^ +Package \[([^\]]+)\][^\n]*\n", section[1] if section else "")
    packages = [body for pkg, body in zip(blocks[1::2], blocks[2::2]) if pkg == PACKAGE]
    if len(packages) == 1:
        names = re.findall(r"(?m)^ +versionName=([^\n]+)", packages[0])
        codes = re.findall(r"(?m)^ +versionCode=(\d+)\b", packages[0])
        if len(names) == len(codes) == 1 and names[0].strip() not in ("", "null"):
            return names[0].strip(), int(codes[0])
    raise AssetError(f"could not establish installed version for {PACKAGE}")


def capture(root, name, serial):
    name = asset_name(name)
    if not re.fullmatch(r"[A-Za-z0-9\[][A-Za-z0-9._:\[\]-]*", serial):
        raise AssetError("expected an explicit adb serial")
    target = private_dir(root / "captures") / f"{name}.json"
    unused(target)
    version, code = package_version(serial)
    before = display_state(serial)
    raw = adb(serial, "exec-out", "screencap", "-p")
    timestamp = datetime.now(timezone.utc).isoformat()
    if display_state(serial) != before:
        raise AssetError("focused window or rotation changed during capture")
    with open_frame(raw) as frame:
        width, height = frame.size
    sha = digest(raw)
    original = private_dir(root / "originals") / f"{sha}.png"
    record = dict(schema_version=1, name=name, sha256=sha, size_bytes=len(raw),
                  width=width, height=height, captured_at_utc=timestamp, serial=serial,
                  package=PACKAGE, version_name=version, version_code=code,
                  rotation_quarters=before[1], original=f"originals/{sha}.png")
    publish_file(original, raw, deduplicate=True)
    publish_file(target, json_bytes(record))
    return original, target


def crop(root, name, template, box):
    name, template = asset_name(name), asset_name(template)
    x, y, w, h = box
    if min(x, y) < 0 or min(w, h) < 1 or x + w > FRAME[0] or y + h > FRAME[1]:
        raise AssetError("box must be nonempty and entirely within the 1280x720 frame")
    parent = private_dir(root / "templates")
    target = parent / template
    unused(target)
    manifest = private_dir(root / "captures") / f"{name}.json"
    source = json.loads(read_regular(manifest))
    if not isinstance(source, dict) or source.get("name") != name:
        raise AssetError(f"invalid capture manifest: {manifest}")
    sha = source.get("sha256")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise AssetError(f"invalid original sha256: {manifest}")
    original = private_dir(root / "originals") / f"{sha}.png"
    raw = read_regular(original)
    if digest(raw) != sha:
        raise AssetError(f"original sha256 mismatch: {original}")
    if (source.get("width"), source.get("height")) != FRAME or source.get("size_bytes") != len(raw):
        raise AssetError(f"original size disagrees with manifest: {manifest}")
    with open_frame(raw) as frame:
        pixels = frame.crop((x, y, x + w, y + h)).convert("RGBA")
        pixels.info.clear()
        encoded = io.BytesIO()
        pixels.save(encoded, format="PNG")
    data = encoded.getvalue()
    record = dict(schema_version=1, name=template, source_name=name, source_sha256=sha,
                  box_xywh=list(box), width=w, height=h, sha256=digest(data),
                  image="image.png", size_bytes=len(data))
    with tempfile.TemporaryDirectory(dir=parent, prefix=".stage-") as tmp:
        stage = Path(tmp)
        for filename, payload in (("image.png", data), ("manifest.json", json_bytes(record))):
            with (stage / filename).open("xb") as f:
                seal(f, payload)
        # A published template is a nonempty directory: concurrent renames cannot replace it.
        try:
            stage.rename(target)
        except OSError as exc:
            if exc.errno in (errno.EEXIST, errno.ENOTEMPTY):
                raise AssetError(f"name already exists: {target}") from None
            raise
    return original, target / "image.png", target / "manifest.json"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="private asset library")
    commands = parser.add_subparsers(dest="command", required=True)
    cap = commands.add_parser("capture", help="store an unmodified adb screenshot")
    cap.add_argument("name")
    cap.add_argument("--serial", required=True)
    clip = commands.add_parser("crop", help="extract pixels from a verified local original")
    clip.add_argument("capture_name")
    clip.add_argument("template_name")
    clip.add_argument("--box", type=int, nargs=4, required=True, metavar=("X", "Y", "WIDTH", "HEIGHT"),
                      help="top-left inclusive; right and bottom exclusive")
    for sub in (cap, clip):
        sub.add_argument("--root", type=Path, default=argparse.SUPPRESS, help="private asset library")
    args = parser.parse_args(argv)
    try:
        root = library(args.root)
        paths = (capture(root, args.name, args.serial) if args.command == "capture" else
                 crop(root, args.capture_name, args.template_name, args.box))
    except (OSError, ValueError) as exc:
        print(f"script_assets: {exc}", file=sys.stderr)
        return 1
    print(*paths, sep="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
