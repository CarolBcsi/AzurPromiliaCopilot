import os

from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from module.config.config import Config

from tasks.combat.field import KIBO_AWAY_TRIES, KIBO_RING_CENTER, KIBO_RING_RADIUS, FieldCombat, ring_fill
from tests.sim import SimDevice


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


class SwitchClock:
    """Seconds since the last switch, for field_switch()"""

    def __init__(self, since):
        self.since = since
        self.resets = 0

    def current_time(self):
        return self.since

    def reset(self):
        self.resets += 1


class TestSwitch:
    @image('combat/team_s1_start.webp')
    def test_switch(self, main: FieldCombat):
        from tasks.combat.field import SWITCH_INTERVAL
        # The offline device keeps no record of repeated clicks
        main.device.click_record_remove = lambda button: None
        # Just switched: wait, whatever the HP
        main._field_switch = SwitchClock(1)
        assert not main.field_switch(0.1)
        # HP fine, or not on screen: the next member at its time only
        main._field_switch = SwitchClock(10)
        assert not main.field_switch(0.9)
        assert not main.field_switch(None)
        main._field_switch = SwitchClock(SWITCH_INTERVAL + 1)
        assert main.field_switch(None)
        # Low: at once
        main._field_switch = SwitchClock(10)
        assert main.field_switch(0.3)
        assert str(main.device.clicks[-1]) == 'TEAM_SIDE_TOP'
        assert main._field_switch.resets == 1


class TestRotation:
    @image('combat/team_s1_start.webp')
    def test_rotation(self, main: FieldCombat):
        # Side portraits are the other two in team order: top and bottom by turns, so the third member comes in
        from tasks.combat.field import SWITCH_INTERVAL
        main.device.click_record_remove = lambda button: None
        taps = []
        for _ in range(3):
            main._field_switch = SwitchClock(SWITCH_INTERVAL + 1)
            assert main.field_switch(0.9)
            taps.append(str(main.device.clicks[-1]))
        assert taps == ['TEAM_SIDE_TOP', 'TEAM_SIDE_BOTTOM', 'TEAM_SIDE_TOP']

    @image('combat/team_t00.webp')
    def test_low_takes_healthiest(self, main: FieldCombat):
        # The top member was swapped out a moment ago (no reading), the bottom one is at full HP
        main.device.click_record_remove = lambda button: None
        main._field_switch = SwitchClock(10)
        assert main.field_switch(0.2)
        assert str(main.device.clicks[-1]) == 'TEAM_SIDE_BOTTOM'


class TestFarBar:
    @image('combat/field_elite.webp')
    def test_top_bar_is_no_distance(self, main: FieldCombat):
        # An elite nearly beaten: its bar at the top is short, the elite is not far
        from tasks.combat.enemy import EnemyBar
        held = []
        main.joystick_hold = lambda dx, dy, duration=2.0: held.append((dx, dy))
        main.control_release = lambda: None
        assert not main.field_far_walk([EnemyBar(566, 47, 40, 8)])
        assert held == []
        # A thin floating bar high on the screen: a mob far away, walk toward it
        assert main.field_far_walk([EnemyBar(900, 200, 30, 2)])
        assert len(held) == 1 and held[0][0] > 0


class TestKiboGuard:
    """
    The owner's rule: a special kibo (异色 / 星彩 / 珍迹 / 特殊奇波) is never attacked. Field fights attack only what
    fights, run away from a kibo name plate next to a fight, and press nothing near a special kibo.
    """

    @image('kibo/plate_world_night.webp')
    def test_plate(self, main: FieldCombat):
        # A 嘟噜 Lv.9 at night on the world HUD: its plate is next to the character
        plates = main.field_kibo_plates()
        assert len(plates) == 1 and abs(plates[0].icon[0] - 517) <= 4

    @image('combat/abyss_hud_icon.webp')
    def test_hud_icon(self, main: FieldCombat):
        # A skill button of the HUD looks like the icon of a plate (0.71), it is no kibo
        assert main.field_kibo_plates() == []

    @image('combat/field_elite.webp')
    def test_elite(self, main: FieldCombat):
        # An elite in its fight: its bar at the top, no plate
        assert main.field_kibo_plates() == []

    @image('combat/abyss_kibo_enemies.webp')
    def test_kibo_enemies(self, main: FieldCombat):
        # 日渡尘影 IV before its fight: kibo enemies carry plates until they fight (dungeon fights have no guard)
        assert len(main.field_kibo_plates()) == 2


class Screens(SimDevice):
    """The same screen every time"""
    screenshot_cost = 1.

    def __init__(self, clock, frame):
        self.frame = frame
        super().__init__(clock)

    def render(self):
        return self.frame

    def screenshot_interval_set(self, interval=None):
        pass

    def stuck_record_clear(self):
        pass


