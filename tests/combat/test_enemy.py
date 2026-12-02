from alasio.testing.screenshot import image

from tasks.combat.enemy import enemy_bars
from tasks.combat.state import CombatState


class TestEnemyBars:
    @image('combat/enemy_mobs.webp')
    def test_mobs(self, main: CombatState):
        # Wave 1 of 银光闪闪 II right after the walk to the arena: three wolves in reach
        bars = enemy_bars(main.device.image)
        assert len(bars) == 3
        assert all(2 <= bar.h <= 6 and bar.w >= 40 for bar in bars)

    @image('combat/enemy_golem.webp')
    def test_elite(self, main: CombatState):
        # The elite 火岩卫 at full HP, close to the camera
        bars = enemy_bars(main.device.image)
        assert len(bars) == 1
        assert bars[0].w > 150

    @image('combat/enemy_cutin.webp')
    def test_skill_cutin(self, main: CombatState):
        # A skill cut-in covers the screen, its red cloth is not a bar
        assert enemy_bars(main.device.image) == []

    @image('combat/stall_28404.webp')
    def test_no_enemy(self, main: CombatState):
        assert enemy_bars(main.device.image) == []

    @image('combat/team_s1_start.webp')
    def test_world_hud(self, main: CombatState):
        assert enemy_bars(main.device.image) == []

    @image('combat/field_elite.webp')
    def test_field_elite(self, main: CombatState):
        # 钻山蜥 (Lv.35) in the field: elites have their bar at the top of the screen
        bars = enemy_bars(main.device.image)
        assert len(bars) == 1
        assert bars[0].y < 60 and bars[0].w > 250
        assert main.is_combo()
        assert main.is_hp_bar() and main.hp_ratio() == 1.

    @image('combat/field_aura.webp')
    def test_field_aura(self, main: CombatState):
        # The red aura at a 未知气息 marker: a red streak with sparks above, but no dark frame
        assert enemy_bars(main.device.image) == []

    @image('combat/field_loot.webp')
    def test_field_loot(self, main: CombatState):
        # 钻山蜥 beaten, its drops in toasts at the bottom left: nothing to fight
        assert enemy_bars(main.device.image) == []
        assert not main.is_combo()
