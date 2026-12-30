"""
What a recorded challenge is worth: its stars, and whether the game shows it as done.
"""
from types import SimpleNamespace

import pytest

from module.config.config_file import ConfigFile
from tasks.explore import solver_versions
from tasks.explore.minigames.data import exploration_challenge_targets, minigame_spec
from tasks.explore.minigames.drawer import LEFT, ROW, stars_before
from tasks.explore.minigames.runner import WorldMinigames
from tasks.explore.panel import RegionExploreStats, reconcile_route_record
from tasks.map.route.record import LOOKS_A_DAY, LOOKS_UNREAD, NOBODY_SECONDS, SOLVER_TRIES, RouteRecord
from tasks.map.world.world import DONE, FAILED, SKIP

DAY = 86400
NOON = 1797912000.


@pytest.fixture
def record(tmp_path):
    return RouteRecord(ConfigFile('apc', 'route', folder=str(tmp_path)))


def targets(scored, region=100001):
    return [t for t in exploration_challenge_targets(100000)
            if t.region == region and minigame_spec(t.ref).is_three_star == scored]


def newer(monkeypatch, target):
    version = solver_versions.solver_version(target.spawner)
    monkeypatch.setitem(solver_versions.SOLVER_VERSION, target.spawner, version + 1)


def test_a_round_won_with_two_stars_waits_for_a_better_solver(record, monkeypatch):
    race = targets(True)[0]
    record.won(race, 2)
    record.failed(race, now=NOON, reached=True, tried=True)
    assert record.counted(race) and record.waits_for_solver(race) and not record.available(race, now=NOON + 30 * DAY)
    newer(monkeypatch, race)
    assert record.available(race, now=NOON + 30 * DAY)
    # A lost round of the new one takes nothing away, and is one of its tries
    record.failed(race, now=NOON, reached=True, tried=True)
    assert record.entries[race.key]['stars'] == 2 and record.available(race, now=NOON + 30 * DAY)
    record.won(race, 1)
    assert record.entries[race.key]['stars'] == 2 and record.waits_for_solver(race)


def test_chests_left_at_the_finish_are_fetched_without_a_new_solver(record):
    race = targets(True)[0]
    record.entries[race.key] = {'status': 'skipped', 'time': 0, 'until': 0, 'rewards': {'race': 'cleared'}}
    record.won(race, 2)
    record.failed(race, now=NOON, reached=True, tried=True)
    assert record.available(race, now=NOON + 30 * DAY)
    del record.entries[race.key]['rewards']['race']
    record.won(race, 2)
    assert record.waits_for_solver(race)


def test_stars_shown_at_the_sign_count_without_a_won_round(record):
    race = targets(True)[0]
    record.won(race, 1, before=True)
    record.failed(race, now=NOON, reached=True, tried=True)
    assert record.counted(race) and record.available(race, now=NOON + 30 * DAY)


def test_a_done_challenge_with_two_stars_of_an_older_version_comes_back_with_a_new_solver(record, monkeypatch):
    race = targets(True)[0]
    # As version 0.4.18 wrote it
    record.entries[race.key] = {'status': 'done', 'time': int(NOON), 'until': None, 'stars': 2}
    monkeypatch.setitem(solver_versions.SOLVER_VERSION, race.spawner, 1)
    assert not record.available(race, now=NOON + 30 * DAY)
    newer(monkeypatch, race)
    assert record.available(race, now=NOON + 30 * DAY)
    for n in range(SOLVER_TRIES):
        assert record.entries[race.key]['status'] == 'done' and record.available(race, now=NOON + (n + 30) * DAY)
        record.failed(race, now=NOON + n * DAY, reached=True, tried=True)
    assert not record.available(race, now=NOON + 60 * DAY)
    record.done(race, now=NOON, stars=3)
    newer(monkeypatch, race)
    assert not record.available(race, now=NOON + 60 * DAY)


