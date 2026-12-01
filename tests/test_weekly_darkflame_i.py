"""Darkflame I immutable capture replay. No device, manual attacks or fake wins."""

import hashlib
import json
import os
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest
from PIL import Image

from module import combat
from module import weekly_remnant_profiles as weekly
from module.ocr import OCRUnavailableError, recognize, verify_models

ROOT = Path(__file__).resolve().parents[1]
STORE = Path(os.environ.get("APC_CAPTURE_STORE", ROOT.parent / "state/script-assets"))
ASSETS = ROOT / "assets/combat/weekly"
STAGE = "weekly_remnant_darkflame_i"
PARENT = "weekly_remnant_darkflame_ii"
READY = "weekly_darkflame_i_1796108256490"
SETUP = "weekly_i_setup_ready_1796108458491"
ARENA = "weekly_i_arena_1796108516350"
AUTO_ON = "weekly_i_top_control_1796108554012"
CHEST = "weekly_i_auto_battle_1796108672083"
BEFORE_CLAIM = "weekly_i_current_1796110028439"
SETTLEMENT = "weekly_i_claim_1796110059224"
RESULT = "weekly_i_result_auto_1796110111288"
RETURNED = "weekly_i_returned_1796110188015"
CUTSCENE = "weekly_i_repeat_arena_1796110276533"
BATTLES = ("weekly_i_repeat_battle1_1796110306335", "weekly_i_repeat_battle2_1796110338625",
           "weekly_i_repeat_end_1796110402254")
REPEAT_CHEST = "weekly_i_repeat_chest_1796110468727"
DECLINED = "weekly_i_decline_result_1796110557057"


def capture(name):
    path = STORE / "captures" / (name + ".json")
    if not path.is_file():
        pytest.skip("private immutable capture unavailable: " + name)
    meta = json.loads(path.read_text())
    original = STORE / meta["original"]
    assert original.resolve().is_relative_to((STORE / "originals").resolve())
    assert hashlib.sha256(original.read_bytes()).hexdigest() == meta["sha256"]
    with Image.open(original) as image:
        assert image.format == "PNG" and image.size == (1280, 720)
        return np.array(image.convert("RGB"))


@pytest.fixture(scope="module")
def real_ocr():
    try:
        verify_models()
    except OCRUnavailableError as exc:
        pytest.skip(str(exc))
    return recognize


def test_i_extends_ii_without_mutating_the_parent_or_inventing_setup_counter():
    fragment = json.loads((ASSETS / "profiles_i.json").read_text())[STAGE]
    assert fragment["extends"] == PARENT
    assert combat._profiles()[PARENT] == weekly.load_profiles()[PARENT]
    profile = combat._profiles()[STAGE]
    assert profile["config_group"] == "NativeAutoWeeklyRemnantDarkflameI"
    assert profile["stage_key"] == "weekly_remnant_darkflame"
    assert (profile["stage"], profile["difficulty"], profile["recommended_level"]) == ("\u6697\u7130\u517d", "I", 20)
    assert (profile["resource"], profile["cost"], profile["charge_at"]) == ("stamina", 40, "reward")
    assert profile["schedule"] == "weekly" and profile["supported_multipliers"] == [1]
    assert profile["setup_limits_from_ready"] is True
    assert profile["regeneration"] == {"min_seconds_per_unit": 120, "max_allowance": 2}
    assert "limits" not in profile["states"]["setup"]
    assert "box" not in profile["limits"]["weekly_claims"]
    assert profile["limits"]["weekly_claims"] == {"total": 3, "cost": 1, "charge_at": "reward"}
    assert "approach" not in profile
    assert profile["entry_mode"] == "native_auto"


def test_complete_i_profile_does_not_promote_ii_or_allow_unsupported_multiplier():
    capabilities = combat.combat_capabilities(STAGE)
    assert capabilities == {"supported": True, "reason": "calibrated", "missing": []}
    assert combat._profiles()[STAGE]["native_auto_verified"] is True
    assert not combat.combat_capabilities(PARENT)["supported"]
    device, callback = Mock(), Mock()
    result = combat.run_combat(device, combat.CombatConfig(STAGE, max_runs=1, resource_cap=80, multiplier=2),
                               recheck_progress=callback)
    assert not result["completed"] and not result["verified"]
    assert result["reason"] == "unsupported_multiplier"
    assert result["attempts"] == result["victories"] == result["resource_reserved"] == 0
    assert device.mock_calls == callback.mock_calls == []


