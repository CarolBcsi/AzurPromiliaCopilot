from alasio.base.timer import Timer
from alasio.logger import logger

from assets.combat.state.asset import (
    AUTO_COLLECT_CHECK,
    AUTO_COLLECT_CLOSE,
    COMBAT_APPROACH,
    COMBAT_STANDBY,
    COMBAT_AUTO_OFF,
    COMBAT_AUTO_ON,
    COMBAT_EXIT,
    COMBAT_GOAL,
    CUTSCENE_SKIP,
)
from tasks.base.ui import UI

# Virtual joystick at the bottom left of the dungeon HUD
JOYSTICK_CENTER = (200, 533)
JOYSTICK_RADIUS = 85
# Walks while native auto battle has nothing in reach: (dx, dy) of the joystick, seconds.
# An outward spiral from where the character stands, forward first: the next wave is usually ahead.
WALK_SPIRAL = [
    (0, -1, 3), (1, 0, 3), (0, 1, 4.5), (-1, 0, 4.5),
    (0, -1, 6), (1, 0, 6), (0, 1, 7.5), (-1, 0, 7.5),
    (0, -1, 9), (1, 0, 9),
]


class CombatState(UI):
    """
    The dungeon HUD while a fight runs: native auto battle and the walk to the arena.
    The HUD is drawn over the 3D scene, every check here is a luma template.
    """
    # Time the HUD has shown 前往调查 with auto battle on, see handle_combat_approach()
    _approach_timer = None
    _approach_holds = 0
    # Auto battle seen off for a while, see handle_combat_auto()
    _auto_off_timer = None

    def is_combat_executing(self):
        """
        Returns:
            bool: If on the dungeon HUD, from the walk to the arena until the chest
        """
        return self.appear(COMBAT_EXIT) and self.appear(COMBAT_GOAL)

    def is_combat_auto_on(self):
        """
        The gear left of the toggle only shows while native auto battle is on
        """
        return self.appear(COMBAT_AUTO_ON)

    def handle_combat_auto(self, interval=3):
        """
        Turn on native auto battle, the game remembers it between fights

        Pages:
            in: dungeon HUD

        Returns:
            bool: If clicked
        """
        if self._auto_off_timer is None:
            self._auto_off_timer = Timer(2.5, count=3)
        if self.is_combat_auto_on() or not self.appear(COMBAT_AUTO_OFF):
            self._auto_off_timer.clear()
            return False
        # The toggle also shows its off look for a moment when the last wave is cleared,
        # right before the chest popup, only act if it stays off
        if not self._auto_off_timer.started():
            self._auto_off_timer.start()
            return False
        if not self._auto_off_timer.reached():
            return False
        if self.appear(COMBAT_AUTO_OFF, interval=interval):
            logger.info('Native auto battle is off, turn it on')
            self.device.click(COMBAT_AUTO_OFF)
            self._auto_off_timer.clear()
            return True
        return False

    def handle_auto_collect_popup(self, interval=2):
        """
        The popup 自动托管领取原初之流宝箱 opens when the gear is tapped by mistake,
        e.g. a tap on the cutscene SKIP pill that lands after the cutscene ended.
        Close it without changing anything.

        Returns:
            bool: If clicked
        """
        if self.appear(AUTO_COLLECT_CHECK) and self.appear(AUTO_COLLECT_CLOSE, interval=interval):
            logger.info('Close the auto collect popup')
            self.device.click(AUTO_COLLECT_CLOSE)
            return True
        return False

    def is_combat_cutscene(self):
        """
        Boss entrance cutscene, it ends by itself
        """
        return self.appear(CUTSCENE_SKIP)

    def combat_approach_reset(self):
        self._approach_timer = Timer(15, count=6)
        self._approach_holds = 0

    def is_combat_waiting(self):
        """
        Native auto battle has nothing to fight: still walking to the arena (objective 前往调查),
        or standing by (banner 待机中) because the next wave is out of its reach.
        """
        return self.appear(COMBAT_APPROACH) or self.appear(COMBAT_STANDBY)

    def handle_combat_approach(self):
        """
        Native auto battle only fights what is in reach. When it keeps waiting, walk with the
        joystick in an outward spiral (forward, right, back, left, a little longer each time)
        until the next wave is in reach. Without this, a wave that spawned out of reach is never
        fought and the fight fails on its timer.

        Pages:
            in: dungeon HUD

        Returns:
            bool: If moved
        """
        if self._approach_timer is None:
            self.combat_approach_reset()
        if not self.is_combat_waiting() or not self.is_combat_auto_on():
            self._approach_timer.clear()
            return False
        if not self._approach_timer.started():
            self._approach_timer.start()
            return False
        if not self._approach_timer.reached():
            return False
        if self._approach_holds >= len(WALK_SPIRAL):
            return False

        dx, dy, duration = WALK_SPIRAL[self._approach_holds]
        self._approach_holds += 1
        logger.info(f'Native auto battle keeps waiting, walk ({dx}, {dy}) for {duration}s '
                    f'({self._approach_holds}/{len(WALK_SPIRAL)})')
        self.joystick_hold(dx=dx * JOYSTICK_RADIUS, dy=dy * JOYSTICK_RADIUS, duration=duration)
        # Look again soon after a walk, the banner changes as soon as a wave is in reach
        self._approach_timer = Timer(5, count=3).start()
        return True

    def joystick_hold(self, dx, dy, duration=2.0):
        """
        Hold the virtual joystick pushed by (dx, dy) for `duration` seconds

        Args:
            dx (int): Pixels to the right
            dy (int): Pixels down, negative is forward
            duration (float): Seconds
        """
        x, y = JOYSTICK_CENTER
        builder = self.device.touch
        builder.down(x, y).commit().wait(50)
        # Move in a few steps, a jump to the edge is not always taken as a drag
        for step in (0.3, 0.6, 1.0):
            builder.move(int(x + dx * step), int(y + dy * step)).commit().wait(30)
        builder.wait(int(duration * 1000))
        builder.up().commit()
        builder.send()
        self.device.stuck_record_clear()
