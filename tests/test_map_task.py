"""No device or ADB dependency. Private capture tests run when the store exists."""

import hashlib
import io
import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, ImageOps
from alasio.base.exception import RequestHumanTakeover

from module.map_task import MapTask, run_round_trip
from module.vision import TITLE_START_XY, classify


ROOT = Path(__file__).resolve().parents[1]
STORE = Path(os.environ.get("APC_CAPTURE_STORE", ROOT.parent / "state/script-assets"))
LAUNCH_PROOFS = STORE.parent / "third-party/azur-promilia"
EXPECTED = {
    "world_idle_01": "world", "world_idle_02": "world", "world_after_map_01": "world",
    "adventure_map_01": "map", "main_menu_01": "main_menu", "settings_camera_01": "settings",
    "settings_graphics_01": "settings", "settings_other_01": "settings",
    "settings_minimap_01": "settings", "title_01": "title", "title_02": "title",
}
OPEN, CLOSE = (125, 117), (1237, 36)


class Replay:
    serial = "offline"

    def __init__(self, frames):
        self.frames = iter(frames)
        self.taps = []
        self.sleeps = []

    def screenshot(self):
        frame = next(self.frames)
        if isinstance(frame, Exception):
            raise frame
        return frame

    def tap(self, x, y):
        self.taps.append((x, y))


def observe_label(page):
    return {"page": page, "confidence": 0.0 if page == "unknown" else 0.91,
            "reason": "weak_anchors" if page == "unknown" else "matched"}


class ControllerTests(unittest.TestCase):
    def replay(self, labels):
        device = Replay(labels)
        with patch("module.map_task.classify", side_effect=observe_label):
            result = run_round_trip(device, sleep=device.sleeps.append)
        json.dumps(result, allow_nan=False)
        self.assertLessEqual(len(device.taps), 4)
        self.assertLessEqual(len(result["states"]), 30)
        self.assertEqual([a["xy"] for a in result["actions"]], list(map(list, device.taps)))
        for action in result["actions"]:
            i = action["source_state_index"]
            self.assertGreaterEqual(i, 1)
            self.assertEqual([s["page"] for s in result["states"][i-1:i+1]], [action["from"]] * 2)
        return result, device

    def test_initial_map_only_closes(self):
        result, device = self.replay(["map", "map", "unknown", "world", "world"])
        self.assertEqual(device.taps, [CLOSE])
        self.assertTrue(result["ok"])
        self.assertEqual((result["initial_page"], result["final_page"]), ("map", "world"))
        self.assertEqual(device.sleeps, [0.35, 1.0, 0.35, 0.35])

    def test_initial_unknown_or_wrong_page(self):
        for labels in (["unknown"] * 6, ["unknown", "world"] * 3, ["main_menu"], ["settings"]):
            with self.subTest(labels=labels):
                result, device = self.replay(labels)
                self.assertFalse(result["ok"])
                self.assertEqual(device.taps, [])

    def test_unknown_breaks_confirmation(self):
        result, device = self.replay(["world"] * 2 + ["map", "unknown", "map", "map",
                                                      "world", "unknown", "world", "world"])
        self.assertTrue(result["ok"])
        self.assertEqual(device.taps, [OPEN, CLOSE])
        self.assertEqual([a["source_state_index"] for a in result["actions"]], [1, 5])
        self.assertEqual(len(result["states"]), 10)

    def test_title_belongs_to_lifecycle(self):
        for before, taps in (([], []), (["world", "world"], [OPEN]), (["map", "map"], [CLOSE])):
            with self.subTest(before=before):
                result, device = self.replay(before + ["title", "world", "world"])
                self.assertFalse(result["ok"])
                self.assertEqual(result["reason"], "unsupported_page")
                self.assertEqual(result["final_page"], "title")
                self.assertEqual(len(result["states"]), len(before) + 1)
                self.assertEqual(device.taps, taps)

    def test_both_missed_taps_can_retry_once(self):
        result, device = self.replay(["world"] * 8 + ["map"] * 8 + ["world"] * 2)
        self.assertTrue(result["ok"])
        self.assertEqual(device.taps, [OPEN, OPEN, CLOSE, CLOSE])

    def test_stuck_on_map_never_reports_success(self):
        result, device = self.replay(["map"] * 14)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "retry_limit")
        self.assertEqual(result["final_page"], "map")
        self.assertEqual(device.taps, [CLOSE, CLOSE])

    def test_unconfirmed_or_off_path_transition_never_retries(self):
        for post in (["unknown"] * 6, ["world"] * 5 + ["map"], ["unknown"] + ["world"] * 5,
                     ["main_menu"], ["settings"], [OSError("offline capture error")]):
            with self.subTest(post=post):
                result, device = self.replay(["world"] * 2 + post)
                self.assertFalse(result["ok"])
                self.assertEqual(device.taps, [OPEN])

    def test_tap_transport_failure_is_not_retried(self):
        device = Replay(["world"] * 2)
        device.tap = Mock(side_effect=TimeoutError())
        with patch("module.map_task.classify", side_effect=observe_label):
            result = run_round_trip(device, sleep=device.sleeps.append)
        self.assertFalse(result["ok"])
        self.assertEqual(result["final_page"], "unknown")
        self.assertEqual(result["reason"], "tap_error")
        device.tap.assert_called_once_with(*OPEN)

    def test_task_propagates_failure_without_scheduling(self):
        task = MapTask(Mock(), Mock())
        with patch("module.map_task.run_round_trip", return_value={"ok": False}):
            with self.assertRaises(RequestHumanTakeover):
                task.run()
        task.config.task_delay.assert_not_called()
        with patch("module.map_task.run_round_trip", return_value={"ok": True}):
            self.assertTrue(task.run()["ok"])
        task.config.task_delay.assert_not_called()

    def test_unknown_screens(self):
        rng = np.random.default_rng(190)
        for frame in (None, np.zeros((720, 1280), dtype=np.uint8),
                      np.zeros((1280, 720, 3), dtype=np.uint8),
                      np.zeros((720, 1280, 3), dtype=np.float32),
                      np.full((720, 1280, 3), 255, dtype=np.uint8),
                      rng.integers(256, size=(720, 1280, 3), dtype=np.uint8)):
            self.assertEqual(classify(frame)["page"], "unknown")


