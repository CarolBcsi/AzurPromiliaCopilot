"""First orb of PL10053 over the gauge area on a stamina-free mount."""
from unittest.mock import MagicMock

import numpy as np
import pytest
from alasio.base.timer import Timer

from tasks.explore.minigames import race, race_flash
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.state import NavState
from tasks.map.minimap.minimap import MinimapResult
from tests.explore.test_minigame_race import _ui


@pytest.mark.parametrize('bad', [None, 'jp', 'ground', 'no_up', 'wrong_count'])
def test_10053_reanchors_only_on_the_airborne_start(monkeypatch, bad):
    ui = _ui()
    spec = minigame_spec(10053)
    course = race.Course.from_spec(spec)
    ui.is_flying.return_value = bad != 'ground'
    ui.is_fly_up_visible.return_value = bad != 'no_up'
    monkeypatch.setattr(race, '_drawer', lambda *_: True)
    monkeypatch.setattr(race, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (0, 8, 8) if bad == 'wrong_count' else (0, 13, 13))
    assert race._start(ui, spec, course) == (bad != 'wrong_count')
    if bad is None:
        ui.minimap.set_plane.assert_called_once_with(100000, position=course.start[:2], radius=40.)
    else:
        ui.minimap.set_plane.assert_not_called()


def _image():
    image = np.zeros((720, 1280, 3), np.uint8)
    image[554:566, 521:631] = (120, 236, 235)
    image[586:591, 518:524] = (110, 211, 165)
    return image


def test_pickup_effect_is_ambiguous_without_fresh_flight_views():
    ui = MagicMock()
    ui.is_flying.return_value = True
    image = ui.device.image = _image()
    assert NavState.flight_stamina(ui) == 0.
    assert race_flash._flash(image)
    image[590:599, 519:527] = (60, 220, 100)
    assert not race_flash._flash(image)
    image[590:599, 519:527] = (220, 70, 40)
    assert not race_flash._flash(image)


