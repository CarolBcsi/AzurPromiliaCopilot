"""Hold a completed group transition briefly without upgrading its objective or starting another encounter."""
import math
import time

import cv2
import numpy as np
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.explore.minigames import stronghold
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.map.world.world import FAILED, SKIP


def _highlight(image):
    """PL20090 05:56:49: the gold flash reduces green minus red at the tick to 29–33."""
    red, green, blue = np.moveaxis(image[253:274, 35:207].astype(np.int16), 2, 0)
    gold = ((red > 135) & (green > 107) & (red - blue > 36) & (green - blue > 29)
            & (red - green > -40) & (red - green < 60))
    pale = (green > 174) & (green - red > 7) & (green - blue > 24)
    # The band must extend across the tick, text and count. Solid gold,
    # regular green and a single bright patch are all insufficient.
    return (gold[:, :18].mean() >= .4 and gold[:, 19:122].mean() >= .8 and gold[:, 129:].mean() >= .7
            and .3 <= pale[:, :18].mean() <= .75 and .15 <= pale[:, 19:122].mean() <= .45
            and 10 <= np.count_nonzero(pale[:, 129:]) <= 140)


class GlowWait:
    """One instance per visit. Only the original solver can validate a clear or claim treasure."""

    def __init__(self):
        self.pending = None
        self.until = None
        self.anchor = None
        self.quiet = None

    def observe(self, ui, spec, state, deadline, raw=()):
        """raw is the parsed counter pair from this frame after both HUD labels were verified."""
        if (spec.id not in (20090, 20322) or spec.plane != 101000 or spec.type != 29 or game_lang() != 'cn'
                or len(spec.objects_by_tag('monster')) != 3):
            return None
        image = ui.device.image
        now = time.monotonic()
        started = self.until is not None or self.pending is not None
        if self.until is not None and now >= min(deadline, self.until):
            return FAILED
        if state != (3, 0) and not (state is None and raw == (3, 0)):
            return FAILED if started else None
        if getattr(image, 'shape', None) != (720, 1280, 3):
            return FAILED
        green = state == (3, 0)
        if not green and (stronghold._checked(image, 263) or stronghold._checked(image, 291) or not _highlight(image)):
            return FAILED if started else None
        if boss_hp_ratio(image) is not None or boss_active_layer_ratio(image) is not None:
            return FAILED
        # A low enemy fill fell below enemy_bars in five consecutive
        # frames, even though the lock ring or COMBO was still active.
        engaged = stronghold._combat(ui) or ui.is_auto_fighting() is True or ui.is_field_locked_on(image) is True
        if green and not engaged and not started:
            return None
        if (now >= deadline or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
                or ui.is_mounted() or ui.is_flying()):
            return FAILED
        if _protected(ui) or _close_plate(image):
            return SKIP
        fix = ui.minimap.update(image, rotation=False)
        here = fix.position
        if (not fix.local or fix.plane != spec.plane or here is None or not all(map(math.isfinite, here))
                or not fix.similarity >= .68 or not fix.inlier >= .42 or math.dist(here, spec.pos[:2]) > spec.range
                or ui.nav_gate_at(spec.plane, here)):
            return FAILED
        sample = image[60:600:8, 240:1060:8]
        if self.until is None:
            stamp = now
            if self.pending is not None:
                stamp, pos, prior = self.pending
                if (now - stamp > 3. or math.dist(pos, here) > 3.
                        or np.count_nonzero(cv2.absdiff(sample, prior).max(axis=2) > 20) < 8):
                    return FAILED
            elif not green:
                # Never let a first candidate combine with unrelated HUD
                # misses to trigger a walk before the second observation.
                self.pending = now, here, sample.copy()
                return 'waiting'
            self.anchor = here
            self.until = min(deadline, stamp + 8.)
            self.pending = None
            logger.info(f'T29 pl={spec.id}: wait at {here} for the green group tick and quiet HUD')
        if (math.dist(here, self.anchor) > 3. or time.monotonic() >= self.until
                or not ui.nav_flight_clear_of_gates(spec.plane, self.anchor, here)):
            return FAILED
        if not green or engaged:
            self.quiet = None
            return 'waiting'
        if not stronghold._checked(image, 263) or stronghold._checked(image, 291):
            return FAILED
        previous, self.quiet = self.quiet, (here, sample.copy())
        if (previous and math.dist(previous[0], here) <= .35
                and np.count_nonzero(cv2.absdiff(sample, previous[1]).max(axis=2) > 20) >= 8):
            # Resume the normal consecutive-read checks on this real
            # green frame. A later threat restarts only the quiet pair.
            return None
        return 'waiting'
