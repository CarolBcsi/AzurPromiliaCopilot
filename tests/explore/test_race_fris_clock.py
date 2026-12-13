"""The first live Fris clock is 01:29, even though the bronze budget is 70 s."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import race, race_fris_clock
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED

FIXES = {
    20040: (((618.77, 834.31), 20.8, 9.), ((618.75, 834.31), 21.1, 9.)),
    20042: (((574.09, 1108.91), 138.1, 161.), ((574.81, 1107.3), 158.9, 166.)),
}


def _session(monkeypatch, pid, bad=None):
    spec = minigame_spec(pid)
    course = race.Course.from_spec(spec)
    ui = Mock()
    ui.is_in_main.return_value = True
    ui.appear.side_effect = lambda button: bad == 'popup'
    ui.match_white.return_value = False
    ui._mg_is_challenge_hud.return_value = bad != 'no_hud'
    ui.is_field_combat.return_value = bad == 'combat'
    ui.is_mounted.return_value = bad != 'mount'
    ui.is_flying.side_effect = lambda: not (bad == 'down' and ui.step == 0)
    ui.is_fly_up_visible.side_effect = lambda: not (bad == 'up' and ui.step == 1)
    ui.is_fly_up_locked.return_value = bad == 'locked'
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.step = 0

    def frames(*, skip_first, timeout):
        assert skip_first
        for ui.step in range(1 if bad == 'single' else 2):
            ui.device.image[120:240, 240:420] = 15 if bad == 'frozen' else ui.step * 75
            yield None

    def locate(frame, rotation):
        assert rotation
        here, yaw, facing = FIXES[pid][ui.step]
        if ui.step == 1:
            if bad == 'beyond':
                here = course.seeds[0][:2]
            if bad == 'lateral':
                here = (here[0] + 1.25, here[1])
            if bad == 'drift':
                x, z = (p - q for p, q in zip(here, course.start))
                here = (here[0] - x * .49, here[1] - z * .49)
            if bad == 'camera':
                yaw += 30.
        rotation = None if bad == 'occluded' else facing + (60. if bad == 'facing' else 0.)
        return SimpleNamespace(
            position=here, camera=yaw, rotation=rotation,
            plane=100000 if bad == 'plane' else spec.plane, local=bad != 'global',
            similarity=.94, inlier=.31 if bad == 'weak' else .7)

    def score(ui, total):
        assert total == len(course.seeds)
        if bad == 'missing':
            return None
        return int((bad == 'prior' and ui.step == 0) or (bad == 'changed' and ui.step == 1))

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = locate
    monkeypatch.setattr(race, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(race_fris_clock, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(race, '_score', score)
    text = {'early': '01:30', 'late': '01:27', 'bronze': '01:10', 'blank': '', 'typo': '0l:29',
            'full_width': '01：28'}.get(bad, '01:29')
    monkeypatch.setattr(race.OCR_RACE_CLOCK, 'ocr_single_line', lambda _: text)
    return ui, spec, course


@pytest.mark.parametrize('pl', [20040, 20042])
@pytest.mark.parametrize('bad', [
    None, 'full_width', 'jp', 'early', 'late', 'bronze', 'blank', 'typo', 'global', 'weak', 'plane', 'facing',
    'camera', 'occluded', 'beyond', 'lateral', 'drift', 'mount', 'down', 'up', 'locked', 'combat', 'no_hud',
    'single', 'frozen', 'missing', 'prior', 'changed', 'popup', 'changed_course',
])
def test_fris_clock_needs_two_fresh_flying_fixes_and_a_live_zero_count(monkeypatch, pl, bad):
    ui, spec, course = _session(monkeypatch, pl, bad)
    if bad == 'changed_course':
        course = replace(course, start=(1., 2., 3.))
    expected = bad in (None, 'full_width')
    assert race_fris_clock.wait_fris_clock(ui, spec, course) is expected
    if expected and pl == 20040:
        ui.minimap.set_plane.assert_called_once_with(101000, position=course.start[:2], radius=40.)
    if pl == 20042:
        ui.minimap.set_plane.assert_not_called()
    assert course.limit == 70 and course.gold == 50
    ui.device.click.assert_not_called()
    ui.joystick.steer.assert_not_called()
    ui.joystick.fly_vertical_release.assert_not_called()


@pytest.mark.parametrize('pl,blocked', [(20040, False), (20042, False), (20042, True), (20041, False)])
def test_mount_race_does_not_change_fris_gold_or_arm_during_countdown(monkeypatch, pl, blocked):
    ui, _, _ = _session(monkeypatch, 20042 if pl == 20041 else pl, 'early' if blocked else None)
    spec = minigame_spec(pl)
    launch = Mock(return_value=False)
    monkeypatch.setattr(race, '_start', lambda *args: True)
    monkeypatch.setattr(race, '_race', launch)
    assert race.mount_race(ui, spec) == FAILED
    assert launch.call_count == int(not blocked)
    assert ui.loop.call_count == int(pl != 20041)
    if not blocked:
        _, course, timer = launch.call_args.args
        assert (course.limit, course.gold, timer.limit) == (70, 50, 70)
    ui._mg_claim_all_rewards.assert_not_called()
