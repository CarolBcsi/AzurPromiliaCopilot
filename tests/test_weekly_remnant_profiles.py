"""Offline weekly captures and asset provenance only. No ADB or fake victories."""

import copy
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest
from PIL import Image

from module import combat, weekly_remnant_profiles as weekly
from module.ocr import OCRUnavailableError, recognize, verify_models

ROOT = Path(__file__).resolve().parents[1]
STORE = Path(os.environ.get("APC_CAPTURE_STORE", ROOT.parent / "state/script-assets"))
STAGE = "weekly_remnant_darkflame_ii"
READY = "weekly_remnant_catalog_1796067518587"
SETUP = "weekly_remnant_setup_ready_1796067558164"


def capture(name):
    path = STORE / "captures" / (name + ".json")
    if not path.exists():
        pytest.skip("private immutable capture unavailable")
    meta = json.loads(path.read_text())
    original = STORE / meta["original"]
    assert hashlib.sha256(original.read_bytes()).hexdigest() == meta["sha256"]
    with Image.open(original) as image:
        assert image.size == (1280, 720)
        return np.asarray(image.convert("RGB"))


@pytest.fixture(scope="module")
def real_ocr():
    try:
        verify_models()
    except OCRUnavailableError as exc:
        pytest.skip(str(exc))
    return recognize


def test_fragment_identity_and_no_unobserved_combat_controls():
    profile = weekly.load_profiles()[STAGE]
    assert profile["stage"] == "\u6697\u7130\u517d"
    assert (profile["difficulty"], profile["recommended_level"]) == ("II", 40)
    assert (profile["resource"], profile["cost"], profile["charge_at"]) == ("stamina", 40, "reward")
    assert profile["schedule"] == "weekly"
    assert profile["supported_multipliers"] == [1]
    assert profile["unavailable_reason"] == "native_auto_not_observed"
    assert profile["native_auto_verified"] is False
    assert set(profile["states"]) == {"ready", "setup"}
    assert not {"approach", "extends", "settlement_flow", "entry_mode"} & profile.keys()
    assert profile["limits"]["weekly_claims"] == {"total": 3, "cost": 1, "charge_at": "reward"}
    controls = {key for spec in profile["states"].values() for key in spec["controls"]}
    assert controls == {"solo", "start"}
    assert "result" in profile["required_states"]


def test_generic_loader_reads_fragment_without_overriding_other_profiles():
    assert combat._profiles()[STAGE] == weekly.load_profiles()[STAGE]
    registry = combat.stage_registry()
    row = registry[STAGE]
    assert row["mode"] == "weekly_remnant"
    assert row["stage_key"] == "weekly_remnant_darkflame"
    assert row["default_enabled"] is False and row["supported"] is False
    assert row["unavailable_reason"] == "native_auto_not_observed"
    assert row["default_schedule"] == "weekly"
    assert {"native_auto_verification", "victory", "result", "battle"} <= set(row["missing"])
    assert "daily_silver_ii" in registry and "crisis_herbs_ii" in registry


def test_unavailable_weekly_never_touches_device_or_callback():
    device, callback = Mock(), Mock()
    config = combat.CombatConfig(STAGE, max_runs=1, resource_cap=40, navigate=True)
    result = combat.run_combat(device, config, recheck_progress=callback)
    assert not result["completed"] and not result["verified"]
    assert result["attempts"] == result["victories"] == result["resource_reserved"] == 0
    assert result["capabilities"]["supported"] is False
    assert "native_auto_verification" in result["capabilities"]["missing"]
    assert device.mock_calls == callback.mock_calls == []


@pytest.mark.parametrize("name,page", [(READY, "ready"), (SETUP, "setup")])
def test_real_weekly_selected_state_and_stamina(name, page, real_ocr):
    result = combat.read_combat(capture(name), STAGE, ocr=real_ocr)
    assert (result["page"], result["verified"]) == (page, True)
    assert result["resource"] == {"kind": "stamina", "current": 222, "total": 300,
                                  "cost": 40, "verified": True}
    claims = result["limits"]["weekly_claims"]
    assert (claims["total"], claims["cost"]) == (3, 1)
    if page == "ready":
        assert claims["remaining"] == 3 and claims["verified"] is True
    else:
        assert claims["remaining"] is None and claims["verified"] is False


def test_real_weekly_navigation_selectors(real_ocr):
    rgb = capture(READY)
    for step in weekly.load_profiles()[STAGE]["navigation"]["selectors"]:
        result = combat._navigation_observation(rgb, step, real_ocr)
        assert result is not None and result["command"] == step["name"]