def test_two_looks_without_a_tick_open_a_challenge_again(record):
    places = targets(False)[:LOOKS_A_DAY + 1]
    for n, target in enumerate(places):
        record.done(target, now=NOON + n)
    assert not any(record.available(t, now=NOON) for t in places)
    # The oldest first, no more than a day has
    assert record.look_at(places, now=NOON) == places[:LOOKS_A_DAY]
    assert record.look_at(places, now=NOON) == [] and record.look_due(places[0], now=NOON)
    first, second, third, fourth = places
    record.confirm(first, True, now=NOON)
    record.confirm(second, False, now=NOON)
    record.confirm(third, None, now=NOON)
    assert not any(record.available(t, now=NOON) for t in places)
    assert record.look_at(places, now=NOON) == []
    # Tomorrow: the one without a tick before the others, the confirmed one never again
    assert record.look_at(places, now=NOON + DAY) == [second, fourth, third]
    record.confirm(second, False, now=NOON + DAY)
    assert second.key not in record.entries and record.available(second, now=NOON + DAY)
    # A visit on the look's day that found nothing to do leaves it done
    record.skipped(fourth, now=NOON + DAY)
    record.failed(third, now=NOON + DAY, tried=True)
    assert [record.entries[t.key]['status'] for t in (first, third, fourth)] == ['done'] * 3


@pytest.mark.parametrize('how', ['failed', 'skipped', 'no way'])
def test_a_tent_that_is_not_reached_gives_way_to_the_others(record, how):
    places = targets(False)
    for n, target in enumerate(places):
        record.done(target, now=NOON - 9 * DAY + n)
    seen = []
    for day in range(4):
        walks = []
        # The panel is read several times a day
        for reading in range(6):
            now = NOON + day * DAY + reading * 1800
            record.look_at(places, now=now)
            for target in places:
                if record.look_due(target, now=now):
                    walks.append(target)
                    if how == 'failed':
                        record.failed(target, now=now)
                    elif how == 'skipped':
                        record.skipped(target, now=now)
        assert len({t.key for t in walks}) == LOOKS_A_DAY and (how == 'no way' or len(walks) == LOOKS_A_DAY)
        seen += [t.key for t in walks]
    assert len(set(seen)) == min(len(places), 4 * LOOKS_A_DAY)
    assert all(record.entries[t.key]['status'] == 'done' for t in places)


def test_a_panel_that_misses_more_than_the_record_looks_instead_of_playing_all_again(record):
    places, scored = targets(False), targets(True)
    total = len(places) + len(scored)
    for target in places:
        record.done(target)
    for target in scored[1:]:
        record.done(target, stars=3)
    # Lost, but won with one star before: the panel counts it
    record.won(scored[0], 1)
    record.failed(scored[0], tried=True)

    def panel(done):
        return reconcile_route_record(
            record, [RegionExploreStats(100000, 100001, '倚风林地', challenge=(done, total))])

    assert panel(total - 1) == {}
    looks = [t for t in places if record.look_due(t)]
    assert len(looks) == LOOKS_A_DAY and len(record.entries) == total
    # As many as the record has open: nothing to look at
    for target in looks:
        record.confirm(target, True)
    del record.entries[places[0].key]
    panel(total - 1)
    assert not any(record.look_due(t) for t in places)


def test_a_challenge_with_opened_chests_does_not_hide_one_that_is_not_done(record):
    """
    丰饶谷地 12-28: the panel missed as many as were open here. One of these had its chests opened, so another one was
    recorded done and was not. Nothing looked for it.
    """
    places, scored = targets(False), targets(True)
    for target in places:
        record.done(target)
    for target in scored[1:]:
        record.done(target, stars=3)
    # Won before its stars were kept, lost since then
    record.entries[scored[0].key] = {'status': 'failed', 'time': 0, 'until': 0, 'rewards': {'opened': 2}}
    total = len(places) + len(scored)
    reconcile_route_record(record, [RegionExploreStats(100000, 100001, '倚风林地', challenge=(total - 1, total))])
    looks = [t for t in places if record.look_due(t)]
    # The strongholds first, older versions took an egg for their treasure
    assert len(looks) == LOOKS_A_DAY and any(t.spawner == 29 for t in looks)
    # It is played for its stars as before
    assert record.available(scored[0]) and not record.panel_counts([scored[0]], False)
    # A full region tells of it like of any other without a star
    assert record.panel_counts([scored[0]], True) == [scored[0]]


@pytest.mark.parametrize('rows, stars', [((), 0), ((373,), 1), ((341, 373), 2), ((309, 341, 373), 3), ((309, 360), 0)])
def test_ticks_of_the_start_drawer(rows, stars):
    ui = SimpleNamespace(match_multi=lambda *a, **k: [SimpleNamespace(area=(LEFT, y, LEFT + 20, y + 20)) for y in rows])
    assert ROW == 32 and stars_before(ui) == stars


