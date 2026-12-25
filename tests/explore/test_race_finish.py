"""T02 finish: the world after the last pickup, the CLEARED screen, and finish chests left for a later visit."""
import itertools
import math
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from tasks.explore.minigames import race, race_finish
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.solver_versions import solver_version
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.record import RouteRecord
from tasks.map.world.world import DONE, FAILED
from tests.explore.race_sim import Mount


class Record(RouteRecord):
    def __init__(self):
        self.entries, self.player_level = {}, 0
        self.saved = 0

    def save(self, now=None):
        self.saved += 1


def _screens(frames):
    """A ui that shows one screen per frame: 'world', 'race', 'cleared', 'banner' or 'popup'."""
    ui = MagicMock()
    shown = iter(frames)
    state = {'now': None}

    def loop(**kw):
        for screen in shown:
            state['now'] = screen
            yield None

    ui.loop.side_effect = loop
    ui.is_in_main.side_effect = lambda: state['now'] in ('world', 'race')
    ui._mg_is_challenge_hud.side_effect = lambda: state['now'] == 'race'
    ui.match_white.return_value = False

    def appear(button, **kw):
        if button is race.POPUP_CONFIRM:
            return state['now'] == 'popup'
        if button in (race_finish.MG_RACE_CLEARED, race_finish.MG_RACE_RESULT_EXIT):
            return state['now'] == 'cleared'
        return False

    ui.appear.side_effect = appear
    return ui


@pytest.mark.usefixtures('slow_looks')
def test_level_up_banner_and_toast_are_waited_out_without_a_tap():
    # PL12081, 09:12:24-28: race HUD gone, banner over the world, then the plain world
    ui = _screens(['race', 'banner', 'banner', 'banner', 'world', 'world'])
    assert race_finish.wait_finish(ui, minigame_spec(12081))
    ui.device.click.assert_not_called()


@pytest.mark.usefixtures('slow_looks')
def test_cleared_screen_is_left_by_its_exit_after_two_frames():
    # PL10053, 09:07:59: CHALLENGE CLEARED with 结算退出 / 重新挑战
    ui = _screens(['cleared', 'cleared', 'cleared', 'world', 'world'])
    assert race_finish.wait_finish(ui, minigame_spec(10053))
    ui.device.click.assert_called_once_with(race_finish.MG_RACE_RESULT_EXIT)


@pytest.mark.parametrize('frames', [['cleared'] + ['popup'] * 3, ['banner'] * 60, ['race'] * 60])
def test_no_world_after_the_finish_is_no_claim(frames):
    ui = _screens(frames)
    assert not race_finish.wait_finish(ui, minigame_spec(12081))


def test_two_quick_looks_without_the_race_hud_are_no_finish():
    # The HUD is hard to read over bright water for a moment, a look takes 0.3 s
    assert not race_finish.wait_finish(_screens(['race', 'world', 'world']), minigame_spec(12081))


