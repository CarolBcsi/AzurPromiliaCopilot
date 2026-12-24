"""
Challenges a solver keeps losing: they wait for another version of it instead of being lost every day.
"""
import pytest

from module.config.config_file import ConfigFile
from tasks.explore import solver_versions
from tasks.explore.minigames.data import minigame_targets
from tasks.map.route.record import SOLVER_TRIES, RouteRecord
from tasks.map.route.target import select_targets

DAY = 86400
NOON = 1797912000.


@pytest.fixture
def record(tmp_path):
    return RouteRecord(ConfigFile('apc', 'route', folder=str(tmp_path)))


def spot(ptype):
    return minigame_targets(100000, types=(ptype,))[0]


def lose(record, target, times, tried=True):
    for n in range(times):
        record.failed(target, now=NOON + n * DAY, reached=True, tried=tried)


def test_three_lost_tries_wait_for_the_solver(record, monkeypatch):
    race = spot(2)
    lose(record, race, SOLVER_TRIES - 1)
    assert record.available(race, now=NOON + 30 * DAY)
    lose(record, race, 1)
    # Not tomorrow, not next month
    assert record.waits_for_solver(race) and not record.available(race, now=NOON + 30 * DAY)
    assert record.filter([race], now=NOON + 30 * DAY) == []
    # Its solver changed: three more tries, counted anew
    monkeypatch.setitem(solver_versions.SOLVER_VERSION, 2, solver_versions.solver_version(2) + 1)
    assert record.available(race, now=NOON + 30 * DAY) and not record.waits_for_solver(race)
    lose(record, race, SOLVER_TRIES - 1)
    assert not record.waits_for_solver(race)
    lose(record, race, 1)
    assert record.waits_for_solver(race)
    # Won by hand or by a test wave
    record.done(race)
    assert not record.waits_for_solver(race)


def test_a_visit_is_no_try(record):
    # Left because of a special kibo, a closed door: nothing is known about the solver
    race = spot(2)
    lose(record, race, 5, tried=False)
    assert not record.waits_for_solver(race) and record.available(race, now=NOON + 30 * DAY)
    # A visit in between does not forget the tries
    lose(record, race, SOLVER_TRIES - 1)
    record.skipped(race, now=NOON)
    lose(record, race, 1, tried=False)
    lose(record, race, 1)
    assert record.waits_for_solver(race)


def test_a_fight_is_worth_a_try_at_a_higher_level(record):
    race, camp = spot(2), spot(3)
    record.player_level = 45
    for target in (race, camp):
        lose(record, target, SOLVER_TRIES)
        assert record.waits_for_solver(target)
    record.player_level = 46
    assert record.available(camp, now=NOON + 30 * DAY) and record.waits_for_solver(race)
    lose(record, camp, 1)
    assert not record.waits_for_solver(camp)
    # The level is not known this time
    lose(record, camp, SOLVER_TRIES - 1)
    record.player_level = 0
    assert record.waits_for_solver(camp)


def test_an_unreachable_challenge_is_back_with_a_new_solver(record, monkeypatch):
    race = spot(2)
    chest = select_targets(100000, categories=['chest'])[0]
    for target in (race, chest):
        for n in range(2):
            record.failed(target, now=NOON + n * DAY)
        assert record.entries[target.key]['status'] == 'unreachable'
        assert not record.available(target, now=NOON + 3 * DAY)
    monkeypatch.setitem(solver_versions.SOLVER_VERSION, 2, solver_versions.solver_version(2) + 1)
    assert record.available(race, now=NOON + 3 * DAY) and not record.available(chest, now=NOON + 3 * DAY)


def test_the_wait_is_kept_in_the_file(record):
    race = spot(2)
    lose(record, race, SOLVER_TRIES)
    record.save()
    assert RouteRecord(record.file).waits_for_solver(race)
