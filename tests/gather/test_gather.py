"""
Gather settings and the plan of a run, offline: options, selection, the order of the legs.
"""
import json
from pathlib import Path

from tasks.gather.gather import GATHER_PLANES, gather_options, gather_selection, leg_value
from tasks.gather.keywords import GatherCategory, GatherItem
from tasks.map.keywords import Teleport
from tasks.map.route.planner import plan_route
from tasks.map.route.target import select_targets


def test_options():
    options = gather_options()
    names = [k.name for k in options]
    assert len(names) == len(set(names)) == 5 + 48
    assert all(isinstance(k, GatherCategory) for k in options[:5])
    items = options[5:]
    assert [i.category for i in items] == sorted(i.category for i in items)
    # The generated settings carry the same options
    config = json.loads(Path(__file__).parents[2].joinpath('module/config/gather/gather_config.json').read_text())
    args = config['card-Gather-Gather']['Gather']
    assert args['Targets']['option'] == names
    assert args['Planes']['option'] == [f'MapPlane_{p}' for p in GATHER_PLANES]


def test_selection():
    items, categories = gather_selection(['GatherCategory_5', 'GatherItem_3002', 'MapPlane_100000'])
    assert items == [GatherItem.find(3002)] and categories == [GatherCategory.find(5)]
    assert items[0].cn == '岚灵花'


def test_plan_near_landing():
    # The live test route: the 岚灵花 around 狼嚎平原·星脉节点, one leg from that landing
    wolf = Teleport.find(1000001)
    targets = select_targets(100000, items=[GatherItem.find(3002)])
    assert len(targets) == 234 and all(t.kind == 'flower' and t.reborn == '2' for t in targets)
    near = sorted(targets, key=lambda t: (t.position[0] - wolf.landing[0]) ** 2
                  + (t.position[1] - wolf.landing[1]) ** 2)[:10]
    plan = plan_route(near, [wolf], plane=100000)
    assert len(plan.legs) == 1 and len(plan.legs[0].targets) == 10 and not plan.unreachable
    assert plan.stats()['metres'] < 600


def test_leg_value():
    wolf = Teleport.find(1000001)
    targets = select_targets(100000, items=[GatherItem.find(3002)])
    plan = plan_route(targets, [t for t in Teleport.instances.values() if t.arrival_plane_id == 100000
                                and t.landing and not t.is_gate], plane=100000)
    values = sorted((leg_value(leg) for leg in plan.legs), reverse=True)
    assert values[0] > values[-1] > 0
    assert wolf.cn == '狼嚎平原·星脉节点'