def test_fixed_multiplier_has_no_unobserved_selector_or_manual_controls():
    profile = combat._profiles()[STAGE]
    chest = profile["states"]["victory"]
    assert chest["fixed_multiplier"] == 1
    assert "chest_multiplier" not in chest["anchors"]
    assert not {"multiplier_line", "multiplier_pattern"} & chest.keys()
    assert "multiplier_selection" not in profile
    controls = {key for spec in profile["states"].values() for key in spec["controls"]}
    assert controls == {"solo", "start", "enable_auto", "claim_reward", "exit_result"}
    assert chest["controls"] == {"claim_reward": [995, 535]}
    assert profile["states"]["cutscene"]["controls"] == {}
    assert profile["states"]["settlement"]["controls"] == {}
    assert profile["settlement_flow"] == {
        "claim": "claim_reward", "after_claim": ["result"], "claim_transient": ["victory", "settlement"],
        "receipt": "result", "exit": "exit_result", "destinations": ["ready"]}


@pytest.mark.parametrize("requested", [1, 2])
def test_fixed_chest_readback_does_not_inherit_requested_multiplier(requested, real_ocr):
    obs = combat.read_combat(capture(CHEST), STAGE, ocr=real_ocr, multiplier=requested)
    assert obs["page"] == "victory" and obs["verified"], obs
    assert obs["multiplier"] == 1
    assert obs["resource"]["verified"] and obs["resource"]["cost"] == 40
    assert obs["limits"]["weekly_claims"]["cost"] == 1
    assert obs["evidence"]["lines"]["coins"] == "2400"


@pytest.mark.parametrize("name,page", [(READY, "ready"), (SETUP, "setup")])
def test_real_i_selection_has_stamina_and_only_observed_weekly_limits(name, page, real_ocr):
    obs = combat.read_combat(capture(name), STAGE, ocr=real_ocr)
    assert obs["page"] == page and obs["verified"], obs
    assert obs["resource"] == {"kind": "stamina", "current": 35, "total": 300, "cost": 40, "verified": True}
    limit = obs["limits"]["weekly_claims"]
    assert limit["total"] == 3 and limit["cost"] == 1
    assert limit["remaining"] == (3 if page == "ready" else None)
    assert limit["verified"] is (page == "ready")
    assert page != "victory"  # Existing achievement ticks are not a new win.


@pytest.mark.parametrize("name", [READY, "weekly_remnant_catalog_1796067518587"])
def test_i_navigation_selectors_are_actual_labels_even_when_ii_is_selected(name, real_ocr):
    rgb = capture(name)
    for step in combat._profiles()[STAGE]["navigation"]["selectors"]:
        obs = combat._navigation_observation(rgb, step, real_ocr)
        assert obs is not None and obs["command"] == step["name"]


@pytest.mark.parametrize("name,page", [(ARENA, "arena_approach"), (AUTO_ON, "arena_approach"), (CHEST, "victory")])
def test_real_approach_auto_toggle_and_chest_are_not_interchangeable(name, page, real_ocr):
    obs = combat.read_combat(capture(name), STAGE, ocr=real_ocr)
    assert obs["page"] == page and obs["verified"], obs
    if name in (ARENA, AUTO_ON):
        assert obs["auto_control"] == ("off" if name == ARENA else "on")
        assert obs["marker"]["distance_m"] == (15 if name == ARENA else 12)
        assert obs["marker"]["centered"]
        if name == AUTO_ON:
            assert obs["auto_status"] == "on"
    else:
        assert obs["resource"] == {"kind": "stamina", "current": 36, "total": 300, "cost": 40, "verified": True}
        assert obs["limits"]["weekly_claims"]["remaining"] == 3
        assert obs["limits"]["weekly_claims"]["verified"]
        assert obs["multiplier"] == 1
        assert [obs["evidence"]["lines"][key] for key in
                ("boss_material", "large_feather", "small_feather", "coins")] == ["1", "3", "3", "2400"]


@pytest.mark.parametrize("name,damage", list(zip(BATTLES, (8773, 12802, 19530))))
def test_real_native_battle_progress_requires_current_level20_boss(name, damage, real_ocr):
    obs = combat.read_combat(capture(name), STAGE, ocr=real_ocr)
    assert obs["page"] == "battle" and obs["verified"], obs
    assert obs["damage"] == damage and obs["waves"] is None
    assert obs["auto_status"] == obs["auto_control"] == "on"
    assert obs["evidence"]["lines"]["boss"] == "\u6697\u7130\u517d"
    assert obs["evidence"]["lines"]["level"] == "Lv.20"
    assert obs["evidence"]["objective"] == "\u51fb\u8d25\u5f53\u524d\u654c\u4eba"


