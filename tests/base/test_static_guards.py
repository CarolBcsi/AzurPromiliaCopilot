"""Automated static code-quality guards and AchievementReward regression tests."""
from types import SimpleNamespace

import numpy as np

from dev_tools.check_apc import (
    check_box_coordinates,
    check_click_button_in_appear,
    check_no_sleep_in_tasks,
    check_ocr_discipline,
)


def test_no_click_button_passed_to_appear():
    errors = check_click_button_in_appear()
    assert not errors, '\n'.join(errors)


def test_no_forbidden_sleep_in_tasks():
    errors = check_no_sleep_in_tasks()
    assert not errors, '\n'.join(errors)


def test_no_invalid_box_coordinates():
    errors = check_box_coordinates()
    assert not errors, '\n'.join(errors)


def test_no_ocr_abuse_in_tasks(tmp_path):
    # 1. Full repository must pass all 5 ALAS / SRC OCR discipline checks with 0 violations
    errors = check_ocr_discipline()
    assert not errors, '\n'.join(errors)

    # 2. Verify check_ocr_discipline catches every banned OCR abuse pattern on synthetic files
    (tmp_path / 'tasks' / 'base').mkdir(parents=True)
    (tmp_path / 'tasks' / 'demo').mkdir(parents=True)
    (tmp_path / 'tasks' / 'base' / 'page.py').write_text(
        "from module.ocr.ocr import Ocr\nBAD_PAGE_OCR = Ocr((10, 10, 100, 40), name='BAD_PAGE_OCR')\n",
        encoding='utf-8',
    )
    (tmp_path / 'tasks' / 'base' / 'popup.py').write_text(
        "from module.ocr.ocr import Ocr\nOCR_NEW_FIXED_POPUP = Ocr((50, 20, 180, 60), name='OCR_NEW_FIXED_POPUP')\n",
        encoding='utf-8',
    )
    (tmp_path / 'tasks' / 'demo' / 'abuse.py').write_text(
        "from module.ocr.ocr import Ocr\n"
        "OCR_FULL = Ocr((0, 0, 1280, 720), name='OCR_FULL')\n"
        "OCR_UNNAMED = Ocr((10, 10, 120, 40))\n"
        "def run(img):\n"
        "    return Ocr((20, 20, 120, 50), name='OCR_INLINE').ocr_single_line(img)\n",
        encoding='utf-8',
    )
    caught = '\n'.join(check_ocr_discipline(tmp_path))
    assert 'tasks/base/page.py' in caught
    assert 'OCR_NEW_FIXED_POPUP' in caught
    assert 'OCR_FULL' in caught
    assert 'must specify `name=...`' in caught
    assert 'inside a function/loop' in caught


def test_achievement_rejects_clipped_milestone_and_closes_without_match_error(monkeypatch):
    from tasks.freebies import achievement as ach_mod

    # 1. Milestone validation rejects clipped OCR like 610/70 and accepts official 100..2200
    assert ach_mod.is_valid_achievement_milestone(70) is False
    assert ach_mod.is_valid_achievement_milestone(0) is False
    assert ach_mod.is_valid_achievement_milestone(700) is True
    assert ach_mod.is_valid_achievement_milestone(2200) is True

    # 2. When 成就奖励 modal has no 领取 (already claimed top rows), scrolls down then closes via
    #    click_interval(ACHIEVEMENT_REWARD_CLOSE) without calling .match() on ClickButton.
    state = {'modal': True, 'swipes': 0, 'clicks': []}

    class _FakeDev:
        image = np.zeros((720, 1280, 3), dtype=np.uint8)

        def click(self, btn):
            name = getattr(btn, 'name', str(btn))
            state['clicks'].append(name)
            if name == ach_mod.ACHIEVEMENT_REWARD_CLOSE.name:
                state['modal'] = False

        def swipe(self, p1, p2, name='SWIPE'):
            state['swipes'] += 1

    ar = ach_mod.AchievementReward.__new__(ach_mod.AchievementReward)
    ar.device = _FakeDev()
    ar.interval_timer = {}
    ar.loop = lambda timeout=30: iter(range(15))
    ar.handle_reward = lambda: False

    def _fake_appear(btn, interval=0, similarity=None):
        # Strictly verify appear() is NEVER called on a ClickButton
        assert hasattr(btn, 'match'), f'appear() called on non-template object: {btn!r}'
        if btn is ach_mod.ACHIEVEMENT_REWARD_CHECK:
            return state['modal']
        if btn is ach_mod.ACHIEVEMENT_CHECK:
            return not state['modal']
        return False

    ar.appear = _fake_appear
    ar.click_interval = lambda btn, interval=0: (ar.device.click(btn) or True)
    ar.interval_clear = lambda btn: None
    monkeypatch.setattr(ach_mod.OCR_ACHIEVEMENT_REWARD, 'matched_ocr', lambda img, word: [])
    monkeypatch.setattr(ach_mod.Timer, 'reached', lambda self: True)

    claimed = ar.achievement_claim_milestone()
    assert claimed is False
    assert state['swipes'] == 4
    assert ach_mod.ACHIEVEMENT_REWARD_CLOSE.name in state['clicks']
    assert state['modal'] is False
    assert SimpleNamespace  # keep import checked
