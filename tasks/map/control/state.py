"""
What the character does, read from the world HUD: riding, its HP, and the checks that interrupt a walk.

The mount button at the bottom left shows a white kibo with an up arrow on foot and a yellow one with a down
arrow while riding. The village and the homestead have no mount button.

A fight in the field: native auto battle shows 自动战斗中 above the HP bar when something is in its reach (fight
track, COMBAT_FIGHTING), but while the joystick is held the banner reads 玩家接管中 whatever happens. So a walk
also watches the HP bar: HP going down while walking means something hits the character.
"""
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.combat.state.asset import COMBAT_FIGHTING
from module.base.button import ClickButton
from tasks.base.ui import UI
from tasks.combat.state import CombatState

# Mount button of the world HUD, tap to get on or off the riding kibo, and the area of its icon and ring
MOUNT_BUTTON = (68, 566)
MOUNT_AREA = (38, 536, 98, 596)
# Follower kibo button at the bottom right: a kibo head and an arrow, down while the follower walks with the
# character, up while it is put away. A tap toggles (probe 12-03: one tap away, the next back beside the
# character). The area of the arrow
FOLLOWER_BUTTON = (1204, 643)
FOLLOWER_ARROW = (1208, 613, 1230, 673)


def _count(image, area, condition):
    x1, y1, x2, y2 = area
    region = image[y1:y2, x1:x2].astype(int)
    return int(condition(region[:, :, 0], region[:, :, 1], region[:, :, 2]).sum())


class NavState(UI):
    # The walk hands over to handle_walk_combat() when HP dropped this much since the walk started
    HURT_DROP = 0.04
    # Below this HP a fight is not fled on foot, the walk stops and its caller decides (teleport away)
    FLEE_HP = 0.4
    # Seconds between two taps of the follower button
    FOLLOWER_INTERVAL = 1.

    def is_mounted(self):
        """
        Returns:
            bool: If riding: the saddle of the mount button is yellow, about 400 px (the scene behind gives 0-8)
        """
        yellow = _count(self.device.image, MOUNT_AREA,
                        lambda r, g, b: (r > 220) & (g > 180) & (b < 170) & (r - b > 60))
        return yellow >= 200

    def is_mount_available(self):
        """
        Returns:
            bool: If the HUD has a mount button: white saddle and ring on foot (530-585 px), yellow riding
        """
        if self.is_mounted():
            return True
        white = _count(self.device.image, MOUNT_AREA, lambda r, g, b: (r > 200) & (g > 200) & (b > 200))
        return white >= 400

    def follower_state(self):
        """
        Returns:
            str: 'out' while the follower kibo walks with the character, 'away' while put away,
                '' if the button can not be read (its summon animation, a bright scene behind)
        """
        x1, y1, x2, y2 = FOLLOWER_ARROW
        white = self.device.image[y1:y2, x1:x2].min(axis=2) > 200
        # The arrow alone is 176 px, the half it points to has 110 of them
        if not 120 <= int(white.sum()) <= 240:
            return ''
        half = (y2 - y1) // 2
        top, bottom = int(white[:half].sum()), int(white[half:].sum())
        if bottom > top + 20:
            return 'out'
        if top > bottom + 20:
            return 'away'
        return ''

    def follower_set(self, out):
        """
        Bring the follower kibo back or put it away, a field action of the HUD like the mount

        Args:
            out (bool): True to have it walk with the character

        Returns:
            bool: If the button shows the state
        """
        want = 'out' if out else 'away'
        logger.info(f'Follower set: {want}')
        button = ClickButton(
            (FOLLOWER_BUTTON[0] - 8, FOLLOWER_BUTTON[1] - 8, FOLLOWER_BUTTON[0] + 8, FOLLOWER_BUTTON[1] + 8),
            name='FOLLOWER_BUTTON')
        # The button takes a moment to show the new state (its summon animation hides it): a tap is repeated only
        # after FOLLOWER_INTERVAL, twice at most
        interval = Timer(self.FOLLOWER_INTERVAL)
        tapped = 0
        for _ in self.loop(timeout=5):
            state = self.follower_state()
            if state == want:
                return True
            if state and tapped < 2 and interval.reached():
                self.device.click(button)
                interval.reset()
                tapped += 1
        logger.warning(f'Follower set {want}: no change on the HUD')
        return False

    # HP of the member on the field, 0 to 1: the HP bar is the same on the world HUD as in a dungeon
    hp_ratio = CombatState.hp_ratio

    def is_field_combat(self):
        """
        A fight started in the field: 自动战斗中 of native auto battle. Override with the field combat of the fight
        track for more.

        Returns:
            bool:
        """
        return self.appear(COMBAT_FIGHTING)

    def handle_walk_combat(self):
        """
        Something fights the character during a walk. Override with the field combat of the fight track: fight, then
        return True to walk on. Until then the walk flees: it keeps running to its target while HP stays above
        FLEE_HP, else it stops and its caller decides (teleport away).

        Returns:
            bool: True to walk on, False to end the walk with 'combat'
        """
        hp = self.hp_ratio()
        if hp >= self.FLEE_HP:
            logger.info(f'Fight on the way, HP {hp:.2f}: keep running')
            return True
        logger.warning(f'Fight on the way, HP {hp:.2f}: stop the walk')
        return False

    def nav_interrupts(self):
        """
        Checks that end a walk, called every frame on the world HUD. The name of the one that fired is the
        result of the walk.

        Returns:
            list[callable]:
        """
        return []

    def nav_interrupted(self):
        """
        Returns:
            str: Name of the interrupt that fired, '' if none
        """
        for check in self.nav_interrupts():
            if check():
                logger.info(f'Walk interrupted: {check.__name__}')
                return check.__name__
        return ''
