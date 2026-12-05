from alasio.testing.screenshot import image

from tasks.map.route.planner import RouteStop
from tasks.map.world.world import World


class TestWorldCombatInterrupt:
    @image('base/world_day.webp')
    def test_route_walk_aborts_when_handle_world_combat_returns_false(self, main: World):
        goto_calls = []
        combat_calls = []

        def fake_goto(*waypoints):
            goto_calls.append([w.position for w in waypoints])
            return ['is_world_combat']

        main.goto = fake_goto
        main.handle_world_combat = lambda: combat_calls.append('false') or False

        stop = RouteStop(position=(10., 10.), kind='goto')
        assert main.route_walk([(5., 5.)], stop) == 'combat'
        assert combat_calls == ['false']
        assert goto_calls == [[(5., 5.), (10., 10.)]]

    @image('base/world_day.webp')
    def test_route_walk_resumes_when_handle_world_combat_returns_true(self, main: World):
        results = [['is_world_combat'], ['arrive']]
        goto_calls = []

        def fake_goto(*waypoints):
            goto_calls.append([w.position for w in waypoints])
            return results.pop(0)

        main.goto = fake_goto
        main.handle_world_combat = lambda: True

        stop = RouteStop(position=(10., 10.), kind='goto')
        assert main.route_walk([(5., 5.)], stop) == 'arrive'
        assert goto_calls == [[(5., 5.), (10., 10.)], [(10., 10.)]]
