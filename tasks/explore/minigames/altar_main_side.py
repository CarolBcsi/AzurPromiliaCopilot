"""PL10202. Step out of the main pillar's footprint before turning toward its activation row."""
import math
import time

import cv2
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD
from module.base.lang import game_lang
from module.ocr.ocr import Ocr
from tasks.combat.identity import SKILL_BUTTON, button_glyph, skill_icons
from tasks.explore.minigames.altar_entry import _settled, _stair_view
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.camp_chest import _saddle_colour
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing

MAIN = (207.872, 278.272, 189.87)
SOUTH = (207.76, 277.68)
EAST = (209.54, 277.43)
ACTIVATE = (209.20, 277.63)
OCR_ALTAR_MAIN_ACTION = Ocr((730, 302, 995, 428), name='OCR_ALTAR_MAIN_ACTION')


def _south_skill(image, row):
    """Verify the entire skill glyph independently of the interaction strip above it."""
    if row.ocr_text.strip() != 'X' or not 0. <= row.score < .7:
        return None
    left, top, right, bottom = SKILL_BUTTON
    x1, y1, x2, y2 = row.box
    if not (left <= x1 < x2 <= right and top <= y1 < y2 <= bottom):
        return None
    icons = skill_icons()
    matches = sorted(icons.match(image, icons.templates).items(), key=lambda item: -item[1][0])
    if len(matches) < 2:
        return None
    hero, (score, lit) = matches[0]
    if not (score >= .80 and lit >= .65 and score - matches[1][1][0] >= .12):
        return None
    glyph = button_glyph(image)
    for template in icons.templates[hero]:
        h, w = template.shape
        _, confidence, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(glyph, template, cv2.TM_CCOEFF_NORMED))
        centre = left+x+w//2, top+y+h//2
        if (confidence >= max(.80, score-.01) and math.dist(centre, (895, 474)) <= 2.5
                and math.dist(centre, row.center) <= 5.):
            return None if OCR_ALTAR_MAIN_ACTION.detect_and_ocr(image) else hero
    return None


def _south_facing(fix, error):
    # 16:58:53–58. The character had turned toward the pillar but
    # still stood only .69 m from its centre. Eight reads had no row.
    return (error >= 120. or
            (math.dist(fix.position, (207.82, 277.58)) <= .09
             and .64 <= math.dist(fix.position, MAIN[:2]) <= .77
             and abs(angle_diff(fix.rotation, 339.)) <= 6.
             and abs(angle_diff(fix.camera, 158.)) <= 5. and 15. <= error <= 35.))


def _level(ui, walk, start, end, clearance):
    line = walk.line(start, end)
    if (line.water or line.steep or line.is_blocked or not ui.nav_flight_clear_of_gates(100000, start, end)):
        return False
    for point in (start, *_samples(start, end, .15)):
        y = _floor(walk.mesh, point)
        if (y is None or not abs(y - MAIN[2]) <= .35 or math.dist(point, MAIN[:2]) < clearance
                or ui.nav_gate_at(100000, point)):
            return False
    route = walk.mesh.route(start, end, heights=(_floor(walk.mesh, start), y), radius=.15)
    return route.status == 'mesh' and route.points == [end] and not hasattr(route.points[0], 'kind')


def _fix(ui, walk):
    from tasks.explore.minigames.altar import _active, _quiet_entrance

    image = ui.device.image
    if (getattr(image, 'shape', None) != (720, 1280, 3) or _active(ui) or ui.appear(GET_REWARD)
            or ui.is_world_dead() or ui.is_field_locked_on() or ui.is_fly_up_visible() or ui.joystick.is_down
            or _saddle_colour(image) != 'white' or not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1.):
        return None
    fix = ui.minimap.update(image, rotation=True)
    here = fix.position
    if (not fix.local or fix.plane != 100000 or here is None or fix.camera is None
            or not all(map(math.isfinite, (*here, fix.camera))) or not (fix.similarity >= .85 and fix.inlier >= .5)
            or ui.nav_gate_at(100000, here) or not _quiet_entrance(ui)):
        return None
    floor = _floor(walk.mesh, here)
    tracked = ui.nav_height_here(here)
    if (floor is None or not abs(floor - MAIN[2]) <= .35 or tracked is None or not abs(tracked - floor) <= .55
            or math.dist(here, MAIN[:2]) > 2.45):
        return None
    return fix