@pytest.mark.parametrize("name", [
    "daily_resource_catalog_ready_1796066830060", "daily_silver_setup_1796066846449",
    "weekly_remnant_arena_1796067600198", "weekly_remnant_fight_ready_1796067758205",
    "weekly_remnant_manual_probe_1796067860632", "weekly_remnant_exit_prompt_1796067890555",
    "weekly_remnant_return_catalog_1796067937991",
])
def test_other_stages_and_manual_fight_are_not_weekly_ready_or_results(name, real_ocr):
    result = combat.read_combat(capture(name), STAGE, ocr=real_ocr)
    assert result["page"] not in {"ready", "setup", "battle", "victory", "result"}


@pytest.mark.parametrize("page,anchor,name", [
    ("ready", "weekly/remnant_ii", READY),
    ("setup", "weekly/remnant_setup_ii", SETUP),
])
def test_missing_selected_difficulty_rejects_identity(page, anchor, name, real_ocr):
    rgb = capture(name).copy()
    x0, y0, x1, y1 = weekly.load_anchors()[anchor]["box"]
    rgb[y0:y1, x0:x1] = 0
    assert combat.read_combat(rgb, STAGE, ocr=real_ocr)["page"] != page


@pytest.mark.parametrize("value,remaining,verified", [
    ("0/3", 0, True), ("2/3", 2, True), ("3/3", 3, True),
    ("4/3", None, False), ("3/4", None, False), ("?", None, False),
])
def test_weekly_counter_parsing_is_independent_of_stamina(value, remaining, verified, real_ocr):
    # Synthetic OCR replacement exercises parser safety, not a live claim receipt.
    box = tuple(weekly.load_profiles()[STAGE]["states"]["ready"]["limits"]["weekly_claims"]["box"])

    def ocr(image, *, region=None, **kwargs):
        if region == box:
            return [{"text": value, "confidence": 0.99, "box": list(box)}]
        return real_ocr(image, region=region, **kwargs)

    result = combat.read_combat(capture(READY), STAGE, ocr=ocr)
    assert result["resource"]["current"] == 222
    limit = result["limits"]["weekly_claims"]
    assert (limit["remaining"], limit["verified"]) == (remaining, verified)


def test_crop_pixels_are_exact_and_originals_unchanged(tmp_path):
    manifest = weekly.load_anchors()
    for spec in manifest.values():
        capture(spec["capture"])
    outputs = weekly.build_templates(STORE, destination=tmp_path / "combat")
    assert len(outputs) == len(manifest)
    templates = combat._templates()
    for name, spec in manifest.items():
        x0, y0, x1, y1 = spec["box"]
        expected = capture(spec["capture"])[y0:y1, x0:x1]
        with Image.open(tmp_path / "combat" / (name + ".png")) as image:
            np.testing.assert_array_equal(np.asarray(image), expected)
        np.testing.assert_array_equal(templates[name][1], expected)
        assert spec["file"] == Path(name).name + ".png"
        assert y1 <= 695


@pytest.mark.parametrize("change", ["checksum", "bounds", "uid", "namespace", "original_path"])
def test_invalid_manifest_writes_nothing(tmp_path, change):
    # The generated image is exclusively a builder test fixture, never a game asset.
    store = tmp_path / "private"
    (store / "captures").mkdir(parents=True)
    (store / "originals").mkdir()
    original = store / "originals" / "synthetic.png"
    Image.new("RGB", (1280, 720), "black").save(original)
    raw = original.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    meta = {"sha256": digest, "original": "originals/synthetic.png"}
    spec = {"capture": "synthetic", "sha256": digest, "box": [10, 10, 40, 40]}
    manifest = {"weekly/valid": copy.deepcopy(spec), "weekly/invalid": spec}
    if change == "checksum":
        spec["sha256"] = "0" * 64
    elif change == "bounds":
        spec["box"] = [0, 0, 1281, 20]
    elif change == "uid":
        spec["box"] = [0, 694, 20, 710]
    elif change == "namespace":
        manifest["../outside"] = manifest.pop("weekly/invalid")
    else:
        meta["original"] = "../outside.png"
    (store / "captures" / "synthetic.json").write_text(json.dumps(meta))
    output = tmp_path / "output"
    with pytest.raises(ValueError):
        weekly.build_templates(store, destination=output, manifest=manifest)
    assert not output.exists()
    assert original.read_bytes() == raw


def test_builder_cannot_write_into_private_store(tmp_path):
    with pytest.raises(ValueError, match="separate"):
        weekly.build_templates(tmp_path, destination=tmp_path / "originals")
