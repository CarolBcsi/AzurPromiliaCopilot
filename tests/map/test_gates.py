from tasks.map.keywords import MapRegion, WorldGate, closed_gates


def test_storm_wall_closes_jiying_until_the_quest_step():
    storm = WorldGate.instances[200943]
    assert storm.kind == 'air_wall' and storm.regions == (100005,) and storm.opens_at == (106019, 4)
    assert storm.cn.startswith('呜哇') and storm.closes_ground

    def before(condition):
        return False

    def after(condition):
        return condition in ('12045#106019#4', '12045#106020#11')
    assert storm.is_up(before) and not storm.is_up(after)
    # ground inside 迹影崖谷 (its 星脉节点) is closed, ground in 狼嚎平原 (its node's landing) is not
    from tasks.map.keywords import Teleport
    node = Teleport.instances[1000005]
    assert MapRegion.instances[100005].contains(*node.position) and storm.covers(*node.position)
    assert not storm.covers(-220.0, -611.9) and MapRegion.instances[100004].contains(-220.0, -611.9)
    closed = closed_gates(100000, before)
    assert storm in closed and WorldGate.instances[1800010] in closed
    assert storm not in closed_gates(100000, after) and WorldGate.instances[1800010] not in closed_gates(100000, after)


def test_gates_off_by_quest_or_without_ground():
    # walls a quest turns on, weather, and walls without enclosed regions or a box close nothing on their own
    for gate in WorldGate.instances.values():
        if gate.initially_off or gate.kind == 'weather':
            assert not gate.closes_ground
    poison = WorldGate.instances[1800010]
    assert poison.kind == 'buff_zone' and poison.buff == 4001 and len(poison.footprint) == 4
    assert poison.opens_at == (106020, 11)
    x = sum(p[0] for p in poison.footprint) / 4
    z = sum(p[1] for p in poison.footprint) / 4
    assert poison.covers(x, z)


def test_follow_path_on_quest_objective():
    from tasks.story.keywords import Quest
    node = Quest.instances[106016].graph.node_of_step(1621)
    follow = next(o for o in node.objectives if o.form == 16100)
    assert follow.path == 100100 and len(follow.path_points) >= 2
    assert follow.path_points[0][::2] == (601.85, -245.67)


def test_unknown_conditions_keep_gates_up():
    # without a quest reader every condition is unknown: nothing is provably open, every gate that closes ground stands
    unknown = closed_gates(101000, lambda condition: None)
    airship = WorldGate.instances[1400034]
    assert airship.appear and airship in unknown
    # known not placed yet (appear not met): the airship wall is down
    assert airship not in closed_gates(101000, lambda condition: False)


def test_border_boxes_close_nothing():
    # the 弗利斯城邦 height limit is a box around the whole map (it holds the map's arrival point): no footprint
    limit = WorldGate.instances[1400023]
    assert limit.kind == 'air_wall' and not limit.footprint and not limit.regions and not limit.closes_ground


def test_border_reach_and_playable_ground():
    from tasks.map.keywords import Teleport, in_playable, region_reach
    # 终战之痕 lies mostly beyond 弗利斯城邦's border: its middle is not playable, its node strip is
    assert region_reach(101004) < 0.2 and region_reach(101001) > 0.5
    node = Teleport.instances[1010005]
    assert in_playable(101000, *node.position) and in_playable(101000, *node.landing[:2])
    assert not in_playable(101000, 1707.0, 493.0)
    # 新芽山谷: the crystal ring at the centre is closed, the 狼嚎平原 landing is open
    assert in_playable(100000, -220.0, -611.9)

