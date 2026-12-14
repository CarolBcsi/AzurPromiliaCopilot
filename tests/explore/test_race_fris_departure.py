"""First input after the running clock, before the mount has received a steering command."""
from dataclasses import replace
from unittest.mock import Mock

import numpy as np
import pytest
from alasio.base.timer import Timer

from tasks.explore.minigames import race, race_fris_clock
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController
from tasks.map.minimap.minimap import MinimapResult
from tests.explore.test_minigame_race import _ui
from tests.explore.test_race_fris_clock import FIXES, _session

# The conflicting heading is recorded on 20017, injected on the other
# two courses. The clear headings come from all three opening straights.
DEPARTURES = {
    20017: ((335.2, 656.), 259.9, 29.5),
    20018: ((198.49, 417.33), 208., 74.1),
    20040: ((618.77, 834.31), 258., 21.4),
}


@pytest.mark.parametrize('pl', DEPARTURES)
def test_fris_clock_cannot_confirm_a_reencoded_frame(monkeypatch, pl):
    ui, spec, course = _session(monkeypatch, pl)

    def frames(**kw):
        for ui.step in range(2):
            ui.device.image[120:240, 240:420] = ui.step * 5
            ui.device.image[120, 240] = ui.step * 255
            yield

    ui.loop.side_effect = frames
    assert not race_fris_clock.wait_fris_clock(ui, spec, course)
    ui.joystick.steer.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('pl', DEPARTURES)
@pytest.mark.parametrize('case', ['recovered', 'clean', 'one', 'frozen', 'lost', 'global', 'plane', 'popup', 'combat'])
def test_first_flight_needs_a_current_consistent_heading(monkeypatch, clock, pl, case):
    ui = _ui()
    course = race.Course.from_spec(minigame_spec(pl))
    origin, heading, facing = FIXES[pl][1]
    reference = MinimapResult(plane=101000, position=origin, local=True, camera=heading, rotation=facing,
                              similarity=.965, inlier=.62)
    ui.minimap.result = reference
    ui.device.image = np.full((720, 1280, 3), 50, np.uint8)
    ui.is_mounted.side_effect = lambda: True
    ui.is_fly_up_visible.return_value = True
    ui.nav_fly_has_stamina = False
    monkeypatch.setattr(race_fris_clock, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(race, '_score', Mock(return_value=0))
    stick = ui.joystick.__enter__.return_value
    position, conflicting, fresh = DEPARTURES[pl]

    def frames(**kw):
        for i in range(8 if case == 'lost' else 1 if case in ('one', 'clean') else 2):
            stick.steer.assert_not_called()
            stick.fly_up_hold.assert_not_called()
            stick.fly_down_hold.assert_not_called()
            clock.tick(.7)
            valid = case == 'clean' or (i and case != 'lost')
            ui.minimap.update.return_value = replace(
                reference, position=position, camera=fresh if valid else conflicting,
                local=case != 'global', plane=100000 if case == 'plane' else 101000)
            ui.device.image[120:240, 240:420] = 55 if case == 'frozen' else 125 + 10 * i
            ui.appear.return_value = case == 'popup'
            ui.is_field_combat.return_value = case == 'combat'
            yield
            if not valid:
                stick.release.assert_called()
                stick.fly_vertical_release.assert_called()

    ui.loop.side_effect = frames
    assert not race._race(ui, course, Timer(course.limit).start())
    if case in ('recovered', 'clean'):
        stick.steer.assert_called_once()
        assert stick.camera == pytest.approx((fresh + GotoController.CONE_OFFSET) % 360.)
    else:
        stick.steer.assert_not_called()
        stick.fly_up_hold.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    ui.device.click.assert_not_called()
    ui.joystick.__exit__.assert_called_once()


@pytest.mark.parametrize('pl', [20039, 20041, 20117, 20042, 20118, 10039])
def test_other_layouts_do_not_use_the_fris_departure_check(pl):
    assert race_fris_clock.departure_view(_ui(), race.Course.from_spec(minigame_spec(pl))) is None
