"""
What the character does, read from the world HUD: riding, its HP, and the checks that interrupt a walk.

The mount button at the bottom left shows a white kibo with an up arrow on foot and a yellow one with a down
arrow while riding. The village and the homestead have no mount button.

A fight in the field: native auto battle shows 自动战斗中 above the HP bar when something is in its reach (fight
track, COMBAT_FIGHTING), but while the joystick is held the banner reads 玩家接管中 whatever happens. So a walk
also watches the HP bar: HP going down while walking means something hits the character.
"""
import numpy as np

from alasio.logger import logger

from tasks.base.ui import UI

# Mount button of the world HUD, tap to get on or off the riding kibo, and the area of its icon and ring
MOUNT_BUTTON = (68, 566)
MOUNT_AREA = (38, 536, 98, 596)
# HP bar of the world HUD, the white fill grows from the left
HP_BAR = (501, 652, 767, 657)


def _count(image, area, condition):
    x1, y1, x2, y2 = area
    region = image[y1:y2, x1:x2].astype(int)
    return int(condition(region[:, :, 0], region[:, :, 1], region[:, :, 2]).sum())


class NavState(UI):
    # The walk hands over to handle_walk_combat() when HP dropped this much since the walk started
    HURT_DROP = 0.04
    # Below this HP a fight is not fled on foot, the walk stops and its caller decides (teleport away)
    FLEE_HP = 0.4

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

    def hp_fill(self):
        """
        Returns:
            float: Share of the HP bar that is filled, read from the right: the HP text drawn in its middle does
                not matter above 2/3. About 0.98 at full HP
        """
        x1, y1, x2, y2 = HP_BAR
        band = self.device.image[y1:y2, x1:x2]
        filled = (band.min(axis=2) >= 200).sum(axis=0) >= 3
        columns = np.nonzero(filled)[0]
        if not len(columns):
            return 0.
        return float((columns.max() + 1) / (x2 - x1))

    def is_field_combat(self):
        """
        A fight started in the field: 自动战斗中 of native auto battle. Override with the field combat of the fight
        track for more.

        Returns:
            bool:
        """
        try:
            from assets.combat.state.asset import COMBAT_FIGHTING
        except ImportError:
            return False
        return self.appear(COMBAT_FIGHTING)

    def handle_walk_combat(self):
        """
        Something fights the character during a walk. Override with the field combat of the fight track: fight, then
        return True to walk on. Until then the walk flees: it keeps running to its target while HP stays above
        FLEE_HP, else it stops and its caller decides (teleport away).

        Returns:
            bool: True to walk on, False to end the walk with 'combat'
        """
        hp = self.hp_fill()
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
