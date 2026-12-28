"""The chests of a won challenge that stayed closed (12-26: 10105, 11027 and 10106)."""
import math
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from module.config.config_file import ConfigFile
from tasks.chest import indicator
from tasks.explore.minigames import chests_left, chick, rewards
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.route.planner import RouteStop
from tasks.map.route.record import CHEST_VISITS, LOOKS_A_DAY, RouteRecord
from tasks.map.world.world import DONE, FAILED, SKIP

NOW = 1798271000.
DAY = 86400.


def record(tmp_path):
    return RouteRecord(ConfigFile('apc', 'route', folder=str(tmp_path)))


class World(WorldMinigames):
    """
    She stands somewhere, and some of the three reward chests are closed.

    Args:
        way: If she gets to the chests on foot from where the round leaves her
        goto: The same for the way over the map
    """

    def __init__(self, spec, rec, tags, here=None, way=True, goto=True, row=1.6):
        self.spec, self._active_route_record = spec, rec
        self.chests = {tag: spec.object_world_pos(spec.objects_by_tag(tag)[0]) for tag in tags}
        self.way, self.goto, self.row = way, goto, row
        self.minimap = SimpleNamespace(position=here or spec.pos[:2], update=self._fix)
        self.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8), click=lambda b: None)
        self.joystick = MagicMock()
        self.chest_count, self.gone, self.rounds, self.travelled = 0, [], [], 0
        self.mg_rest_enabled = False
        self.field_special_kibo = lambda: None
        self._mg_stats_record = lambda *a: None
        self._mg_diag = lambda *a: None

    def _fix(self, *args, **kwargs):
        return SimpleNamespace(position=self.minimap.position, similarity=.98, inlier=.8, local=True, camera=0.)

    def loop(self, **kwargs):
        return range(6)

    def is_in_main(self):
        return True

    def is_field_combat(self):
        return False

    def is_flying(self):
        return False

    def is_stop_blocked_by_energy_door(self, stop):
        return False

    def appear(self, *args, **kwargs):
        return False

    def _mg_is_challenge_hud(self):
        return False

    _mg_hud_left = _mg_is_challenge_hud

    def _mg_settle(self, *args):
        pass

    def _mg_dismount(self):
        pass

    def _mg_move_to(self, plane, pos, threshold=1.8, **kwargs):
        if self.way:
            self.minimap.position = pos[0], pos[1] + .3
        return self.way

    def world_goto(self, plane, position, threshold=None, height=None, allow_teleport=True, landing=False):
        assert landing and height
        self.travelled += 1
        if self.goto:
            self.minimap.position = position
            self.way = True
        return self.goto

    def near(self, reach):
        here = self.minimap.position
        return sorted((t for t, p in self.chests.items() if math.dist(here, p[:2]) <= reach),
                      key=lambda t: math.dist(here, self.chests[t][:2]))

    def interact_rows(self, keyword):
        return [SimpleNamespace(center=(700, 300 + 40 * i), button=None) for i in range(len(self.near(self.row)))]

    def interact_until_gone(self, *args, **kwargs):
        near = self.near(self.row)
        if near:
            self.gone.append(near[0])
            del self.chests[near[0]]
        return bool(near)

    def solver_for_type(self, ptype):
        return self._round

    def _round(self, spec):
        self.rounds.append(spec.id)
        return FAILED


@pytest.fixture(autouse=True)
def hud(monkeypatch):
    def icons(ui):
        here = ui.minimap.position
        gaps = sorted(math.dist(here, p[:2]) for p in ui.chests.values())
        return [indicator.ChestIndicator((640, 400), round(g)) for g in gaps if g < 22]

    monkeypatch.setattr(indicator, 'chest_indicators', icons)
    monkeypatch.setattr(chests_left, 'chest_indicators', icons)
    ticks = []
    monkeypatch.setattr('tasks.explore.minigames.marker.log_marker_tick', lambda *a, **k: ticks[0] if ticks else None)

    def cluster(ui, size, here):
        for _ in range(size):
            ui.interact_until_gone()
            ui.chest_count += 1
        return True

    monkeypatch.setattr(rewards, '_collect_cluster', cluster)
    monkeypatch.setattr(rewards, '_cluster_size', lambda *a: 1)
    return ticks


def visit(ui, target):
    return ui.collect_minigame(RouteStop(position=target.position, kind='minigame', target=target))


