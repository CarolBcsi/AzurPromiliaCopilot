import math

from module.config.config_file import ConfigFile
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.target import KIBO_RADIUS, SPOT_LINK, KiboSpotLog, group_spots, kibo_spots, landing_distance, \
    landing_teleports, species_options, target_species, wild_placements
from tasks.map.keywords import Teleport
from tasks.map.route.planner import plan_route

WOLF_NODE = '狼嚎平原·星脉节点'


class TestSpots:
    def test_placements(self):
        placements = wild_placements(100000)
        assert placements
        assert all(t.kind == 'kibo' and target_species(t).catchable for t in placements)

    def test_groups(self):
        placements = wild_placements(100000)
        groups = group_spots(placements)
        assert sum(len(g) for g in groups) == len(placements)
        # A spot is within reach of its middle placement
        for group in groups:
            assert any(all(math.dist(a.position, b.position) <= SPOT_LINK for b in group) for a in group)
        sizes = [len(g) for g in groups]
        assert sizes == sorted(sizes, reverse=True)

    def test_spots_near_landings(self):
        teleports = landing_teleports(100000)
        spots = kibo_spots(100000, teleports)
        assert spots
        assert all(landing_distance(s, teleports) <= KIBO_RADIUS for s in spots)
        counts = [s.item_id for s in spots]
        assert counts == sorted(counts, reverse=True)

    def test_wolf_plain(self):
        # The open ground around 狼嚎平原·星脉节点: one spot of many placements next to the landing
        wolf = Teleport.find(WOLF_NODE)
        spots = kibo_spots(100000, [wolf], radius=40)
        best = spots[0]
        assert best.item_id >= 8
        assert landing_distance(best, [wolf]) < 30

    def test_species(self):
        chicken = KiboSpecies.find('菜鸡')
        spots = kibo_spots(100000, landing_teleports(100000), species=[chicken])
        assert spots and all(target_species(s) == chicken for s in spots)

    def test_log_first(self, tmp_path):
        teleports = landing_teleports(100000)
        spots = kibo_spots(100000, teleports)
        log = KiboSpotLog(ConfigFile('test', 'kibo', folder=str(tmp_path)))
        last = spots[-1]
        log.add(last, now=100)
        log.save()
        log = KiboSpotLog(ConfigFile('test', 'kibo', folder=str(tmp_path)))
        assert log.caught(last) == 1
        # A spot where a kibo was caught comes first, whatever the data says
        assert kibo_spots(100000, teleports, log=log)[0].key == last.key
        # Then the ones where kibo were seen
        seen = spots[-2]
        log.add(seen, caught=False)
        assert log.seen(seen) == 1 and log.caught(seen) == 0
        assert [s.key for s in kibo_spots(100000, teleports, log=log)[:2]] == [last.key, seen.key]

    def test_plan(self, planner_clock):
        teleports = [Teleport.find(WOLF_NODE)]
        spots = kibo_spots(100000, teleports, radius=80)
        plan = plan_route(spots, teleports, plane=100000, max_leg_length=300, time_limit=2)
        assert plan.legs and all(leg.teleport == teleports[0] for leg in plan.legs)
        assert sorted(t.key for t in plan.targets) == sorted(t.key for t in spots)


class TestSpeciesOptions:
    def test_options(self):
        options = species_options()
        assert len(options) > 50
        assert all(s.catchable for s in options)
        assert KiboSpecies.find('迅狼') in options
        assert [s.id for s in options] == sorted(s.id for s in options)


class TestSpotValue:
    def test_visits(self, tmp_path):
        from tasks.kibo.target import RESPAWN_HOURS, SPOT_PRIOR
        spots = kibo_spots(100000, landing_teleports(100000))
        empty, full, fresh = spots[0], spots[1], spots[2]
        log = KiboSpotLog(ConfigFile('test', 'kibo', folder=str(tmp_path)))
        assert log.value(fresh) == SPOT_PRIOR
        for _ in range(3):
            log.visit(empty, sighted=False, now=100)
            log.visit(full, sighted=True, now=100)
        # Three empty looks drop a spot under one never visited, kibo on every look keep it first
        assert log.value(empty) < SPOT_PRIOR < log.value(full)
        order = [s.key for s in kibo_spots(100000, landing_teleports(100000), log=log)]
        assert order[0] == full.key and order.index(empty.key) > order.index(fresh.key)
        # A catch empties the spot for a day
        log.add(full, now=1000)
        assert log.value(full, now=1000 + 3600) < SPOT_PRIOR
        assert log.value(full, now=1000 + RESPAWN_HOURS * 3600 + 1) > SPOT_PRIOR