@pytest.mark.parametrize("name,page", [(CUTSCENE, "cutscene"), (SETTLEMENT, "settlement"), (RESULT, "result")])
def test_real_cutscene_settlement_and_loot_result(name, page, real_ocr):
    obs = combat.read_combat(capture(name), STAGE, ocr=real_ocr)
    assert obs["page"] == page and obs["verified"], obs
    if page == "result":
        keys = ("boss_material", "large_feather", "small_feather", "coins", "clover", "exp", "exp_secondary")
        assert [obs["evidence"]["lines"][key] for key in keys] == ["1", "3", "3", "2400", "200", "400", "200"]
    else:
        assert "auto_status" not in obs  # Cutscene AUTO and settlement are not battle authorization.


@pytest.mark.parametrize("name,page,stamina,remaining", [
    (BEFORE_CLAIM, "victory", 40, 3), (RETURNED, "ready", 0, 2), (REPEAT_CHEST, "victory", 1, 2),
    ("weekly_i_limit_readback_1796119209000", "ready", 28, 2),
])
def test_real_claim_and_return_counters_survive_proportional_position_shift(name, page, stamina, remaining, real_ocr):
    obs = combat.read_combat(capture(name), STAGE, ocr=real_ocr)
    assert obs["page"] == page and obs["verified"], obs
    assert obs["resource"] == {"kind": "stamina", "current": stamina, "total": 300, "cost": 40, "verified": True}
    assert obs["limits"]["weekly_claims"]["remaining"] == remaining
    assert obs["limits"]["weekly_claims"]["verified"] is True


def test_declined_result_with_old_gold_stars_is_not_a_reward_receipt(real_ocr):
    rgb = capture(DECLINED)
    assert all(combat._matches(rgb, name) for name in ("silver_result_title", "silver_result_star", "silver_result_completed"))
    obs = combat.read_combat(rgb, STAGE, ocr=real_ocr)
    assert obs["page"] != "result" and not obs["verified"], obs


@pytest.mark.parametrize("key", ["boss_material", "large_feather", "small_feather", "coins", "clover", "exp", "exp_secondary"])
def test_every_result_loot_amount_is_required(key, real_ocr):
    rgb = capture(RESULT)
    x0, y0, x1, y1 = combat._profiles()[STAGE]["states"]["result"]["lines"][key]["box"]
    rgb[y0:y1, x0:x1] = 0
    assert combat.read_combat(rgb, STAGE, ocr=real_ocr)["page"] != "result"


def test_actual_claim_settlement_and_readback_pipeline_without_fake_entry_budget(real_ocr):
    # The first entry really had only 35 stamina. Exercise its later, observed
    # 40-stamina claim separately; do not fabricate an affordable entry frame.
    class Replay:
        def __init__(self):
            self.frames = iter([capture(name) for name in
                                [BEFORE_CLAIM]*2 + [SETTLEMENT] + [RESULT]*2 + [RETURNED]*4])
            self.taps = []

        def screenshot(self):
            return next(self.frames)

        def tap(self, x, y):
            self.taps.append((x, y))

    device = Replay()
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    run = combat._Run(device, combat.CombatConfig(STAGE, max_runs=1, resource_cap=40), None,
                      real_ocr, sleep, lambda: now[0], Mock(side_effect=AssertionError("no manual movement")))
    victory = run.wait({"victory"})
    run.entry_limits = combat.read_combat(capture(READY), STAGE, ocr=real_ocr)["limits"]
    run.result["resource_reserved"] = 40
    before_claim = run.settle(victory, 40)
    after = run.ready()
    run.verify_spend(after, before_claim)
    assert device.taps == [(995, 535), (800, 668)]
    assert run.result["resource_spent_verified"] == 40
    receipt = run.result["evidence"]["resource_receipts"][-1]
    assert (receipt["before_claim"], receipt["after"], receipt["cost"]) == (40, 0, 40)
    assert receipt["limits"]["weekly_claims"]["remaining"] == 2
    assert [a["outcome"] for a in run.result["evidence"]["actions"]] == ["reward_receipt_verified", "exit_verified"]
    assert run.result["victories"] == 0  # This is a settlement replay, not an invented battle receipt.


def test_actual_repeat_native_auto_monitor_reaches_chest_without_attack_or_claim(real_ocr):
    device = Mock()
    frames = {name: capture(name) for name in (*BATTLES, REPEAT_CHEST)}
    device.screenshot.side_effect = [frames[name] for name in
                                     [BATTLES[0]]*4 + [BATTLES[1]]*2 + [BATTLES[2]]*2 + [REPEAT_CHEST]*2]
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    run = combat._Run(device, combat.CombatConfig(STAGE, max_runs=1, resource_cap=40), None,
                      real_ocr, sleep, lambda: now[0], Mock(side_effect=AssertionError("no manual movement")))
    battle = run.wait({"battle"})
    battle = run.enable_auto(battle, 1200)
    chest = run.fight(battle, 1200)
    assert chest["page"] == "victory" and chest["resource"]["current"] == 1
    assert run.result["victories"] == 1
    assert run.result["resource_spent_verified"] == 0
    assert run.result["evidence"]["automatic_mode"]["status"] == "on"
    assert [(row["from_damage"], row["to_damage"]) for row in
            run.result["evidence"]["battle_progress"]] == [(8773, 12802), (12802, 19530)]
    device.tap.assert_not_called()


