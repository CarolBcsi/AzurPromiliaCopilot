"""
What the character does, read from the world HUD: riding, and the checks that interrupt a walk.

The mount button at the bottom left shows a white kibo with an up arrow on foot and a yellow one with a down
arrow while riding. The village and the homestead have no mount button.
"""
from alasio.logger import logger

from tasks.base.ui import UI

# Mount button of the world HUD, tap to get on or off the riding kibo
MOUNT_BUTTON = (68, 566)
MOUNT_AREA = (48, 546, 88, 586)


def _count(image, area, condition):
    x1, y1, x2, y2 = area
    region = image[y1:y2, x1:x2].astype(int)
    return int(condition(region[:, :, 0], region[:, :, 1], region[:, :, 2]).sum())


class NavState(UI):
    def is_mounted(self):
        """
        Returns:
            bool: If riding: the mount button is yellow
        """
        yellow = _count(self.device.image, MOUNT_AREA, lambda r, g, b: (r > 200) & (g > 150) & (b < 120))
        return yellow >= 10

    def is_mount_available(self):
        """
        Returns:
            bool: If the HUD has a mount button, white on foot or yellow riding
        """
        if self.is_mounted():
            return True
        white = _count(self.device.image, MOUNT_AREA, lambda r, g, b: (r > 200) & (g > 200) & (b > 200))
        return white >= 150

    def is_field_combat(self):
        """
        A fight started in the field: override with the field combat of the fight track.

        Returns:
            bool:
        """
        return False

    def nav_interrupts(self):
        """
        Checks that end a walk, called every frame on the world HUD. The name of the one that fired is the
        result of the walk.

        Returns:
            list[callable]:
        """
        return [self.is_field_combat]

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
