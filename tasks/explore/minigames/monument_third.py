"""Reacquire PL20386's third push after coasting out of range at the southern edge."""
import math
import time

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD
from assets.explore.nest_pin.asset import MG_NEST_DISTANCE_STAR
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.data import minigame_spec, solve_t13_monument_square
from tasks.explore.minigames.monument import OCR_MONUMENT_PROGRESS, PUSH, _switch_leg, push_aligned
from tasks.explore.minigames.monument_corner import _observation, _steady
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing

_STOP = (752.40, -158.02)
_END = (752.05, -157.16)


def _pin(image, row):
    """The 1215m waypoint is above the interaction strip, with a star 33 px higher."""
    x, y = row.center
    if (row.ocr_text not in ('1215m', '1214m') or not row.score >= .98
            or math.dist((x, y), (897, 266)) > 6.):
        return False
    template = get_button(MG_NEST_DISTANCE_STAR).templates[0]
    star = template.match_template(image, search=(x-20, y-54, x+20, y-14), similarity=.91)
    return bool(star and math.dist(star.area.center(), (x, y-33)) <= 3.
                and template.match_template_white(image, search=star.area, threshold=195, similarity=.72))


def _read(board, step, start):
    from tasks.explore.minigames.runner import OCR_MG_INTERACT, parse_progress_pair

    ui, box = board.ui, step['box_pos']
    image = ui.device.image
    observation = _observation(board, box)
    if (not observation or ui.is_field_locked_on() or ui.is_world_dead() or ui.appear(GET_REWARD)
            or ui.joystick.is_down or not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1.):
        return None
    here, camera, _ = observation
    aim = bearing(box, step['to_pos'])
    if (abs(angle_diff(camera, aim)) > 8. or abs(angle_diff(bearing(here, box), aim)) > 12.
            or math.dist(here, _STOP) > (1.1 if start else .14)):
        return None
    distance = math.dist(here, box[:2])
    if start:
        if (not 1.4 <= distance <= 2.25 or not push_aligned(here, step)
                or not .2 <= math.dist(here, start) <= 1.05
                or math.dist(start, box[:2]) - distance < .20):
            return None
    elif not 2.4 <= distance <= 2.58:
        return None
    mesh = getattr(ui.nav_walk(board.spec.plane), 'mesh', None)
    height = ui.nav_height_here(here)
    if (mesh is None or mesh.vertex_y is None or mesh.tags is None
            or height is None or not abs(height - box[2]) <= .55):
        return None
    a, b = (start, here) if start else (here, _END)
    if not ui.nav_flight_clear_of_gates(board.spec.plane, a, b):
        return None
    for p in (a, *_samples(a, b, .15)):
        y = _floor(mesh, p)
        if y is None or not abs(y - box[2]) <= .35 or ui.nav_gate_at(board.spec.plane, p):
            return None
    if not start and not _switch_leg(ui, board.spec, here, _END, box[2], board.tablets):
        return None
    if parse_progress_pair(OCR_MONUMENT_PROGRESS.ocr_single_line(image)) != (0, 2):
        return None
    rows = sorted(OCR_MG_INTERACT.detect_and_ocr(image), key=lambda r: r.center[1])
    if len(rows) != (2 if start else 1) or image is not ui.device.image:
        return None
    if not _pin(image, rows[0]):
        return None
    if not start:
        return (observation, None) if rows[0].ocr_text == '1215m' else None
    action = rows[1]
    if (action.ocr_text.strip() not in PUSH or not action.score >= .95
            or math.dist(action.center, (808, 364)) > 7.):
        return None
    return observation, action


def recover_third(board, step):
    """One bounded walk and two fresh readings. The caller still verifies the actual slide."""
    spec, ui = board.spec, board.ui
    if (spec.id != 20386 or game_lang() != 'cn' or spec != minigame_spec(20386)
            or step != solve_t13_monument_square(spec)[2]
            or ui.minimap.position is None or math.dist(ui.minimap.position, _STOP) > .14):
        return None
    if (board.raised or board.solved or not ui._has_nav_context()
            or len(board.tablets) != 2 or set(board.tablets) != {
                (751.527, -155.708, 237.616), (748.415, -147.263, 237.056)}):
        return False
    # 00:36:07–29: after the pan the gap grew from 1.77 to 2.47 m.
    # A continuous walk then reached 1.49 m but slid off the push axis.
    start = previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(8., count=4)):
        stamp = time.monotonic()
        reading = _read(board, step, start)
        if reading is None:
            return False
        current, action = reading
        if time.monotonic() - stamp > 1.25:
            previous = None
            continue
        if (previous and 0. < stamp - previous[0] <= 2.5 and _steady(previous[1], current)
                and math.dist(previous[1][0], current[0]) <= .15):
            if start:
                if math.dist(action.center, previous[2].center) > 5.:
                    return False
                logger.info(f'T13 pl=20386: confirmed third push after release at {current[0]}')
                ui.device.click(action.button)
                return True
            start, camera, _ = current
            logger.info(f'T13 pl=20386: close the third push gap from {start}')
            walk_pulse(ui.device, bearing(start, _END) - camera - GotoController.CONE_OFFSET, 320)
            ui._mg_settle(.55)
            previous = None
            continue
        previous = stamp, current, action
    return False
