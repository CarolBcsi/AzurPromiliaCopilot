import math

import pytest

from module.config.config_file import ConfigFile
from tasks.kibo.keywords import KiboSource, KiboSpecies
from tasks.kibo.target import (
    AIR_CAMPS, AIR_METRES, BOSS_EXCLUSION_METRES, FIGHT_REBORN_SECONDS, KIBO_PLANES, KIBO_RADIUS, LEVEL_MARGIN,
    LEVEL_UNSURE, PLATELESS_SPECIES, REBORN_DAY, SPOT_LINK, SPOT_PRIOR, SPOT_PRIOR_KNOWN, KiboSpotLog, camp_fights,
    figure_species, group_spots, has_camp, kibo_camps, kibo_spots, landing_distance, landing_teleports, near_camps,
    near_world_boss, reborn_seconds, species_options, spot_prior, spot_target, target_species)
from tasks.map.keywords import Teleport
from tasks.map.route.planner import plan_route
from tasks.map.route.target import RouteTarget, select_targets
from tasks.world.keywords import WorldBoss

WOLF_NODE = '狼嚎平原·星脉节点'
CHICKEN = KiboSpecies.find('菜鸡')


def visit_log(tmp_path):
    return KiboSpotLog(ConfigFile('test', 'kibo', folder=str(tmp_path)))