def field(clock, frame, special=None):
    main = FieldCombat(config=Config('template', task='WorldFight'), device=Screens(clock, frame))
    main.device.click_record_remove = lambda button: None
    main.inputs = []
    main.joystick_hold = lambda dx, dy, duration=2.0: main.inputs.append(('hold', round(dx), round(dy)))
    main.field_attack = lambda taps=3: main.inputs.append(('attack', taps))
    main.field_tap = lambda button: main.inputs.append(('tap', str(button)))
    main.field_special_kibo = lambda: special
    # The controller of the fight by hand: its taps recorded, no frame thread, no record file
    main.control_tap = lambda button: main.inputs.append(
        ('attack', 1) if isinstance(button, tuple) else ('tap', str(button)))
    main.control_hold = lambda: main.inputs.append(('hold-attack',))
    main.control_release = lambda: None
    main._control_grab = lambda: None
    main._control_ungrab = lambda: None
    main._control_open_log = lambda: None
    return main


def frame(name):
    return image_load(os.path.join(os.path.dirname(__file__), '..', '..', 'collection', f'{name}.webp'))


class TestKiboFight:
    def test_kibo_only(self, clock):
        # A kibo grazing next to the character and nothing fighting: nothing is attacked, the look around walks
        main = field(clock, frame('kibo/plate_world_night'))
        assert main.field_fight(timeout=120) == 'none'
        assert main.inputs and all(kind == 'hold' for kind, *_ in main.inputs)

    def test_fight_next_to_kibo(self, clock):
        # The elite fights with a kibo plate next to the character (the plate of the night frame laid over the
        # elite frame): away from it, never a lock or an attack, then the fight is left
        screen = frame('combat/field_elite').copy()
        screen[300:400, 440:600] = frame('kibo/plate_world_night')[300:400, 440:600]
        main = field(clock, screen)
        assert main.field_kibo_plates()
        assert main.field_fight(timeout=120) == 'avoid'
        assert [kind for kind, *_ in main.inputs] == ['hold'] * KIBO_AWAY_TRIES
        # Away from a plate left of the middle: to the right and back
        assert all(dx > 0 and dy > 0 for _, dx, dy in main.inputs)

    def test_special_kibo(self, clock):
        # A special kibo known near: no input of the fight at all, straight back, then left
        main = field(clock, frame('combat/field_elite'), special=(310., -140.))
        assert main.field_fight(timeout=120) == 'avoid'
        assert [kind for kind, *_ in main.inputs] == ['hold'] * KIBO_AWAY_TRIES
        assert all(dx == 0 and dy > 0 for _, dx, dy in main.inputs)

    def test_elite(self, clock):
        # The elite alone: locked and attacked as before
        main = field(clock, frame('combat/field_elite'))
        main.field_fight(timeout=4)
        kinds = [kind for kind, *_ in main.inputs]
        assert ('tap', 'FIGHT_LOCKON') in main.inputs and 'attack' in kinds


class TestWorldGuard:
    def test_census(self, monkeypatch):
        # WorldFight asks the census of the big map for a special kibo within 40 m of its minimap fix, of the last day
        import time
        import tasks.combat.field as field_module
        from tasks.combat.field import FieldWorldGuard

        calls = []

        def near(config, plane, position, metres=40., since=0):
            calls.append((plane, position, metres, since))
            return ('special_kibo', 310., -140., 1_800_000_000) if position == (305., -141.) else None

        monkeypatch.setattr(field_module, 'special_kibo_near', near)
        guard = FieldWorldGuard()
        guard.config = 'template'
        guard.minimap = type('Minimap', (), {'plane': 100000, 'position': (305., -141.)})()
        assert guard.field_special_kibo()[0] == 'special_kibo'
        plane, position, metres, since = calls[-1]
        assert (plane, metres) == (100000, 40.)
        assert abs(since - (time.time() - 86400)) < 5
        # Far from it: nothing near
        guard.minimap.position = (100., 100.)
        assert guard.field_special_kibo() is None
        # No fix of the minimap: the census cannot tell
        guard.minimap.position = None
        assert guard.field_special_kibo() is None



class TestProvoke:
    def test_provoke_quest_enemy(self, clock):
        # A quest fight: enemies stand here and nothing fights yet, no kibo plate: lock on and attack to start it
        main = field(clock, frame('combat/team_s1_start'))
        main.field_fight(timeout=6, provoke=True)
        assert ('tap', 'FIGHT_LOCKON') in main.inputs
        assert any(kind == 'attack' for kind, *_ in main.inputs)

    def test_no_provoke_by_default(self, clock):
        main = field(clock, frame('combat/team_s1_start'))
        main.field_fight(timeout=6)
        assert all(kind == 'hold' for kind, *_ in main.inputs)

    def test_provoke_not_next_to_kibo(self, clock):
        # A quest fight, but a kibo plate in sight: it may be a wild kibo, nothing is provoked
        main = field(clock, frame('kibo/plate_world_night'))
        main.field_fight(timeout=12, provoke=True)
        assert all(kind == 'hold' for kind, *_ in main.inputs)

    def test_provoke_not_near_special(self, clock):
        # A special kibo near: nothing at all
        main = field(clock, frame('combat/team_s1_start'), special=(310., -140.))
        assert main.field_fight(timeout=12, provoke=True) == 'avoid'
        assert all(kind == 'hold' for kind, *_ in main.inputs)