def runner(monkeypatch, record, target, result, *, now=None, before=0, ticked=None, proven=True, chests=0):
    ui = WorldMinigames.__new__(WorldMinigames)
    ui._active_route_record = record
    ui.mg_rest_enabled = False
    ui.chest_count = 0
    ui.device = SimpleNamespace(image=None)
    ui.minimap = SimpleNamespace(position=None, plane=target.plane)
    ui.field_must_leave = lambda *a, **k: False
    ui.is_in_main = lambda: True
    ui._mg_diag = ui._mg_stats_record = lambda *a: None
    ui._mg_hud_left = lambda: False
    played = []

    def solve(spec):
        played.append(spec.id)
        ui._mg_stars, ui._mg_stars_before, ui._mg_ticked = now, before, ticked
        ui._mg_proven, ui.chest_count = proven, chests
        return result

    ui.solver_for_type = lambda _: solve
    monkeypatch.setattr('tasks.explore.minigames.marker.log_marker_tick',
                        lambda ui, spec, when: setattr(ui, '_mg_ticked', True) or True)
    stop = SimpleNamespace(target=target, position=target.position, plane=target.plane)
    return ui, stop, played


@pytest.mark.parametrize('now, before, ticked, rewards, result, stars', [
    (2, 0, None, {}, FAILED, 2),
    (None, 1, None, {}, FAILED, 1),
    (3, 0, None, {'race': 'gold'}, FAILED, 3),
    (None, 0, True, {}, DONE, 3),
    (3, 3, None, {}, DONE, 3),
    (None, 3, True, {'race': 'gold'}, FAILED, 3),
    (None, 0, None, {}, FAILED, None),
])
def test_stars_of_a_lost_round_reach_the_record(record, monkeypatch, now, before, ticked, rewards, result, stars):
    target = next(t for t in exploration_challenge_targets(100000) if t.spawner == 5)
    if rewards:
        record.entries[target.key] = {'status': 'skipped', 'time': 0, 'until': 0, 'rewards': rewards}
    ui, stop, _ = runner(monkeypatch, record, target, FAILED, now=now, before=before, ticked=ticked)
    assert ui.collect_minigame(stop) == result
    if result == DONE:
        record.done(target)
        ui.on_route_stop_done(stop, record=record)
    assert record.entries.get(target.key, {}).get('stars') == stars


@pytest.mark.parametrize('proven, chests, tick, near, stars', [
    # The page of the result, or a chest that stood there after the round
    (True, 0, None, True, 2), (False, 1, None, True, 2),
    # The tick on the tent means all three
    (False, 0, True, True, 3),
    # 12036 12-25 21:09: 7 of 10 down, then the roll left the area. No page, no chest, and it was recorded as won
    (False, 0, False, True, None), (False, 0, None, True, None), (False, 0, True, False, None),
])
def test_a_win_nobody_saw_is_not_recorded(record, monkeypatch, proven, chests, tick, near, stars):
    from tasks.explore.minigames import marker

    target = next(t for t in exploration_challenge_targets(100000) if t.spawner == 19)
    ui, stop, played = runner(monkeypatch, record, target, FAILED, now=2, proven=proven, chests=chests)
    x, z = minigame_spec(target.ref).pos[:2]
    ui.minimap.position = (x + 3. if near else x + 300., z)

    def look(ui, *args, **kwargs):
        ui._mg_ticked = tick
        return tick

    monkeypatch.setattr(marker, 'log_marker_tick', look)
    for n in range(SOLVER_TRIES):
        assert record.available(target, now=NOON + n * DAY)
        assert ui.collect_minigame(stop) == FAILED
        record.failed(target, now=NOON + n * DAY, reached=True, tried=ui.route_stop_tried(stop))
        assert record.entries[target.key].get('stars') == stars
        if stars:
            break
    # Where nobody can tell the result it is not played again and again: only with a newer solver
    assert len(played) == (1 if stars else SOLVER_TRIES)
    assert record.available(target, now=NOON + 60 * DAY) == (stars == 3)
    newer(monkeypatch, target)
    assert record.available(target, now=NOON + 60 * DAY)


def test_a_tent_that_cannot_be_read_is_not_looked_at_for_ever(record):
    target = targets(False)[0]
    record.done(target, now=NOON)
    for n in range(LOOKS_UNREAD):
        assert record.look_at([target], now=NOON + n * DAY) == [target]
        record.confirm(target, None, now=NOON + n * DAY)
    assert record.look_at([target], now=NOON + 30 * DAY) == []
    assert record.entries[target.key]['status'] == 'done'