class Finish:
    """The finish of a race: the closed chests on the HUD, and a row for each one she looks at from near enough"""

    def __init__(self, monkeypatch, spec, closed=race_finish.TIERS, stuck=(), start=(3., -7.)):
        self.places = {tag: spec.object_world_pos(spec.objects_by_tag(tag)[0])[:2] for tag in race_finish.TIERS}
        self.closed, self.stuck = list(closed), stuck
        x, z = self.places['chest_2']
        self.here, self.facing, self.camera, self.walks = (x + start[0], z + start[1]), 180., 40., []
        # Closed chests of other challenges, and looks until their distance can be read
        self.foreign, self.unreadable = [], 0
        # Looks for which the indicator of an opened chest stays, and those still there: [place, looks]
        self.fades, self.fading = 0, []
        # Metres she stands under the chests, and whether the flight up to them arrives
        self.under, self.flies, self.flights = 0., True, []
        self.high = spec.object_world_pos(spec.objects_by_tag('chest_2')[0])
        ui = self.ui = MagicMock()
        ui.chest_count = ui._mg_stars_before = 0
        ui._mg_stars = None
        ui._active_route_record = Record()
        ui.is_in_main.return_value = True
        ui.is_field_combat.return_value = ui.is_flying.return_value = ui.appear.return_value = False
        ui.loop.side_effect = lambda **kw: iter(range(8))
        # Two looks from one place are some 10 cm apart
        self.shift = itertools.cycle([(0., 0.), (.15, -.1), (-.1, .2), (.05, .1)])
        ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
            position=tuple(a + b for a, b in zip(self.here, next(self.shift))),
            camera=self.camera, local=True, similarity=.95, inlier=.8)
        ui._mg_move_to.side_effect = self.walk
        ui._goto_fly.side_effect = self.fly
        ui._mg_face_nearby.side_effect = self.face
        ui.interact_row.side_effect = lambda _: self.rows()[0] if self.rows() else None
        ui.interact_until_gone.side_effect = self.open
        monkeypatch.setattr(race_finish, 'chest_indicators', self.indicators)

    def walk(self, plane, target, threshold, **kwargs):
        self.walks.append(target)
        way = math.dist(self.here, target[:2])
        if way > threshold:
            self.facing = bearing(self.here, target[:2])
            part = 1. - threshold / way
            self.here = tuple(a + part * (b - a) for a, b in zip(self.here, target))
        return True

    def fly(self, waypoint, end):
        self.flights.append((self.here, waypoint))
        if self.flies:
            self.here, self.under = tuple(waypoint.position), 0.
        return ['arrive']

    def face(self, place):
        if .2 <= math.dist(self.here, place[:2]) <= 1.6:
            self.facing = bearing(self.here, place[:2])

    def rows(self):
        return [tag for tag in self.closed if math.hypot(math.dist(self.here, self.places[tag]), self.under) <= 2.4
                and abs(angle_diff(bearing(self.here, self.places[tag]), self.facing)) <= 80.]

    def open(self, *args, **kwargs):
        taken = [tag for tag in self.rows() if tag not in self.stuck]
        self.closed = [tag for tag in self.closed if tag not in taken]
        self.fading += [[self.places[tag], self.fades] for tag in taken]
        return bool(taken)

    def indicators(self, _):
        view = self.camera + GotoController.CONE_OFFSET
        self.unreadable -= 1
        self.fading = [[place, looks - 1] for place, looks in self.fading if looks > 0]
        # An indicator shows within 30 m on the ground (stroll.py)
        return [SimpleNamespace(distance=0 if place in self.foreign and self.unreadable >= 0
                                else int(math.hypot(math.dist(self.here, place), self.under)), held=self.under > 5.,
                                bearing=0. if self.under > 5. else angle_diff(bearing(self.here, place), view))
                for place in [*(self.places[tag] for tag in self.closed), *(f[0] for f in self.fading), *self.foreign]
                if place in self.foreign or math.hypot(math.dist(self.here, place), self.under) <= 30.]


@pytest.mark.usefixtures('slow_looks')
@pytest.mark.parametrize('pl', [20042, 10107, 10053, 20116, 12081])
@pytest.mark.parametrize('closed', [race_finish.TIERS, ('chest_2',), ('chest_1', 'chest_2'), ('chest_1', 'chest_0')])
@pytest.mark.parametrize('state', ['gold', 'close', 'cleared'])
def test_every_chest_that_stands_at_the_finish_is_opened(monkeypatch, pl, closed, state):
    spec = minigame_spec(pl)
    finish = Finish(monkeypatch, spec, closed)
    race_finish.remember_finish(finish.ui, spec, state)
    assert race_finish.pending_finish(finish.ui, spec) == state
    # Two or one with the gold time: the others were opened on earlier visits (10053, 20041 and 20116 on 12-24)
    won = state == 'gold' or state == 'close' and len(closed) == 3
    assert race_finish.claim_finish(finish.ui, spec, state) == (DONE if won else FAILED)
    assert finish.ui._mg_stars == (3 if won else min(2, len(closed)))
    assert not finish.closed and finish.ui.chest_count == len(closed)
    # The first walk is the one to the finish, none for a chest that is gone
    assert len(finish.walks) <= 1 + len(closed)
    # Opened chests do not come back
    assert race_finish.pending_finish(finish.ui, spec) is None


