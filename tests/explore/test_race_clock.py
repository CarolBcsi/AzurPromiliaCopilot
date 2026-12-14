"""The orb count and flying controls can both appear before the countdown ends."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import race
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED


@pytest.mark.parametrize('bad', [
    None, 'slash_as_one', 'other_board', 'jp', 'third_digit', 'no_zero', 'no_slash', 'digit', 'point', 'unknown',
])
def test_12061_dark_branch_after_the_eight_needs_a_full_independent_read(monkeypatch, bad):
    a = np.zeros((720, 1280, 3), np.uint8)
    patch = a[247:275, 108:175]
    patch[8:19, [10, 17, 36, 43]] = 224
    patch[[8, 18], 10:18] = 224
    patch[[8, 13, 18], 36:44] = 224
    for y in range(7, 20):
        patch[y, 28-(y-7)//4] = 211
    if bad == 'third_digit':
        patch[7:18, 53] = 240
    if bad == 'no_slash':
        patch[:, 22:32] = 0
    if bad == 'no_zero':
        patch[:, 8:16] = 0
    if bad == 'digit':
        patch[:, 22:32] = 0
        patch[7:19, 26] = 211
    ui = SimpleNamespace(device=SimpleNamespace(image=a))
    monkeypatch.setattr(race, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (0, 81, 81))
    second = Mock(return_value={'slash_as_one': '018', 'point': '1/8', 'unknown': '0/81'}.get(bad, '0/8'))
    monkeypatch.setattr(race.OCR_SHORT_SEEDS, 'ocr_single_line', second)
    assert race._score(ui, 13 if bad == 'other_board' else 8) == (0 if bad in (None, 'slash_as_one') else None)
    assert second.call_count == int(bad in (None, 'slash_as_one', 'point', 'unknown'))


@pytest.mark.parametrize('pl,here,score,readings', [
    (10077, (195.27, -248.99), 1, ['', '', '01:59', '01:59', '01:58']),
    (12061, (-404.24, 352.22), 0, ['', '01:20', '01:19']),
    (10107, (-134.06, 660.07), 0, ['A6', '03:00', '02:59']),
    (10117, None, 0, ['', '03:00', '02:59']),
    (20116, None, 0, ['', '02:59', '02:58']),
])
@pytest.mark.parametrize('bad', [
    None, 'frozen', 'clock_jump', 'reversed', 'invalid', 'late', 'different_start', 'wrong_plane',
    'global', 'weak', 'drift', 'combat', 'missing', 'landed', 'popup', 'mismatch', 'extra_orb',
])
def test_flight_launch_waits_for_a_running_timer_and_stable_start(monkeypatch, pl, here, score, readings, bad):
    spec = minigame_spec(pl)
    if here is None:
        start = race.Course.from_spec(spec).start
        here = start[0], start[1] + 5.53
    ui = Mock()
    ui.is_in_main.return_value = ui.is_mounted.return_value = True
    ui.appear.side_effect = lambda button: bad == 'popup'
    ui.is_field_combat.return_value = bad == 'combat'
    ui._mg_is_challenge_hud.return_value = bad != 'missing'
    ui.match_white.return_value = False
    ui.is_flying.side_effect = lambda: not (bad == 'landed' and getattr(ui.device, 'image', None) == 1)
    limit = race.Course.from_spec(spec).limit
    times = {
        'frozen': [readings[-1]] * 4,
        'clock_jump': [readings[-2], '%02d:%02d' % divmod(limit - 8, 60)],
        'reversed': readings[-2:][::-1], 'invalid': ['01:70', '01:69'], 'late': ['01:08', '01:07'],
    }.get(bad, readings)
    if bad == 'different_start':
        here = (here[0] + 35., here[1])

    def frames(*, skip_first, timeout):
        assert not skip_first
        for i in range(len(times)):
            ui.device.image = i
            yield i

    def locate(i, rotation):
        pos = (here[0] + 1., here[1]) if bad == 'drift' and i == len(times) - 1 else here
        plane = 201000 - spec.plane if bad == 'wrong_plane' else spec.plane
        return SimpleNamespace(position=pos, local=bad != 'global', plane=plane,
                               similarity=.55 if bad == 'weak' else .96, inlier=.65)

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = locate
    monkeypatch.setattr(race, '_start', lambda *args: True)
    monkeypatch.setattr(race, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(race.OCR_RACE_CLOCK, 'ocr_single_line', lambda i: times[i])
    monkeypatch.setattr(race, '_score', lambda *a: {'mismatch': None, 'extra_orb': 2}.get(bad, score))
    launch = Mock(return_value=False)
    monkeypatch.setattr(race, '_race', launch)
    assert race.mount_race(ui, spec) == FAILED
    assert launch.call_count == int(bad is None)
    if not bad:
        assert ui.device.image == len(times) - 1
    ui._mg_claim_all_rewards.assert_not_called()
    ui._mg_dismount.assert_called_once()


@pytest.mark.parametrize('pl,lang', [
    (10077, 'jp'), (10107, 'jp'), (12061, 'jp'), (10041, 'jp'), (10041, 'cn'), (10039, 'cn'),
])
def test_race_clock_only_applies_to_confirmed_automatic_launches(monkeypatch, pl, lang):
    ui = Mock()
    ui.is_fly_up_visible.return_value = lang == 'jp'
    monkeypatch.setattr(race, 'game_lang', lambda: lang)
    monkeypatch.setattr(race, '_start', lambda *args: True)
    wait = Mock(return_value=False)
    monkeypatch.setattr('tasks.explore.minigames.race_fris_clock.wait_fris_clock', wait)
    monkeypatch.setattr(race, '_wait_flight_clock', wait)
    launch = Mock(return_value=False)
    monkeypatch.setattr(race, '_race', launch)
    assert race.mount_race(ui, minigame_spec(pl)) == FAILED
    wait.assert_not_called()
    launch.assert_called_once()


@pytest.mark.parametrize('bad', [
    None, 'full_width', 'same', 'single', 'jump', 'reverse', 'bronze', 'other_clock', 'late', 'frozen',
    'weak', 'global', 'wrong_plane', 'drift', 'moved', 'cone', 'missing', 'two', 'wrong_orb', 'wild', 'stamina',
    'combat', 'locked', 'health', 'no_control', 'popup', 'gate', 'wall', 'score', 'changed', 'replaced',
])
def test_20134_waits_for_the_actual_clock_without_changing_the_bronze_budget(monkeypatch, bad):
    from dataclasses import replace

    from tasks.explore.minigames import race_20134_clock as ridge
    from tasks.map.minimap.minimap import MinimapResult

    spec = minigame_spec(20134)
    course = race.Course.from_spec(spec)
    ui = Mock()
    ui._has_nav_context.return_value = ui.is_in_main.return_value = ui._mg_is_challenge_hud.return_value = True
    ui.is_mounted.return_value = ui.is_flying.return_value = True
    ui.is_fly_up_visible.return_value = bad != 'no_control'
    ui.is_combo.return_value = ui.is_auto_fighting.return_value = ui.is_fly_up_locked.return_value = False
    ui.is_field_combat.return_value = bad == 'combat'
    ui.is_field_locked_on.return_value = bad == 'locked'
    ui.appear.return_value = bad == 'popup'
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = [1] if bad == 'wild' else []
    ui.nav_fly_has_stamina = False
    ui.flight_stamina.return_value = .1 if bad == 'stamina' else None
    ui.FLY_STAMINA_LAND_MIN = .2
    ui.is_hp_bar.return_value = True
    ui.hp_ratio.return_value = .42 if bad == 'health' else 1.
    ui.nav_gate_at.return_value = bad == 'gate'
    ui.nav_flight_clear_of_gates.return_value = bad != 'wall'
    texts = {
        'single': ['01:39'], 'same': ['01:39', '01:39'], 'jump': ['01:39', '01:37'],
        'reverse': ['01:38', '01:39'], 'bronze': ['01:10', '01:09'], 'other_clock': ['01:29', '01:28'],
        'late': ['01:22', '01:21'], 'full_width': ['01：39', '01：38'],
    }.get(bad, ['', '1', '01:39', '01:39', '01:38'])

    def frames(*, skip_first, timeout):
        assert not skip_first
        for ui.index, _ in enumerate(texts):
            image = np.zeros((720, 1280, 3), np.uint8)
            image[233:420, 555:670] = 50 if bad == 'frozen' else 40 * ui.index
            ui.device.image = image
            yield

    def pose(*args, **kw):
        p = (967.15, -10.42)
        if bad == 'moved':
            p = (967., -8.)
        if bad == 'drift' and ui.index == len(texts)-1:
            p = (967.48, -10.42)
        return MinimapResult(plane=100000 if bad == 'wrong_plane' else 101000, position=p,
                             local=bad != 'global', camera=342., similarity=.95, inlier=.55 if bad == 'weak' else .65)

    def score(_, total):
        assert total == 16
        if bad == 'replaced':
            ui.device.image = ui.device.image.copy()
        return 1 if bad == 'score' else 0

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = pose
    monkeypatch.setattr(race, '_start', lambda *args: True)
    monkeypatch.setattr(race, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(ridge, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(race.OCR_RACE_CLOCK, 'ocr_single_line', lambda _: texts[ui.index])
    monkeypatch.setattr(race, '_score', score)
    monkeypatch.setattr(ridge, '_cones', lambda *args: (352. if bad == 'cone' else 344.2, None))
    marker = SimpleNamespace(area=SimpleNamespace(center=lambda: (490 if bad == 'wrong_orb' else 457, 263)))
    rows = [marker] * {'missing': 0, 'two': 2}.get(bad, 1)
    monkeypatch.setattr(ridge, 'get_button', lambda _: SimpleNamespace(match_multi=lambda *a, **k: rows))
    launch = Mock(return_value=False)
    monkeypatch.setattr(race, '_race', launch)
    if bad == 'changed':
        assert not ridge.wait_ridge_clock(ui, spec, replace(course, seeds=course.seeds[::-1]))
        ui.loop.assert_not_called()
        return
    assert race.mount_race(ui, spec) == FAILED
    assert launch.call_count == int(bad in (None, 'full_width'))
    if launch.called:
        assert ui.index == len(texts)-1
        ui.minimap.set_plane.assert_called_once_with(101000, position=course.start[:2], radius=40.)
        assert (launch.call_args.args[1].limit, launch.call_args.args[1].gold) == (70, 50)
    ui.device.click.assert_not_called()
    ui.joystick.steer.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
