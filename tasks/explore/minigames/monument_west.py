"""Pass west of the moved tablet before PL20386's fourth push."""
import math
import time

from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec, solve_t13_monument_square
from tasks.explore.minigames.monument import OCR_MONUMENT_PROGRESS, _switch_leg
from tasks.explore.minigames.monument_corner import _steady
from tasks.map.resource.resource import angle_diff

# 03:17:16: the generic flank at (749.29,-149.64) was just .46m
# from the other tablet after its slide to (749.45,-150.08).
# At 19:29 the second corner (746.65,-152.4) released at (746.5,-153.03).
# That left 5.17 m and an extra mesh bend before the fourth stance.
# Balance the two legs at 3.88 m each, leaving room for the .9 m drift.
WEST_PATH = ((749.5, -154.9), (747.3, -151.7))
_WEST_STOP = (749.02, -153.93)


def _after_release(board, fix, release, stamp):
    """Recheck the observed coast after a successful arrival, without changing the corner tolerance."""
    from tasks.explore.minigames.runner import parse_progress_pair

    ui, spec = board.ui, board.spec
    image = ui.device.image
    here = fix.position
    if (getattr(image, 'shape', None) != (720, 1280, 3) or fix.camera is None
            or not abs(angle_diff(fix.camera, 343.)) <= 7. or not (fix.similarity >= .9 and fix.inlier >= .55)
            or not .8 <= math.dist(release, here) <= 1.25 or ui.appear(GET_REWARD) or ui.is_world_dead()
            or ui.is_combo() or ui.is_auto_fighting() or ui.is_field_locked_on() or ui.is_fly_up_visible()
            or not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1. or ui.joystick.is_down
            or enemy_bars(image) or _protected(ui) or _close_plate(image)
            or ui.nav_gate_at(spec.plane, here) or ui.nav_gate_at(spec.plane, release)):
        return None
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return None
    for point in (release, here):
        y = _floor(mesh, point)
        if y is None or not abs(y - 237.056) <= .35:
            return None
    if (not _switch_leg(ui, spec, release, here, 237.056, board.tablets)
            or parse_progress_pair(OCR_MONUMENT_PROGRESS.ocr_single_line(image)) != (1, 2)
            or image is not ui.device.image or time.monotonic() - stamp > 1.):
        return None
    return here, fix.camera, image[120:540:8, 240:1060:8].copy()


def _corner(board, origin, radius, release=None):
    ui = board.ui
    previous = stopped = None
    for _ in ui.loop(skip_first=False, timeout=5.):
        stamp = time.monotonic()
        if (not ui.is_in_main() or not board._active() or ui.appear(POPUP_CONFIRM)
                or ui.is_field_combat() or ui.is_mounted() or ui.is_flying()):
            return None
        fix = ui.minimap.update(ui.device.image, rotation=False)
        p = fix.position
        if (not fix.local or fix.plane != board.spec.plane or p is None or not all(map(math.isfinite, p))
                or not (fix.similarity >= .68 and fix.inlier >= .42)):
            previous = stopped = None
            continue
        if math.dist(p, origin) > radius:
            previous = None
            # At 21:07:34 the walk ended at (749.64,-154.74). It then
            # coasted 1.02 m to a stable floor, 2.82 m from corner two.
            if release is None or math.dist(p, _WEST_STOP) > .20:
                stopped = None
                continue
            current = _after_release(board, fix, release, stamp)
            if current is None:
                return None
            if stopped and 0. < stamp - stopped[0] <= 2. and _steady(stopped[1], current):
                logger.info(f'T13 pl=20386: verified western stop after release at {p}, progress 1/2')
                return p
            stopped = stamp, current
            continue
        stopped = None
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
    release = None
    for i, end in enumerate((*WEST_PATH, step['stand_pos'][:2])):
        # The arrow moved another .7m between the previous arrival and
        # the first steering frame. Check each segment from the new fix.
        here = _corner(board, origin, 1.65 if i == 0 else .9, release)
        if here is None or not _switch_leg(board.ui, spec, here, end, height, board.tablets):
            return False
        if i == len(WEST_PATH):
            return True
        logger.info(f'T13 pl=20386: pass west of the third slide from {here} to {end}')
        arrived = board._walk((*end, height), threshold=.65)
        release = None
        if i == 0 and arrived and board.solved == 1:
            actual = board.ui.minimap.position
            if (actual is not None and math.dist(actual, end) <= .35
                    and _switch_leg(board.ui, spec, here, actual, height, board.tablets)):
                release = actual
        origin = end
    return False
