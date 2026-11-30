"""Offline tests only. Private raw sources stay in the adjacent capture store."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from module.minimap import track


STORE = Path(__file__).resolve().parents[2] / "state/script-assets"


def original(name):
    if not STORE.is_dir():
        pytest.skip("requires local state/script-assets raw captures")
    meta = json.loads((STORE / "captures" / f"{name}.json").read_text())
    bgr = cv2.imread(str(STORE / meta["original"]))
    assert bgr is not None and bgr.shape == (720, 1280, 3)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


@pytest.fixture(scope="module")
def world():
    return original("world_idle_01")


def compare(reference, current, age=0.4):
    return track(reference, current, reference_time=10.0, current_time=10.0 + age)


def movable():
    # Independently marked on world_idle_01: leave rim, player and POIs fixed.
    y, x = np.ogrid[:720, :1280]
    mask = (x - 132)**2 + (y - 114)**2 <= 72**2
    for cx, cy, radius in [(132, 114, 19), (80, 112, 12), (171, 73, 14), (106, 54, 12)]:
        mask &= (x - cx)**2 + (y - cy)**2 > radius**2
    return mask


@pytest.mark.parametrize("dx,dy", [(5, -4), (-8, 6), (19, -3)])
def test_real_terrain_translation_only(world, dx, dy):
    current = world.copy()
    mask = movable()
    overlap = mask & np.roll(mask, (dy, dx), axis=(0, 1))
    current[overlap] = np.roll(world, (dy, dx), axis=(0, 1))[overlap]
    result = compare(world, current)
    if dx == 19:  # Outside the local search; do not clamp it or report zero.
        assert result["status"] == "rejected" and result["map_delta_px"] is None
    else:
        assert result["status"] == "translated" and result["map_delta_px"] == [dx, dy]
        assert 0.65 < result["confidence"] <= 1


@pytest.mark.parametrize("name", ["world_idle_01", "world_idle_02", "world_after_map_01"])
def test_stationary(world, name):
    # Replay image content at fresh timestamps, not the archival capture times.
    result = compare(world, original(name))
    assert result["status"] == "stationary" and result["map_delta_px"] == [0, 0]
    assert result["confidence"] > 0.85
    assert np.linalg.norm(result["map_delta_subpx"]) < 0.05


def test_recorded_walk_340ms():
    ref, step = original("walk_ref_01"), original("walk_step_01")
    # Independent annotation, not the joystick sign or the tracker's output:
    # exhaustive +/-1 px ZNCC on 16x bicubic R-B, sampling one point per
    # native pixel. Four hand-picked coastline boxes (native x,y,w,h):
    # (94,123,26,34) -> (+.3125,-.3125); (146,115,34,30) -> (+.4375,-.25);
    # (128,137,39,29) -> (+.3125,-.25); (127,63,36,28) -> (+.5,-.25).
    # Component medians estimate image displacement, not engine coordinates.
    expected = np.array([0.375, -0.25])
    for first, second, sign in [(ref, step, 1), (step, ref, -1)]:
        result = compare(first, second, age=3.239548)
        assert result["confidence"] >= 0.65 and result["map_delta_px"] == [0, 0], result
        np.testing.assert_allclose(result["map_delta_subpx"], sign * expected, atol=0.15)


@pytest.mark.parametrize("age", [0, -0.1, 6, float("nan")])
def test_stale_or_unordered(world, age):
    result = compare(world, world, age)
    assert result["reason"] == "stale_or_unordered_reference" and result["map_delta_px"] is None


def test_world_required_on_both_sides(world):
    menu = original("adventure_map_01")
    assert compare(menu, world)["reason"] == "reference_not_world"
    assert compare(world, menu)["reason"] == "current_not_world"
    assert compare(world[:, ::2], world)["reason"] == "reference_invalid_rgb"


@pytest.mark.parametrize("pattern", ["flat", "repeated", "unrelated"])
def test_fixed_hud_is_not_terrain_evidence(world, pattern):
    reference, current = world.copy(), world.copy()
    mask = movable()
    if pattern == "unrelated":
        # All HUD pixels still match; all eligible terrain has changed.
        current[mask] = np.random.default_rng(17).integers(40, 155, (mask.sum(), 3), dtype=np.uint8)
    else:
        y, x = np.nonzero(mask)
        values = 62 if pattern == "flat" else (50 + 70 * ((x // 4 + y // 4) % 2))[:, None]
        reference[mask] = current[mask] = values
    result = compare(reference, current)
    assert result["status"] == "rejected" and result["map_delta_px"] is None, result
    assert result["confidence"] == 0