@pytest.mark.usefixtures('slow_looks')
@pytest.mark.parametrize('before, result, stars', [(0, FAILED, 1), (1, FAILED, 2), (2, DONE, 3)])
def test_one_new_chest_is_the_next_star(monkeypatch, before, result, stars):
    # 10048 once: 51 s by the own clock, 50 for three stars, and the third chest stood there
    spec = minigame_spec(10048)
    finish = Finish(monkeypatch, spec, closed=race_finish.TIERS[2 - before:3 - before])
    finish.ui._mg_stars_before = before
    assert race_finish.claim_finish(finish.ui, spec, 'close') == result and finish.ui._mg_stars == stars


@pytest.mark.usefixtures('slow_looks')
@pytest.mark.parametrize('before, closed', [
    (2, ('chest_1', 'chest_0')), (2, ('chest_1',)), (1, ('chest_1', 'chest_0')),
])
def test_chests_of_earlier_stars_are_no_third_star(monkeypatch, before, closed):
    # Two stars by the clock, and the chests of an earlier round of two stars still stand
    spec = minigame_spec(12081)
    finish = Finish(monkeypatch, spec, closed)
    finish.ui._mg_stars_before, finish.ui._mg_stars = before, 2
    assert race_finish.claim_finish(finish.ui, spec, 'cleared') == FAILED and finish.ui._mg_stars == 2
    assert not finish.closed


@pytest.mark.usefixtures('slow_looks')
@pytest.mark.parametrize('pl, other, tag', [(20039, 20280, 'chest_1'), (20118, 20401, None)])
def test_a_chest_of_another_challenge_beside_the_finish_stays(monkeypatch, pl, other, tag):
    spec, other = minigame_spec(pl), minigame_spec(other)
    chests = [o for o in other.objects if o.tag.startswith('chest')] if tag is None else other.objects_by_tag(tag)
    finish = Finish(monkeypatch, spec)
    finish.foreign = [other.object_world_pos(o)[:2] for o in chests]
    assert min(math.dist(f, p) for f in finish.foreign for p in finish.places.values()) < 8.
    assert race_finish.claim_finish(finish.ui, spec, 'gold') == DONE and finish.ui.chest_count == 3
    # Its row is not taken for one of the finish either
    assert len(finish.walks) <= 4


@pytest.mark.usefixtures('slow_looks')
@pytest.mark.parametrize('looks', [2, 3, 4, 6])
def test_a_far_chest_with_an_unreadable_distance_is_not_at_the_finish(monkeypatch, looks):
    spec = minigame_spec(12081)
    finish = Finish(monkeypatch, spec, ('chest_1', 'chest_0'))
    finish.foreign, finish.unreadable = [(finish.here[0] + 40., finish.here[1])], looks
    race_finish.claim_finish(finish.ui, spec, 'cleared')
    assert finish.ui.chest_count == 2


@pytest.mark.usefixtures('slow_looks')
@pytest.mark.parametrize('closed', [('chest_2',), race_finish.TIERS])
def test_the_indicator_of_an_opened_chest_that_stays_a_while_is_none(monkeypatch, closed):
    # 20039, 12-25 06:05:09: it stood there for 3 s, and she walked round it for 40 s
    spec = minigame_spec(20039)
    finish = Finish(monkeypatch, spec, closed=closed)
    finish.fades = 8
    assert race_finish.open_finish_chests(finish.ui, spec) == (len(closed), True)
    assert not finish.closed and len(finish.walks) <= len(closed)


