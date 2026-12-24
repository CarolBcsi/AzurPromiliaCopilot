from contextlib import contextmanager
from types import SimpleNamespace

import tasks.kibo.kibo as kibo_module
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.kibo import KiboCatch
from tasks.kibo.target import landing_teleports

# 星鳐 and 晶晶萤 have camps of 新芽山谷 from map level II on; 汐灵偶 lives there by the codex and has none
RAY, DOLL, WOLF = 500068, 500004, 500001


def make_kibo(monkeypatch, codex_hunt, missing, team=60):
    kibo = KiboCatch.__new__(KiboCatch)
    kibo.config = SimpleNamespace(config_name='codex_hunt', KiboCatch=SimpleNamespace(CodexHunt=codex_hunt,
                                                                                        Species='any'))
    monkeypatch.setattr(kibo_module, 'missing_species',
                        lambda record, catches=None: [KiboSpecies.find(s) for s in missing])
    monkeypatch.setattr(kibo_module.CodexRecord, 'for_config', classmethod(lambda cls, config: None))
    held = []

    @contextmanager
    def hold(plane, level):
        held.append(('in', plane, level))
        try:
            yield True
        finally:
            held.append(('out', plane, level))

    kibo._catch_record = SimpleNamespace(count=lambda species: None)
    kibo.map_level_hold = hold
    kibo.ui_goto_main = lambda: None
    monkeypatch.setattr(kibo_module, 'team_level', lambda config: team)
    kibo.kibo_log = None
    kibo.collect_locked = lambda: set()
    kibo.world_teleports = landing_teleports
    return kibo, held


def test_hold_for_missing(monkeypatch):
    kibo, held = make_kibo(monkeypatch, True, [RAY, WOLF])
    with kibo.kibo_codex_level():
        assert held == [('in', 100000, 2)]
    assert held == [('in', 100000, 2), ('out', 100000, 2)]


def test_back_on_error(monkeypatch):
    kibo, held = make_kibo(monkeypatch, True, [RAY])
    try:
        with kibo.kibo_codex_level():
            raise RuntimeError('stuck')
    except RuntimeError:
        pass
    assert held[-1] == ('out', 100000, 2)


def test_no_hold(monkeypatch):
    # Off, or nothing of the higher level missing
    kibo, held = make_kibo(monkeypatch, False, [RAY])
    with kibo.kibo_codex_level():
        pass
    kibo, held2 = make_kibo(monkeypatch, True, [WOLF])
    with kibo.kibo_codex_level():
        pass
    assert held == [] and held2 == []


def test_no_hold_without_a_camp(monkeypatch):
    # The level of the player's map is not changed for a species that is nowhere to be caught (issue #74), nor for
    # camps the team has no chance at
    for missing, team in (([DOLL], 60), ([RAY], 30)):
        kibo, held = make_kibo(monkeypatch, True, missing, team=team)
        with kibo.kibo_codex_level():
            pass
        assert held == []