@pytest.mark.parametrize("name", [READY, RETURNED])
def test_underfunded_real_catalog_never_starts_or_spends(name, real_ocr):
    rgb = capture(name)
    device = Mock()
    device.screenshot.return_value = rgb
    result = combat.run_combat(device, combat.CombatConfig(STAGE, max_runs=1, resource_cap=40),
                               ocr=real_ocr, sleep=lambda _: None)
    assert result["reason"] == "resource_exhausted"
    assert result["attempts"] == result["victories"] == result["resource_reserved"] == 0
    device.tap.assert_not_called()


@pytest.mark.parametrize("name", ["weekly_remnant_catalog_1796067518587", "weekly_remnant_setup_ready_1796067558164",
                                  "daily_silver_settlement_1796067396258", "herbs_boss_1796059668892",
                                  "crisis_reward_exit_1796059990102"])
def test_ii_and_other_reward_pages_cannot_authorize_i(name, real_ocr):
    obs = combat.read_combat(capture(name), STAGE, ocr=real_ocr)
    assert obs["page"] not in {"ready", "setup", "victory", "result"}, obs


@pytest.mark.parametrize("name,anchor,page", [(READY, "weekly/remnant_i_selected", "ready"),
                                             (SETUP, "weekly/remnant_i_setup_selected", "setup"),
                                             (CHEST, "weekly/remnant_i_chest_rewards", "victory")])
def test_missing_stage_or_difficulty_evidence_rejects_identity(name, anchor, page, real_ocr):
    rgb = capture(name)
    x0, y0, x1, y1 = combat._templates()[anchor][0]["box"]
    rgb[y0:y1, x0:x1] = 0
    assert combat.read_combat(rgb, STAGE, ocr=real_ocr)["page"] != page


@pytest.mark.parametrize("name", [READY, SETUP, ARENA, AUTO_ON, CHEST, BATTLES[0], CUTSCENE, RESULT])
def test_dimmed_capture_never_authorizes_i_input(name, real_ocr):
    rgb = (capture(name).astype(float) * 0.3).astype(np.uint8)
    assert combat.read_combat(rgb, STAGE, ocr=real_ocr)["page"] == "unknown"


@pytest.mark.parametrize("page,name", [("ready", READY), ("victory", CHEST)])
@pytest.mark.parametrize("text,remaining,verified", [("0/3", 0, True), ("2/3", 2, True),
                                                     ("4/3", None, False), ("3/4", None, False), ("?", None, False)])
def test_fresh_weekly_counter_is_independent_of_stamina(page, name, text, remaining, verified, real_ocr):
    box = tuple(combat._profiles()[STAGE]["states"][page]["limits"]["weekly_claims"]["box"])

    def ocr(image, *, region=None, **kwargs):
        if region == box:
            return [{"text": text, "confidence": 0.99, "box": list(box)}]
        return real_ocr(image, region=region, **kwargs)

    obs = combat.read_combat(capture(name), STAGE, ocr=ocr)
    assert obs["page"] == page and obs["resource"]["verified"]
    assert obs["limits"]["weekly_claims"]["remaining"] == remaining
    assert obs["limits"]["weekly_claims"]["verified"] is verified


def test_i_assets_are_exact_traced_crops_and_do_not_change_originals(tmp_path):
    manifest = json.loads((ASSETS / "anchors_i.json").read_text())
    assert not set(manifest) & weekly.load_anchors().keys()
    for spec in manifest.values():
        capture(spec["capture"])
    outputs = weekly.build_templates(STORE, destination=tmp_path / "combat", manifest=manifest)
    assert len(outputs) == len(manifest)
    for name, spec in manifest.items():
        assert name.startswith("weekly/remnant_i_")
        assert spec["file"] == Path(name).name + ".png"
        meta = json.loads((STORE / "captures" / (spec["capture"] + ".json")).read_text())
        assert spec["sha256"] == meta["sha256"]
        original = capture(spec["capture"])
        x0, y0, x1, y1 = spec["box"]
        assert 0 <= y0 < y1 <= 695
        expected = original[y0:y1, x0:x1]
        with Image.open(ASSETS / spec["file"]) as image:
            np.testing.assert_array_equal(np.asarray(image), expected)
        with Image.open(tmp_path / "combat" / (name + ".png")) as image:
            np.testing.assert_array_equal(np.asarray(image), expected)
        np.testing.assert_array_equal(combat._templates()[name][1], expected)