@pytest.mark.usefixtures('slow_looks')
def test_a_chest_that_does_not_open_waits_for_another_visit(monkeypatch):
    spec = minigame_spec(12081)
    finish = Finish(monkeypatch, spec, stuck=('chest_0',))
    race_finish.remember_finish(finish.ui, spec, 'gold')
    assert race_finish.claim_finish(finish.ui, spec, 'gold') == FAILED
    assert finish.closed == ['chest_0'] and len(finish.walks) <= 1 + race_finish.CHEST_TRIES
    assert race_finish.pending_finish(finish.ui, spec) == 'gold'


@pytest.mark.usefixtures('slow_looks')
@pytest.mark.parametrize('pl', [20042, 10107, 10053, 20116, 12081])
@pytest.mark.parametrize('start', [(1., .8), (.5, .4), (.2, .1)])
def test_landed_on_top_of_a_chest(monkeypatch, pl, start):
    # The indicator of a chest underfoot shows 0m, the same as one that can't be read
    spec = minigame_spec(pl)
    finish = Finish(monkeypatch, spec, start=start)
    assert race_finish.claim_finish(finish.ui, spec, 'gold') == DONE and finish.ui.chest_count == 3


@pytest.mark.usefixtures('slow_looks')
def test_no_chest_is_opened_behind_a_popup(monkeypatch):
    spec = minigame_spec(12081)
    finish = Finish(monkeypatch, spec)
    finish.ui.appear.side_effect = lambda button, **kw: button is race_finish.POPUP_CONFIRM
    assert race_finish.claim_finish(finish.ui, spec, 'gold') == FAILED
    finish.ui.interact_until_gone.assert_not_called()


@pytest.mark.usefixtures('slow_looks')
def test_finished_race_with_chests_left_is_claimed_without_racing(monkeypatch):
    spec = minigame_spec(12081)
    finish = Finish(monkeypatch, spec)
    race_finish.remember_finish(finish.ui, spec, 'gold')
    started = MagicMock()
    monkeypatch.setattr(race, '_start', started)
    assert race.mount_race(finish.ui, spec) == DONE
    started.assert_not_called()
    assert finish.walks[0] == spec.object_world_pos(spec.objects_by_tag('chest_2')[0])
    assert race_finish.pending_finish(finish.ui, spec) is None


@pytest.mark.usefixtures('slow_looks')
@pytest.mark.parametrize('pl, floor', [(20042, 206.), (10117, 201.), (20134, 235.)])
@pytest.mark.parametrize('flies', [True, False])
def test_chests_on_a_platform_over_her_are_not_gone(monkeypatch, pl, floor, flies):
    # 20042, 12-25 05:36: at the foot of the tower, the chests 24 m over her, "none left" and the finish forgotten
    spec = minigame_spec(pl)
    finish = Finish(monkeypatch, spec)
    finish.under, finish.flies = finish.high[2] - floor, flies
    race_finish.remember_finish(finish.ui, spec, 'gold')
    result = race_finish.claim_finish(finish.ui, spec, 'gold')
    (start, up), = finish.flights
    assert up.height == finish.high[2] and up.precise
    # She knows her floor, and is out from under the platform before she takes off
    height, _ = finish.ui.nav_height_set.call_args.args
    assert abs(height - floor) < 1.6
    assert math.dist(start, finish.high[:2]) > 6.
    if flies:
        assert result == DONE and finish.ui.chest_count == 3
        assert race_finish.pending_finish(finish.ui, spec) is None
    else:
        assert result == FAILED and not finish.ui.chest_count
        assert race_finish.pending_finish(finish.ui, spec) == 'gold'


