"""Move away from the adjacent tablet before PL20388's final push."""
import math

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.monument import OCR_MONUMENT_PROGRESS, push_aligned
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG


def separate_final_pair(board, step, other):
    """Only reposition. The caller still requires the original full push checks."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT, parse_progress_pair

    ui, spec = board.ui, board.spec
    box = step['box_pos']
    if step['to_pos'][:2] not in board.goals or other not in board.goals or spec.plane != 101000:
        return False
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    previous = None
    for _ in ui.loop(skip_first=False, timeout=4.5):
        image = ui.device.image
        if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or not board._active()
                or ui.is_field_combat() or ui.appear(POPUP_CONFIRM) or ui.is_flying() or ui.is_mounted()):
            return False
        fix = ui.minimap.update(image, rotation=False)
        here = fix.position
        if (not fix.local or fix.plane != spec.plane or here is None or fix.camera is None
                or fix.similarity < .68 or fix.inlier < .42 or math.dist(here, (905.45, -13.82)) > .25
                or abs(angle_diff(fix.camera, bearing(box, step['to_pos']))) > 18.
                or not push_aligned(here, step)):
            return False
        gap = math.dist(here, box[:2])
        if not 1.53 <= gap <= 1.78 or not 0. < math.dist(here, other) - gap < .12:
            return False
        # A lower level at 234.8m overlaps the board. Verify the 245.22m
        # layer, one occupied goal and one exact row before a short step.
        height = ui.nav_height_here(here)
        if (height is None or abs(height - box[2]) > .8 or ui.nav_gate_at(spec.plane, here)
                or parse_progress_pair(OCR_MONUMENT_PROGRESS.ocr_single_line(image)) != (1, 2)):
            return False
        rows = [r for r in OCR_MG_INTERACT.detect_and_ocr(image) if 300 <= r.center[1] <= 427]
        if len(rows) != 1 or rows[0].ocr_text.strip() != '推动' or math.dist(rows[0].center, (809, 364)) > 12:
            return False
        sample = image[120:540:8, 240:1060:8].tobytes()
        if previous is not None:
            if (math.dist(previous[0], here) > .14 or abs(angle_diff(previous[1], fix.camera)) > 6.
                    or math.dist(previous[2], rows[0].center) > 5.):
                return False
            if sample == previous[3]:
                continue
            end = tuple(x + .45 * (b - x) / gap for x, b in zip(here, box))
            if not ui.nav_flight_clear_of_gates(spec.plane, here, end):
                return False
            for p in (here, *_samples(here, end, .08)):
                if (math.dist(p, other) < 1.56 or any(math.dist(p, q[:2]) < 1.4 for q in board.raised)
                        or not any(mesh.contains(t, p) and mesh.tags[t] != WATER_TAG
                                   and abs(mesh.height(t, p) - box[2]) <= .5 for t in mesh.candidates(p))):
                    return False
            logger.info(f'T13 pl=20388: separating the last two push distances from {here}')
            walk_pulse(ui.device, bearing(here, box) - fix.camera - GotoController.CONE_OFFSET, 135)
            ui._mg_settle(.55)
            return True
        previous = here, fix.camera, rows[0].center, sample
    return False
