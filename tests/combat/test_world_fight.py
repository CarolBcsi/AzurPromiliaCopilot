from tasks.combat.field import FieldCombat
from tasks.combat.world_fight import WorldFight, elite_options
from tasks.map.world.world import World


class TestWorldFight:
    def test_elites(self):
        names = {b.name: b.cn for b in elite_options()}
        # Defaults of the task: the two elites nearest to the first activated teleports of 新芽山谷
        assert names['WorldBoss_1001017'] == '钻山蜥'
        assert names['WorldBoss_1001010'] == '菜鸡'
        assert all(b.kind == 'elite' for b in elite_options())

    def test_hooks(self):
        # The field fight answers the interruptions of the world navigation
        assert WorldFight.is_world_combat is FieldCombat.is_world_combat
        assert WorldFight.handle_world_combat is FieldCombat.handle_world_combat
        assert World.is_world_combat is not FieldCombat.is_world_combat


class TestWorldFightTargets:
    from alasio.testing.screenshot import image

    @image('combat/team_s1_start.webp')
    def test_targets(self, main: WorldFight):
        targets = main.world_fight_fixed()
        assert [t.name for t in targets] == ['钻山蜥', '菜鸡']
        assert all(t.plane == 100000 for t in targets)
        # Fixed places of the elites in world metres
        assert abs(targets[0].position[0] - 307.3) < 1 and abs(targets[0].position[1] + 139.7) < 1


class TestWorldFightNear:
    from alasio.testing.screenshot import image

    @image('combat/team_s1_start.webp')
    def test_near(self, main: WorldFight):
        from tasks.combat.world_fight import FightTarget
        target = FightTarget('钻山蜥', 100000, (307.3, -139.7))
        main.world_goto = lambda plane, position, threshold=None: False
        main.field_fight = lambda: 'win'
        teleported = []
        main.teleport_nearest = lambda plane, position: teleported.append(position) or 'landing'
        # The walk stopped 6 m short: fight from there
        main.minimap.position = (301.3, -139.7)
        assert main.world_fight_target(target) == 'win'
        assert not teleported
        # Far, or the position lost: once more from the nearest landing, then given up
        main.minimap.position = (250., -139.7)
        assert main.world_fight_target(target) == 'unreachable'
        assert teleported == [target.position]
        main.minimap.position = None
        assert main.world_fight_target(target) == 'unreachable'
        # Stuck far away, arrived from the landing
        walks = [False, True]
        main.world_goto = lambda plane, position, threshold=None: walks.pop(0)
        main.minimap.position = (250., -139.7)
        assert main.world_fight_target(target) == 'win'


class TestWorldFightScan:
    from alasio.testing.screenshot import image

    @image('combat/team_s1_start.webp')
    def test_markers(self, main: WorldFight):
        from tasks.map.bigmap.markers import Marker
        from tasks.map.keywords import MapMarkerType
        elite, shadow = MapMarkerType.find(26), MapMarkerType.find(28)
        teleport = [k for k in MapMarkerType.instances.values() if k.id not in (26, 28)][0]
        markers = [
            Marker(kind=elite, point=(600, 300), position=(505.4, -376.5), similarity=0.93),
            Marker(kind=shadow, point=(300, 200), position=(357.3, -316.5), similarity=0.71),
            # A static marker of a view, an overlay nobody named, a marker without a world position
            Marker(kind=teleport, point=(100, 100), position=(10., 10.), static=1001),
            Marker(kind=None, point=(200, 100), position=(20., 20.)),
            Marker(kind=elite, point=(200, 400)),
        ]
        main.bigmap_scan = lambda plane, kinds=None: markers
        targets = main.world_fight_markers()
        # The 影 is 67 m from the landing of 倚风林地·星脉节点, the 头目 215 m
        assert [t.name for t in targets] == [shadow.cn, elite.cn]
        assert targets[0].position == (357.3, -316.5)
        assert targets[1].plane == 100000
        assert 60 < main.world_fight_reach(targets[0]) < 75


class TestWorldFightRun:
    from alasio.testing.screenshot import image

    @image('combat/team_s1_start.webp')
    def test_fixed_first(self, main: WorldFight):
        from tasks.combat.world_fight import FightTarget
        marker = FightTarget('未知气息·头目', 100000, (505.4, -376.5))
        visited = []
        scans = []
        main.world_fight_markers = lambda: scans.append(1) or [marker]
        main.ui_goto_main = lambda: None
        main.config.task_call = lambda *args, **kwargs: None
        main.config.task_delay = lambda *args, **kwargs: None

        def fight(results):
            def world_fight_target(target):
                visited.append(target.name)
                return results.pop(0)
            return world_fight_target

        # The first fixed elite is beaten: no big map scan
        main.world_fight_target = fight(['win'])
        main.run()
        assert visited == ['钻山蜥'] and not scans
        # Both fixed ones gone: the markers are next
        visited.clear()
        main.world_fight_target = fight(['none', 'unreachable', 'win'])
        main.run()
        assert visited == ['钻山蜥', '菜鸡', '未知气息·头目'] and scans == [1]