@pytest.mark.usefixtures('slow_looks')
@pytest.mark.parametrize('pl, floor', [(10107, 101.), (12061, 106.)])
def test_chests_too_far_over_her_for_an_indicator_are_kept(monkeypatch, pl, floor):
    spec = minigame_spec(pl)
    finish = Finish(monkeypatch, spec)
    finish.under = finish.high[2] - floor
    race_finish.remember_finish(finish.ui, spec, 'gold')
    assert race_finish.claim_finish(finish.ui, spec, 'gold') == FAILED
    assert not finish.flights and race_finish.pending_finish(finish.ui, spec) == 'gold'


@pytest.mark.usefixtures('slow_looks')
def test_a_chest_far_off_is_not_over_her(monkeypatch):
    # None is left at the finish, and one of the world stands 60 m away: no flight for it
    spec = minigame_spec(20042)
    finish = Finish(monkeypatch, spec, closed=())
    x, z, _ = finish.high
    finish.foreign = [(x + 60., z)]
    race_finish.remember_finish(finish.ui, spec, 'gold')
    assert race_finish.claim_finish(finish.ui, spec, 'gold') == FAILED
    assert not finish.flights and race_finish.pending_finish(finish.ui, spec) == 'gold'


def test_the_stop_of_a_finished_race_is_at_its_chests(monkeypatch):
    spec = minigame_spec(10107)
    ui, target = Finish(monkeypatch, spec).ui, spec.to_route_target()
    assert race_finish.finish_stop(ui._active_route_record, target) is target
    race_finish.remember_finish(ui, spec, 'gold')
    stop = race_finish.finish_stop(ui._active_route_record, target)
    assert (*stop.position, stop.height) == spec.object_world_pos(spec.objects_by_tag('chest_2')[0])
    assert stop.key == target.key and math.dist(stop.position, target.position) > 600.
    # 0.3.71 to 0.3.90 wrote 'checked' for a finish without chests (10048)
    race_finish.remember_finish(ui, spec, 'checked')
    assert race_finish.finish_stop(ui._active_route_record, target) is target
    assert race_finish.pending_finish(ui, spec) is None and not ui._active_route_record.to_claim(target)
    # Of a race only
    other = minigame_spec(20202).to_route_target()
    assert race_finish.finish_stop(ui._active_route_record, other) is other


@pytest.mark.usefixtures('slow_looks')
def test_finish_with_nothing_left_races_again_next_time(monkeypatch):
    # One floor only: she stands where the chests would
    spec = minigame_spec(20116)
    finish = Finish(monkeypatch, spec, closed=())
    race_finish.remember_finish(finish.ui, spec, 'gold')
    assert race.mount_race(finish.ui, spec) == FAILED
    assert race_finish.pending_finish(finish.ui, spec) is None


@pytest.mark.usefixtures('slow_looks')
@pytest.mark.parametrize('pl', [12081, 10077, 10107, 10117, 12061, 20017, 20042, 20134])
def test_a_claim_with_more_than_one_floor_is_kept_for_some_days(monkeypatch, pl):
    # 20042, 12-25: the chests stood on the platform 24 m over her, and their claim was taken out of the record
    spec = minigame_spec(pl)
    finish, today = Finish(monkeypatch, spec, closed=()), 1766600000.
    monkeypatch.setattr(race_finish.time, 'time', lambda: today)
    race_finish.remember_finish(finish.ui, spec, 'gold')
    for day in range(race_finish.LOOK_DAYS):
        for visit in range(2 if day < race_finish.LOOK_DAYS - 1 else 1):
            assert race_finish.pending_finish(finish.ui, spec) == 'gold'
            assert race.mount_race(finish.ui, spec) == FAILED
        # A failed visit writes the entry anew
        finish.ui._active_route_record.failed(spec.to_route_target(), now=today, reached=True)
        today += 86400.
    assert race_finish.pending_finish(finish.ui, spec) is None
    # The next race starts with a new count
    race_finish.remember_finish(finish.ui, spec, 'gold')
    entry = finish.ui._active_route_record.entries[spec.to_route_target().key]
    assert entry['rewards'] == {'race': 'gold'}