@pytest.mark.parametrize('bad', [
    None, 'jp', 'other', 'stamina', 'uncertain', 'orange', 'no_flash', 'one_clean', 'frozen', 'lost',
    'second', 'falling', 'far', 'popup', 'combat', 'no_hud', 'changed_score', 'no_score', 'plane',
    'locked', 'walking', 'expired', 'positive', 'displaced', 'low_again', 'no_gauge_clear',
])
def test_flash_releases_contacts_and_only_resumes_towards_orb_two(monkeypatch, clock, bad):
    ui = MagicMock()
    course = race.Course.from_spec(minigame_spec(10039 if bad == 'other' else 10053))
    ui.nav_fly_has_stamina = {'stamina': True, 'uncertain': None}.get(bad, False)
    ui.FLY_STAMINA_LAND_MIN = .2
    ui.is_in_main.return_value = True
    ui.is_fly_up_visible.return_value = ui.is_mounted.return_value = True
    ui.is_flying.side_effect = lambda: not (bad == 'walking' and ui.step == 2)
    ui.is_fly_up_locked.side_effect = lambda: bad == 'locked' and ui.step == 2
    ui.is_field_combat.side_effect = lambda: bad == 'combat' and ui.step == 2
    ui.appear.side_effect = lambda a: a == race.POPUP_CONFIRM and bad == 'popup' and ui.step == 2
    monkeypatch.setattr(race, '_active', lambda ui: not (bad == 'no_hud' and ui.step == 2))
    monkeypatch.setattr(race_flash, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    ui.flight_stamina.side_effect = lambda: (
        .1 if bad == 'positive' and ui.step == 1 else
        .8 if bad == 'no_gauge_clear' and ui.step == 2 else
        0. if ui.step == 1 or (bad == 'low_again' and ui.step == 3) else None)
    scores = [0, 1, 1, 1, 1]
    if bad == 'changed_score':
        scores[3] = 2
    if bad == 'no_score':
        scores[1] = None
    monkeypatch.setattr(race, '_score', lambda ui, _: scores[ui.step])
    positions = [(219., -404.77), (224.53, -410.75), (228.5, -413.), (228.8, -413.1), (228.8, -413.1)]
    if bad == 'far':
        positions[1] = (227., -413.)
    if bad == 'displaced':
        positions[0] = (197., -400.)
    if bad == 'second':
        positions[2] = course.seeds[1][:2]
    if bad == 'falling':
        positions[3] = (237., -411.)
    ui.minimap.update.side_effect = lambda *a, **k: MinimapResult(
        position=positions[ui.step], plane=101000 if bad == 'plane' else 100000, camera=216.,
        similarity=.85, inlier=.72, local=not (bad == 'lost' and ui.step == 2))
    stick = MagicMock()
    steps = []
    stick.steer.side_effect = lambda *a, **kw: steps.append(ui.step)

    def frames(skip_first, **kw):
        indexes = [1, 2] if bad == 'one_clean' else [1, 2, 3]
        for ui.step in (indexes if skip_first else [0, 1, 4]):
            if skip_first:
                assert stick.release.called and stick.fly_vertical_release.called
                assert steps == [0]
            if not skip_first or ui.step != 1:
                clock.tick(60. if bad == 'expired' and ui.step == 2 else .5)
                img = _image() if ui.step == 1 else np.zeros((720, 1280, 3), np.uint8)
                if bad == 'no_flash':
                    img[:] = 0
                if bad == 'orange':
                    img[586:591, 516:521] = (230, 120, 50)
                img[192:288, 400:480] = 50 if bad == 'frozen' else ui.step * 40
                ui.device.image = img
            yield

    ui.loop.side_effect = frames
    assert not race._fly_race(ui, course, Timer(course.limit).start(), stick, took_off=False)
    assert steps == ([0, 4] if bad is None else [0])
    if bad is None:
        assert 180. < stick.steer.call_args.args[0] < 220.
        stick.fly_down_hold.assert_called_once()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'empty', 'single', 'different', 'stale', 'noise', 'drift', 'wrong_plane', 'jump', 'lost', 'late', 'popup',
])
def test_10053_long_first_chord_needs_two_fresh_scores(monkeypatch, clock, bad):
    course = race.Course.from_spec(minigame_spec(10053))
    ui = MagicMock()
    ui.nav_fly_has_stamina = False
    ui.is_in_main.return_value = ui.is_flying.return_value = True
    ui.is_fly_up_locked.return_value = ui.is_field_combat.return_value = False
    ui.flight_stamina.return_value = None
    ui.appear.side_effect = lambda _: ui.step == 2 and bad == 'popup'
    monkeypatch.setattr(race, '_active', lambda _: True)
    monkeypatch.setattr(race_flash, 'game_lang', lambda: 'cn')
    positions = [(219.8, -404.24), (230.81, -419.67), (230.83, -424.18)]
    if bad == 'drift':
        positions[2] = (230., -428.)
    if bad == 'jump':
        positions[1] = (239., -419.67)
    ui.minimap.update.side_effect = lambda *a, **k: MinimapResult(
        position=positions[ui.step], plane=101000 if bad == 'wrong_plane' and ui.step == 2 else 100000,
        local=not (bad == 'lost' and ui.step == 2), similarity=.86, inlier=.72, camera=216.)
    stick = MagicMock()
    commands = []
    stick.steer.side_effect = lambda *a, **k: commands.append(('steer', ui.step))
    stick.release.side_effect = lambda: commands.append(('release', ui.step))

    def score(_, total):
        assert total == 13
        if ui.step == 1:
            assert commands[-1] == ('release', 1)
            return None if bad == 'empty' else 1
        if ui.step == 2:
            return 0 if bad == 'different' else 1
        return 0

    def frames(**kw):
        for ui.step, dt in enumerate((.5, 1.31, 1.91 if bad == 'late' else 1.08)):
            if bad == 'single' and ui.step == 2:
                break
            clock.tick(dt)
            n = {'stale': 0, 'noise': 3}.get(bad, 90)
            ui.device.image = np.full((720, 1280, 3), ui.step * n, np.uint8)
            yield

    ui.loop.side_effect = frames
    monkeypatch.setattr(race, '_score', score)
    assert not race._fly_race(ui, course, Timer(course.limit).start(), stick, took_off=False)
    if bad == 'jump':
        assert not race_flash.long_first_pass(course, positions[0], MinimapResult(
            position=positions[1], plane=100000, local=True, similarity=.89, inlier=.73), 1.31, course.start[2])
    else:
        assert commands[:2] == [('steer', 0), ('release', 1)]
        assert (('steer', 2) in commands) == (bad is None)
        assert stick.fly_down_hold.called == (bad is None)
    ui._mg_claim_all_rewards.assert_not_called()
