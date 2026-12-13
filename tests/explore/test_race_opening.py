"""Use the real PL10077 progression to avoid steering back into collected orbs."""
from types import SimpleNamespace

import numpy as np
import pytest
from alasio.base.timer import Timer

from tasks.explore.minigames import race
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_minigame_race import MountReplay, _ui


@pytest.mark.parametrize('bad', [None, 'count', 'outside', 'wrong_course', 'jp', 'weak', 'global', 'plane'])
def test_last_short_straight_rechecks_only_the_original_course(monkeypatch, bad):
    course = race.Course.from_spec(minigame_spec(10039 if bad != 'wrong_course' else 20040))
    here = (-364.62, -356.13) if bad != 'outside' else (-365., -368.)
    fix = SimpleNamespace(plane=101000 if bad == 'plane' else 100000, local=bad != 'global',
                          similarity=.96, inlier=.3 if bad == 'weak' else .71)
    monkeypatch.setattr(race, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    assert race._late_finish(course, here, 13 if bad == 'count' else 14, fix) is (bad is None)


@pytest.mark.parametrize('delay', [2.4, None])
def test_10039_wait_for_late_final_count_without_another_turn(monkeypatch, clock, delay):
    replay = MountReplay(clock, 10039, frame=.4, reject=15, always_miss=True)
    last = []

    def locate(*args, **kwargs):
        if replay.misses >= 2:
            if not last:
                last.append(clock.now)
            if delay is not None and clock.now - last[0] >= delay:
                replay.count = 15
        return SimpleNamespace(position=replay.pos, plane=100000, camera=3., local=True, similarity=.93, inlier=.8)

    replay.ui.minimap.update.side_effect = locate
    assert replay.run(monkeypatch) == (delay is not None)
    assert replay.misses == 2 and replay.count == (15 if delay else 14)
    assert 2.4 <= clock.now - last[0] <= 4.5
    replay.ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'jp', 'unreadable', 'counter', 'frozen', 'plane', 'far', 'weak', 'misaligned', 'gap', 'late', 'combat',
])
def test_10077_first_double_pickup_requires_two_reads_and_both_positions(monkeypatch, clock, bad):
    course = race.Course.from_spec(minigame_spec(10077))
    ui = _ui()
    ui.is_mounted.side_effect = lambda: True
    ui.is_field_combat.side_effect = lambda: bad == 'combat' and ui.step == 4
    stick = ui.joystick.__enter__.return_value
    headings = {}
    releases = []
    stick.steer.side_effect = lambda angle, **kw: headings.update({ui.step: angle})
    stick.release.side_effect = lambda: releases.append(ui.step)
    points = [(195.26, -248.97), (195.26, -248.97), (195.82, -251.0), (197.52, -257.86), (199.46, -263.56)]
    if bad == 'misaligned':
        points[2] = (191., -251.)
    if bad == 'far':
        points[4] = (206., -271.)
    seen = []

    def frames(**kw):
        for ui.step, here in enumerate(points):
            dt = (.7, .72, .93, .73, .67)[ui.step]
            if (bad == 'late' and ui.step == 4) or (bad == 'gap' and ui.step == 3):
                dt = 1.65
            clock.tick(dt)
            ui.device.image = np.full((720, 1280, 3), 3 if bad == 'frozen' else ui.step, np.uint8)
            ui.minimap.update.return_value = SimpleNamespace(
                position=here, plane=101000 if bad == 'plane' else 100000, camera=165., local=True,
                similarity=.58 if bad == 'weak' and ui.step == 4 else .93, inlier=.71)
            yield

    def score(frame):
        seen.append(ui.step)
        if ui.step == 4 and bad == 'unreadable':
            return 0, 0, 0
        n = 1 if ui.step < 3 or (bad == 'counter' and ui.step == 4) else 3
        return n, 13 - n, 13

    ui.loop.side_effect = frames
    monkeypatch.setattr(race, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', score)
    assert not race._race(ui, course, Timer(course.limit).start())
    if bad is None:
        assert 3 in releases and 3 not in headings and seen[-2:] == [3, 4]
        assert 137. < headings[4] < 161.  # Fourth orb at (201.92,-267.88).
    else:
        assert 4 not in headings or not 137. < headings[4] < 161.
    ui._mg_claim_all_rewards.assert_not_called()
    ui.joystick.__exit__.assert_called_once()