@pytest.mark.usefixtures('slow_looks')
def test_a_claim_kept_for_a_day_is_still_opened(monkeypatch):
    spec = minigame_spec(20042)
    finish = Finish(monkeypatch, spec, closed=())
    race_finish.remember_finish(finish.ui, spec, 'gold')
    assert race.mount_race(finish.ui, spec) == FAILED
    finish.closed = list(race_finish.TIERS)
    assert race.mount_race(finish.ui, spec) == DONE
    assert not finish.closed and race_finish.pending_finish(finish.ui, spec) is None


@pytest.mark.usefixtures('slow_looks')
@pytest.mark.parametrize('seconds, before, kept', [
    (75., 2, None),  # 10077, 12-25: two stars again, no chest is due
    (75., 1, 'cleared'), (55., 2, 'gold'), (60.5, 2, 'close'), (75., None, 'cleared')])
def test_only_a_race_without_a_new_star_drops_the_claim_at_once(monkeypatch, seconds, before, kept):
    spec = minigame_spec(10077)
    ui = Finish(monkeypatch, spec, closed=()).ui
    ui._mg_stars_before = before
    monkeypatch.setattr(race, '_start', lambda *a: True)
    monkeypatch.setattr(race, '_wait_clock', lambda *a: 200.)

    def fly(ui, course, timer):
        ui._mg_race_over = seconds
        return True

    monkeypatch.setattr(race, '_race', fly)
    monkeypatch.setattr(race_finish, 'wait_finish', lambda *a: True)
    assert race.mount_race(ui, spec) == FAILED
    assert race_finish.pending_finish(ui, spec) == kept


def _won(ui, *stars, status=DONE):
    """Races with a finish on a platform, won earlier"""
    targets = [minigame_spec(pl).to_route_target() for pl in PLATFORMS[:len(stars)]]
    for target, n in zip(targets, stars):
        # Its solver has done what it can
        ui._active_route_record.entries[target.key] = {
            'status': status, 'time': 1, 'until': None, 'fails': 0, 'stars': n, 'tries': 3, 'solver': solver_version(2)}
    return targets


PLATFORMS = 12081, 10077, 10107, 12061, 20017, 20042, 20134, 10117


@pytest.mark.usefixtures('slow_looks')
@pytest.mark.parametrize('stars', [3, 2])
@pytest.mark.parametrize('closed', [(), ('chest_2',), race_finish.TIERS])
def test_a_race_won_earlier_gets_one_look_at_its_finish(monkeypatch, stars, closed):
    finish = Finish(monkeypatch, minigame_spec(PLATFORMS[0]), closed=closed)
    ui, record = finish.ui, finish.ui._active_route_record
    ui._mg_stars_before = None
    started = MagicMock(return_value=False)
    monkeypatch.setattr(race, '_start', started)
    target, = _won(ui, stars)
    assert not record.filter([target])
    race_finish.choose_finish_look(record, [target])
    assert record.filter([target]) == [target]
    stop = race_finish.finish_stop(record, target)
    assert stop.position == tuple(finish.high[:2]) and stop.height == finish.high[2]
    assert race.mount_race(ui, minigame_spec(target.ref)) == (DONE if stars == 3 else FAILED)
    started.assert_not_called()
    assert not finish.closed and ui.chest_count == len(closed)
    assert (ui._mg_stars, ui._mg_stars_before) == (3 if stars == 3 else None, stars)
    assert not record.finish_look_due(target) and not record.to_claim(target)
    # Neither today nor later
    for day in range(3):
        monkeypatch.setattr('tasks.map.route.record.time.time', lambda now=2e9 + day * 86400: now)
        race_finish.choose_finish_look(record, [target])
        assert not record.finish_look_due(target)


