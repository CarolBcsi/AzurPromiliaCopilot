"""Reproduce the two inbound angles from the 22-orb course with the original marker template."""
from dataclasses import replace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from tasks.explore.minigames import race_cave_launch as launch
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race import Course
from tasks.map.minimap.minimap import MinimapResult


def _view(marker):
    a = np.zeros((720, 1280, 3), np.uint8)
    if marker:
        x, y = marker
        a[y-10:y+10, x-12:x+12] = get_button(MG_RACE_SEED).templates[0].image
    return a


@pytest.mark.parametrize('bad', [
    None, 'ordinary', 'high', 'other', 'missing', 'unconfirmed', 'late', 'moving', 'yaw', 'weak', 'reverse',
    'held', 'gate', 'lost', 'field', 'changed', 'unknown',
])
def test_10107_stop_only_a_measured_climb(monkeypatch, bad):
    course = Course.from_spec(minigame_spec(10107))
    climb = launch.FirstClimb.for_course(course)
    ui = Mock()
    ui.device.image = _view(None if bad == 'unconfirmed' else (655, 132))
    ui.nav_flight_clear_of_gates.return_value = bad != 'gate'
    ui.nav_gate_at.return_value = False
    start = MinimapResult(plane=100000, position=(-134.1, 660.11), similarity=.96, inlier=.73,
                          local=True, camera=110.5)
    assert climb.check(ui, start, None, 1., .4, False) is False
    fix = replace(start, position=(-126.96, 656.5), camera=113.4, inlier=.75)
    if bad == 'yaw':
        fix = replace(fix, camera=268.)
    if bad == 'weak':
        fix = replace(fix, inlier=.46)
    if bad == 'lost':
        fix = replace(fix, local=False)
    if bad == 'unknown':
        fix = replace(fix, camera=None)
    old = (-129.28, 657.86)
    if bad == 'reverse':
        old = (-126., 656.)
    if bad == 'moving':
        old = (-135., 668.)
    marker = {'ordinary': (646, 132), 'high': (638, 166), 'other': (600, 330), 'missing': None}.get(bad, (650, 305))
    ui.device.image = _view(marker)

    def safe(_):
        if bad == 'changed':
            ui.device.image = ui.device.image.copy()
        return bad != 'field'

    monkeypatch.setattr(launch, '_flying', safe)
    observed = climb.check(ui, fix, old, 6. if bad == 'late' else 4.09, .66, bad != 'held')
    if bad in ('gate', 'field', 'changed'):
        assert observed is None
    else:
        assert observed is (bad is None)
    if bad is None:
        assert climb.check(ui, fix, old, 5., .42, False)
        assert climb.check(ui, replace(fix, local=False), old, 5.4, .4, False) is None
    ui.device.click.assert_not_called()
    ui.nav_height_set.assert_not_called()


def test_other_boards_and_servers_retain_the_ordinary_flight(monkeypatch):
    course = Course.from_spec(minigame_spec(10107))
    assert launch.FirstClimb.for_course(Course.from_spec(minigame_spec(10117))) is None
    assert launch.FirstClimb.for_course(replace(course, gold=89)) is None
    monkeypatch.setattr(launch, 'game_lang', lambda: 'jp')
    assert launch.FirstClimb.for_course(course) is None