@pytest.mark.parametrize('ticked, near, rewards, result', [
    (True, True, {}, DONE), (False, True, {}, FAILED), (None, True, {}, FAILED),
    (True, False, {}, FAILED), (True, True, {'race': 'gold'}, FAILED),
    # Written by 0.3.71 to 0.3.90 for a finish without chests
    (True, True, {'race': 'checked'}, DONE),
])
def test_a_sign_without_a_start_is_told_by_the_tent(record, monkeypatch, ticked, near, rewards, result):
    # 10048 and 20114: no row at the sign after three stars, also after those won by hand
    from tasks.explore.minigames import marker

    target = next(t for t in exploration_challenge_targets(100000) if t.spawner == 2)
    if rewards:
        record.entries[target.key] = {'status': 'skipped', 'time': 0, 'until': 0, 'rewards': rewards}
    ui, stop, _ = runner(monkeypatch, record, target, FAILED, before=None)
    x, z = minigame_spec(target.ref).pos[:2]
    ui.minimap.position = (x + 3. if near else x + 300., z)
    monkeypatch.setattr(marker, 'log_marker_tick', lambda ui, *a, **k: setattr(ui, '_mg_ticked', ticked))
    assert ui.collect_minigame(stop) == result


@pytest.mark.parametrize('ticked, played, status', [(True, 0, 'done'), (None, 0, 'done'), (False, 1, 'done')])
def test_a_look_plays_only_what_has_no_tick(record, monkeypatch, ticked, played, status):
    from tasks.explore.minigames import marker

    target = next(t for t in targets(False) if minigame_spec(t.ref).type not in (3, 12))
    record.done(target)
    assert record.look_at([target]) == [target]
    ui, stop, plays = runner(monkeypatch, record, target, FAILED)
    monkeypatch.setattr(marker, 'log_marker_tick', lambda *a, **k: ticked)
    result = ui.collect_minigame(stop)
    assert len(plays) == played and result == (FAILED if played else SKIP)
    (record.failed if played else record.skipped)(target)
    assert record.entries[target.key]['status'] == status and not record.look_due(target)
    assert bool(record.entries[target.key].get('counted')) == bool(ticked)


def on_the_way(ui, stop, readings):
    """The way to a stop: what the minimap shows of its tent on one picture after the other"""
    seen = ui.route_stop_observation(stop, target_key=stop.target.key, kind='minigame', plane=stop.target.plane,
                                     target_pos=stop.target.position)
    values = iter(readings)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr('tasks.explore.minigames.marker.completed_marker', lambda *a, **k: next(values))
        for _ in readings:
            seen.observe(object(), None)
    ui._minimap_target_obs = seen


@pytest.mark.parametrize('scored', [False, True])
@pytest.mark.parametrize('readings, finished', [
    ((None, True, None, True), True), ((True,), False), ((None, None), False), ((True, True, False), False)])
def test_a_challenge_finished_by_hand_is_known_on_the_way_in(record, monkeypatch, scored, readings, finished):
    target = targets(scored)[0]
    record.failed(target, now=NOON - DAY, reached=True, tried=True)
    ui, stop, played = runner(monkeypatch, record, target, FAILED)
    on_the_way(ui, stop, readings)
    assert ui.collect_minigame(stop) == (DONE if finished else FAILED)
    assert played == ([] if finished else [target.ref])
    if finished:
        record.done(target)
        ui.on_route_stop_done(stop, record=record)
        # The tick means all three stars, and there is no more tent to look at
        assert record.entries[target.key].get('stars') == (3 if scored else None)
        assert not record.unconfirmed(target) and not record.available(target, now=NOON + 60 * DAY)


def test_the_tick_of_one_challenge_tells_nothing_about_the_next(record, monkeypatch):
    first, second = targets(False)[:2]
    ui, stop, played = runner(monkeypatch, record, second, FAILED)
    on_the_way(ui, SimpleNamespace(target=first), (True, True))
    assert ui.collect_minigame(stop) == FAILED and played == [second.ref]
    # Neither does the same picture, seen twice
    ui, stop, played = runner(monkeypatch, record, second, FAILED)
    seen = ui.route_stop_observation(stop, target_key=second.key, kind='minigame', plane=second.plane,
                                     target_pos=second.position)
    monkeypatch.setattr('tasks.explore.minigames.marker.completed_marker', lambda *a, **k: True)
    picture = object()
    seen.observe(picture, None), seen.observe(picture, None)
    assert seen.ticked == 1 and not seen.finished


