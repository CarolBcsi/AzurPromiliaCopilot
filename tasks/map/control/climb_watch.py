"""
Does a climb in the air go up at all? Told by the pictures alone: the game tells no height.
"""
import cv2
import numpy as np

# Inside and outside the left edge of the button that goes up, where nothing is drawn on it. It lets 62% of the scene
# through, its own colour is blue while the finger is on it and dark grey without: what is left of (blue - red) is 28 to
# 60 and -20 to 20. 1282 pictures of both servers, sky, sea and night among them, in between only while it fades
BUTTON_INSIDE = np.s_[372:424, 1024:1031]
BUTTON_OUTSIDE = np.s_[372:424, 1010:1017]
BUTTON_THROUGH = .62
BUTTON_LIT = 28.
BUTTON_DARK = 14.


def is_fly_up_lit(image):
    """
    Args:
        image (np.ndarray): Screenshot in flight, RGB

    Returns:
        bool | None: If the game has a finger on the button that goes up. None while it fades
    """
    inside, outside = (image[area][..., 2].mean(1) - image[area][..., 0].mean(1)
                       for area in (BUTTON_INSIDE, BUTTON_OUTSIDE))
    tint = np.median(inside - BUTTON_THROUGH * outside)
    return True if tint >= BUTTON_LIT else False if tint <= BUTTON_DARK else None


# Her mount beats its wings all the time: grey levels its area changes by between two pictures, 17 at least, and 0 when
# the same picture came twice
MOUNT_BODY = np.s_[120:520, 460:820]
MOUNT_ALIVE = 4.


def is_picture_fresh(before, after):
    """
    Returns:
        bool: If the second picture was taken after the first one, in the game as well
    """
    return cv2.absdiff(before[MOUNT_BODY], after[MOUNT_BODY]).mean() >= MOUNT_ALIVE


# The speed she asks of her mount, green digits above its food bar: three of them while she flies, rises or pushes
# against a rock, a single 0 while she hovers or is as high as she may fly. The first digit and the others
SPEED_COLOUR = 72, 208, 156
SPEED_FIRST = np.s_[518:536, 546:558]
SPEED_OTHERS = np.s_[518:536, 559:582]
SPEED_NEAR = 40
SPEED_PIXELS = 10


def is_speed_shown(image):
    """
    Args:
        image (np.ndarray): Screenshot in flight, RGB

    Returns:
        bool | None: If she pushes on, False with a 0 there, None if neither can be read
    """
    first, others = (int((cv2.absdiff(image[area], np.full_like(image[area], SPEED_COLOUR)).max(2)
                          <= SPEED_NEAR).sum()) for area in (SPEED_FIRST, SPEED_OTHERS))
    if others >= SPEED_PIXELS:
        return True
    return False if first >= SPEED_PIXELS and others < SPEED_PIXELS // 2 else None


# 20 px blocks of the halved picture beside her and the mount, without minimap, quest lines, squad and buttons. JP
# 01-01 under the floating island of 迹影崖谷: a third to three quarters of the blocks that show anything rest, over the
# others the mount beats its wings. Of 740 looks at a climb or a flight 6 had a quarter, never two in a row
REST_BLOCK = 20
REST_AREAS = ((60, 180, 220, 320), (420, 60, 500, 320), (500, 260, 580, 320))
REST_LEVELS = 1.
REST_TEXTURE = 1.5
REST_SHARE = .25
REST_COUNT = 20


def is_scene_resting(before, after):
    """
    Whether the scene around her stands still to the pixel, what it does not while she rises or flies

    Args:
        before, after (np.ndarray): Screenshots half a second apart or more, RGB

    Returns:
        bool: False as well with too little in view to tell it by
    """
    before, after = (
        cv2.GaussianBlur(cv2.resize(cv2.cvtColor(image, cv2.COLOR_RGB2GRAY), (640, 360), interpolation=cv2.INTER_AREA),
                         (0, 0), .8).astype(np.float32) for image in (before, after))
    seen = rest = 0
    for x1, y1, x2, y2 in REST_AREAS:
        for y in range(y1, y2, REST_BLOCK):
            for x in range(x1, x2, REST_BLOCK):
                block = np.s_[y:y + REST_BLOCK, x:x + REST_BLOCK]
                if after[block].std() >= REST_TEXTURE:
                    seen += 1
                    rest += int(np.abs(after[block] - before[block]).mean() <= REST_LEVELS)
    return seen >= REST_COUNT and rest >= REST_SHARE * seen


class ClimbWatch:
    """
    Looks at a climb twice a second. A look counts with a fresh picture and the button lit only. JP 01-01 15:48: the
    picture stood still for 5.5 s, the game with it, and was taken for a rock overhead; then the button was dark twice,
    she hovered, and that was a rock as well. The climb was 7 s short and ended in a cliff.
    """
    INTERVAL = .5
    # Looks in a row that show her held, and those with a dark button before it is pressed again
    HELD_LOOKS = 4
    DARK_LOOKS = 2
    # Most seconds one climb gets longer by, for what was not climbed
    LOST_MAX = 10.

    # Above so many seconds a picture is too old to tell anything of the climb
    LATE_MAX = 5.

    def __init__(self, image, now, aside=True, streamed=False):
        """
        Args:
            image (np.ndarray): Screenshot before the button is pressed, RGB
            now (float):
            aside (bool): She can step aside when something holds her down
            streamed (bool): The pictures come over the net: when they stand still the stream does, and the game flies
                on. Its PNG of the page brings the last picture again as one of now, so their time does not tell
        """
        self.image = image
        self.time = self.pressed = now
        self.aside, self.streamed = aside, streamed
        self.rests = self.darks = 0
        # Seconds without a climb: the game stood still or had no finger on the button
        self.lost = 0.

    def look(self, image, now, late=0.):
        """
        Args:
            image (np.ndarray): Screenshot in flight, RGB
            now (float):
            late (float): Seconds the picture is behind the game, where the device tells

        Returns:
            str: 'held' when something above her holds her down, 'dark' when the button is to be pressed again, or ''
        """
        seconds = now - self.time
        if seconds < self.INTERVAL or image is self.image:
            return ''
        before, self.image, self.time = self.image, image, now
        if late >= self.LATE_MAX:
            self.rests = self.darks = 0
            return ''
        if not is_picture_fresh(before, image):
            if not self.streamed:
                self._lose(seconds)
            return ''
        lit = is_fly_up_lit(image)
        if lit is False:
            self.rests = 0
            self._lose(seconds)
            # A picture of before the press tells nothing of it
            self.darks += now - late - self.pressed >= self.INTERVAL
            if self.darks >= self.DARK_LOOKS:
                self.darks, self.pressed = 0, now
                return 'dark'
        elif lit:
            self.darks = 0
            # Pushing on and not moving is a rock, a 0 there only the height she may fly to
            self.rests = self.rests + 1 if is_speed_shown(image) and is_scene_resting(before, image) else 0
            if self.rests >= self.HELD_LOOKS and self.aside:
                return 'held'
        return ''

    def _lose(self, seconds):
        self.lost = min(self.lost + seconds, self.LOST_MAX)
