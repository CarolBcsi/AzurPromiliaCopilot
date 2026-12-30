import math

from dev_tools.particle_extract import Tables, random_list
from module.config.config_file import ConfigFile
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.shiny import RARE_SPECIES
from tasks.map.route.planner import RoutePlan, plan_route
from tasks.map.route.record import RouteRecord
from tasks.map.route.target import select_targets
from tasks.particle.keywords import ELEMENT_PARTICLE, ParticleCamp
from tasks.particle.plan import (
    PARTICLE_CURRENCY, PARTICLE_OPTIONS, ParticleGain, attack_groups, camp_elements, camp_value, is_attacker,
    particle_targets, particle_targets_of, particle_weights, particles_reached, sort_legs, target_camp,
)


class TestData:
    def test_element_particle(self):
        # The game's ELEMENT_CURRENCY_SINGLE order 地 水 火 风 冰 雷 木 光 暗 against element_type 1 火 2 风 3 地 ...
        assert ELEMENT_PARTICLE == {1: 702, 2: 703, 3: 700, 4: 706, 5: 704, 6: 701, 7: 705, 8: 707, 9: 708}
        assert sorted(PARTICLE_CURRENCY.values()) == list(range(700, 709))

    def test_camps_drop_their_elements(self):
        # A camp drops the particles of its kibo's elements and nothing else
        assert len(ParticleCamp.instances) > 250
        for camp in ParticleCamp.instances.values():
            drops = {c for c, _ in camp.particles}
            elements = {ELEMENT_PARTICLE[e] for e in camp_elements(camp)}
            # 巨刺凶鸟 (105) is no kibo of the tables, its element is only in WorldBoss
            assert drops and (drops <= elements or camp.id == 105), camp

    def test_yields(self):
        # 星云伊欧, 暗+雷, one member: 8 rolls at the first level step (10 from Lv.81), each roll one of the two,
        # dark 0-1
        camp = ParticleCamp.find(3230)
        assert KiboSpecies.find(camp.species[0]).element == (9, 7)
        assert camp.yield_of(0) == {705: 4.0, 708: 2.0}
        assert camp.yield_of(99) == {705: 5.0, 708: 2.5}

    def test_camps_on_the_maps(self):
        # Every placed enemy_fixed camp of particle kibo is a ParticleCamp
        for plane in (100000, 101000):
            targets = select_targets(plane, categories=['enemy_fixed'])
            camps = [t for t in targets if target_camp(t) is not None]
            assert len(camps) > 400
            assert all(t.reborn in ('6|600', '5|1|4', '1|1', '') for t in camps)

    def test_random_camps(self):
        # The row 4002 of world_enemy_group_random, not the enemy group of that number (木灵朵/菜鸡/苗鸡): production
        # drove to its 7 places on 12-25 and won 1 of 9 visits
        camp = ParticleCamp.find(4002)
        assert camp.kind == 'enemy_random' and camp.placements == 7
        assert {KiboSpecies.find(s).cn for s in camp.species} == {'跳跳稻草人', '幽幽稻草人'}
        assert set(dict(camp.particles)) == {ELEMENT_PARTICLE[3]}
        # Nothing stands there by day, or by night
        assert not {3012, 3030, 3034, 3039} & set(ParticleCamp.instances)

    def test_groups_of_a_random_camp(self):
        assert random_list('1#5116,50,5149,50|2#5200,100') == {1: [5116, 5149], 2: [5200]}
        assert random_list('') == {}
        tables = Tables.__new__(Tables)
        tables.groups = {7: {}}
        tables.random = {
            1: {'enemyGroupRandom': '0#5178,100', 'conditionCompleteEnemyGroup': '0#5179,100'},
            2: {'enemyGroupRandom': '1#6004,100|2#6015,100', 'conditionCompleteEnemyGroup': ''},
            3: {'enemyGroupRandom': '2#5200,100', 'conditionCompleteEnemyGroup': '2#5203,100'},
        }
        assert [tables.camp_groups('enemy_random', row) for row in (1, 2, 3)] == [[5178, 5179], [6004, 6015], []]
        assert tables.camp_groups('enemy_fixed', 7) == [7] and tables.camp_groups('enemy_fixed', 8) == []


    def test_whose_kibo_begin_the_fight(self):
        tables = Tables.__new__(Tables)
        tables.groups = {n: {'enemyAI': ai} for n, ai in enumerate(('1|2', '2', '3|2', '9', '', '2|9'))}
        plain = {'path': 'bevtree_subtree_daily', 'paramBool': '', 'subTrees': ''}
        tables.behaviours = {1: {**plain, 'subTrees': '102#4|101#2'}, 2: plain, 4: {**plain, 'path': 'subtree_chase'},
                             3: {**plain, 'paramBool': 'TagBool_IsFrightenable#true'}}
        # A behaviour that is not known: careful with it, and nothing to go there for
        assert [tables.is_attacker(n) for n in range(6)] == [True, False, True, False, False, False]
        assert [tables.is_wary(n) for n in range(6)] == [True, False, True, True, True, True]

    def test_the_camps_that_attack(self):
        camps = [camp for camp in ParticleCamp.instances.values() if camp.attacks and camp.kind != 'boss']
        assert all(camp.wary for camp in camps) and {camp.kind for camp in camps} == {'enemy_fixed'}
        # Those of the logs: 26 of 45 visits came to a fight with nothing hit
        assert {'笑面蝠/嘻哈蝠', '嘻哈蝠', '嘻哈蝠/竖耳蝠', '黑白无安/小黑小白'} <= {camp.cn for camp in camps}
        # What the help of ParticleFarm.AttackFirst says, its numbers too
        every = [camp for camp in ParticleCamp.instances.values() if camp.kind != 'boss']
        assert (len(camps), len(every)) == (35, 326)
        given = {currency for camp in camps for currency, _ in camp.particles}
        assert given == set(range(700, 709)) - {706, 707}


