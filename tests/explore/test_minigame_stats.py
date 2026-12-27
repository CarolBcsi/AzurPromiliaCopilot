"""The order of the challenge kinds follows what has cleared, and a kind failing over and over rests for the day."""
from types import SimpleNamespace

import pytest

from module.config.config_file import ConfigFile
from tasks.explore import solver_versions
from tasks.explore.minigames.data import minigame_specs
from tasks.explore.minigames.stats import LOSING_ROUNDS, LOSING_SECONDS, REST_AFTER_FAILS, MinigameStats

DAY = 1797000000
NEXT_DAY = DAY + 86400
TIERS = ((1, 6, 11), (3, 4), (2,))


def stats(tmp_path):
    return MinigameStats(ConfigFile('apc', 'minigame_stats', folder=str(tmp_path)))


def test_kinds_that_clear_come_first_and_untried_ones_are_a_coin_toss(tmp_path):
    s = stats(tmp_path)
    assert s.order(TIERS, DAY) == [1, 6, 11, 3, 4, 2]
    for _ in range(5):
        s.record(4, True, DAY)
    s.record(11, False, DAY)
    s.record(11, False, DAY)
    order = s.order(TIERS, DAY)
    assert order[0] == 4 and order[-1] == 11
    assert s.score(4) > s.score(1) > s.score(11)


def test_a_kind_failing_over_and_over_rests_until_the_next_server_day(tmp_path):
    s = stats(tmp_path)
    for _ in range(REST_AFTER_FAILS):
        s.record(12, False, DAY)
    assert s.resting(12, DAY)
    assert 12 not in s.order(((12, 3),), DAY)
    # a clear today lifts it, and the next server day starts over
    s.record(12, True, DAY)
    assert not s.resting(12, DAY)
    for _ in range(REST_AFTER_FAILS):
        s.record(5, False, DAY)
    assert s.resting(5, DAY) and not s.resting(5, NEXT_DAY)


def losing(tmp_path, ptype=17, rounds=LOSING_ROUNDS):
    s = stats(tmp_path)
    for _ in range(rounds):
        s.record(ptype, False, DAY)
    return s


def test_a_kind_the_solver_loses_gets_one_try_a_day_until_the_solver_changes(tmp_path, monkeypatch):
    s = losing(tmp_path, rounds=LOSING_ROUNDS - 1)
    assert not s.is_losing(17, NEXT_DAY)
    s.record(17, False, DAY)
    s.save()
    s = stats(tmp_path)
    assert s.is_losing(17, NEXT_DAY) and not s.resting(17, NEXT_DAY)
    s.record(17, False, NEXT_DAY)
    assert s.resting(17, NEXT_DAY) and not s.resting(17, NEXT_DAY + 86400)
    # Another version: full tries at once, the order still knows how the kind did
    score = s.score(17)
    monkeypatch.setitem(solver_versions.SOLVER_VERSION, 17, 99)
    assert not s.is_losing(17, NEXT_DAY) and not s.resting(17, NEXT_DAY)
    s.record(17, False, NEXT_DAY)
    assert not s.resting(17, NEXT_DAY) and s.score(17) < score


def test_the_file_of_an_older_version_starts_with_full_tries(tmp_path):
    ConfigFile('apc', 'minigame_stats', folder=str(tmp_path)).save({'version': 1, 'types': {
        '17': {'done': 0, 'failed': 34, 'day': '20814', 'failed_today': 6, 'done_today': 0}}})
    s = stats(tmp_path)
    assert not s.resting(17, DAY) and s.types[17]['failed'] == 34


@pytest.mark.parametrize('won, lost, expected', [
    (1, 19, True), (2, 18, False), (1, 18, False), (0, 6, True), (0, 5, False),
])
def test_when_a_solver_counts_as_losing(tmp_path, won, lost, expected):
    s = stats(tmp_path)
    for n in range(won + lost):
        s.record(26, n < won, DAY)
    assert s.is_losing(26, NEXT_DAY) is expected


def test_a_win_today_lifts_the_limit_and_a_round_for_more_stars_is_no_loss(tmp_path):
    s = losing(tmp_path)
    s.record(17, True, NEXT_DAY)
    s.record(17, False, NEXT_DAY)
    assert not s.resting(17, NEXT_DAY)
    s = stats(tmp_path / 'other')
    for _ in range(LOSING_ROUNDS):
        s.record(16, False, DAY, more_stars=True)
    # It took its time today
    assert s.resting(16, DAY)
    assert not s.is_losing(16, NEXT_DAY) and s.types[16]['failed'] == 0