@pytest.mark.usefixtures('slow_looks')
def test_chests_found_by_the_look_but_not_opened_are_claimed_like_others(monkeypatch):
    finish = Finish(monkeypatch, minigame_spec(PLATFORMS[0]), stuck=('chest_0',))
    ui, record = finish.ui, finish.ui._active_route_record
    target, = _won(ui, 3)
    race_finish.choose_finish_look(record, [target])
    assert race.mount_race(ui, minigame_spec(target.ref)) == FAILED
    assert record.to_claim(target) and race_finish.pending_finish(ui, minigame_spec(target.ref)) == 'gold'


def test_one_finish_a_day_and_one_not_reached_comes_after_the_others(monkeypatch):
    ui = Finish(monkeypatch, minigame_spec(12081)).ui
    record, now = ui._active_route_record, [2e9]
    monkeypatch.setattr('tasks.map.route.record.time.time', lambda: now[0])
    targets = _won(ui, 3, 1, 0, 3)
    record.entries[targets[3].key]['rewards'] = {'race': 'gold'}
    seen = []
    for _ in range(5):
        race_finish.choose_finish_look(record, targets)
        race_finish.choose_finish_look(record, targets)
        due = [t for t in targets if record.finish_look_due(t)]
        seen.append([t.ref for t in due])
        for target in due:
            if len(seen) == 1:
                # No way to it today
                record.failed(target)
                assert not record.finish_look_due(target) and record.entries[target.key]['status'] == DONE
            else:
                record.finish_looked(target)
        now[0] += 86400.
    first, second, third, *rest = seen
    assert len(first) == len(second) == 1 and first != second and third == first and rest == [[], []]
    # Neither the one without a star nor the one with an open claim
    assert {*first, *second} == {12081, 10077}


def test_the_look_goes_to_the_finish_nearest_to_another_stop(monkeypatch):
    ui = Finish(monkeypatch, minigame_spec(12081)).ui
    record = ui._active_route_record
    targets = [t for t in _won(ui, *[3] * len(PLATFORMS)) if t.plane == minigame_spec(20042).plane]
    finish = minigame_spec(20042).object_world_pos(minigame_spec(20042).objects_by_tag('chest_2')[0])
    other = SimpleNamespace(key='other', kind='minigame', spawner=12, ref=0, plane=targets[0].plane,
                            position=(finish[0] + 30., finish[1]), reborn='')
    race_finish.choose_finish_look(record, [*targets, other])
    assert [t.ref for t in targets if record.finish_look_due(t)] == [20042]


def test_a_finish_on_open_ground_or_one_claimed_by_now_needs_no_look(monkeypatch):
    spec = minigame_spec(20116)
    ui = Finish(monkeypatch, spec).ui
    record, target = ui._active_route_record, spec.to_route_target()
    record.entries[target.key] = {'status': DONE, 'stars': 3}
    race_finish.choose_finish_look(record, [target])
    assert not record.finish_look_due(target)
    spec, (target,) = minigame_spec(PLATFORMS[0]), _won(ui, 2, status=FAILED)
    race_finish.remember_finish(ui, spec, 'cleared')
    race_finish.forget_finish(ui, spec)
    race_finish.choose_finish_look(record, [target])
    assert not record.finish_look_due(target)


def test_done_entry_or_no_record_has_nothing_pending(monkeypatch):
    spec = minigame_spec(12081)
    ui = Finish(monkeypatch, spec).ui
    race_finish.remember_finish(ui, spec, 'gold')
    ui._active_route_record.entries[spec.to_route_target().key]['status'] = DONE
    assert race_finish.pending_finish(ui, spec) is None
    assert race_finish.pending_finish(SimpleNamespace(), spec) is None


