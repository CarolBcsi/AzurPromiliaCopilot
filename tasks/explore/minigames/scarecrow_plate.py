"""Check weak wild nameplates and pause on two measured post-return flashes."""
import math
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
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


_FLASHES = {
    20396: ((315, 101), (597.23, 730.), (69., 111., 141.)),
    20395: ((262, 175), (418.14, 603.98), (45., 62., 40.)),
}


def _blank(image, plate, pid):
    """Require the actual flat blue/green patch, without white glyphs or a dark nameplate."""
    if (getattr(image, 'shape', None) != (720, 1280, 3) or pid not in _FLASHES
            or not .70 <= getattr(plate, 'similarity', 1.) <= .73 or not hasattr(plate, 'icon')):
        return False
    centre, _, colour = _FLASHES[pid]
    x, y = plate.icon
    if math.dist((x, y), centre) > 3.:
        return False
    core = image[y-10:y+11, x-10:x+11]
    # At (262,175) the leftmost 34px of the level search contain
    # the fixed white home icon. Keep the exposed part and all of the card.
    area = image[y-9:y+23, max(234, x-50):x+13]
    return (np.max(core.std(axis=(0, 1))) < 12. and np.max(area.std(axis=(0, 1))) < 24.
            and np.max(abs(core.mean(axis=(0, 1)) - colour)) <= 12.
            and not np.any(area.min(axis=2) > 144) and not np.any(core.min(axis=2) > 144))


def _live(ui, fix, deadline, anchor):
    from tasks.explore.minigames import scarecrow as sc

    image = ui.device.image
    if (time.monotonic() >= deadline or getattr(image, 'shape', None) != (720, 1280, 3)
            or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
            or not ui.appear(sc.MG_SUBMAP_CHALLENGE_CHECK, similarity=.75)
            or ui.is_mounted() or ui.is_flying() or ui.is_auto_fighting() or not ui.is_hp_bar()
            or not .45 < ui.hp_ratio() <= 1. or ui.field_special_kibo() is not None or sc._close_plate(image)
            or sc.boss_hp_ratio(image) is not None or sc.boss_active_layer_ratio(image) is not None
            or not fix.local or fix.plane != 101000 or fix.position is None
            or not all(map(math.isfinite, fix.position)) or not (fix.similarity >= .86 and fix.inlier >= .55)
            or math.dist(fix.position, anchor[:2]) > 6.6):
        return False
    return True


def wait_after_return(ui, spec, fix, anchor, deadline, returned_at, clock):
    """A weak hit permits waiting only. Require new, independent clean HUD readings before returning."""
    from tasks.explore.minigames import scarecrow as sc

    now = time.monotonic()
    if (game_lang() != 'cn' or spec.id not in _FLASHES or spec != minigame_spec(spec.id)
            or spec.type != 23 or spec.plane != 101000 or deadline is None or returned_at is None
            or not 0. <= now - returned_at <= .95 or not clock or not 0. <= now - clock[0] <= 5.
            or [spec.object_world_pos(o) for o in spec.objects_by_tag('dummy')] != [anchor]
            or not _live(ui, fix, deadline, anchor) or math.dist(fix.position, _FLASHES[spec.id][1]) > .65):
        return None
    image = ui.device.image
    plates = ui.field_kibo_plates()
    if len(plates) != 1 or not _blank(image, plates[0], spec.id):
        return None
    left = sc._remaining(ui)
    if (left is None or not 72. <= left <= 78. or not left < clock[1]
            or abs((now + left) - (clock[0] + clock[1])) > 2.):
        return None
    logger.info(f'T23 pl={spec.id}: waiting in place after an unconfirmed plate during return')
    sample = image[60:600:8, 150:1100:8].copy()
    health = ui.hp_ratio()
    previous = None
    last = now, left
    for _ in ui.loop(skip_first=False, timeout=Timer(3., count=3)):
        stamp = time.monotonic()
        current = ui.device.image
        if (stamp - now > 3. or stamp >= deadline or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
                or getattr(current, 'shape', ()) != (720, 1280, 3)):
            return None
        fresh = ui.minimap.update(current, rotation=False)
        if (not _live(ui, fresh, deadline, anchor) or ui.field_kibo_plates() or ui.hp_ratio() < health
                or math.dist(fix.position, fresh.position) > 4.5):
            return None
        view = current[60:600:8, 150:1100:8]
        if np.count_nonzero(cv2.absdiff(view, sample).max(axis=2) > 20) < 8:
            continue
        sample = view.copy()
        seconds = sc._remaining(ui)
        if (seconds is None or not 0 < seconds < last[1]
                or abs((stamp + seconds) - (last[0] + last[1])) > 1.
                or abs((stamp + seconds) - (clock[0] + clock[1])) > 2.):
            return None
        last = stamp, seconds
        if (previous and math.dist(previous, fresh.position) <= .4
                and time.monotonic() < min(deadline, now + 3.)):
            return last
        previous = fresh.position
    return None