def test_a_row_in_reach_is_pressed_although_she_did_not_arrive(tmp_path):
    # 10105 15:33:44 and 15:34:18: below the ledge, 3.5 m from the chests on the map, the row 宝箱 on screen
    spec, rec = minigame_spec(10105), record(tmp_path)
    ui = World(spec, rec, ('chest_0', 'chest_1', 'chest_2'), here=(182.16, -476.59), way=False, goto=False, row=4.2)
    ui._mg_claim_all_rewards(spec, require_chest=True)
    assert ui.chest_count == 2 and sorted(ui.gone) == ['chest_1', 'chest_2']
    # The third is known to stand there
    assert rec.entries[spec.to_route_target().key]['chests'] == {'open': 1}


def test_a_row_far_from_the_reward_places_is_not_pressed(tmp_path):
    spec = minigame_spec(10105)
    ui = World(spec, record(tmp_path), ('chest_2',), here=(178., -484.), way=False, goto=False, row=30.)
    assert not rewards._in_reach(ui, [(183.3, -472.8, 130.2)]) and not ui.gone


def test_no_way_from_where_the_round_ended_goes_on_from_a_landing(tmp_path):
    # 11027 15:41:26: up on an awning, "no way to its layer at y 119.9 from (-75.6, -454.4)"
    spec = minigame_spec(11027)
    ui = World(spec, record(tmp_path), ('chest_2',), here=(-75.6, -454.4), way=False)
    ui._mg_proven = True
    assert rewards.collect_result(ui, spec, gold=True) == DONE
    assert ui.travelled == 1 and ui.gone == ['chest_2']


def test_no_walk_to_chests_nobody_saw(tmp_path):
    # Only where the round can end anywhere does a chest out of sight say nothing
    spec = minigame_spec(20202)
    ui = World(spec, record(tmp_path), (), way=False)
    ui._mg_claim_all_rewards(spec, require_chest=True)
    assert not ui.travelled


def test_her_back_to_the_chest(tmp_path):
    # 10105 15:34:24: .7 m from the chest, "0 m" beside its icon, and no row for 4 s
    spec = minigame_spec(10105)
    ui = World(spec, record(tmp_path), ('chest_0',), here=(186.9, -475.39))
    turned = []
    ui.joystick.hold = lambda angle, seconds, run: turned.append(round(angle))
    reads = iter([False, True])
    ui.interact_until_gone = lambda *a, **k: next(reads)
    ui._mg_move_to = lambda *a, **k: True
    assert rewards.open_reward(ui, spec, 'chest_0') and ui.chest_count == 1
    away, toward = turned
    assert (away - toward) % 360 == 180 and 225 < toward < 270


def test_won_with_more_stars_than_the_record_had_and_fetched_by_the_next_visit(tmp_path):
    # 11027: done with two stars on 12-25, all seeds on 12-26, the third chest stayed closed
    spec = minigame_spec(11027)
    target, rec = spec.to_route_target(), record(tmp_path)
    rec.done(target, now=NOW, stars=2)
    ui = World(spec, rec, ('chest_2',), here=(-75.6, -454.4), way=False, goto=False)

    def course(spec):
        ui.rounds.append(spec.id)
        ui._mg_proven, ui._mg_stars = True, 3
        return rewards.collect_result(ui, spec, gold=True)

    ui._round = course
    assert visit(ui, target) == DONE
    rec.done(target, stars=ui._mg_stars)
    assert rec.entries[target.key]['stars'] == 3 and rec.entries[target.key]['chests']['open'] == 1
    assert rec.chests_due(target) and rec.available(target)
    ui.goto = True
    assert visit(ui, target) == SKIP
    rec.skipped(target)
    assert ui.gone == ['chest_2'] and ui.rounds == [11027]
    assert rec.entries[target.key]['chests'] == {'open': 0} and rec.entries[target.key]['status'] == 'done'
    assert not rec.available(target)


