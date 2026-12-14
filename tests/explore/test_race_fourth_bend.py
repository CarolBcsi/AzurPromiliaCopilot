"""Replay PL10077's late third score against the two earlier passes to the fourth orb."""
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
from alasio.base.timer import Timer

from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from tasks.explore.minigames import race, race_fourth_bend as bend
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.resource.resource import angle_diff, bearing
from tests.explore.test_minigame_race import _ui


BEFORE = (197.46, -257.30)
AFTER = (198.81, -263.46)
COAST = (199.40, -267.04)


def _frame(x=618, y=600):
    a = np.zeros((720, 1280, 3), np.uint8)
    a[y-10:y+10, x-12:x+12] = get_button(MG_RACE_SEED).templates[0].image
    return a


def _fix(p, camera=167.8):
    return MinimapResult(plane=100000, position=p, local=True, camera=camera, similarity=.94, inlier=.71)


@pytest.mark.parametrize('bad', [
    None, 'jp', 'different', 'other', 'camera', 'missing', 'plane', 'global', 'weak', 'gap', 'score',
    'early', 'low', 'high', 'rise', 'off_axis', 'from_side', 'stale', 'no_icon', 'too_high', 'double',
])
def test_235738_late_2_of_13_only_brakes_on_the_measured_pass(monkeypatch, bad):
    ui = SimpleNamespace(device=SimpleNamespace(image=_frame()))
    course = race.Course.from_spec(minigame_spec(20116 if bad == 'other' else 10077))
    monkeypatch.setattr(bend, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    if bad == 'different':
        course = replace(course, seeds=course.seeds[::-1])
    start, fix = BEFORE, _fix(AFTER)
    if bad == 'camera':
        fix = replace(fix, camera=197.)
    if bad == 'plane':
        fix = replace(fix, plane=101000)
    if bad == 'global':
        fix = replace(fix, local=False)
    if bad == 'weak':
        fix = replace(fix, inlier=.49)
    if bad == 'missing':
        start = None
    if bad == 'early':
        fix = replace(fix, position=(197.77, -260.01))
    if bad == 'off_axis':
        fix = replace(fix, position=(201., -262.))
    if bad == 'from_side':
        start = (194.55, -260.15)
    if bad == 'stale':
        def new_frame(image):
            ui.device.image = image.copy()
            return 618, 600

        monkeypatch.setattr(bend, '_marker', new_frame)
    if bad == 'no_icon':
        ui.device.image[:] = 0
    if bad == 'too_high':
        ui.device.image = _frame(618, 152)
    if bad == 'double':
        ui.device.image += _frame(690, 600)
    dt = 1.65 if bad == 'gap' else .794
    height = {'low': 215., 'high': 225.}.get(bad, 219.38)
    score = {'score': None, 'rise': 4}.get(bad, 2)
    assert bend.fourth_bend(ui, course, start, fix, dt, height, score) is (bad is None)


@pytest.mark.parametrize('prior,here,score,marker,interval,brake', [
    (AFTER, COAST, 3, (614, 600), .996, True),
    (AFTER, AFTER, 3, (618, 600), .47, True),
    (AFTER, COAST, 2, (614, 600), .996, False),
    (AFTER, (195.34, -260.86), 3, (618, 600), .89, False),
    # 18:24:00 and 18:21:41 already showed 3/13 before the third turn.
    ((196.66, -254.34), (196.77, -255.78), 3, (618, 600), .56, False),
    ((200.21, -256.71), (200.83, -259.93), 3, (618, 600), .43, False),
])
def test_only_the_delayed_counter_needs_the_extra_coast(prior, here, score, marker, interval, brake):
    ui = SimpleNamespace(device=SimpleNamespace(image=_frame(*marker)))
    course = race.Course.from_spec(minigame_spec(10077))
    assert bend.fourth_bend(ui, course, prior, _fix(here), interval, 219.38, score) is brake


@pytest.mark.parametrize('fault', [None, 'still_two', 'regressed', 'lost', 'low_stamina', 'popup', 'combat', 'clock'])
def test_235739_release_both_contacts_but_never_turn_to_four_without_two_counts(clock, monkeypatch, fault):
    course = race.Course.from_spec(minigame_spec(10077))
    ui = _ui()
    ui.is_mounted.side_effect = lambda: True
    ui.FLY_STAMINA_LAND_MIN = .2
    ui.nav_fly_has_stamina = False
    ui.flight_stamina.side_effect = lambda: .1 if fault == 'low_stamina' and ui.step == 3 else None
    ui.appear.side_effect = lambda *_: fault == 'popup' and ui.step == 3
    ui.is_field_combat.side_effect = lambda: fault == 'combat' and ui.step == 3
    positions = [course.seeds[0][:2], BEFORE, AFTER, COAST, (199.43, -267.02)]
    scores = [1, 2, 2, 2 if fault == 'still_two' else 3, 2 if fault in ('regressed', 'still_two') else 3]
    ui.minimap.update.side_effect = lambda *a, **k: replace(
        _fix(positions[ui.step]), local=not (fault == 'lost' and ui.step == 3))

    def frames(**kw):
        for ui.step, dt in enumerate((.5, .76, .794, .996, .5)):
            clock.tick(3. if fault == 'clock' and ui.step == 3 else dt)
            ui.device.image = _frame(620-ui.step*2, 600)
            ui.device.image[120:240, 280:330] = 40*ui.step
            yield

    ui.loop.side_effect = frames
    stick = ui.joystick.__enter__.return_value
    released, vertical, dives, aims = [], [], [], {}
    stick.release.side_effect = lambda: released.append(ui.step)
    stick.fly_vertical_release.side_effect = lambda: vertical.append(ui.step)
    stick.fly_down_hold.side_effect = lambda: dives.append(ui.step)
    stick.steer.side_effect = lambda angle, **kw: aims.update({ui.step: angle})
    monkeypatch.setattr(race, '_score', lambda *args: scores[ui.step])
    assert not race._race(ui, course, Timer(course.limit).start())
    assert 2 in released and 2 in vertical and 2 not in aims and 2 not in dives
    if fault is None:
        assert 3 in released and 3 in vertical and 3 not in aims
        assert abs(angle_diff(aims[4], bearing(positions[4], course.seeds[3]))) < 1.
    else:
        assert not any(i >= 3 and abs(angle_diff(aim, bearing(positions[i], course.seeds[3]))) < 20.
                       for i, aim in aims.items())
    ui._mg_claim_all_rewards.assert_not_called()
    ui.device.click.assert_not_called()
    ui.joystick.__exit__.assert_called_once()
