"""Vary the simulated climb rate without exposing actual altitude to the flight controller."""
import pytest

from tasks.explore.minigames import race
from tests.explore.test_minigame_race import FlightReplay


class ClimbReplay(FlightReplay):
    def __init__(self, clock, pl, *, climb=4., descent=6.5, **kwargs):
        super().__init__(clock, pl, **kwargs)
        self.climb = climb
        self.descent = descent
        self.controls = []
        self.ui.is_mounted = self.ui.is_flying = lambda: True
        locate = self.ui.minimap.update

        def update(*args, **kwargs):
            fix = locate(*args, **kwargs)
            fix.plane = 100000
            return fix

        self.ui.minimap.update = update

    def _move(self, dt, motion, vertical):
        if vertical > 0.:
            vertical = self.climb
        elif vertical < 0.:
            vertical = -self.descent
        super()._move(dt, motion, vertical)

    def fly_down_hold(self):
        self.controls.append((self.count, self.frame, 'down'))
        super().fly_down_hold()

    def fly_up_hold(self):
        self.controls.append((self.count, self.frame, 'up'))
        super().fly_up_hold()


@pytest.mark.parametrize('climb, retry', [(3.9, 6), (4., None), (4.1, 8)])
def test_12061_reenter_the_pickup_height_after_a_long_climb(clock, monkeypatch, climb, retry):
    # The eight actual seed heights span a 139m climb. At 3.9m/s the
    # sixth was 2.76m too high for the mount after centring it horizontally.
    # At 4.1m/s the eighth lay 3.67m below it. Retrying in the same plane
    # cannot touch the sphere in either replay.
    replay = ClimbReplay(clock, 12061, climb=climb)
    start = clock.now
    assert replay.run(monkeypatch)
    assert replay.visits == list(range(1, 9))
    assert replay.closed and not replay.takeoffs
    assert clock.now - start <= replay.course.gold
    if retry is not None:
        assert any(n == retry - 1 and cmd == 'down' for n, _, cmd in replay.controls)


@pytest.mark.parametrize('descent', [6.34, 6.5, 6.66])
def test_10077_preserves_all_13_pickups_on_the_late_descent(clock, monkeypatch, descent):
    replay = ClimbReplay(clock, 10077, descent=descent)
    assert replay.run(monkeypatch)
    assert replay.visits == list(range(1, 14))
    assert replay.closed and replay.motion == (0., 0.) and replay.vertical == 0.


@pytest.mark.parametrize('climb', [3.9, 4., 4.1])
def test_12061_last_seed_never_counts_a_permanently_rejected_contact(clock, monkeypatch, climb):
    replay = ClimbReplay(clock, 12061, climb=climb, reject=8, permanent=True)
    assert not replay.run(monkeypatch)
    assert replay.count == 7 and 1 <= replay.visits.count(8) <= 2
    assert replay.closed and replay.motion == (0., 0.) and replay.vertical == 0.


@pytest.mark.parametrize('lang, course, index, distance', [
    ('jp', 12061, 5, .55), ('cn', 10107, 12, .55), ('cn', 12061, 3, .55), ('cn', 12061, 5, 1.6),
])
def test_12061_only_retry_a_verified_steep_climb(clock, monkeypatch, lang, course, index, distance):
    replay = ClimbReplay(clock, 12061)
    assert race._climb_retry(replay.course, 5, .55)
    monkeypatch.setattr(race, 'game_lang', lambda: lang)
    assert not race._climb_retry(ClimbReplay(clock, course).course, index, distance)


@pytest.mark.parametrize('bad', ['plane', 'global', 'camera', 'drift', 'slow', 'popup', 'combat', 'miss'])
def test_12061_vertical_retry_releases_on_interruption_or_second_miss(clock, monkeypatch, bad):
    replay = ClimbReplay(clock, 12061, climb=3.9, reject=6, permanent=True)
    ui = replay.ui
    locate = ui.minimap.update

    def retrying():
        return any(n == 5 and cmd == 'down' for n, _, cmd in replay.controls)

    def update(*args, **kw):
        fix = locate(*args, **kw)
        if retrying():
            if bad == 'plane':
                fix.plane = 101000
            elif bad == 'global':
                fix.local = False
            elif bad == 'camera':
                fix.camera = None
            elif bad == 'drift':
                fix.position = replay.course.seeds[4][:2]
        return fix

    def frames(**kw):
        for state in replay.loop(**kw):
            if retrying() and bad == 'slow':
                clock.tick(1.)
            yield state

    ui.minimap.update = update
    ui.loop = frames
    ui.appear = lambda a: retrying() and bad == 'popup' and a == race.POPUP_CONFIRM
    ui.is_field_combat = lambda: retrying() and bad == 'combat'
    assert not replay.run(monkeypatch)
    assert retrying() and replay.count == 5
    assert sum(n == 5 and cmd == 'down' for n, _, cmd in replay.controls) == 1
    assert replay.closed and replay.motion == (0., 0.) and replay.vertical == 0.