def test_a_tier_whose_chests_are_far_from_the_end_of_the_round(tmp_path):
    # 10106: 17 of 19 seeds, the round ended 70 m from the chests
    spec = minigame_spec(10106)
    target, rec = spec.to_route_target(), record(tmp_path)
    ui = World(spec, rec, ('chest_0', 'chest_1'), here=(-320., 4.6), way=False, goto=False)
    ui._round = lambda spec: chick._claim_course_tier(ui, spec, 17)
    assert visit(ui, target) == DONE and ui._mg_stars == 2
    rec.done(target, stars=2)
    assert rec.chests_due(target) and rec.entries[target.key]['chests'] == {'open': 2}
    ui.goto = True
    assert visit(ui, target) == SKIP and sorted(ui.gone) == ['chest_0', 'chest_1']
    assert not rec.chests_due(target) and rec.entries[target.key]['stars'] == 2


@pytest.mark.parametrize('closed, stars', [((0, 1, 2), 3), ((0, 1), None)])
def test_all_three_chests_of_a_round_booked_as_lost_are_three_stars(tmp_path, closed, stars):
    # A challenge that only the panel counts: the look finds its chests, and it had no star in the record
    spec = minigame_spec(11027)
    target, rec = spec.to_route_target(), record(tmp_path)
    rec.failed(target)
    rec.entries[target.key].update(panel=True, tries=1)
    assert rec.look_at_chests([target]) == [target] and rec.chests_due(target)
    ui = World(spec, rec, [f'chest_{n}' for n in closed])
    assert visit(ui, target) == SKIP and len(ui.gone) == len(closed) and not ui.rounds
    rec.skipped(target)
    entry = rec.entries[target.key]
    assert entry.get('stars') == stars and entry['chests'] == {'open': 0}
    assert (entry['status'] == 'done') is (stars == 3) is not rec.panel_only(target)


def test_a_win_that_was_none_is_played_again(tmp_path, hud):
    # Nothing stands there and the tent has no tick: like the 8 of 10 barrels of 20202
    spec = minigame_spec(11027)
    target, rec = spec.to_route_target(), record(tmp_path)
    rec.done(target, now=NOW, stars=2)
    rec.chests_left(target, 1, stars=3)
    ui = World(spec, rec, ())
    hud.append(True)
    assert visit(ui, target) == SKIP and rec.entries[target.key]['stars'] == 3
    rec.chests_left(target, 1)
    rec.entries[target.key]['chests']['before'] = 2
    hud[0] = False
    assert visit(ui, target) == SKIP and rec.entries[target.key]['stars'] == 2 and not ui.rounds


def test_three_stars_still_open_in_the_record_are_done_by_their_chests(tmp_path):
    # 12035 12-26: two rows opened, the third chest was taken before, the tent had its tick. It stayed "failed"
    spec = minigame_spec(12035)
    target, rec = spec.to_route_target(), record(tmp_path)
    ui = World(spec, rec, ('chest_0', 'chest_1'))
    ui._mg_proven = True
    rewards.remember_gold(ui, spec)
    assert visit(ui, target) == DONE and not ui.rounds


def test_a_solver_with_a_claim_of_its_own_leaves_one(tmp_path):
    # 嘟噜回巢 is done with the round, whatever its chests brought (12054 10:52: stopped 1.06 m short of the gold one)
    spec = minigame_spec(12054)
    target, rec = spec.to_route_target(), record(tmp_path)
    ui = World(spec, rec, ('chest_2',))
    ui._round = lambda spec: DONE
    assert visit(ui, target) == DONE
    rec.done(target, stars=3)
    assert rec.chests_due(target)
    assert visit(ui, target) == SKIP and ui.gone == ['chest_2'] and not rec.chests_due(target)


@pytest.mark.parametrize('distances,count', [
    ((4, 5, 5), 3), ((19, 19, 18), 0), ((0,), 1), ((), 0), ((4, 40), 1),
])
def test_which_icons_are_reward_chests(tmp_path, monkeypatch, distances, count):
    # 10105 15:34:18, and others: too far, not readable, none, another chest of the map
    spec = minigame_spec(10105)
    ui = World(spec, record(tmp_path), (), here=(182.16, -476.59))
    monkeypatch.setattr(chests_left, 'chest_indicators',
                        lambda ui: [indicator.ChestIndicator((640, 400), d) for d in distances])
    assert chests_left.closed(ui, spec) == count
    ui.minimap.position = 164.72, -469.81
    assert chests_left.closed(ui, spec) is None


