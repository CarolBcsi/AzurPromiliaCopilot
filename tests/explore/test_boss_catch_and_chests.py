"""
Unit tests for WorldExplore catchable-boss toggle (`BossAction` / `BossCardReserve`),
zero-missed-chest harvesting (`goto_no_chest_detour`, `harvest_nearby_chests`,
`boss_chest_targets` recovery on already-defeated bosses), and minigame multi-chest claiming.
"""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from tasks.chest.chest import Chest, ChestOpen
from tasks.combat.boss_catch import BossCatchOutcome, is_boss_catchable
from tasks.explore.collectibles import WorldCollectibles
from tasks.explore.minigames import minigame_targets
from tasks.explore.minigames.data import MinigameObject, MinigameSpec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.route.extra import boss_chest_targets, boss_targets, reborn_chest_targets, reborn_egg_targets
from tasks.map.route.objects import load_objects
from tasks.map.route.record import RouteRecord
from tasks.map.world.world import DONE, SKIP
from tasks.world.keywords import WorldBoss


def test_boss_chest_targets_match_all_world_bosses():
    for plane, expected in ((100000, 15), (101000, 12)):
        b_targets = boss_targets(plane)
        c_targets = boss_chest_targets(plane)
        assert len(b_targets) == expected
        assert len(c_targets) == expected
        assert {bt.ref for bt in b_targets} == {ct.ref for ct in c_targets}
        assert all(ct.spawner == 50103 and ct.kind == 'chest' for ct in c_targets)
        assert len({ct.key for ct in c_targets}) == expected

        # Guard: synthetic keys must NEVER collide across objects.json, eggs, reborn chests, bosses, or minigames
        obj_keys = {f'{plane}:{r[3]}' for rows in load_objects(plane).objects.values() for r in rows}
        egg_keys = {t.key for t in reborn_egg_targets(plane)}
        rc_keys = {t.key for t in reborn_chest_targets(plane)}
        boss_keys = {t.key for t in b_targets}
        mg_keys = {t.key for t in minigame_targets(plane)}
        bc_keys = {t.key for t in c_targets}
        assert bc_keys.isdisjoint(obj_keys | egg_keys | rc_keys | boss_keys | mg_keys)

    catchable = [b for b in WorldBoss.instances.values() if b.plane_id in (100000, 101000) and is_boss_catchable(b)]
    assert len(catchable) == 26


def _empty_record() -> RouteRecord:
    return RouteRecord(SimpleNamespace(load=lambda: {}, save=lambda d: None))


def test_chest_targets_includes_missed_boss_chests_only_for_defeated_bosses():
    rec = _empty_record()
    b100 = boss_targets(100000)
    # Before any boss is defeated, zero 50103 boss chests should be queued
    ch = Chest.__new__(Chest)
    ch.world_teleports = lambda plane: []
    ch.nav_gates_closed = lambda plane: []

    initial = ch.chest_targets(100000, rec, allow_flight=True, include_reborn=False)
    assert not any(t.spawner == 50103 for t in initial)

    # Failed/skipped bosses on cooldown are NOT defeated and must NOT queue 50103 chests
    rec.failed(b100[2])
    rec.skipped(b100[3])
    assert not any(t.spawner == 50103 for t in ch.chest_targets(100000, rec, allow_flight=True, include_reborn=False))

    # Mark two bosses defeated without marking their 50103 chests done -> both 50103 chests appear!
    rec.done(b100[0])
    rec.done(b100[1])
    after_defeat = ch.chest_targets(100000, rec, allow_flight=True, include_reborn=False)
    queued_50103 = [t for t in after_defeat if t.spawner == 50103]
    assert {t.ref for t in queued_50103} == {b100[0].ref, b100[1].ref}

    # Once the first boss chest is opened, only the second remains queued
    first_chest = next(ct for ct in boss_chest_targets(100000) if ct.ref == b100[0].ref)
    rec.done(first_chest)
    after_claim = ch.chest_targets(100000, rec, allow_flight=True, include_reborn=False)
    assert {t.ref for t in after_claim if t.spawner == 50103} == {b100[1].ref}


def test_goto_no_chest_detour_suppresses_world_chest_interrupt():
    co = ChestOpen.__new__(ChestOpen)
    co.WORLD_CHESTS = True
    co.chest_detour = False
    observed_detour = []

    def fake_goto(wp, **kwargs):
        observed_detour.append(co.chest_detour)
        return ['arrive']

    co.goto = fake_goto
    res = co.goto_no_chest_detour('wp_test')
    assert res == ['arrive']
    assert observed_detour == [True]
    assert co.chest_detour is False


