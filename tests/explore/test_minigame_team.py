"""A challenge sweep fights with the combat squad: one switch in before the first fight, one back at the end."""
from types import SimpleNamespace

import pytest

from module.config.config_file import ConfigFile
from tasks.explore import region_plan
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.explore.minigames.runner import MINIGAME_FIGHT_TYPES, WorldMinigames, minigame_has_fight
from tasks.explore.minigames.stats import MinigameStats
from tasks.map.route.record import RouteRecord
from tasks.tool import team as team_module


def test_fights_are_the_camps_chests_scarecrows_rescues_strongholds_and_guarded_boards():
    for spec in minigame_specs():
        if spec.type in (3, 12, 23, 28, 29):
            assert minigame_has_fight(spec)
        elif spec.type not in MINIGAME_FIGHT_TYPES:
            assert not minigame_has_fight(spec)
    # PL20389: the Lv.62 elite of group 6202 stands by the board; PL10166 has nobody
    assert minigame_has_fight(minigame_spec(20389))
    assert not minigame_has_fight(minigame_spec(10166))
    assert not minigame_has_fight(None)


class FakeTeam:
    def __init__(self):
        self.calls = []

    def team_combat(self, enable):
        self.calls.append(enable)
        return True


@pytest.fixture
def runner(tmp_path, monkeypatch):
    mg = WorldMinigames.__new__(WorldMinigames)
    mg.config = SimpleNamespace(config_name='test', WorldExplore=SimpleNamespace(
        CombatSquad=True, ChallengeOnly=False, MinigameMode='always'))
    mg._mg_stats = MinigameStats(ConfigFile('test', 'minigame_stats', folder=str(tmp_path)))
    mg._region_options = lambda: (None, None, False)
    mg.nav_gates_closed = lambda _: []
    mg.nav_mount_profile_load = lambda: None
    mg.nav_fly_has_stamina = True
    mg.bigmap_plane_set = lambda pid: True
    mg.world_teleports = lambda _: []
    mg.nav_fly_plane_allowed = lambda plane: False
    mg.nav_walk = lambda _: None
    mg._collect_aerial_pass = False
    mg.chest_detour = False
    mg.device = SimpleNamespace(screenshot=lambda: None)
    mg._mg_is_challenge_hud = lambda: False
    mg.appear = lambda *_a, **_kw: False
    team = FakeTeam()
    mg._mg_team_set = lambda: team
    mg.team = team
    mg.legs = []
    mg.route_run = lambda plan, handler, **kw: mg.legs.append(list(team.calls))
    monkeypatch.setattr(region_plan, 'build_region_plan', lambda *_a, **_kw: [])
    monkeypatch.setattr(region_plan, 'group_targets_by_decisions', lambda *_: [])
    monkeypatch.setattr(region_plan, 'log_region_plan', lambda *_a, **_kw: None)
    monkeypatch.setattr(team_module, 'combat_pending', lambda _name: 0)
    mg.rec = RouteRecord(ConfigFile('test', 'route', folder=str(tmp_path)))
    return mg


def test_a_sweep_with_fights_switches_in_before_the_route_and_back_after(runner):
    runner.sweep_minigame_types([23], record=runner.rec)
    # Switched before the first route of the sweep, one switch for both maps
    assert runner.legs and runner.legs[0] == [True]
    assert runner.team.calls == [True, False]


def test_a_sweep_without_fights_leaves_the_squad(runner):
    runner.sweep_minigame_types([11], record=runner.rec)
    assert runner.legs and runner.team.calls == []
    # A board without guards is no fight
    runner.rec.filter = lambda targets: [t for t in targets if t.ref == 10166]
    runner.sweep_minigame_types([13], planes=[100000], record=runner.rec)
    assert runner.team.calls == []


def test_one_switch_in_and_one_back_for_the_whole_easy_to_hard_pass(runner):
    sweep = WorldMinigames.sweep_minigame_types.__get__(runner)
    seen = []
    runner.sweep_minigame_types = lambda types, **kw: seen.extend(types) or sweep(types, **kw)
    runner.sweep_easy_to_hard(planes=[101000], record=runner.rec)
    assert {3, 12, 23, 28, 29} <= set(seen)
    assert runner.team.calls == [True, False]
    # A wave script holding the scope around its own sweeps gets the same
    runner.team.calls.clear()
    with runner.mg_team_scope():
        runner.sweep_minigame_types([3], record=runner.rec)
        runner.sweep_minigame_types([29], record=runner.rec)
        assert runner.team.calls == [True]
    assert runner.team.calls == [True, False]


def test_the_option_off_keeps_the_active_squad(runner):
    runner.config.WorldExplore.CombatSquad = False
    runner.sweep_minigame_types([23, 29], record=runner.rec)
    assert runner.team.calls == []


def test_no_switch_back_while_a_challenge_is_still_on(runner, monkeypatch):
    runner._mg_is_challenge_hud = lambda: True
    runner.sweep_minigame_types([23], record=runner.rec)
    assert runner.team.calls == [True]
    # The next sweep without fights goes back to the squad left in the team file
    runner._mg_is_challenge_hud = lambda: False
    monkeypatch.setattr(team_module, 'combat_pending', lambda _name: 2)
    runner.sweep_minigame_types([11], record=runner.rec)
    assert runner.team.calls == [True, False]


def test_an_error_leaves_the_switch_back_to_the_next_sweep(runner):
    def route_run(*_a, **_kw):
        raise RuntimeError('game stuck')

    runner.route_run = route_run
    with pytest.raises(RuntimeError):
        runner.sweep_minigame_types([23], record=runner.rec)
    assert runner.team.calls == [True]
    assert runner._mg_team_depth == 0