def test_a_look_at_a_tent_ends_on_the_way_in(record, monkeypatch):
    target = targets(False)[0]
    record.done(target)
    record.look_at([target])
    ui, stop, played = runner(monkeypatch, record, target, FAILED)
    on_the_way(ui, stop, (True, True))
    monkeypatch.setattr('tasks.explore.minigames.marker.log_marker_tick', lambda *a, **k: pytest.fail('walked out'))
    assert ui.collect_minigame(stop) == SKIP and not played and not record.unconfirmed(target)


@pytest.mark.parametrize('what', ['gold', 'chests'])
def test_what_is_still_to_be_fetched_is_fetched_whatever_the_tent_says(record, monkeypatch, what):
    target = targets(True)[0]
    record.done(target, stars=3)
    if what == 'gold':
        record.entries[target.key]['rewards'] = {'gold': True}
    else:
        record.chests_left(target, 1)
    ui, stop, _ = runner(monkeypatch, record, target, FAILED)
    on_the_way(ui, stop, (True, True))
    assert not ui._mg_finished_before(stop, minigame_spec(target.ref))


def camp():
    return next(t for t in exploration_challenge_targets(100000) if t.ref == 10309)


def visit(ui, stop, record, now, nobody):
    """A failed visit, `nobody` as the solver of the camps sets it"""
    def solve(spec):
        ui._mg_nobody = nobody
        return FAILED

    ui.solver_for_type = lambda _: solve
    monkey = pytest.MonkeyPatch()
    monkey.setattr('tasks.map.route.record.time.time', lambda: now)
    try:
        assert ui.collect_minigame(stop) == FAILED
        record.failed(stop.target, now=now, reached=True, tried=ui.route_stop_tried(stop))
    finally:
        monkey.undo()


def test_a_camp_with_nobody_and_no_chest_rests(record, monkeypatch):
    target = camp()
    ui, stop, _ = runner(monkeypatch, record, target, FAILED)
    visit(ui, stop, record, NOON, True)
    # Not a second time on the same day
    assert not record.available(target, now=NOON + 3 * 3600) and record.available(target, now=NOON + DAY)
    visit(ui, stop, record, NOON + DAY, True)
    assert record.available(target, now=NOON + 2 * DAY)
    visit(ui, stop, record, NOON + 2 * DAY, True)
    # A higher level brings nobody back. It is not done, and it was not lost: a week later it is visited
    record.player_level = 80
    last = NOON + 2 * DAY + NOBODY_SECONDS
    assert not record.available(target, now=last - 1) and record.available(target, now=last)
    assert not record.counted(target) and not record.waits_for_solver(target)
    visit(ui, stop, record, last, True)
    assert not record.available(target, now=last + NOBODY_SECONDS - 1)
    # A new solver may see the guards the old one did not: one visit, after that it rests again
    newer(monkeypatch, target)
    assert record.available(target, now=last + DAY)
    visit(ui, stop, record, last + DAY, True)
    assert not record.available(target, now=last + DAY + NOBODY_SECONDS - 1)


def test_nobody_there_and_skipped_rests_too(record, monkeypatch):
    target = camp()
    for day in range(3):
        record.nobody(target, now=NOON + day * DAY)
        record.skipped(target, now=NOON + day * DAY)
    assert not record.available(target, now=NOON + 2 * DAY + NOBODY_SECONDS - 1)
    # A new solver looks once here too
    newer(monkeypatch, target)
    assert record.available(target, now=NOON + 3 * DAY)
    record.nobody(target, now=NOON + 3 * DAY)
    record.skipped(target, now=NOON + 3 * DAY)
    assert not record.available(target, now=NOON + 3 * DAY + NOBODY_SECONDS - 1)


@pytest.mark.parametrize('seen', [False, None])
def test_only_days_without_anybody_count(record, monkeypatch, seen):
    """A guard or the chest seen ends the count, a visit that ended early neither counts nor ends it"""
    target = camp()
    ui, stop, _ = runner(monkeypatch, record, target, FAILED)
    for day, nobody in enumerate((True, True, seen)):
        visit(ui, stop, record, NOON + day * DAY, nobody)
    assert len(record.entries[target.key].get('nobody', ())) == (0 if seen is False else 2)
    assert record.available(target, now=NOON + 4 * DAY)
    record.skipped(target, now=NOON + 4 * DAY)
    visit(ui, stop, record, NOON + 5 * DAY, True)
    assert record.available(target, now=NOON + 7 * DAY) == (seen is False)
