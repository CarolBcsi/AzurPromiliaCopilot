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