class TestCamps:
    @pytest.mark.parametrize('plane', KIBO_PLANES)
    def test_camps(self, plane):
        camps = kibo_camps(plane)
        assert len(camps) > 400
        # Enemy groups, none of the figures of a town or a quest (issue #74)
        assert {camp.target.kind for camp in camps} == {'enemy_fixed', 'enemy_random'}
        for camp in camps:
            assert camp.target.plane == plane and camp.share == 1
            assert camp.species and all(KiboSpecies.instances[s].catchable for s in camp.species)
            assert not near_world_boss(plane, camp.target.position)
            assert len(camp.levels) == 7 and any(camp.levels)

    def test_no_camps_in_the_village(self):
        # 夏露露村 has figures only
        assert kibo_camps(200000) == [] and 200000 not in KIBO_PLANES
        assert select_targets(200000, categories=['kibo'])

    def test_quest_fights_are_no_camps(self):
        # The two groups that wait for a quest (initStatus) are not in the data of the fights
        groups = {fight[4] for source in KiboSource.instances.values() for fight in source.fights}
        assert not {476, 523} & groups
        assert camp_fights(KiboSource.instances[500185]) == [] and camp_fights(None) == []

    def test_no_boss_and_none_next_to_one(self):
        fights = [f for source in KiboSource.instances.values() for f in camp_fights(source)]
        assert fights and all(f[3] != 'boss' and not near_world_boss(f[0], f[1:3]) for f in fights)
        boar = WorldBoss.find('铁鬃霸主')
        x, z = boar.position[:2]
        assert near_world_boss(boar.plane_id, (x + BOSS_EXCLUSION_METRES - 1, z))
        assert not near_world_boss(boar.plane_id, (x + 200, z)) and not near_world_boss(101000, (9999., 9999.))

    def test_air_camps(self):
        # A new version of the game may move them: the list is what the navigation mesh says
        from tasks.map.route.navmesh import load_navmesh
        high = set()
        for plane in KIBO_PLANES:
            mesh = load_navmesh(plane)
            wild = {f[:3] for source in KiboSource.instances.values()
                    for f in (*(f for f in source.fights if f[3] != 'boss'), *source.random_fights) if f[0] == plane}
            camps = {t.position: t for t in select_targets(plane, categories=['enemy_fixed', 'enemy_random'])}
            for row in wild:
                place = row[1:3]
                camp = camps[place]
                ground = [float(mesh.height(t, place)) for t in mesh.candidates(place, radius=2.)]
                under = max((y for y in ground if y <= camp.height + 2.5), default=camp.height)
                if camp.height - under > AIR_METRES:
                    high.add(row)
        assert high == set(AIR_CAMPS)
        # Nobody loses the last place of a species
        for source in KiboSource.instances.values():
            fights = [f for f in (*source.fights, *source.random_fights)
                      if f[3] != 'boss' and not near_world_boss(f[0], f[1:3])]
            assert bool(fights) == bool(camp_fights(source))

    def test_rare_kibo_only_by_name(self):
        # 珍迹 stand at one of many places, KiboRare looks there
        for plane, rare in ((100000, 500220), (101000, 500313)):
            assert not any(rare in camp.species for camp in kibo_camps(plane))
            assert len(kibo_camps(plane, species=[rare])) == 1

    @pytest.mark.parametrize('rule, seconds', [
        ('6|600', 600), ('1|900', 900), ('5|1|4', REBORN_DAY), ('2', REBORN_DAY), ('', REBORN_DAY)])
    def test_reborn_seconds(self, rule, seconds):
        assert reborn_seconds(rule) == seconds

    def test_random_camps(self):
        # Live 12-25 at map level I after the trial: 炎灼角羊 Lv.11 with two 尾火羊 beside (43, -388)
        ram, sheep, lamb = 500039, 500038, 500037
        place = (37.8, -393.8)

        def camp(trial=None):
            return next(c for c in kibo_camps(100000, trial=trial) if c.target.position == place)

        def shares(species, trial):
            return [f.share for f in camp_fights(KiboSource.instances[species], trial) if f[1:3] == place]
        assert camp(True).species == (sheep, ram) and camp(True).level(1) == 11
        assert camp(False).species == (lamb, sheep)
        # Not known: any of them
        assert camp().species == (lamb, sheep, ram)
        assert camp().levels == tuple(map(max, camp(True).levels, camp(False).levels))
        assert (shares(ram, True), shares(ram, False), shares(ram, None)) == ([1.], [], [0.5])
        assert (shares(sheep, True), shares(sheep, None)) == ([1.], [0.5, 0.5])

    def test_camp_of_the_night(self):
        # 小暮鸮 / 夜猫鸮 by night, nothing by day: only for whoever asks for one of them
        owl = KiboSpecies.find('夜猫鸮').id
        night = [c for c in kibo_camps(100000, [owl], True) if c.target.kind == 'enemy_random']
        assert len(night) == 8 and {c.share for c in night} == {0.5}
        assert not {c.target.key for c in night} & {c.target.key for c in kibo_camps(100000, trial=True)}
        # The scarecrows of 弗利斯城邦 change by the hour, the camp is never empty. Production took these rows for the
        # enemy groups 4001 and 4002 and read 稻草人 on every plate of 木灵朵/菜鸡/苗鸡 (12-25)
        camps = [c for c in kibo_camps(101000) if c.target.ref == 4002]
        assert len(camps) == 7 and {c.species for c in camps} == {(500469, 500815)}

    def test_level(self):
        camp = kibo_camps(100000, species=[CHICKEN])[0]
        assert camp.level(1) < camp.level(2) < camp.level(3)
        # Not read: the lowest the map has
        assert camp.level(0) == camp.level(1)
        # 弗利斯城邦 starts at map level II
        camp = kibo_camps(101000, species=[KiboSpecies.find('夜猫鸮')])[0]
        assert camp.levels[0] == 0 and camp.level(0) == camp.level(1) == camp.level(2) == camp.levels[1]
        assert all(c.level(m) for plane in KIBO_PLANES for c in kibo_camps(plane) for m in range(8))

    def test_near_camps(self):
        first = kibo_camps(100000)[0]
        assert first in near_camps(first.target)
        assert all(math.dist(c.target.position, first.target.position) <= SPOT_LINK for c in near_camps(first.target))
        nowhere = RouteTarget(position=(9999., 9999.), kind='kibo', object_id=0, spawner=0, plane=100000)
        assert near_camps(nowhere) == []


