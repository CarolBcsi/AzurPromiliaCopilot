import cv2
import numpy as np

from tasks.combat.identity import (
    CANONICAL_PROTAGONIST_ID,
    PROTAGONIST_IDS,
    SKILL_BUTTON,
    TeamLearner,
    is_protagonist,
    skill_icons,
)
from tasks.planner.scan import find_roster_ys, match_non_avatar_kit


def test_protagonist_gender_and_outfit_invariant_combat_identity():
    matcher = skill_icons()
    assert 199001 in matcher.templates
    assert 199002 in matcher.templates
    assert is_protagonist(199001)
    assert is_protagonist(199002)
    assert not is_protagonist(101010)

    # Render a realistic HUD frame by compositing the real exported protagonist skill icon onto SKILL_BUTTON;
    # side portrait area on the right contains arbitrary outfit/hair colors without affecting recognition.
    from tasks.combat.keywords import CharacterKit

    raw_icon = cv2.imread(CharacterKit.find(199001).skill('skill').icon_file, cv2.IMREAD_UNCHANGED)
    raw_64 = cv2.resize(raw_icon, (64, 64), interpolation=cv2.INTER_AREA)
    bgr_64 = raw_64[..., :3].astype(np.float32)
    alpha_64 = (raw_64[..., 3:4].astype(np.float32) / 255.0) if raw_64.shape[2] == 4 else 1.0
    rgb_64 = bgr_64[..., ::-1] * alpha_64 + 35.0 * (1.0 - alpha_64)

    img = np.full((720, 1280, 3), 35, dtype=np.uint8)
    x1, y1, _, _ = SKILL_BUTTON
    ox, oy = x1 + 8, y1 + 8
    img[oy:oy + 64, ox:ox + 64] = np.clip(rgb_64, 0, 255).astype(np.uint8)

    # Randomize side portrait interior completely (simulating arbitrary wardrobe hair/clothes)
    rng = np.random.default_rng(42)
    img[182:296, 1160:1205] = rng.integers(0, 255, size=(114, 45, 3), dtype=np.uint8)

    hero_all, score_all = matcher.identify(img)
    assert hero_all == CANONICAL_PROTAGONIST_ID
    assert score_all >= 0.85

    # Querying with male protagonist candidate (199002) returns 199002 cleanly
    hero_male, score_male = matcher.identify(img, candidates=[101010, 199002])
    assert hero_male == 199002
    assert score_male >= 0.85

    # TeamLearner canonicalizes both protagonist IDs and resolves slot_of() for either gender
    learner = TeamLearner()
    learner.add(3, 199001)
    learner.add(3, 199002)
    learner.add(3, 199001)
    assert learner.hero(3) in PROTAGONIST_IDS
    assert learner.slot_of(199001) == 3
    assert learner.slot_of(199002) == 3


def test_roster_ring_detector_invariant_to_portrait_interior_and_fuzzy_name():
    # Roster column (x=40..96) with 5 circular portraits filled with completely different colors/textures
    img = np.full((720, 1280, 3), 35, dtype=np.uint8)
    expected_ys = [138 + 80 * i for i in range(5)]
    for idx, cy in enumerate(expected_ys):
        # Arbitrary interior fill (outfit/hair color)
        cv2.circle(img, (68, cy), 23, (40 * idx, 220 - 35 * idx, 130), -1)
        # Standard bright circular portrait border ring (r=26)
        cv2.circle(img, (68, cy), 26, (235, 235, 235), 2)

    found = find_roster_ys(img)
    for cy in expected_ys:
        assert any(abs(y - cy) <= 3 for y in found)

    # Exact & 1-char H.264 slip gacha names resolve to CharacterKit; custom player nicknames return None (AVATAR)
    assert match_non_avatar_kit('涂山小玉').cn == '涂山小玉'
    assert match_non_avatar_kit('涂山小王').cn == '涂山小玉'
    assert match_non_avatar_kit('西芙莉推').cn == '西芙莉雅'
    assert match_non_avatar_kit('星临者') is None
    assert match_non_avatar_kit('自定义玩家昵称') is None
