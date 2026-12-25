"""
The codex hunt planner (tasks/kibo/hunt.py) on fixtures: the species a codex lacks, the landings a user can use (not
locked, not in a fogged region), walks from the nearest landing, the order of the plan; and the plan from the
generated keywords for a codex that has nothing.
"""
import math
from types import SimpleNamespace

from tasks.kibo.hunt import HuntPlanner, fogged_regions, spots, usable_landings


def teleport(ident, x, z, kind='simple_node', region=1, plane=100000):
    return SimpleNamespace(id=ident, kind=kind, landing=(x, z), arrival_plane_id=plane, region_id=region)


def source(ident, name, fights=(), bosses=(), egg_shops=(), egg_wild=(), hint_region=0, catchable=True,
           rarity=5):
    return SimpleNamespace(id=ident, cn=name, rarity=rarity, fights=tuple(fights), random_fights=(),
                           bosses=tuple(bosses),
                           egg_shops=tuple(egg_shops), egg_wild=tuple(egg_wild), catchable=catchable,
                           hint_region=hint_region, hint_plane=100000 if hint_region else 0, hint=f'hint {name}')


def straight(plane, a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


TELEPORTS = [teleport(1, 0, 0), teleport(2, 1000, 0), teleport(3, 500, 500, kind='star_node', region=2),
             teleport(4, 2000, 0, kind='gate')]


def region_of(plane, x, z):
    return 2 if x > 400 and z > 400 else 1


def test_spots_and_fog():
    groups = spots([(0, 0), (10, 0), (100, 0), (20, 5)])
    assert [count for _, count in groups] == [3, 1]
    assert groups[0][0] == (10, 5 / 3)
    assert fogged_regions(TELEPORTS, [3]) == {2}
    landings = usable_landings(TELEPORTS, [2])
    assert [t.id for t in landings[100000]] == [1, 3]
    # the star node locked: its region is fog, the gate is no landing
    assert [t.id for t in usable_landings(TELEPORTS, [3])[100000]] == [1, 2]


def test_plan_order_and_sources():
    sources = [
        source(10, '近', fights=[(100000, 50, 0, 'enemy_fixed', 5), (100000, 60, 0, 'enemy_fixed', 6)]),
        source(11, '远', fights=[(100000, 990, 0, 'enemy_fixed', 7)]),
        source(12, '雾里', fights=[(100000, 520, 520, 'enemy_fixed', 8)]),
        source(13, '蛋', egg_shops=[(2000, 30001, 130100)]),
        source(14, '提示', hint_region=100004),
        source(15, '无'),
        source(16, '已有', fights=[(100000, 5, 0, 'enemy_fixed', 9)]),
        source(17, '首领', bosses=[9]),
    ]
    bosses = {9: SimpleNamespace(cn='铁鬃霸主', plane_id=100000, position=(1100, 0, 5), landing=(1080, 0))}
    planner = HuntPlanner(sources, TELEPORTS, locked=[3], region_of=region_of, walker=straight, bosses=bosses)
    plan = planner.plan(collected=[16])
    kinds = [(t.species, t.kind) for t in plan]
    # walkable first by minutes: 远 10 m from 2, 近 55 m from 1, 首领 80 m from 2
    assert kinds[:3] == [(11, 'fight'), (10, 'fight'), (17, 'boss')]
    # then the shop egg, 雾里 in the fogged region (its star node locked), the hint, nothing
    assert kinds[3:] == [(13, 'egg_shop'), (12, 'locked'), (14, 'hint'), (15, 'none')]
    assert plan[4].detail == 'regions 100000/2'
    near = plan[1]
    assert (near.teleport, near.metres, near.position) == (1, 55, (55.0, 0.0)) and near.minutes == round(55 / 94, 1)
    assert 'enemy_fixed' in plan[0].detail and '2 placements' in near.detail
    assert all(t.species != 16 for t in plan)


def test_plan_from_keywords():
    from tasks.kibo.hunt import hunt_plan
    from tasks.kibo.keywords import KiboSource
    # every codex species, nothing collected, nothing locked; a straight walker keeps it quick
    plan = hunt_plan(collected=(), walker=straight)
    species = {t.species for t in plan}
    assert len(KiboSource.instances) == 216 and species == set(KiboSource.instances)
    walkable = [t for t in plan if t.kind in ('fight', 'boss', 'egg_wild')]
    assert walkable and walkable == sorted(walkable, key=lambda t: t.minutes)
    assert all(t.plane in (100000, 200000, 101000) and t.teleport for t in walkable)
    # A species that only stands about as a figure is not sent for: 河狸仔 comes from an egg of a shop (issue #74)
    assert {t.kind for t in plan if t.species == 500261} == {'egg_shop'}


def test_hatching_eggs():
    sources = [source(18, '店蛋'), source(19, '蛋孵')]
    planner = HuntPlanner(sources, TELEPORTS, walker=straight, hatch={18: [3000], 19: [3001, 3002]},
                          shop_eggs={3000: (130100001, 130100)})
    plan = planner.plan(collected=())
    assert [(t.species, t.kind) for t in plan] == [(18, 'egg_shop'), (19, 'egg')]
    assert 'shop 130100' in plan[0].detail and plan[1].detail == 'eggs 3001, 3002'


def test_rarest_first():
    # KiboPlanner makes goals of the first few. What is walked to stays in the order of the way
    fight = (100000, 50, 0, 'enemy_fixed', 5), (100000, 990, 0, 'enemy_fixed', 7)
    sources = [source(18, '普通', rarity=5), source(19, '稀有', rarity=8), source(20, '稀有2', rarity=8),
               source(21, '近', fights=fight[1:], rarity=3), source(22, '远', fights=fight[:1], rarity=9)]
    planner = HuntPlanner(sources, TELEPORTS, walker=straight, shop_eggs={3000: (130100001, 130100)},
                          hatch={ident: [3000] for ident in (18, 19, 20)})
    assert [t.species for t in planner.plan(collected=())] == [21, 22, 19, 20, 18]


def test_missing_species():
    from tasks.kibo.hunt import missing_species
    from tasks.kibo.keywords import KiboSource, KiboSpecies
    from tasks.kibo.target import camp_fights

    class Record:
        def __init__(self, known, collected):
            self.known, self.collected = known, set(collected)
    # never read: nothing, KiboCatch falls back to any species
    assert missing_species(Record(False, ())) == []
    wild = sorted(s.id for s in KiboSource.instances.values() if s.catchable and camp_fights(s))
    every = missing_species(Record(True, ()))
    assert [k.id for k in every] == wild and all(isinstance(k, KiboSpecies) for k in every)
    assert missing_species(Record(True, wild[:5])) == every[5:]
    # owned but never star-linked is missing too; one never read is not
    counts = {wild[0]: 0, wild[1]: 1, wild[5]: 0}
    catches = SimpleNamespace(count=counts.get)
    assert missing_species(Record(True, wild[:5]), catches) == [every[0]] + every[5:]
    assert missing_species(Record(False, ()), catches) == []
    # a species without a camp is never asked for
    assert not {500261, 500069, 500020} & {k.id for k in every}