def test_pilot_counts_a_finish_behind_the_level_up_banner(clock, monkeypatch):
    # PL12081: 13/14 read, the last pickup cleared the HUD before the next read, then the banner
    rider = Mount(clock, 12081)
    total = len(rider.course.seeds)
    seen = {'gone': None}

    def hud():
        if rider.count >= total and seen['gone'] is None:
            seen['gone'] = rider.frame
        return rider.count < total

    rider.ui._mg_is_challenge_hud = hud
    rider.ui.is_in_main = lambda: seen['gone'] is None or rider.frame <= seen['gone'] + 1
    rider.score = lambda _: (min(rider.count, total - 1), total - min(rider.count, total - 1), total)
    assert rider.fly(monkeypatch)[0]
    assert rider.count == total


def test_pilot_still_fails_on_a_screen_change_mid_course(clock, monkeypatch):
    rider = Mount(clock, 12081)
    rider.ui.is_in_main = lambda: rider.count < 5
    assert not rider.fly(monkeypatch)[0]
    assert 5 <= rider.count < len(rider.course.seeds)


def _at_sign(ui, spec, monkeypatch):
    course = race.Course.from_spec(spec)
    def start(ui, *a):
        ui._mg_race_sign = None
        return False

    monkeypatch.setattr(race, '_start', start)
    ui.is_in_main.return_value = True
    ui.appear.return_value = False
    ui.is_field_combat.return_value = False
    ui._mg_is_challenge_hud.return_value = False
    ui.match_white.return_value = False
    ui.minimap.update.return_value = SimpleNamespace(position=course.entrance[:2], local=True,
                                                     similarity=.95, inlier=.8)
    ui._mg_move_to.return_value = True


def test_sign_without_a_prompt_leaves_the_record_and_the_finish_alone(monkeypatch):
    # PL20018 17:59 and PL10107 22:34: no prompt at the sign; neither had finished, yet missing finish
    # chests were taken as a race completed earlier. Only the drawer's medals or the panel tell that.
    spec = minigame_spec(12081)
    ui = Finish(monkeypatch, spec).ui
    _at_sign(ui, spec, monkeypatch)
    assert race.mount_race(ui, spec) == FAILED
    ui._mg_move_to.assert_not_called()
    assert spec.to_route_target().key not in ui._active_route_record.entries


def test_failed_start_away_from_the_sign_does_not_fly_to_the_finish(monkeypatch):
    spec = minigame_spec(12081)
    ui = Finish(monkeypatch, spec).ui
    _at_sign(ui, spec, monkeypatch)
    ui.minimap.update.return_value = SimpleNamespace(position=(0., 0.), local=True, similarity=.95, inlier=.8)
    assert race.mount_race(ui, spec) == FAILED
    ui._mg_move_to.assert_not_called()


@pytest.mark.usefixtures('slow_looks')
@pytest.mark.parametrize('pl, flying', [(20042, True), (10107, True), (10053, False)])
def test_a_flyer_gets_off_at_the_finish_chests(monkeypatch, pl, flying):
    # 12-24: let go at the last seed of 20042, 10107 and 10117, she fell past the platform with the chests
    spec = minigame_spec(pl)
    ui = Finish(monkeypatch, spec).ui
    ui.is_flying.return_value = flying
    ui.is_in_main.return_value = True
    calls = MagicMock()
    ui._goto_fly, ui._mg_dismount = calls.fly, calls.dismount
    calls.fly.return_value = ['arrive']
    monkeypatch.setattr(race, '_start', lambda *a: True)
    monkeypatch.setattr(race, '_wait_clock', lambda *a: 60.)
    monkeypatch.setattr(race, '_race', lambda *a: True)
    monkeypatch.setattr(race_finish, 'wait_finish', lambda *a: True)
    assert race.mount_race(ui, spec) == DONE
    assert [c[0] for c in calls.mock_calls][:2] == ['fly' if flying else 'dismount', 'dismount']
    if flying:
        waypoint = calls.fly.call_args.args[0]
        assert (*waypoint.position, waypoint.height) == spec.object_world_pos(spec.objects_by_tag('chest_2')[0])
        assert ui.nav_height_set.call_args.args[0] == race.Course.from_spec(spec).seeds[-1][2]
