"""Check weak wild nameplates over the wheat and the meadow before the first 调查."""

import numpy as np

from tasks.kibo.plate import kibo_plates


def wheat_plate(image):
    # 08:21:32–40: Lv.51 小岩蹄 crossed (574,345) to (477,333).
    # The white card over yellow wheat scored .525–.747, including
    # .634 and .673 immediately before the investigation. Do not wait
    # for the next strong match or require a cyan rim to stop here.
    for plate in kibo_plates(image, area=(452, 300, 608, 372), similarity=.52):
        x, y = plate.icon
        # Wheat alone also scores .52–.60. All thirteen marked frames
        # had 15+ white core pixels and 7+ pale pixels in the level.
        # Either one is enough for the additional veto, even if faint.
        glyph = image[y-5:y+6, x-5:x+6]
        level = image[y-8:y+9, x-52:x-8]
        if (plate.similarity >= .70 or (glyph.min(axis=2) > 175).any()
                or (level.min(axis=2) > 175).any()):
            return True
    return False


def meadow_plate(image):
    """PL20393: the level-51 plate crossed the right meadow before the first 调查."""
    for plate in kibo_plates(image, area=(960, 208, 1082, 274), similarity=.6):
        x, y = plate.icon
        # 15:06:10-12: x=998/1019/1042 scored .686/.660/.711. Wheat
        # washed out the cyan ring, but the card and level remained visible.
        core = image[y-5:y+6, x-5:x+6]
        level = image[y-7:y+8, x-58:x-9]
        if (plate.similarity >= .70 or (np.count_nonzero(core.min(axis=2) > 165) >= 10
                                        and np.count_nonzero(level.min(axis=2) > 165) >= 8)):
            return True
    return False
