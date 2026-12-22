"""
Enemies that may be a special kibo and look ordinary: what enemy_proof() says and what the tasks do with SpecialKibo
Unproven strict. The rule: a plain name is no proof, only the enemy group (groupType 1「不能刷出特殊奇波」) is.
"""
import pytest

from dev_tools.ordinary_extract import has_odds, ordinary_groups
from module.config.config import Config
from tasks.combat.field import FieldCombat
from tasks.combat.world_fight import WorldFight, elite_options
from tasks.kibo.shiny import PROOF_ORDINARY, PROOF_SPECIAL, PROOF_UNPROVEN, enemy_proof
from tasks.particle.farm import ParticleFarm
from tasks.particle.keywords import ParticleCamp
from tasks.world.keywords import WorldBoss
from tests.sim import SimDevice

# 23110: the kibo of the scarecrow challenge, groupType 0; 105 / 113 / 114: 巨刺凶鸟, 柯瑞夏, 阿玛尔蒂亚, groupType 1
OPEN_GROUP, SAFE_GROUP = 23110, 105


class TestProof:
    def test_group_is_the_proof(self):
        assert enemy_proof(groups=(SAFE_GROUP,)) == PROOF_ORDINARY
        assert enemy_proof(groups=(OPEN_GROUP,)) == PROOF_UNPROVEN
        # One open group among them is enough, and nothing known is no proof
        assert enemy_proof(groups=(SAFE_GROUP, OPEN_GROUP)) == PROOF_UNPROVEN
        assert enemy_proof() == PROOF_UNPROVEN

    def test_name(self):
        assert enemy_proof(name='异色小浮蝶', groups=(SAFE_GROUP,)) == PROOF_SPECIAL
        # 闪光 小浮蝶 has a name of its own, 闪光 柔风鹰 has none
        assert enemy_proof(name='小浮蝶', species=(500043, 500044)) == PROOF_ORDINARY
        assert enemy_proof(name='小浮蝶', species=(500043, 500082)) == PROOF_UNPROVEN
        assert enemy_proof(name='雷冠牦') == PROOF_UNPROVEN
        # The species alone, without a name read
        assert enemy_proof(species=(500043,)) == PROOF_UNPROVEN

    def test_marker(self):
        assert enemy_proof(groups=(SAFE_GROUP,), special=True) == PROOF_SPECIAL

    def test_bosses_and_camps(self):
        safe = {b.enemy_group for b in WorldBoss.all() if enemy_proof(groups=(b.enemy_group,)) == PROOF_ORDINARY}
        assert safe == {105, 113, 114}
        assert all(enemy_proof(groups=(c.id,)) == PROOF_UNPROVEN for c in ParticleCamp.instances.values())


class TestExtract:
    def test_odds(self):
        assert has_odds('0#997084|1#875|2#582')
        assert not has_odds('0#1000000|1#0|2#0', '', None)

    def test_groups(self):
        groups = {i: {'groupType': kind, 'enemyList': members}
                  for i, (kind, members) in enumerate([(1, '1'), (0, '1'), (0, '2|2'), (0, '2|3'), (0, '9'), (0, '')])}
        packs = {i: {'enemyId': i} for i in (1, 2, 3)}
        enemies = {1: {'id': 1, 'petId': 50}, 2: {'id': 2, 'petId': 0}, 3: {'id': 3, 'petId': 0}}
        pets = {50: {'petDailyRefreshProb': '0#1|2#5', 'petOnceRefreshProb': ''}}
        bosses = {3: {'petProb': '0#1|2#5', 'petOnceRefreshProb': ''}}
        # type 1, and the group without a kibo; not: a kibo with odds, a boss with odds, an unknown or no member
        assert ordinary_groups(groups, packs, enemies, pets, bosses) == [0, 2]


class FieldDevice(SimDevice):
    def screenshot_interval_set(self, interval=None):
        pass


class Fighter(FieldCombat):
    def __init__(self, clock, unproven):
        config = Config('template')
        config.SpecialKibo.Unproven = unproven
        super().__init__(config, device=FieldDevice(clock))
        self.calls = []

    def field_leave_combat(self, *args, **kwargs):
        self.calls.append('leave')
        return True

    def field_timers_reset(self):
        # The first thing a fight does
        raise RuntimeError('fight started')

    def is_auto_fighting(self):
        return True

    def hp_ratio(self):
        return self.hp

    hp = 1.
    FLEE_HP = 0.4


class TestStrict:
    @pytest.mark.parametrize('kwargs', [{}, {'provoke': True}, {'groups': (OPEN_GROUP,), 'provoke': True}])
    def test_unproven_is_left(self, clock, kwargs):
        main = Fighter(clock, 'strict')
        assert main.field_fight(**kwargs) == 'unproven'
        assert main.calls == ['leave']

    def test_proven_is_fought(self, clock):
        main = Fighter(clock, 'strict')
        for kwargs in ({'groups': (SAFE_GROUP,)}, {'boss': next(b for b in WorldBoss.all() if b.enemy_group == 113)}):
            with pytest.raises(RuntimeError, match='fight started'):
                main.field_fight(**kwargs)

    def test_usual_is_as_before(self, clock):
        main = Fighter(clock, 'usual')
        assert Config('template').SpecialKibo.Unproven == 'usual'
        assert main.is_world_combat() is True
        with pytest.raises(RuntimeError, match='fight started'):
            main.field_fight()

    def test_walks_run_on(self, clock):
        main = Fighter(clock, 'strict')
        # The walk is not stopped for a fight, it keeps running while HP lasts
        assert main.is_world_combat() is False
        assert main.handle_walk_combat() is True
        main.hp = 0.2
        assert main.handle_walk_combat() is False
        assert main.calls == []


class TestTasks:
    def test_world_fight_ends(self, clock, monkeypatch):
        config = Config('template', task='WorldFight')
        config.SpecialKibo.Unproven = 'strict'
        config.WorldFight.Count = 3
        main = WorldFight(config, device=SimDevice(clock))
        monkeypatch.setattr(type(config.WorldFightToday), 'update', lambda self: None)
        assert elite_options() and all(main.field_must_leave(boss=b) for b in elite_options())
        monkeypatch.setattr(main, 'world_fight_quests_left', lambda: 2)
        monkeypatch.setattr(main, 'world_fight_hunt', lambda need: pytest.fail('hunted'))
        delays = []
        monkeypatch.setattr(config, 'task_delay', lambda **kwargs: delays.append(kwargs))
        main.run()
        assert delays == [{'server_update': True}]

    def test_particle_farm_ends(self, clock, monkeypatch):
        config = Config('template', task='ParticleFarm')
        config.SpecialKibo.Unproven = 'strict'
        main = ParticleFarm(config, device=SimDevice(clock))
        monkeypatch.setattr(main, 'particle_update', lambda: pytest.fail('went on'))
        delays = []
        monkeypatch.setattr(config, 'task_delay', lambda **kwargs: delays.append(kwargs))
        main.run()
        assert delays == [{'server_update': True}]

    def test_boss_is_not_weakened(self, clock, monkeypatch):
        config = Config('template', task='WorldFight')
        config.SpecialKibo.Unproven = 'strict'
        main = WorldFight(config, device=SimDevice(clock))
        monkeypatch.setattr(main, 'field_fight', lambda **kwargs: pytest.fail('attacked'))
        assert main.boss_weaken_and_catch(elite_options()[0]).status == 'avoid'
