from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.target import KIBO_RADIUS, kibo_targets, landing_distance, landing_teleports, species_options, \
    target_species
from tasks.map.keywords import Teleport
from tasks.map.route.planner import plan_route

WOLF_NODE = '狼嚎平原·星脉节点'


class TestKiboTargets:
    def test_near_landings(self):
        teleports = landing_teleports(100000)
        targets = kibo_targets(100000, teleports)
        assert targets
        assert all(t.kind == 'kibo' and target_species(t).catchable for t in targets)
        assert all(landing_distance(t, teleports) <= KIBO_RADIUS for t in targets)
        distances = [landing_distance(t, teleports) for t in targets]
        assert distances == sorted(distances)
        # The nearest wild kibo of 新芽山谷: 红宝虫 13 m from 缘岩山地·星脉节点
        assert target_species(targets[0]).cn == '红宝虫'
        assert 12 < distances[0] < 14

    def test_wolf_plain(self):
        # Only the landing of 狼嚎平原: 加杜 16 m south-east of it comes first
        teleports = [Teleport.find(WOLF_NODE)]
        targets = kibo_targets(100000, teleports, radius=30)
        assert [target_species(t).cn for t in targets[:3]] == ['加杜', '加杜', '拉加野猪']
        assert all(t.key.startswith('100000:') for t in targets)

    def test_species(self):
        chicken = KiboSpecies.find('菜鸡')
        targets = kibo_targets(100000, landing_teleports(100000), species=[chicken])
        assert targets and all(target_species(t) == chicken for t in targets)

    def test_locked_teleport(self):
        wolf = Teleport.find(WOLF_NODE)
        teleports = landing_teleports(100000, exclude=[wolf])
        assert wolf not in teleports
        assert all(t.arrival_plane_id == 100000 and t.kind != 'gate' for t in teleports)

    def test_plan(self):
        teleports = [Teleport.find(WOLF_NODE)]
        targets = kibo_targets(100000, teleports, radius=40)
        plan = plan_route(targets, teleports, plane=100000, max_leg_length=300, time_limit=2)
        assert plan.legs and all(leg.teleport == teleports[0] for leg in plan.legs)
        assert sorted(t.key for t in plan.targets) == sorted(t.key for t in targets)


class TestSpeciesOptions:
    def test_options(self):
        options = species_options()
        assert len(options) > 50
        assert all(s.catchable for s in options)
        assert KiboSpecies.find('迅狼') in options
        assert [s.id for s in options] == sorted(s.id for s in options)
