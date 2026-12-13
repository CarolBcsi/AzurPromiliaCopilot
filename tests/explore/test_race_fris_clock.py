"""Confirm the first running clock after the automatic launch."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import race, race_fris_clock
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED

FIXES = {
    10041: (((-45.81, -462.86), 6.2, 11.), ((-45.81, -462.28), 5.4, 11.)),
    20017: (((335.2, 655.98), 263.7, 17.), ((335.19, 656.02), 26.4, 17.)),
    20018: (((198.49, 417.33), 84.3, 85.), ((198.47, 417.32), 86.1, 85.)),
    20040: (((618.77, 834.31), 20.8, 9.), ((618.75, 834.31), 21.1, 9.)),
    20042: (((574.09, 1108.91), 138.1, 161.), ((574.81, 1107.3), 158.9, 166.)),
    20118: (((-310.82, 107.21), 90., 89.), ((-310.85, 107.2), 76.6, 89.)),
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
                if pid == 20017:
                    here = here[0] - 1.25, here[1]
                elif pid in (20118, 20018):
                    here = here[0], here[1] - 1.5
                else:
                    here = here[0] + 1.25, here[1]
            if bad == 'drift':
                x, z = (p - q for p, q in zip(here, course.start))
                here = (here[0] - x * .49, here[1] - z * .49)
            if bad == 'camera':
                yaw += 30.
        rotation = None if bad == 'occluded' else facing + (60. if bad == 'facing' else 0.)
        return SimpleNamespace(
            position=here, camera=yaw, rotation=rotation,
            plane=(101000 if pid == 10041 else 100000) if bad == 'plane' else spec.plane, local=bad != 'global',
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
    if pid == 20018:
        text = {'early': '01:01', 'late': '00:59', 'other_race': '01:29', 'bronze': '01:10', 'blank': '',
                'typo': '0l:00', 'full_width': '01：00'}.get(bad, '01:00')
    elif pid in (10041, 20118):
        text = {'early': '02:00', 'late': '01:58' if pid == 10041 else '01:57', 'other_race': '01:29',
                'bronze': '01:10', 'blank': '', 'typo': '0l:59',
                'full_width': '01：59' if pid == 10041 else '01：58'}.get(bad, '01:59')
    else:
        text = {'early': '01:30', 'late': '01:27', 'other_race': '01:59', 'bronze': '01:10', 'blank': '',
                'typo': '0l:29', 'full_width': '01：28'}.get(bad, '01:29')
    monkeypatch.setattr(race.OCR_RACE_CLOCK, 'ocr_single_line', lambda _: text)
    return ui, spec, course


@pytest.mark.parametrize('pl', [10041, 20017, 20018, 20040, 20042, 20118])
@pytest.mark.parametrize('bad', [
    None, 'full_width', 'jp', 'early', 'late', 'bronze', 'blank', 'typo', 'global', 'weak', 'plane', 'facing',
    'camera', 'occluded', 'beyond', 'lateral', 'drift', 'mount', 'down', 'up', 'locked', 'combat', 'no_hud',
    'single', 'frozen', 'missing', 'prior', 'changed', 'popup', 'changed_course', 'other_race',
])
def test_fris_clock_needs_two_fresh_flying_fixes_and_a_live_zero_count(monkeypatch, pl, bad):
    ui, spec, course = _session(monkeypatch, pl, bad)
    if bad == 'changed_course':
        course = replace(course, start=(1., 2., 3.))
    expected = bad in (None, 'full_width')
    assert race_fris_clock.wait_fris_clock(ui, spec, course) is expected
    if expected and pl in (20018, 20040):
        ui.minimap.set_plane.assert_called_once_with(101000, position=course.start[:2], radius=40.)
    if pl in (10041, 20042, 20118):
        ui.minimap.set_plane.assert_not_called()
    assert (course.limit, course.gold) == {10041: (120, 60), 20118: (120, 60), 20018: (60, 40)}.get(pl, (70, 50))
    ui.device.click.assert_not_called()
    ui.joystick.steer.assert_not_called()
    ui.joystick.fly_vertical_release.assert_not_called()


@pytest.mark.parametrize('pl,blocked', [
    (10041, False), (10041, True),
    (20040, False), (20042, False), (20042, True), (20041, False), (20118, True), (20118, False),
])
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
        assert (course.limit, course.gold, timer.limit) == ((120, 60, 120) if pl in (10041, 20118) else (70, 50, 70))
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'duplicate', 'noise', 'initial_yaw', 'missing_yaw', 'wrong_count', 'wrong_course', 'far', 'near', 'moving',
])
def test_10041_cannot_start_on_the_static_zero_counter_or_a_later_second(monkeypatch, bad):
    ui, spec, course = _session(monkeypatch, 10041)
    if bad == 'wrong_course':
        course = replace(course, kind=1)
    positions = [(-45.82, -462.88)] * 4
    if bad == 'far':
        positions[-1] = (-45.82, -465.5)
    if bad == 'near':
        positions[-1] = (-45.82, -461.63)
    if bad == 'moving':
        positions[2] = (-45.82, -464.03)
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=positions[ui.step], camera=(
            None if bad == 'missing_yaw' and ui.step == 2 else 83. if bad == 'initial_yaw' and ui.step == 2 else 6.7),
        rotation=11., plane=100000, local=True, similarity=.976, inlier=.753)
    monkeypatch.setattr(race, '_score', lambda *a: int(bad == 'wrong_count' and ui.step == 3))
    clock = Mock(side_effect=lambda _: ('', '3', '2', '01:59')[ui.step])
    monkeypatch.setattr(race.OCR_RACE_CLOCK, 'ocr_single_line', clock)

    def frames(**kw):
        for ui.step in range(4):
            image = ui.device.image
            image[120:240, 240:420] = ui.step * 50
            if ui.step == 3 and bad in ('duplicate', 'noise'):
                image[120:240, 240:420] = 100
                if bad == 'noise':
                    image[120:240, 240:420] += 5
                    image[120, 240] = 200
            yield None
            ui.joystick.steer.assert_not_called()

    ui.loop.side_effect = frames
    assert race_fris_clock.wait_fris_clock(ui, spec, course) == (bad is None)
    if bad is None:
        assert ui.step == 3
    ui.minimap.set_plane.assert_not_called()
    ui.device.click.assert_not_called()