class TestDecision:
    def test_who_comes_first(self):
        targets = particle_targets(101000, dict.fromkeys(PARTICLE_CURRENCY.values(), 1.))
        first, others = attack_groups(targets, 'prefer')
        assert first and others and len(first) + len(others) == len(targets)
        assert all(map(is_attacker, first)) and not any(map(is_attacker, others))
        assert attack_groups(targets, 'only') == [first] and attack_groups(targets, 'any') == [targets]

    def test_no_rare_kibo(self):
        """Up to 0.4.60 the camp of the 珍迹 kibo of each map was one to defeat, for its 微粒"""
        for plane in (100000, 101000):
            found = particle_targets(plane, dict.fromkeys(PARTICLE_CURRENCY.values(), 1.))
            assert found and not any(RARE_SPECIES & set(target_camp(target).species) for target in found)

    def test_no_kibo_that_shows_no_plate(self):
        """菜鸡 are cabbages until they fight, and other camps give 木 too"""
        for plane in (100000, 101000):
            found = [target_camp(target) for target in particle_targets(plane, {PARTICLE_CURRENCY['wood']: 1.})]
            assert found and '菜鸡' not in {camp.cn for camp in found}

    def test_targets(self):
        caps = {702: 7000}
        goals = particle_targets_of(caps, 0)
        assert goals[702] == 7000 and goals[700] == 6000
        goals = particle_targets_of(caps, 3000)
        assert goals[702] == 3000 and goals[708] == 3000
        # A target above the cap is the cap
        assert particle_targets_of({}, 9000)[700] == 6000

    def test_weights_auto(self):
        amounts = {c: 6000 for c in range(700, 709)}
        amounts[702] = 1500
        amounts[703] = 4500
        weights = particle_weights(amounts, {}, 0, PARTICLE_OPTIONS)
        assert weights[702] == 0.75
        assert weights[703] == 0.25
        assert weights[700] == 0.
        # Unknown amounts: every chosen one counts fully
        assert particle_weights({}, {}, 0, ('fire', 'wind')) == {702: 1., 703: 1.}

    def test_weights_custom_and_target(self):
        amounts = {c: 1000 for c in range(700, 709)}
        weights = particle_weights(amounts, {}, 2000, ('ice', 'dark'))
        assert weights == {704: 0.5, 708: 0.5}

    def test_reached(self):
        amounts = {c: 6000 for c in range(700, 709)}
        assert particles_reached(amounts, {}, 0, PARTICLE_OPTIONS)
        amounts[701] = 5999
        assert not particles_reached(amounts, {}, 0, PARTICLE_OPTIONS)
        assert particles_reached(amounts, {}, 0, ('fire',))
        # 元素星楔 raised the cap: 6000 is not full any more
        assert not particles_reached(amounts, {702: 7000}, 0, ('fire',))
        assert not particles_reached({}, {}, 0, ('fire',))

    def test_camp_choice(self):
        weights = {702: 1.}
        targets = particle_targets(100000, weights)
        assert targets
        for t in targets:
            assert 702 in dict(target_camp(t).particles)
        # The most valuable first
        values = [camp_value(target_camp(t), weights) for t in targets]
        assert values == sorted(values, reverse=True)
        # Nothing wanted, nothing planned
        assert particle_targets(100000, {702: 0.}) == []

    def test_protected(self):
        weights = {c: 1. for c in range(700, 709)}
        targets = particle_targets(100000, weights)
        point = targets[0].position
        kept = particle_targets(100000, weights, protected=[point])
        assert targets[0] not in kept
        assert all(math.dist(t.position, point) > 50. for t in kept)

    def test_legs_by_rate(self, tmp_path):
        weights = {705: 1., 708: 1.}
        record = RouteRecord(ConfigFile('apc', 'route', folder=str(tmp_path)))
        targets = record.filter(particle_targets(100000, weights))
        from tasks.map.keywords import Teleport
        teleports = [t for t in Teleport.instances.values() if not t.is_gate and t.landing]
        plan = plan_route(targets, teleports, plane=100000, walk=False, roads=False)
        assert isinstance(plan, RoutePlan) and len(plan.legs) > 1
        sort_legs(plan, weights)
        from tasks.particle.plan import leg_seconds, leg_value
        rates = [leg_value(leg, weights) / leg_seconds(leg) for leg in plan.legs]
        assert rates == sorted(rates, reverse=True)

    def test_gain(self):
        gain = ParticleGain()
        assert gain.estimate({}) == {}
        gain.add(ParticleCamp.find(3230))
        gain.add(ParticleCamp.find(3230))
        estimate = gain.estimate({c: 100 for c in range(700, 709)})
        assert estimate[705] == 108 and estimate[708] == 104 and estimate[700] == 100
        assert gain.cleared == 2 and gain.total == 12