@unittest.skipUnless((STORE / "captures").is_dir(), "private captures unavailable")
class CaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = {}
        cls.specs = json.loads((ROOT / "assets/map_round_trip/anchors.json").read_text())
        for name in EXPECTED:
            meta = json.loads((STORE / "captures" / (name + ".json")).read_text())
            data = (STORE / meta["original"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != meta["sha256"]:
                raise ValueError(f"Corrupt private capture: {name}")
            with Image.open(io.BytesIO(data)) as im:
                cls.frames[name] = np.asarray(im.convert("RGB"))

    def test_all_labeled_originals(self):
        for name, expected in EXPECTED.items():
            with self.subTest(name=name):
                obs = classify(self.frames[name])
                self.assertEqual(obs["page"], expected, obs)
                self.assertGreater(obs["confidence"], 0.90)
                for page, score in obs["scores"].items():
                    if page != expected:
                        self.assertLess(score, 0.65, (page, obs))

    def test_real_frame_round_trip(self):
        order = ("world_idle_01", "world_idle_02", "adventure_map_01", "adventure_map_01",
                 "world_after_map_01", "world_idle_02")
        device = Replay(self.frames[n] for n in order)
        result = run_round_trip(device, sleep=device.sleeps.append)
        self.assertTrue(result["ok"])
        self.assertEqual(device.taps, [OPEN, CLOSE])
        self.assertEqual(result["final_page"], "world")
        json.dumps(result, allow_nan=False)

    def test_title_requires_start_badge_and_context(self):
        def box(name):
            x, y, w, h = self.specs[name]["xywh"]
            return np.s_[y:y+h, x:x+w]

        x, y = TITLE_START_XY
        ys, xs = box("title_start")
        self.assertIn(x, range(xs.start, xs.stop))
        self.assertIn(y, range(ys.start, ys.stop))
        for missing in (("title_start",), ("title_age",), ("title_logo", "title_tool")):
            frame = self.frames["title_02"].copy()
            for name in missing:
                frame[box(name)] = 0
            self.assertEqual(classify(frame)["page"], "unknown", missing)

        # No scenery, version, or other account/launch information is required.
        frame = np.zeros_like(self.frames["title_02"])
        for name in ("title_start", "title_age", "title_tool"):
            frame[box(name)] = self.frames["title_02"][box(name)]
        self.assertEqual(classify(frame)["page"], "title")
        for name in ("world_menu", "world_book", "world_bag", "world_switch"):
            frame[box(name)] = self.frames["world_idle_02"][box(name)]
        self.assertEqual(classify(frame)["reason"], "conflicting_anchors")

    def test_registered_title_is_never_tapped_by_map_task(self):
        device = Replay([self.frames["title_02"]])
        result = run_round_trip(device, sleep=device.sleeps.append)
        self.assertEqual((result["initial_page"], result["reason"]), ("title", "unsupported_page"))
        self.assertEqual(device.taps, [])

    @unittest.skipUnless((LAUNCH_PROOFS / "login.png").is_file(), "private launch proofs unavailable")
    def test_login_and_resource_loading_are_unknown(self):
        for name in ("login", "resource-update"):
            with Image.open(LAUNCH_PROOFS / (name + ".png")) as proof:
                # Original wide-aspect captures. Preserve UI scale by height
                # and exercise both center-anchored and right-anchored controls.
                for cx in (0.5, 1.0):
                    with self.subTest(name=name, center=cx):
                        frame = ImageOps.fit(proof.convert("RGB"), (1280, 720), centering=(cx, 0.5))
                        self.assertEqual(classify(np.asarray(frame))["page"], "unknown")

    def test_recomposited_hud_on_novel_day_and_night_scenes(self):
        # Independently extract soft white ink from originals, not from the
        # detector's masks. Replace even the scenery immediately around icons.
        rng = np.random.default_rng(72)
        for page, names, capture in (
            ("world", ("world_menu", "world_book", "world_bag"), "world_idle_02"),
            ("map", ("map_title", "map_filter", "map_close"), "adventure_map_01"),
        ):
            for base in (12, 146):
                with self.subTest(page=page, base=base):
                    scene = rng.integers(base, base + 34, (720, 1280, 3), dtype=np.uint8)
                    for name in names:
                        x, y, w, h = self.specs[name]["xywh"]
                        source = self.frames[capture][y:y+h, x:x+w]
                        lum = np.asarray(Image.fromarray(source).convert("L"), dtype=float)
                        alpha = np.clip((lum - 140) / 100, 0, 1)[:, :, None] * 0.85
                        region = scene[y+1:y+h+1, x-2:x+w-2]
                        region[:] = region * (1 - alpha) + 253 * alpha
                    obs = classify(scene)
                    self.assertEqual(obs["page"], page, obs)

    def test_single_control_or_conflicting_huds_rejected(self):
        blank = np.zeros_like(self.frames["world_idle_01"])

        def transplant(dest, source, name):
            x, y, w, h = self.specs[name]["xywh"]
            dest[y:y+h, x:x+w] = self.frames[source][y:y+h, x:x+w]

        for name, spec in self.specs.items():
            with self.subTest(name=name):
                frame = blank.copy()
                transplant(frame, spec["capture"], name)
                self.assertEqual(classify(frame)["page"], "unknown")
        frame = self.frames["world_idle_02"].copy()
        for name in ("settings_title", "close"):
            transplant(frame, "settings_camera_01", name)
        self.assertEqual(classify(frame)["reason"], "conflicting_anchors")

    def test_dimmed_underlay_does_not_authorize_input(self):
        for name in ("world_idle_02", "adventure_map_01"):
            with self.subTest(name=name):
                self.assertEqual(classify(self.frames[name] // 2)["page"], "unknown")
