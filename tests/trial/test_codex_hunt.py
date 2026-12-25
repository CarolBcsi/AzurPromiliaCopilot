from contextlib import contextmanager
from types import SimpleNamespace

import pytest

import tasks.kibo.kibo as kibo_module
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.kibo import KiboCatch
from tasks.kibo.target import camp_species, landing_teleports

# 星鳐 and 炎灼角羊 are two of the 12 the level page names as new from II on; 迅狼 lives at every level
RAY, RAM, WOLF = 500068, 500039, 500001
NEW = (500004, 500048, 500116, 500068, 500039, 500128, 500149, 500370, 500367, 500085, 500355, 500209)


@pytest.fixture
def only_from_ii(monkeypatch):
    """A table in which 星鳐 has no camp at map level I"""
    monkeypatch.setattr(kibo_module, 'camp_species', lambda plane, level, trial=None: (
        camp_species(plane, level, trial) - ({RAY} if level == 1 else set())))


def make_kibo(monkeypatch, missing, codex_hunt=True, team=60, trial=True, map_level=1):
    kibo = KiboCatch.__new__(KiboCatch)
    kibo.config = SimpleNamespace(config_name='codex_hunt', KiboCatch=SimpleNamespace(CodexHunt=codex_hunt,
                                                                                        Species='any'))
    monkeypatch.setattr(kibo_module, 'missing_species',
                        lambda record, catches=None: [KiboSpecies.find(s) for s in missing])
    monkeypatch.setattr(kibo_module.CodexRecord, 'for_config', classmethod(lambda cls, config: None))
    monkeypatch.setattr(kibo_module, 'first_trial_load', lambda config: trial)
    held = []

    @contextmanager
    def hold(plane, level):
        held.append(('in', plane, level))
        try:
            yield True
        finally:
            held.append(('out', plane, level))

    kibo._catch_record = SimpleNamespace(count=lambda species: None)
    kibo.map_level_get = lambda plane: map_level
    kibo.map_level_hold = hold
    kibo.ui_goto_main = lambda: None
    monkeypatch.setattr(kibo_module, 'team_level', lambda config: team)
    kibo.kibo_log = None
    kibo.collect_locked = lambda: set()
    kibo.world_teleports = landing_teleports
    return kibo, held


def test_the_new_species_live_at_level_i(monkeypatch):
    assert set(NEW) <= camp_species(100000, 1, True)
    # Nothing to raise the level for
    kibo, held = make_kibo(monkeypatch, NEW)
    with kibo.kibo_codex_level():
        pass
    assert held == []


def test_hold_for_a_species_from_ii_on(monkeypatch, only_from_ii):
    kibo, held = make_kibo(monkeypatch, [RAY, RAM, WOLF])
    with kibo.kibo_codex_level():
        assert held == [('in', 100000, 2)]
    assert held == [('in', 100000, 2), ('out', 100000, 2)]


def test_back_on_error(monkeypatch, only_from_ii):
    kibo, held = make_kibo(monkeypatch, [RAY])
    with pytest.raises(RuntimeError), kibo.kibo_codex_level():
        raise RuntimeError('stuck')
    assert held[-1] == ('out', 100000, 2)


@pytest.mark.parametrize('change', [
    # Not known if the first trial is done, or it is not: no level can be chosen then
    {'trial': None}, {'trial': False},
    {'codex_hunt': False}, {'missing': [RAM, WOLF]},
    # Its camp is too strong for the team there
    {'team': 30},
    # The player has the map at a higher level, that is not lowered
    {'map_level': 2}, {'map_level': 3}])
def test_no_hold(monkeypatch, only_from_ii, change):
    kibo, held = make_kibo(monkeypatch, **({'missing': [RAY]} | change))
    with kibo.kibo_codex_level():
        pass
    assert held == []