class TestSpots:
    def test_groups(self):
        placements = [camp.target for camp in kibo_camps(100000)]
        groups = group_spots(placements)
        assert sum(len(g) for g in groups) == len(placements)
        # A spot is within reach of its middle placement
        for group in groups:
            assert any(all(math.dist(a.position, b.position) <= SPOT_LINK for b in group) for a in group)
        sizes = [len(g) for g in groups]
        assert sizes == sorted(sizes, reverse=True)

    def test_spot_target(self):
        camp = kibo_camps(100000)[0].target
        plateless = min(PLATELESS_SPECIES)
        # The most common species, one with a plate to see first, one that is wanted before all
        assert spot_target([camp], species=[CHICKEN.id, 500001, 500001]).ref == 500001
        assert spot_target([camp], species=[plateless, plateless, CHICKEN.id]).ref == CHICKEN.id
        assert spot_target([camp], species=[plateless, CHICKEN.id], first_of={plateless}).ref == plateless
        assert spot_target([camp], species=[plateless]).ref == plateless
        spot = spot_target([camp], species=[CHICKEN.id])
        # Its own respawn rule, so that a camp that is back once a day is not visited twice
        assert (spot.kind, spot.reborn, spot.key) == ('kibo', camp.reborn, camp.key)

    def test_spots_near_landings(self):
        teleports = landing_teleports(100000)
        spots = kibo_spots(100000, teleports)
        assert spots
        assert all(landing_distance(s, teleports) <= KIBO_RADIUS for s in spots)
        # Never visited: the most kibo for the time first, for a team that can take them all
        spots = kibo_spots(100000, teleports, team=60, map_level=1)
        assert spots[0].item_id >= 2

    def test_species(self):
        spots = kibo_spots(100000, landing_teleports(100000), species=[CHICKEN])
        assert spots and all(target_species(s) == CHICKEN for s in spots)

    def test_every_spot_is_a_camp(self):
        for plane in KIBO_PLANES:
            camps = [c.target.position for c in kibo_camps(plane)]
            for spot in kibo_spots(plane, landing_teleports(plane)):
                assert min(math.dist(spot.position, c) for c in camps) <= SPOT_LINK

    def test_missing_first(self):
        teleports = landing_teleports(100000)
        spots = kibo_spots(100000, teleports, team=60, map_level=1)
        last = spots[-1].ref
        first = kibo_spots(100000, teleports, team=60, map_level=1, missing={last})
        assert first[0].ref == last
        count = sum(s.ref == last for s in first)
        assert all(s.ref == last for s in first[:count])

    def test_far_for_a_missing_species(self):
        # 星鳐 has one camp of its own on 新芽山谷, 235 m from the next landing, and a random one after the trial
        teleports = landing_teleports(100000)
        ray = KiboSpecies.find('星鳐').id
        assert all(s.ref != ray for s in kibo_spots(100000, teleports, radius=200, missing={ray}, trial=False))
        spots = kibo_spots(100000, teleports, radius=200, far=420, missing={ray}, team=60, map_level=2, trial=False)
        assert spots[0].ref == ray and landing_distance(spots[0], teleports) > 200
        assert all(landing_distance(s, teleports) <= 200 for s in spots[1:])

    def test_fog(self):
        teleports = landing_teleports(100000)
        spots = kibo_spots(100000, teleports)
        region = spots[0].region
        assert region and all(s.region != region for s in kibo_spots(100000, teleports, fog={region}))

    def test_log_first(self, tmp_path):
        teleports = landing_teleports(100000)
        spots = kibo_spots(100000, teleports, team=60, map_level=1)
        log = visit_log(tmp_path)
        # A spot where kibo are seen on every visit goes before one of the same way that is empty on every visit
        seen, empty = spots[10], spots[11]
        for _ in range(4):
            log.visit(seen, sighted=True)
            log.visit(empty, sighted=False)
        log.save()
        log = visit_log(tmp_path)
        order = [s.key for s in kibo_spots(100000, teleports, log=log, team=60, map_level=1)]
        assert order.index(seen.key) < 10 and order.index(empty.key) > 11

    def test_plan(self, planner_clock):
        teleports = [Teleport.find(WOLF_NODE)]
        spots = kibo_spots(100000, teleports, radius=80)
        plan = plan_route(spots, teleports, plane=100000, max_leg_length=300, time_limit=2)
        assert plan.legs and all(leg.teleport == teleports[0] for leg in plan.legs)
        assert sorted(t.key for t in plan.targets) == sorted(t.key for t in spots)


