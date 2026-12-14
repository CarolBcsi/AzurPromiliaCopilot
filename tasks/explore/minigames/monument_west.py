"""Pass west of the moved tablet before PL20386's fourth push."""
import math

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec, solve_t13_monument_square
from tasks.explore.minigames.monument import _switch_leg

# 03:17:16: the generic flank at (749.29,-149.64) was just .46m
# from the other tablet after its slide to (749.45,-150.08).
# At 19:29 the second corner (746.65,-152.4) released at (746.5,-153.03).
# That left 5.17 m and an extra mesh bend before the fourth stance.
# Balance the two legs at 3.88 m each, leaving room for the .9 m drift.
WEST_PATH = ((749.5, -154.9), (747.3, -151.7))


def _corner(board, origin, radius):
    ui = board.ui
    previous = None
    for _ in ui.loop(skip_first=False, timeout=5.):
        if (not ui.is_in_main() or not board._active() or ui.appear(POPUP_CONFIRM)
                or ui.is_field_combat() or ui.is_mounted() or ui.is_flying()):
            return None
        fix = ui.minimap.update(ui.device.image, rotation=False)
        p = fix.position
        if (not fix.local or fix.plane != board.spec.plane or p is None or not all(map(math.isfinite, p))
                or not (fix.similarity >= .68 and fix.inlier >= .42) or math.dist(p, origin) > radius):
            previous = None
            continue
        if previous is not None and math.dist(previous, p) <= .3:
            return p
        previous = p
    return None


def approach_fourth(board, step):
    """Only align the approach. The board independently verifies the stance, prompt and slide."""
    spec = board.spec
    if (spec.id != 20386 or spec.plane != 101000 or spec.type != 13 or game_lang() != 'cn'
            or spec != minigame_spec(20386)):
        return None
    plan = solve_t13_monument_square(spec)
    if not plan or len(plan) != 5 or step != plan[3]:
        return None
    moved = plan[2]['to_pos']
    if (moved != (749.452, -150.078, 237.056) or step['box_pos'] != (748.415, -147.263, 237.056)
            or len(board.tablets) != 2 or set(board.tablets) != {moved, step['box_pos']}
            or board.raised or not board.ui._has_nav_context()):
        return False
    origin = plan[2]['stand_pos'][:2]
    height = step['stand_pos'][2]
    for i, end in enumerate((*WEST_PATH, step['stand_pos'][:2])):
        # The arrow moved another .7m between the previous arrival and
        # the first steering frame. Check each segment from the new fix.
        here = _corner(board, origin, 1.65 if i == 0 else .9)
        if here is None or not _switch_leg(board.ui, spec, here, end, height, board.tablets):
            return False
        if i == len(WEST_PATH):
            return True
        logger.info(f'T13 pl=20386: pass west of the third slide from {here} to {end}')
        board._walk((*end, height), threshold=.65)
        origin = end
    return False
