import concurrent.futures
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta
import hashlib
import io
import json
from pathlib import Path
import stat
import struct
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
import zlib

from PIL import Image, PngImagePlugin

from tools import script_assets as assets


SERIAL = "127.0.0.1:15562"
PKG = "com.manjuu.promilia"
DISPLAY = f"""
  Display: mDisplayId=0
    mCurrentFocus=Window{{fb01 u0 {PKG}/.Game}}
    mFocusedApp=ActivityRecord{{abc u0 {PKG}/.Game t20}}
    mOverrideConfig={{ winConfig={{ mRotation=undefined }} }}
    DisplayRotation
    mRotation=0 mDeferredRotationPauseCount=0
  Display: mDisplayId=2
    mCurrentFocus=Window{{fb02 u0 other.pkg/.Other}}
    mRotation=ROTATION_90 mDeferredRotationPauseCount=0
""".encode()
PACKAGE_REPORT = f"""
Packages:
  Package [{PKG}] (abc):
    versionCode=123 minSdk=28 targetSdk=33
    versionName=1.2.3
Hidden system packages:
  Package [{PKG}] (def):
    versionCode=100
    versionName=1.0.0
""".encode()


def png(size=(1280, 720), tag="synthetic", fmt="PNG"):
    frame = Image.new("RGBA", size, (1, 2, 3, 4))
    for point, color in [((1, 2), "red"), ((2, 2), "green"), ((1, 3), "blue"),
                         ((2, 3), "white"), ((size[0]-1, size[1]-1), "yellow")]:
        frame.putpixel(point, Image.new("RGBA", (1, 1), color).getpixel((0, 0)))
    info = PngImagePlugin.PngInfo()
    info.add_text("fixture", tag)
    buf = io.BytesIO()
    frame.save(buf, fmt, pnginfo=info)
    return buf.getvalue()


def sha(data):
    return hashlib.sha256(data).hexdigest()


class ScriptAssetsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = png()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "assets"
        self.package = PACKAGE_REPORT
        self.display = [DISPLAY, DISPLAY]
        mock_run = patch.object(assets.subprocess, "run", side_effect=self.adb)
        self.run_adb = mock_run.start()
        self.addCleanup(mock_run.stop)

    def adb(self, argv, **options):
        self.assertEqual(argv[:3], ["adb", "-s", SERIAL])
        self.assertTrue(options["check"])
        self.assertGreater(options["timeout"], 0)
        args = argv[3:]
        if args == ["shell", "dumpsys", "package", PKG]:
            data = self.package
        elif args == ["shell", "dumpsys", "window", "displays"]:
            data = self.display.pop(0) if len(self.display) > 1 else self.display[0]
        elif args == ["exec-out", "screencap", "-p"]:
            data = self.raw
        else:
            self.fail(f"unexpected command: {argv}")
        return subprocess.CompletedProcess(argv, 0, stdout=data, stderr=b"")

    def cli(self, *args, ok=True):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = assets.main(list(map(str, args)))
        self.assertEqual(code, 0 if ok else 1, err.getvalue())
        if not ok:
            self.assertEqual(out.getvalue(), "")
            return err.getvalue()
        self.assertEqual(err.getvalue(), "")
        return list(map(Path, out.getvalue().splitlines()))

    def capture(self, name="home", **kw):
        return self.cli("capture", name, "--serial", SERIAL, "--root", self.root, **kw)

    def crop(self, name="icon", box=(1, 2, 2, 2), **kw):
        return self.cli("--root", self.root, "crop", "home", name, "--box", *box, **kw)

    def test_private_verbatim_capture_and_metadata(self):
        original, sidecar = self.capture()
        self.assertEqual(original, self.root / f"originals/{sha(self.raw)}.png")
        self.assertEqual(sidecar, self.root / "captures/home.json")
        self.assertEqual(original.read_bytes(), self.raw)
        record = json.loads(sidecar.read_bytes())
        utc = datetime.fromisoformat(record.pop("captured_at_utc"))
        self.assertEqual(utc.utcoffset(), timedelta(0))
        self.assertEqual(record, dict(schema_version=1, name="home", sha256=sha(self.raw),
                                      original=str(original.relative_to(self.root)), size_bytes=len(self.raw),
                                      width=1280, height=720, serial=SERIAL, package=PKG,
                                      version_name="1.2.3", version_code=123, rotation_quarters=0))
        for path in (self.root, sidecar.parent, original.parent):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)
        for path in (original, sidecar):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o400)

    def test_crop_exact_pixels_origin_and_edges_offline(self):
        original, sidecar = self.capture()
        self.run_adb.side_effect = AssertionError("crop must not invoke adb")
        source, image, manifest = self.crop()
        self.assertEqual(source, original)
        self.assertEqual(image, self.root / "templates/icon/image.png")
        self.assertEqual(manifest, image.with_name("manifest.json"))
        record = json.loads(manifest.read_bytes())
        self.assertEqual(record["source_name"], json.loads(sidecar.read_bytes())["name"])
        self.assertEqual(record["source_sha256"], sha(original.read_bytes()))
        self.assertEqual(record["box_xywh"], [1, 2, 2, 2])
        self.assertEqual(record["sha256"], sha(image.read_bytes()))
        with Image.open(image) as result:
            self.assertEqual(result.size, (2, 2))
            self.assertEqual(list(result.getdata()), [(255, 0, 0, 255), (0, 128, 0, 255),
                                                      (0, 0, 255, 255), (255, 255, 255, 255)])
        _, last, _ = self.crop("corner", (1279, 719, 1, 1))
        with Image.open(last) as result:
            self.assertEqual(result.getpixel((0, 0)), (255, 255, 0, 255))
        for box in [(-1, 0, 1, 1), (0, -1, 1, 1), (0, 0, 0, 1), (0, 0, 1, -1),
                    (1279, 0, 2, 1), (0, 719, 1, 2)]:
            with self.subTest(box=box):
                self.assertIn("box", self.crop("outside", box, ok=False))
                self.assertFalse((image.parent.parent / "outside").exists())

    def test_names_are_write_once_and_originals_are_deduplicated(self):
        original, first = self.capture()
        before = first.read_bytes()
        inode = original.stat().st_ino
        self.assertEqual(self.capture("alias")[0].stat().st_ino, inode)
        self.raw = png(tag="different")
        other, _ = self.capture("second")
        self.assertNotEqual(original, other)
        self.run_adb.reset_mock()
        self.assertIn("already exists", self.capture(ok=False))
        self.run_adb.assert_not_called()
        self.assertEqual(first.read_bytes(), before)
        _, image, record = self.crop()
        before = (image.read_bytes(), record.read_bytes())
        self.assertIn("already exists", self.crop(box=(0, 0, 1, 1), ok=False))
        self.assertEqual((image.read_bytes(), record.read_bytes()), before)

    def test_invalid_frames_never_published(self):
        good = self.raw
        idat = good.index(b"IDAT")
        length = int.from_bytes(good[idat-4:idat], "big")
        def replace_idat(chunk):
            return (good[:idat-4] + struct.pack(">I", len(chunk)-4) + chunk
                    + struct.pack(">I", zlib.crc32(chunk)) + good[idat+length+8:])

        # Chunk CRC still verifies; pixel data alone is not proof of a complete zlib stream.
        broken = replace_idat(b"IDATnot deflate")
        no_checksum = replace_idat(good[idat:idat+length])
        for bad in [b"not PNG", png((720, 1280)), png(fmt="BMP"), good[:-1], good[:-4],
                    good[:-1] + b"X", good + b"junk", good + good[-12:], no_checksum,
                    good[:idat+5] + bytes([good[idat+5] ^ 1]) + good[idat+6:], broken]:
            with self.subTest(length=len(bad)):
                self.raw = bad
                self.assertIn("PNG", self.capture(ok=False))
                self.assertFalse(any(self.root.rglob("*.png")))
                self.assertFalse(any(self.root.rglob("*.json")))

    def test_rejects_wrong_focus_uncertain_rotation_and_transitions(self):
        wrong = DISPLAY.replace(PKG.encode()+b"/.Game}", b"other.pkg/.Game}")
        rot = b"mRotation=0 mDeferredRotationPauseCount=0"
        other = b"mRotation=1 mDeferredRotationPauseCount=0"
        for pre, post in [(wrong, DISPLAY), (DISPLAY, wrong), (DISPLAY, DISPLAY.replace(rot, other)),
                          (DISPLAY.replace(rot, b"winConfig={ mRotation=0 }"), DISPLAY),
                          (DISPLAY.replace(rot, b"mRotation=0"), DISPLAY),
                          (DISPLAY.replace(rot, rot+b"\n    "+other), DISPLAY),
                          (DISPLAY.replace(b"mDisplayId=0", b"mDisplayId=1"), DISPLAY)]:
            with self.subTest(pre=pre[:60], post=post[:60]):
                self.display = [pre, post]
                self.capture(ok=False)
                self.assertFalse(any(self.root.rglob("*.png")))
                self.assertFalse(any(self.root.rglob("*.json")))

    def test_wrong_package_version_and_adb_failure(self):
        self.package = self.package.replace(PKG.encode(), b"other.pkg")
        self.assertIn("version", self.capture(ok=False))
        self.run_adb.side_effect = subprocess.TimeoutExpired("adb", 15)
        self.assertIn("timed out", self.capture(ok=False))
        self.assertFalse(any(self.root.rglob("*.png")))

    def test_detects_tampering_in_crop_and_deduplication(self):
        original, _ = self.capture()
        original.chmod(0o600)
        original.write_bytes(png(tag="changed"))
        self.assertIn("sha256 mismatch", self.crop(ok=False))
        self.assertIn("original differs", self.capture("second", ok=False))
        self.assertFalse((self.root / "captures/second.json").exists())
        self.assertEqual(list((self.root / "templates").iterdir()), [])

    def test_no_traversal_symlinks_or_in_tree_frames(self):
        self.capture("../capture", ok=False)
        self.crop("../template", ok=False)
        self.cli("capture", "invalid", "--root", assets.PROJECT / "tools", "--serial", SERIAL, ok=False)
        self.run_adb.assert_not_called()
        self.root.joinpath("originals").symlink_to(self.root.parent, target_is_directory=True)
        self.assertIn("private directory", self.capture(ok=False))
        self.assertFalse(any(self.root.parent.glob("*.png")))

    def test_template_pair_not_visible_on_failure(self):
        self.capture()
        seal = assets.seal

        def fail_manifest(f, payload):
            if f.name.endswith(".json"):
                raise OSError("simulated disk error")
            seal(f, payload)

        with patch.object(assets, "seal", side_effect=fail_manifest):
            self.assertIn("disk error", self.crop(ok=False))
        self.assertEqual(list((self.root / "templates").iterdir()), [])

    def test_competing_writers_never_replace_winner(self):
        self.capture()

        def race(dest, jobs):
            barrier = threading.Barrier(2)
            unused = assets.unused

            def synchronize(path):
                unused(path)
                if path == dest:
                    barrier.wait(timeout=5)

            with patch.object(assets, "unused", side_effect=synchronize), concurrent.futures.ThreadPoolExecutor(2) as pool:
                futures = [pool.submit(job, *args) for job, args in jobs]
                errors = [f.exception(timeout=10) for f in futures]
            self.assertEqual(errors.count(None), 1, errors)
            self.assertIsInstance(next(e for e in errors if e), assets.AssetError)

        dest = self.root / "captures/race.json"
        race(dest, [(assets.capture, (self.root, "race", SERIAL))] * 2)
        self.assertEqual(json.loads(dest.read_bytes())["sha256"], sha(self.raw))
        dest = self.root / "templates/race"
        race(dest, [(assets.crop, (self.root, "home", "race", box))
                    for box in ((1, 2, 2, 2), (1279, 719, 1, 1))])
        winner = json.loads((dest / "manifest.json").read_bytes())
        self.assertEqual(winner["sha256"], sha((dest / "image.png").read_bytes()))
        with Image.open(dest / "image.png") as image:
            self.assertEqual(image.size, tuple(winner["box_xywh"][2:]))


if __name__ == "__main__":
    unittest.main()