def test_visits_without_a_round_have_a_limit_of_their_own(tmp_path):
    s = losing(tmp_path)
    s.spent(17, LOSING_SECONDS / 2, NEXT_DAY)
    assert not s.resting(17, NEXT_DAY)
    s.spent(17, LOSING_SECONDS / 2, NEXT_DAY)
    assert s.resting(17, NEXT_DAY) and not s.resting(17, NEXT_DAY + 86400)
    # Only of a kind that is lost
    s.spent(5, LOSING_SECONDS * 2, NEXT_DAY)
    assert not s.resting(5, NEXT_DAY)


def test_what_the_player_asks_for_is_not_held_back(tmp_path, monkeypatch):
    import time

    from tasks.explore.reset import full_tries_for_challenges

    monkeypatch.setattr(time, 'time', lambda: NEXT_DAY)
    s = losing(tmp_path)
    s.record(17, False, NEXT_DAY)
    s.save()
    monkeypatch.setattr(MinigameStats, 'for_config', lambda name: stats(tmp_path))
    config = SimpleNamespace(config_name='apc')
    for scope in 'mismatch_only', 'daily_chest', 'pure':
        full_tries_for_challenges(config, scope)
        assert stats(tmp_path).resting(17, NEXT_DAY)
    full_tries_for_challenges(config, 'minigame')
    s = stats(tmp_path)
    assert not s.is_losing(17, NEXT_DAY)
    s.record(17, False, NEXT_DAY)
    assert not s.resting(17, NEXT_DAY)
    # For that day
    assert s.is_losing(17, NEXT_DAY + 86400)


def test_the_one_try_goes_to_the_spot_with_the_fewest_tries_and_no_star(tmp_path):
    from tasks.map.route.record import RouteRecord

    s = losing(tmp_path, 16)
    rec = RouteRecord(ConfigFile('apc', 'route', folder=str(tmp_path)))
    a, b, c = [spec.to_route_target() for spec in minigame_specs(100000) if spec.type == 16][:3]
    version = solver_versions.solver_version(16)
    rec.entries[a.key] = {'status': 'done', 'stars': 1, 'tries': 0, 'solver': version}
    rec.entries[b.key] = {'status': 'failed', 'tries': 2, 'solver': version}
    rec.entries[c.key] = {'status': 'failed', 'tries': 3, 'solver': version - 1}
    # Three tries of another version are none. One that was chosen and never reached does not stay first
    assert [s.one_spot([a, b, c], rec, DAY).ref for _ in range(4)] == [c.ref, c.ref, b.ref, b.ref]


def test_stats_are_kept_between_runs(tmp_path):
    s = stats(tmp_path)
    s.record(13, True, DAY)
    s.record(13, False, DAY)
    s.save()
    again = stats(tmp_path)
    assert again.types[13]['done'] == 1 and again.types[13]['failed'] == 1


def test_rest_stops_an_active_route_before_the_next_leg_or_plane(monkeypatch, tmp_path):
    import time

    from tasks.explore import region_plan
    from tasks.explore.minigames.runner import WorldMinigames
    from tasks.map.route.record import RouteRecord

    mg = WorldMinigames.__new__(WorldMinigames)
    mg._mg_stats = stats(tmp_path)
    for _ in range(REST_AFTER_FAILS - 1):
        mg._mg_stats.record(11, False, time.time())
    mg._region_options = lambda: (None, None, False)
    mg.nav_gates_closed = lambda _: []
    opened = []
    mg.bigmap_plane_set = lambda pid: opened.append(pid) or True
    mg.world_teleports = lambda _: []
    mg.nav_fly_plane_allowed = lambda plane: False
    mg.nav_walk = lambda _: None
    mg._collect_aerial_pass = False
    monkeypatch.setattr(region_plan, 'build_region_plan', lambda *_a, **_kw: [])
    monkeypatch.setattr(region_plan, 'group_targets_by_decisions', lambda *_: [])
    monkeypatch.setattr(region_plan, 'log_region_plan', lambda *_a, **_kw: None)

    def route_run(_plan, _handler, *, enough, **_kw):
        assert mg.chest_detour
        assert not enough()
        mg._mg_stats.record(11, False, time.time())
        assert enough()
        mg.mg_rest_enabled = False
        assert not enough()
        mg._mg_exit_unresolved = True
        assert enough()
        mg._mg_exit_unresolved = False
        mg.mg_rest_enabled = True

    mg.route_run = route_run
    rec = RouteRecord(ConfigFile('apc', 'route', folder=str(tmp_path)))
    mg.sweep_minigame_types([11], record=rec)
    assert not mg.chest_detour
    assert opened == [100000]
    assert not rec.entries
