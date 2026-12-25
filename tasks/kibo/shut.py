from alasio.logger import logger

from module.base.frames import save_frame

FIGHT = 'fight'
RIDING = 'riding'
UNSEEN = 'unseen'
# HP lost while the button was tapped: something hits her, also from behind the camera (live 12-25 10:43: 44 % to 38 %)
HP_LOST = 0.03
# A sign on one frame alone may be an effect
SIGN_FRAMES = 2
# Frames kept in one run of a task
KEEP_FRAMES = 10


class StarlinkShut:
    """
    What the screen shows while the star-link button is tapped and the mode does not open. The game says nothing: no
    toast, and the button looks as ever, in a fight too (four frames of 12-25 05:24 and 10:43).
    A fight as such does not shut it: a boss being fought is thrown at every day. Single taps go unheard. Counted did 8
    of 28 with an HP bar on screen, 89 of 141 at a boss, 285 of 358 else (logs of December). On the three frames known
    of it she had a foot off the ground, hit, or swaying next to a big kibo.
    """

    def __init__(self):
        # sign -> frames that show it
        self.signs = {}
        self.frames = 0
        self.hp = []
        # The last frame with a sign, the last one if none has any
        self.image = None

    def look(self, image, signs=(), hp=None):
        """
        Args:
            image (np.ndarray):
            signs (iterable[str]): RIDING, anything else is a sign of a fight
            hp (float | None): HP of the member on the field, None if it does not show
        """
        self.frames += 1
        for sign in signs:
            self.signs[sign] = self.signs.get(sign, 0) + 1
        if signs or not self.signs:
            self.image = image
        if hp is not None:
            self.hp.append(hp)

    @property
    def hp_lost(self):
        """
        Returns:
            float: From the lowest of the first readings to the highest of the last ones: an effect over the bar reads
                low for a frame or two
        """
        count = min(3, len(self.hp) // 2)
        return max(0., min(self.hp[:count]) - max(self.hp[-count:])) if count else 0.

    @property
    def reason(self):
        """
        Returns:
            str: FIGHT, RIDING or UNSEEN. The last one is a fight as well, as far as is known: the menus stay shut the
                same way with nothing of it on screen, see FieldCombat.field_leave_combat()
        """
        seen = {sign for sign, frames in self.signs.items() if frames >= SIGN_FRAMES}
        if seen - {RIDING} or self.hp_lost >= HP_LOST:
            return FIGHT
        return RIDING if seen else UNSEEN

    def __str__(self):
        text = [self.reason]
        text += [f'{sign} on {frames} of {self.frames} frames' for sign, frames in sorted(self.signs.items())]
        if self.hp:
            text.append(f'HP {self.hp[0]:.0%} to {self.hp[-1]:.0%}')
        return ', '.join(text)

    def keep(self):
        """
        Returns:
            str: The frame in log/bug, '' if there is none
        """
        return self._keep(self.image, f'starlink_shut_{self.reason}')

    def keep_tap(self, image):
        """
        Args:
            image (np.ndarray): After a tap without an answer

        Returns:
            str: As for keep()
        """
        return self._keep(image, 'starlink_ignored')

    @staticmethod
    def _keep(image, name):
        if image is None:
            return ''
        file = save_frame(image, 'bug', name, quick=True)
        if file:
            logger.info(f'Kept: {file}')
        return file
