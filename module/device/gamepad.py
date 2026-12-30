"""
Controller mode of the game: after one key of a gamepad (a pad at the emulator, or one it presents by itself) the game
draws hints for a pad instead of its touch layout, until the next touch. On the world HUD the skill buttons stand
elsewhere and the slot numbers at the side portraits become D-pad signs, on the pages the X and the return arrow at the
upper-right are gone (#65, JP 12-30). One tap brings the touch layout back, 0.5 to 2.5 s later.

The keys are opaque white discs with a coloured letter, the same on every background, so they are told by their colours.
"""
import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.button import ClickButton

# Middle of the keys of the skill cluster on the world HUD, and the colour of their letters (R, G, B)
WORLD_KEYS = (
    ((977, 534), (200, 145, 20)),   # Y
    ((956, 553), (25, 135, 210)),   # X
    ((995, 553), (205, 90, 100)),   # B
    ((976, 572), (70, 175, 60)),    # A
)
# B at the bottom right of a page: B 戻る. The second place is that of a page with a bar of tabs below it. The map has
# its B further left on purpose not listed: a tap opens the panel of the markers there
PAGE_KEYS = (
    ((1203, 702), (205, 90, 100)),
    ((1203, 629), (205, 90, 100)),
)
KEY_RADIUS = 6
# One key alone is told by the shape of its letter too, round the middle of the page keys
LETTER_B = np.array([[pixel == '#' for pixel in row] for row in (
    '..#####......',
    '..#...##.....',
    '..#....#.....',
    '..#....#.....',
    '..#...##.....',
    '..#####......',
    '..#...##.....',
    '..#....##....',
    '..#....##....',
    '..#....##....',
    '..######.....',
    '.............',
    '.............',
)], dtype=np.float32)
LETTER_SIMILARITY = 0.8
# Of the 13 x 13 px of a key: white pixels at least, and pixels of the letter from ... to
KEY_WHITE = 85
KEY_LETTER = (8, 70)


def is_key(image, key):
    """
    Args:
        image (np.ndarray): RGB screenshot
        key: Of WORLD_KEYS or PAGE_KEYS

    Returns:
        bool: If the hint for this key is drawn there
    """
    (x, y), color = key
    part = image[y - KEY_RADIUS:y + KEY_RADIUS + 1, x - KEY_RADIUS:x + KEY_RADIUS + 1].reshape(-1, 3).astype(np.float32)
    if np.count_nonzero(part.min(axis=1) > 200) < KEY_WHITE:
        return False
    # The colour without its brightness: the edges of a letter are mixed with the white round it
    color = np.array(color, dtype=np.float32)
    color -= color.mean()
    part -= part.mean(axis=1, keepdims=True)
    size = np.linalg.norm(part, axis=1)
    letter = np.count_nonzero((size > 35) & (part @ color > .93 * size * np.linalg.norm(color)))
    return KEY_LETTER[0] <= letter <= KEY_LETTER[1]


def is_letter_b(image, key):
    """
    Returns:
        bool: If the letter on the key is a B, up to a pixel beside its place
    """
    (x, y), _ = key
    r = KEY_RADIUS + 1
    # Red letter on white: darkest in green
    area = 255 - image[y - r:y + r + 1, x - r:x + r + 1, 1]
    result = cv2.matchTemplate(area.astype(np.float32), LETTER_B, cv2.TM_CCOEFF_NORMED)
    return float(result.max()) >= LETTER_SIMILARITY


def is_world_pad(image):
    """
    Returns:
        bool: If the world HUD is drawn for a gamepad
    """
    return all(is_key(image, key) for key in WORLD_KEYS)


def is_page_pad(image):
    """
    Returns:
        bool: If a page is drawn for a gamepad
    """
    return any(is_key(image, key) and is_letter_b(image, key) for key in PAGE_KEYS)


# The corner has nothing to press on the world HUD and on the pages of PAGE_KEYS. Over a dialog it is a tap beside it,
# in a dialogue the next line, and on the map a new marker: those are not tapped, their buttons are found as they are
GAMEPAD_CORNER = ClickButton((2, 2, 6, 6), name='GAMEPAD_CORNER')
# Seconds the hints stay before the tap. A tap of the task on a page brings the touch layout back as well, so a page is
# only helped when nothing else happens
WORLD_WAIT = 0.4
PAGE_WAIT = 3
# Seconds between two taps, the layout takes about one to change
TAP_INTERVAL = 2
# Taps in one run after which the pad is named as something to disconnect
TAPS_MANY = 10


class GamepadMixin:
    """
    Brings the touch layout back, on every screenshot of every loop. A pad that never rests (JP 12-30: a key every
    second) takes it away again and again, the touch layout holds about half of the time then.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._gamepad_world = Timer(WORLD_WAIT, count=1)
        self._gamepad_page = Timer(PAGE_WAIT, count=2)
        self._gamepad_interval = Timer(TAP_INTERVAL)
        self._gamepad_taps = 0

    def handle_gamepad(self, image):
        """
        Args:
            image (np.ndarray): The new screenshot

        Returns:
            bool: If tapped
        """
        if is_world_pad(image):
            wait, other = self._gamepad_world, self._gamepad_page
        elif is_page_pad(image):
            wait, other = self._gamepad_page, self._gamepad_world
        else:
            self._gamepad_world.clear()
            self._gamepad_page.clear()
            return False
        other.clear()
        # A finger is down: the game takes no key of a pad meanwhile, and a second finger may be in its way
        if not wait.start().reached() or self.touch_contacts or not self._gamepad_interval.reached():
            return False
        self._gamepad_taps += 1
        if self._gamepad_taps == 1:
            logger.warning('The game shows gamepad hints (手柄按键提示), tap to get its touch layout back')
        elif self._gamepad_taps == TAPS_MANY:
            logger.warning('The gamepad hints keep coming back: disconnect the gamepad, or turn it off in the emulator '
                           '(手柄按键提示反复出现, 请断开手柄或在模拟器里关闭手柄)')
        self.click(GAMEPAD_CORNER, control_check=False)
        self._gamepad_interval.reset()
        wait.clear()
        return True