def test_old_records_get_one_look_each(tmp_path):
    rec = record(tmp_path)
    specs = [minigame_spec(pl) for pl in (10101, 20357, 20275, 20403, 20004)]
    targets = [s.to_route_target() for s in specs]
    for target in targets:
        rec.done(target, now=NOW, stars=3)
    race = minigame_spec(10039).to_route_target()
    rec.done(race, now=NOW, stars=3)
    chests_left.choose_looks(rec, [race, *targets])
    chosen = [t for t in targets if rec.chests_due(t)]
    assert len(chosen) == LOOKS_A_DAY and not rec.chests_due(race)
    assert rec.look_at_chests(targets) == []
    for target in chosen[:2]:
        ui = World(minigame_spec(target.ref), rec, ())
        assert visit(ui, target) == SKIP and not ui.rounds and not ui.travelled
        rec.skipped(target)
        assert not rec.available(target)
    # No way to the third today: another day, after those nobody went to yet
    rec.failed(chosen[2])
    assert not rec.available(chosen[2])
    # choose_looks() went by the clock: three days after NOW were the same day on 12-29
    later = rec.look_at_chests(targets, now=time.time() + 3 * DAY)
    assert len(later) == 3 and later[-1] == chosen[2]


def test_visits_for_chests_get_rarer_and_end(tmp_path):
    rec, target = record(tmp_path), minigame_spec(11027).to_route_target()
    rec.done(target, now=NOW, stars=3)
    rec.chests_left(target, 1)
    now, waits = NOW, []
    for _ in range(CHEST_VISITS):
        assert rec.chests_due(target, now)
        rec.failed(target, now=now)
        waits.append(rec.entries[target.key]['chests']['until'] - now)
        now += waits[-1]
    assert waits == sorted(waits) and waits[0] == 1800 and waits[-1] <= DAY
    assert not rec.chests_due(target, now + 10 * DAY)
    # A new round earned another one
    rec.chests_left(target, 0)
    rec.chests_left(target, 1)
    assert rec.chests_due(target, now)


def test_a_visit_for_the_chests_leaves_the_challenge_as_it_was(tmp_path):
    # Lost with two stars and to be played again tomorrow
    rec, spec = record(tmp_path), minigame_spec(10106)
    target = spec.to_route_target()
    for _ in range(3):
        rec.failed(target, now=NOW, reached=True, tried=True)
    rec.chests_left(target, 2)
    before = dict(rec.entries[target.key])
    ui = World(spec, rec, ('chest_0', 'chest_1'), way=False, goto=False)
    assert rec.chests_due(target) and visit(ui, target) == SKIP and not ui.rounds
    rec.skipped(target)
    after = rec.entries[target.key]
    assert after['chests']['visits'] == 1 and {**after, 'chests': 0} == {**before, 'chests': 0}
    # What comes after it does not
    rec.skipped(target)
    assert rec.entries[target.key]['status'] == 'skipped'


def test_no_way_to_the_chests_is_no_lost_round(tmp_path):
    rec, target = record(tmp_path), minigame_spec(10106).to_route_target()
    rec.failed(target, now=NOW, reached=True, tried=True)
    rec.chests_left(target, 2)
    before = dict(rec.entries[target.key])
    rec.failed(target, now=NOW + 60)
    assert {**rec.entries[target.key], 'chests': 0} == {**before, 'chests': 0}
    assert rec.entries[target.key]['chests']['visits'] == 1
    # The visit was for its chests, and ended with a round that was lost
    rec.entries[target.key]['chests'] = {'open': 2}
    rec.failed(target, now=NOW + 120, reached=True, tried=True)
    assert rec.entries[target.key]['fails'] == before['fails'] + 1 and rec.entries[target.key]['tries'] == 2
    before = dict(rec.entries[target.key])
    # Its round was due too
    rec.failed(target, now=before['until'] + DAY)
    assert rec.entries[target.key]['fails'] == before['fails'] + 1


def test_the_chests_of_a_type_that_rests_are_fetched(tmp_path):
    rec, spec = record(tmp_path), minigame_spec(11027)
    target = spec.to_route_target()
    rec.done(target, now=NOW, stars=3)
    ui = World(spec, rec, ('chest_2',))
    ui.mg_rest_enabled, ui.mg_stats = True, lambda: SimpleNamespace(resting=lambda *a: True)
    assert visit(ui, target) == SKIP and not ui.gone
    rec.chests_left(target, 1)
    assert visit(ui, target) == SKIP and ui.gone == ['chest_2'] and not ui.rounds