def test_should_catch_explore_boss_modes():
    wc = WorldCollectibles.__new__(WorldCollectibles)
    catchable_boss = next(b for b in WorldBoss.instances.values() if is_boss_catchable(b))
    uncatchable_boss = WorldBoss.instances[1001001]  # 巨刺凶鸟 (pet=0)
    assert not is_boss_catchable(uncatchable_boss)

    wc.config = SimpleNamespace(WorldExplore=SimpleNamespace(BossAction='kill_only', BossCardReserve=7))
    assert wc._should_catch_explore_boss(catchable_boss) == (False, 7)

    wc.config = SimpleNamespace(WorldExplore=SimpleNamespace(BossAction='catch_all', BossCardReserve=4))
    assert wc._should_catch_explore_boss(catchable_boss) == (True, 4)
    assert wc._should_catch_explore_boss(uncatchable_boss) == (False, 4)

    wc.config = SimpleNamespace(WorldExplore=SimpleNamespace(BossAction='catch_missing', BossCardReserve=5))
    fake_codex = SimpleNamespace(known={catchable_boss.pet}, has=lambda pid: pid == catchable_boss.pet)
    with patch('tasks.codex.record.CodexRecord.for_config', return_value=fake_codex):
        assert wc._should_catch_explore_boss(catchable_boss) == (False, 5)
    empty_codex = SimpleNamespace(known={500001}, has=lambda pid: False)
    with patch('tasks.codex.record.CodexRecord.for_config', return_value=empty_codex):
        assert wc._should_catch_explore_boss(catchable_boss) == (True, 5)


def test_collect_boss_catches_and_marks_50103_chest_done():
    wc = WorldCollectibles.__new__(WorldCollectibles)
    wc.config = SimpleNamespace(
        WorldExplore=SimpleNamespace(BossAction='catch_all', BossCardReserve=5),
        KiboCaughtToday=MagicMock(),
        KiboCaughtWeek=MagicMock(),
    )
    wc.device = MagicMock()
    wc.collected_counts = {'boss': 0}
    wc.nav_riding = False
    wc._active_route_record = _empty_record()
    wc.field_special_kibo = lambda: None
    wc.is_in_main = lambda *a, **kw: True
    wc.follower_state = lambda: 'in'
    wc.follower_set = MagicMock()
    wc.harvest_nearby_chests = MagicMock(return_value=1)
    wc.boss_weaken_and_catch = MagicMock(return_value=BossCatchOutcome(status='caught', throws=2, caught_kibo=500060))

    # Timer inside spawn_wait: yield two frames from wc.loop
    def fake_loop(timeout=None):
        yield 0
        yield 1

    wc.loop = fake_loop
    bt = next(t for t in boss_targets(101000) if is_boss_catchable(WorldBoss.instances[t.ref]))
    stop = SimpleNamespace(target=bt, position=bt.position)

    with patch('tasks.explore.minigames.runner.find_safe_interact_row', return_value=None):
        with patch('tasks.codex.record.CodexRecord.for_config') as mock_codex_for:
            mock_codex = MagicMock()
            mock_codex_for.return_value = mock_codex
            with patch('tasks.explore.collectibles.Timer') as mock_timer:
                t_inst = MagicMock()
                t_inst.start.return_value = t_inst
                t_inst.reached.return_value = True
                mock_timer.return_value = t_inst
                res = wc.collect_boss(stop)

    assert res == DONE
    assert wc.collected_counts['boss'] == 1
    wc.boss_weaken_and_catch.assert_called_once()
    wc.harvest_nearby_chests.assert_called_once()
    matching_chest = next(ct for ct in boss_chest_targets(101000) if ct.ref == bt.ref)
    assert not wc._active_route_record.available(matching_chest)


def test_collect_boss_shiny_guard_skips_with_zero_attacks():
    wc = WorldCollectibles.__new__(WorldCollectibles)
    wc.config = SimpleNamespace(WorldExplore=SimpleNamespace(BossAction='catch_all', BossCardReserve=5))
    wc.nav_riding = False
    wc.field_special_kibo = lambda: ('shiny', (640, 360))
    wc.boss_weaken_and_catch = MagicMock()
    wc.field_fight = MagicMock()
    bt = boss_targets(100000)[0]
    stop = SimpleNamespace(target=bt, position=bt.position)
    assert wc.collect_boss(stop) == SKIP
    wc.boss_weaken_and_catch.assert_not_called()
    wc.field_fight.assert_not_called()


