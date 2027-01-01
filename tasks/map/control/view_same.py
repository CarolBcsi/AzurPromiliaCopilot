"""
Did a drag turn the view at all? The view cone of the minimap tells it only to the sides, and not everywhere.
"""
import cv2
import numpy as np

# The scene of two pictures is the same view from this similarity on, on both sides of her figure: .92 to .99 for the
# same view with grass and birds that move, .22 to .61 for one turned up or down, .50 after a landing whose camera had
# not come to rest
VIEW_SAME = .8
VIEW_PATCHES = ((330, 170, 600, 560), (730, 170, 900, 560))
# Grey levels a patch varies by, without the shade from top to bottom and from side to side. A sky without clouds has
# less and looks alike before and after every drag; the plainest patch of 16 real views had 3.4
VIEW_PLAIN = 1.


def is_view_same(before, after):
    """
    Args:
        before, after (np.ndarray): Screenshots, RGB

    Returns:
        bool | None: If both show the same scene, a few pixels off at most. None if they show nothing to tell it by
    """
    before, after = (
        cv2.GaussianBlur(cv2.resize(cv2.cvtColor(image, cv2.COLOR_RGB2GRAY), (320, 180), interpolation=cv2.INTER_AREA),
                         (0, 0), 1.2) for image in (before, after))
    plain = False
    for patch in VIEW_PATCHES:
        x1, y1, x2, y2 = (v // 4 for v in patch)
        near = after[y1 - 3:y2 + 3, x1 - 3:x2 + 3]
        if _is_plain(before[y1:y2, x1:x2]):
            plain = True
        elif cv2.minMaxLoc(cv2.matchTemplate(near, before[y1:y2, x1:x2], cv2.TM_CCOEFF_NORMED))[1] < VIEW_SAME:
            return False
    return None if plain else True


def _is_plain(patch):
    """
    Returns:
        bool: If nothing is in it but an even shade
    """
    patch = patch.astype(float)
    return (patch - patch.mean(0) - patch.mean(1)[:, None] + patch.mean()).std() < VIEW_PLAIN


# Is she held in the air? 20 px blocks of the halved picture beside her and the mount, without minimap, quest lines,
# squad and buttons. JP 01-01, seven climbs of 20 s: held under the claw of a node 88 to 100% of the blocks rest, rising
# 0 to 15% do, 45% with nothing but far mountains left in view
REST_BLOCK = 20
REST_AREAS = ((60, 180, 220, 320), (420, 60, 500, 320), (500, 260, 580, 320))
REST_LEVELS = 1.
REST_TEXTURE = 6.
REST_SHARE = .8
REST_COUNT = 20


def is_scene_resting(before, after):
    """
    Whether the scene around her stands still to the pixel, what it never does while she rises or flies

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
