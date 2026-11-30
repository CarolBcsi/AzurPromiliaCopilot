import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from module import walk_probe as probe


class Replay:
    def __init__(self, frames):
        self.frames = iter(frames)
        self.now = 10.0
        self.drags = []

    def screenshot(self):
        self.now += 0.04
        return next(self.frames)

    def joystick_drag(self, dx, dy, duration_ms):
        self.drags.append((dx, dy, duration_ms))
        self.now += duration_ms / 1000

    def sleep(self, delay):
        self.now += delay

    def run(self):
        report = probe.run_walk_probe(self, clock=lambda: self.now, sleep=self.sleep)
        json.dumps(report, allow_nan=False)
        return report


def original(name):
    store = Path(__file__).resolve().parents[2] / "state/script-assets"
    if not store.is_dir():
        pytest.skip("requires local raw world capture")
    meta = json.loads((store / "captures" / f"{name}.json").read_text())
    return cv2.cvtColor(cv2.imread(str(store / meta["original"])), cv2.COLOR_BGR2RGB)


def test_real_tracker_return():
    rgb = original("world_idle_01")
    y, x = np.ogrid[:720, :1280]
    ring = (x - 132)**2 + (y - 114)**2
    mask = (ring > 20**2) & (ring < 70**2)

    def terrain(dx, dy):
        frame = rgb.copy()
        overlap = mask & np.roll(mask, (dy, dx), axis=(0, 1))
        frame[overlap] = np.roll(rgb, (dy, dx), axis=(0, 1))[overlap]
        return frame

    replay = Replay([rgb, rgb, terrain(-8, 4), terrain(-3, 2), terrain(-1, 0), terrain(-1, 0)])
    report = replay.run()
    assert report["ok"] and report["reason"] == "local_return_verified", report
    assert replay.drags[:2] == [(65, 0, 1050), (-65, 0, 1050)]
    assert len(replay.drags) == 3 and replay.drags[2][:2] == (-65, 0)
    assert 250 <= replay.drags[2][2] <= 650
    assert report["frames"][-1]["from_origin"]["map_delta_px"] == [-1, 0]


def test_measured_short_pulse_is_not_a_departure():
    ref, step = original("walk_ref_01"), original("walk_step_01")
    replay = Replay([ref, ref, step])
    report = replay.run()
    assert report["reason"] == "out_dead_zone" and not report["back"]
    assert report["frames"][-1]["from_origin"]["map_delta_subpx"] is not None


def test_small_fractional_excursion_and_return():
    ref = original("world_idle_01")
    y, x = np.ogrid[:720, :1280]
    r2 = (x - 132)**2 + (y - 114)**2
    ring = (20**2 < r2) & (r2 < 70**2)

    def shifted(dx, dy):
        moved = ref.copy()
        warp = np.float32([[1, 0, dx], [0, 1, dy]])
        moved[ring] = cv2.warpAffine(ref, warp, (1280, 720))[ring]
        return moved

    end = shifted(0.15, -0.05)
    replay = Replay([ref, ref, shifted(1.45, -0.7), end, end])
    report = replay.run()
    assert report["ok"] and len(replay.drags) == 2, report
    assert report["return_tolerance_px"] < 0.45


def test_coarse_consensus_cannot_authorize_reverse():
    # Reproduce the decision in 20261130T162602, not its unarchived pixels.
    # Both halves round to (+1, -1), but only one clears the departure radius.
    ref = original("world_idle_01")
    out = ref.copy()
    y, x = np.ogrid[:720, :1280]
    r2 = (x - 132)**2 + (y - 114)**2
    terrain = (20**2 < r2) & (r2 < 70**2)
    for side, dx in [(x < 132, 0.625), (x >= 132, 1.375)]:
        mask = terrain & side
        warp = np.float32([[1, 0, dx], [0, 1, -1]])
        out[mask] = cv2.warpAffine(ref, warp, (1280, 720))[mask]

    replay = Replay([ref, ref, out])
    report = replay.run()
    motion = report["frames"][-1]["from_origin"]
    assert motion["map_delta_px"] == [1, -1] and motion["confidence"] > 0.8
    assert motion["map_delta_subpx"] is None
    assert not report["ok"] and report["reason"] == "weak_localization"
    assert replay.drags == [(65, 0, 1050)] and report["back"] == []


@pytest.fixture
def registration(monkeypatch):
    def classify(frame):
        return dict(page="map" if frame == "map" else "world", confidence=1.0, reason="test")

    def track(a, b, *, reference_time, current_time):
        assert reference_time < current_time
        if b == "ambiguous":
            return dict(status="rejected", confidence=0, map_delta_px=None)
        if b == "coarse_only":
            return dict(status="translated", confidence=0.92, map_delta_px=[2, 0], map_delta_subpx=None)
        return dict(status="stationary" if a == b else "translated", confidence=1,
                    map_delta_px=[round(b-a), 0], map_delta_subpx=[b-a, 0])

    monkeypatch.setattr(probe, "classify", classify)
    monkeypatch.setattr(probe, "track", track)


@pytest.mark.parametrize("frames,reason,count", [
    (["map"], "not_world", 0),
    ([0, 1], "baseline_moving", 0),
    ([0, "ambiguous"], "weak_localization", 0),
    ([0, 0, 1.1], "out_dead_zone", 1),
    ([0, 0, "coarse_only"], "weak_localization", 1),
    ([0, 0, "ambiguous"], "weak_localization", 1),
    ([0, 0, "map"], "not_world", 1),
    ([0, 0, 8, "ambiguous"], "weak_localization", 2),
    ([0, 0, 8, 8], "back_dead_zone", 2),
    ([0, 0, 8, 10], "return_not_converging", 2),
    ([0, 0, 8, -4], "return_off_axis", 2),
    ([0, 0, 8, 1, 3], "return_unconfirmed", 2),
    ([0, 0, 8, 6, 4], "return_limit", 3),
])
def test_aborts_without_blind_drags(registration, frames, reason, count):
    replay = Replay(frames)
    report = replay.run()
    assert not report["ok"] and report["reason"] == reason
    assert len(replay.drags) == count


def test_expired_origin_prevents_reverse(registration):
    replay = Replay([0, 0, 8])
    drag = replay.joystick_drag

    def slow_drag(*args):
        drag(*args)
        replay.now += 5

    replay.joystick_drag = slow_drag
    report = replay.run()
    assert not report["ok"] and report["reason"] == "expired_reference"
    assert replay.drags == [(65, 0, 1050)]


def test_disagreeing_origin_and_step(registration, monkeypatch):
    replay = Replay([0, 0, 8, 1])
    track = probe.track

    def conflict(a, b, **times):
        motion = track(a, b, **times)
        if a == 8 and b == 1:
            motion["map_delta_subpx"] = [-3, 0]
        return motion

    monkeypatch.setattr(probe, "track", conflict)
    report = replay.run()
    assert not report["ok"] and report["reason"] == "inconsistent_motion"
    assert len(replay.drags) == 2