def _pair(ui, walk, phase):
    """Wait for the stationary character arrow. The camera alone stayed on the pillar after an overshoot."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(5., count=3)):
        stamp = time.monotonic()
        image = ui.device.image
        fix = _fix(ui, walk)
        if fix is None:
            return None
        p = fix.position
        if phase == 'south':
            if (math.dist(p, SOUTH) > .2 or not .48 <= math.dist(p, MAIN[:2]) <= .78
                    or abs(angle_diff(fix.camera, 156.)) > 12.):
                return None
        elif math.dist(p, EAST) > .55 and math.dist(p, ACTIVATE) > .45:
            previous = None
            continue
        if fix.rotation is None or not math.isfinite(fix.rotation):
            previous = None
            continue
        rows = OCR_MG_INTERACT.detect_and_ocr(image)
        if image is not ui.device.image or time.monotonic() - stamp > 1.:
            return None
        error = abs(angle_diff(bearing(p, MAIN), fix.rotation))
        skill = None
        if (phase == 'south' and len(rows) == 1 and len(rows[0].ocr_text.strip()) == 1
                and rows[0].score < .7 and math.dist(rows[0].center, (896, 472)) <= 5.
                and 55 <= rows[0].box[2] - rows[0].box[0] <= 68
                and 55 <= rows[0].box[3] - rows[0].box[1] <= 70):
            # At 15:20:59–15:21:02 the same lit button read as X on
            # successive views. Only a pair matching the same skill and
            # an empty action strip can permit the original lateral step.
            skill = _south_skill(image, rows[0])
            if image is not ui.device.image or time.monotonic() - stamp > 1.:
                return None
            if skill is None:
                previous = None
                continue
        if rows and skill is None:
            if (len(rows) != 1 or rows[0].ocr_text.strip() != '开启' or not rows[0].score >= .94
                    or math.dist(rows[0].center, (808, 364)) > 9.):
                return None
            if phase == 'south' or math.dist(p, ACTIVATE) > .55 or error > 30.:
                return None
            row = rows[0]
        else:
            if (phase == 'activate' or (phase == 'turn' and error < 120.)
                    or (phase == 'south' and not _south_facing(fix, error))):
                previous = None
                continue
            row = None
        view = _stair_view(image)
        if (previous and previous[6] == skill and 0. < stamp - previous[0] <= 1.8 and math.dist(p, previous[1]) <= .18
                and abs(angle_diff(fix.camera, previous[2])) <= 6.
                and abs(angle_diff(fix.rotation, previous[3])) <= 8. and _settled(previous[4], view)
                and ((row is None and previous[5] is None)
                     or (row and previous[5] and math.dist(row.center, previous[5]) <= 5.))):
            return fix, row
        previous = stamp, p, fix.camera, fix.rotation, view, row.center if row else None, skill
    return None


def open_from_south(ui, spec, position):
    """None keeps either existing working side unchanged. Never perform a child action here."""
    if (spec.id != 10202 or spec.plane != 100000 or spec.type != 14 or game_lang() != 'cn'
            or spec != minigame_spec(10202) or position != MAIN or not ui._has_nav_context()
            or ui.minimap.position is None or not math.dist(ui.minimap.position, SOUTH) <= .2):
        return None
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    for phase in ('south', 'turn', 'activate'):
        pair = _pair(ui, walk, phase)
        if not pair:
            return False
        fix, row = pair
        here = fix.position
        if row:
            logger.info(f'T14 pl=10202: confirmed activation on the east side at {here}')
            ui.device.click(row.button)
            ui._mg_settle(.85)
            return True
        # 15:21:05. A forward step from .6 m away went through the
        # centre. Go east first, then turn back toward the 22:12 stance.
        if phase == 'south':
            end = EAST
            travel = min(1.75, math.dist(here, end))
            clearance, coast = .45, travel + .35
        else:
            end = MAIN[:2]
            if not 1.6 <= math.dist(here, end) <= 2.25:
                return False
            travel = .18
            clearance, coast = 1., .6
        far = tuple(x + (y - x) * coast / math.dist(here, end) for x, y in zip(here, end))
        if not _level(ui, walk, here, far, clearance):
            return False
        direction = angle_diff(bearing(here, end), fix.camera + GotoController.CONE_OFFSET)
        logger.info(f'T14 pl=10202: {phase} at main pillar from {here}, step {travel:.2f}m')
        walk_pulse(ui.device, direction, round(1000 * travel / MotionModel.WALK_SPEED))
    return False