class TestLevels:
    """
    A camp above the team is no target only because the tables have a kibo there
    """
    def camps_of(self, plane, spot):
        return [c for c in kibo_camps(plane) if math.dist(c.target.position, spot.position) <= SPOT_LINK]

    @pytest.mark.parametrize('plane, map_level', [(100000, 1), (100000, 2), (100000, 3), (101000, 2), (101000, 3)])
    @pytest.mark.parametrize('team', [20, 40, 60])
    def test_too_strong_left_out(self, plane, map_level, team):
        teleports = landing_teleports(plane)
        limit = team + LEVEL_MARGIN
        spots = kibo_spots(plane, teleports, radius=200, team=team, map_level=map_level)
        levels = [min(c.level(map_level) for c in self.camps_of(plane, s)) for s in spots]
        assert all(level <= limit + LEVEL_UNSURE for level in levels)
        every = kibo_spots(plane, teleports, radius=200, map_level=map_level)
        assert len(spots) <= len(every)
        if any(c.level(map_level) <= limit for s in every for c in self.camps_of(plane, s)):
            assert spots

    def test_unsure_ones_last(self):
        # A little above the team by the tables: still visited, after all others, the plate there decides
        teleports = landing_teleports(100000)
        spots = kibo_spots(100000, teleports, radius=200, team=25, map_level=1)
        by_key = {c.target.key: c for c in kibo_camps(100000)}
        groups = {s.key: by_key[s.key].level(1) > 25 + LEVEL_MARGIN for s in spots if s.item_id == 1}
        late = [groups[s.key] for s in spots if s.key in groups]
        assert any(late) and not all(late) and late == sorted(late)
        # Species without a plate that could say so are not among them
        assert not any(s.ref in PLATELESS_SPECIES for s in spots if groups.get(s.key))

    def test_unknown_team_low_levels_first(self):
        teleports = landing_teleports(100000)
        spots = kibo_spots(100000, teleports, radius=200, missing=set(KiboSpecies.instances))
        by_key = {c.target.key: c for c in kibo_camps(100000)}
        tens = [by_key[s.key].level(0) // 10 for s in spots if s.item_id == 1]
        assert tens == sorted(tens) and tens[0] == 0


class TestSpeciesOptions:
    def test_options(self):
        options = species_options()
        assert len(options) > 100
        assert all(s.catchable for s in options)
        assert KiboSpecies.find('迅狼') in options
        assert [s.id for s in options] == sorted(s.id for s in options)

    def test_old_options_stay(self):
        # A species with a figure only was an option: a config with it must not go to another one without a word
        ids = {s.id for s in species_options()}
        assert figure_species() <= ids
        for name in ('导电螳', '电锯螳', '宝蓝雏龙', '焰哞哞', '河狸仔', '小雪狼', '冰速狼', '霜刃狼'):
            species = KiboSpecies.find(name)
            assert species.id in ids and not has_camp([species])
        assert has_camp([CHICKEN]) and has_camp([CHICKEN.id, 500069])


class TestSpotValue:
    def test_prior(self):
        spots = kibo_spots(100000, landing_teleports(100000))
        one = next(s for s in spots if s.item_id == 1)
        two = next(s for s in spots if s.item_id == 2)
        assert spot_prior(one) == pytest.approx(SPOT_PRIOR) and SPOT_PRIOR < spot_prior(two) < 1

    def test_visits(self, tmp_path):
        spots = [s for s in kibo_spots(100000, landing_teleports(100000)) if s.item_id == 1]
        empty, full, fresh = spots[0], spots[1], spots[2]
        log = visit_log(tmp_path)
        assert log.value(fresh) == pytest.approx(SPOT_PRIOR)
        for _ in range(3):
            log.visit(empty, sighted=False, now=100)
            log.visit(full, sighted=True, now=100)
        # Three empty looks drop a spot under one never visited, kibo on every look keep it first
        assert log.value(empty) < SPOT_PRIOR < log.value(full)
        # A catch empties the spot until the camp is back
        log.add(full, now=1000)
        assert log.value(full, now=1000 + FIGHT_REBORN_SECONDS - 1) < SPOT_PRIOR
        assert log.value(full, now=1000 + FIGHT_REBORN_SECONDS + 1) > SPOT_PRIOR

    def test_empty_looks_of_an_old_version(self, tmp_path):
        spots = [s for s in kibo_spots(100000, landing_teleports(100000)) if s.item_id == 1]
        empty, half, caught = spots[:3]
        file = visit_log(tmp_path).file
        file.save({'spots': {
            empty.key: {'caught': 0, 'seen': 0, 'position': [0, 0], 'visits': 4, 'visit_time': 5},
            half.key: {'caught': 1, 'seen': 2, 'position': [0, 0], 'visits': 4, 'sighted': 2, 'visit_time': 5},
            caught.key: {'caught': 1, 'seen': 1, 'position': [0, 0]}}})
        log = visit_log(tmp_path)
        assert log.value(empty) == pytest.approx(SPOT_PRIOR)
        assert log.value(half) == pytest.approx(2.5 / 3.5)
        assert log.value(caught) == SPOT_PRIOR_KNOWN
        # Once only: what the new look finds empty counts
        log.visit(empty, sighted=False, now=100)
        log.save()
        assert visit_log(tmp_path).value(empty) == pytest.approx(.5 / 2.5)
