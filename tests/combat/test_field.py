from alasio.testing.screenshot import image

from tasks.combat.field import KIBO_RING_CENTER, KIBO_RING_RADIUS, FieldCombat, ring_fill


class TestFieldHud:
    @image('combat/team_s1_start.webp')
    def test_kibo_ready(self, main: FieldCombat):
        # World HUD, the ring around the kibo skill is full
        assert main.is_kibo_ready()

    @image('combat/team_t00.webp')
    def test_kibo_charging(self, main: FieldCombat):
        # A quarter of the ring lit, still charging
        fill = ring_fill(main.device.image, KIBO_RING_CENTER, KIBO_RING_RADIUS)
        assert 0.1 < fill < 0.5
        assert not main.is_kibo_ready()

    @image('combat/team_s1_start.webp')
    def test_world_idle(self, main: FieldCombat):
        # Native auto battle on, nothing in reach: not a fight for the walk
        assert main.is_auto_standby()
        assert not main.is_world_combat()


class TestCombo:
    @image('combat/field_combo.webp')
    def test_field_fight(self, main: FieldCombat):
        # 倚风林地, a Lv.14 creature provoked by the field fight: the COMBO counter is the sign,
        # its bar is too small at this distance
        assert main.is_combo()

    @image('combat/field_after.webp')
    def test_field_after(self, main: FieldCombat):
        # The creature is gone, loot toasts, the counter faded
        assert not main.is_combo()

    @image('combat/combo_dungeon.webp')
    def test_dungeon(self, main: FieldCombat):
        assert main.is_combo()

    @image('combat/team_s1_start.webp')
    def test_world_idle(self, main: FieldCombat):
        assert not main.is_combo()

    @image('combat/stall_28404.webp')
    def test_no_hits(self, main: FieldCombat):
        assert not main.is_combo()