def test_minigame_claim_all_rewards_opens_all_three_finish_chests():
    wm = WorldMinigames.__new__(WorldMinigames)
    wm.chest_count = 0
    wm.minimap = SimpleNamespace(position=(100.0, 200.0))
    wm.minimap.update = lambda *a, **k: SimpleNamespace(position=wm.minimap.position, similarity=.98, inlier=.8)
    wm.device = SimpleNamespace(image=None)
    wm.loop = lambda **kwargs: range(3)
    wm.interact_rows = lambda _: []
    wm.is_in_main = lambda: True
    wm._mg_settle = lambda s=1.0: None
    wm._mg_dismount = lambda: None
    visited = []
    wm._mg_is_challenge_hud = wm.is_field_combat = lambda: False

    def approach(plane, pos, **kw):
        visited.append(pos)
        wm.minimap.position = pos[:2]
        return True

    wm._mg_move_to = approach
    wm.interact_until_gone = lambda *a, **kw: True
    wm.harvest_nearby_chests = lambda **kw: 0

    spec = MinigameSpec(
        id=999001,
        wm_id=999001,
        type=2,
        plane=100000,
        region=1003,
        pos=(100.0, 200.0, 50.0),
        scores=(45,),
        reward='',
        appear='',
        forbid_fly=False,
        forbid_mount=False,
        can_restart=True,
        range=60.0,
        objects=(
            MinigameObject(idx=1, spawner=50010, tag='chest_1', dx=2.0, dz=0.0, dy=0.0),
            MinigameObject(idx=2, spawner=50030, tag='chest_2', dx=4.0, dz=0.0, dy=0.0),
            MinigameObject(idx=3, spawner=50000, tag='chest_0', dx=6.0, dz=0.0, dy=0.0),
        ),
    )
    assert wm._mg_claim_all_rewards(spec, require_chest=True) == DONE
    assert len(visited) == 3
    assert wm.chest_count == 3


def test_collect_boss_retreat_heals_at_pillar_and_fast_travels_to_nearest_waypoint():
    wc = WorldCollectibles.__new__(WorldCollectibles)
    wc.config = SimpleNamespace(
        WorldExplore=SimpleNamespace(BossAction='kill_only', BossCardReserve=5),
    )
    wc.device = MagicMock()
    wc.device.image = None
    wc.collected_counts = {'boss': 0}
    wc.nav_riding = False
    wc._active_route_record = _empty_record()
    wc.field_special_kibo = lambda: None
    wc.is_in_main = lambda *a, **kw: True
    wc.harvest_nearby_chests = MagicMock(return_value=1)

    fights = ['retreat', 'win']
    wc.field_fight = MagicMock(side_effect=lambda **kw: fights.pop(0))

    bt = next(t for t in boss_targets(101000) if t.ref == 1011003)
    stop = SimpleNamespace(target=bt, position=bt.position)

    star_tp = SimpleNamespace(
        cn='融冬湖·星脉节点',
        kind='star_node',
        arrival_plane=101000,
        position=(425.0, 1215.0),
        landing=(430.8, 1220.7),
    )
    near_tp = SimpleNamespace(
        cn='执言者祭坛·简易节点',
        kind='mini_node',
        arrival_plane=101000,
        position=(1260.0, 1340.0),
        landing=(1265.0, 1345.0),
    )
    wc.world_teleports = lambda plane_id: [star_tp, near_tp]
    teleported = []
    wc.teleport = lambda tp: teleported.append(tp.cn) or True
    wc.map_init = MagicMock()
    gotos = []
    wc.goto_no_chest_detour = lambda wp: gotos.append((wp.position, wp.threshold))
    wc._nudge_goto = wc.goto_no_chest_detour
    wc.is_hp_bar = lambda: True
    # Hurt on arrival (so the pillar walk is needed), healed to full once inside its aura.
    hp_reads = iter([0.4])
    wc.hp_ratio = lambda: next(hp_reads, 1.0)
    wc.team_side_hp = lambda: [1.0, 1.0]

    def fake_loop(timeout=None):
        yield 0

    wc.loop = fake_loop

    with patch('tasks.explore.minigames.runner.find_safe_interact_row', return_value=None):
        with patch('tasks.explore.collectibles.Timer') as mock_timer:
            t_inst = MagicMock()
            t_inst.start.return_value = t_inst
            t_inst.reached.return_value = True
            mock_timer.return_value = t_inst
            res = wc.collect_boss(stop)

    assert res == DONE
    assert teleported == ['融冬湖·星脉节点', '执言者祭坛·简易节点']
    assert gotos[0] == ((425.0, 1215.0), 3.2)
    assert gotos[1] == ((430.8, 1220.7), 2.0)
    assert gotos[-1] == (tuple(bt.position), 3.5)
