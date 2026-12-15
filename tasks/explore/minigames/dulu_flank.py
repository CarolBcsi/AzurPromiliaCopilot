"""Brake at PL12054's western flank, before turning towards the first rear position."""
import math
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from module.base.lang import game_lang
from module.device.control import TouchBuilder
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames import dulu
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.camp_chest import _saddle_colour
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.herd_route import _dry_lane
from tasks.map.control.joystick import CONTACT_JOYSTICK, JOYSTICK_CENTER, RADIUS_RUN, angle_to_point, walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing

FIRST = (-2.984, -509.985, 121.533)
SECOND = (-8.39, -481.398, 123.052)
THIRD = (8.448, -509.83, 122.394)
PEN = (2.153, -492.812, 123.141)
FLANK = (-12.7, -509.4)
START = (-1.42, -495.14)
FENCE_START = (-1.74, -494.71)
FENCE = (-1.233, -493.215)
FENCE_STOP = (-1.78, -494.71)
NPC_PAD = (-2.316, -495.186)
REAR = (-5.85, -519.57)
ANIMALS = (FIRST[:2], SECOND[:2], THIRD[:2])
POST = (-1.672, -496.043)
GUAGUA = (-2.343, -495.162)
BLOCKED = (-1.29, -495.49)
EAST = (1.05, -496.55)
TURN = (-3.8, -499.95)


def layout(spec, spawn, pen):
    if (game_lang() != 'cn' or not spec or spec.id != 12054 or spec.plane != 100000 or spec.type != 26
            or spec != minigame_spec(12054) or spawn != FIRST or pen != PEN):
        return False
    animals = [spec.object_world_pos(o) for o in spec.objects_by_tag('qibo') if o.spawner == 112]
    return (sorted(animals) == sorted((FIRST, SECOND, THIRD))
            and [spec.object_world_pos(o) for o in spec.objects_by_tag('trigger')] == [PEN])


def _start_banner(image):
    """The bouncing 3, 2, 1 and START share a blue gradient inside a thick white outline."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return False
    panel = image[210:460, 535:745]
    blue = cv2.inRange(cv2.cvtColor(panel, cv2.COLOR_RGB2HSV), (95, 95, 170), (120, 220, 255))
    _, labels, boxes, _ = cv2.connectedComponentsWithStats(blue)
    for i, (x, y, w, h, area) in enumerate(boxes[1:].tolist(), 1):
        if not (32 <= w <= 100 and 48 <= h <= 115 and 1200 <= area <= 5200
                and 82 <= x + w/2 <= 115 and 102 <= y + h/2 <= 158 and .32 <= area/(w*h) <= .70):
            continue
        glyph = (labels == i).astype(np.uint8)
        edge = cv2.dilate(glyph, np.ones((9, 9), np.uint8)) - cv2.dilate(glyph, np.ones((3, 3), np.uint8))
        if (panel[edge != 0].min(axis=1) > 210).mean() < .90:
            continue
        rows, cols = np.nonzero(glyph)
        green = panel[rows, cols, 1]
        if green[rows >= y + .7*h].mean() - green[rows < y + .3*h].mean() > 22:
            return True
    return False


class HerdView:
    """A cancelled observation ends the local manoeuvre without combat or an automatic replan."""

    def __init__(self, ui, walk, budget, seconds):
        self.ui = ui
        self.walk = walk
        self.budget = budget
        self.deadline = time.monotonic() + seconds
        self.previous = None
        self.hp = 0.
        self.blocked = None

    def expired(self):
        return self.budget.reached() or time.monotonic() >= self.deadline

    def frame(self, *, relock=False, rotation=False, countdown=False):
        ui = self.ui
        image = ui.device.image
        if (self.expired() or getattr(image, 'shape', None) != (720, 1280, 3)
                or not ui.is_in_main() or not dulu.escort_hud(ui) or ui.appear(POPUP_CONFIRM)
                or ui.is_mounted() or ui.is_flying() or ui.is_field_combat() or ui.is_auto_fighting()
                or ui.is_combo() or enemy_bars(image)
                or _saddle_colour(image) != 'white' or ui.joystick.is_down or not ui.is_hp_bar()):
            return None
        locked = ui.is_field_locked_on()
        if locked and not (relock and countdown):
            return None
        hp = ui.hp_ratio()
        if not .45 < hp <= 1. or hp < self.hp or (countdown and (hp < .98 or ui.appear(GET_REWARD))):
            return None
        self.hp = hp
        fix = ui.minimap.update(image, rotation=rotation)
        p = fix.position
        if fix.plane != 100000 or _protected(ui) or _close_plate(image):
            return None
        # The dialogue outlasts the local minimap prediction. Wait in
        # place for two new local fixes after the initial global search.
        if relock and (not fix.local or p is None or fix.camera is None):
            if countdown:
                logger.info(f'T26 pl=12054: countdown, waiting for local position at {p}, lock={locked}')
            return False
        if (not fix.local or p is None or fix.camera is None
                or not all(map(math.isfinite, (*p, fix.camera))) or not (fix.similarity >= .68 and fix.inlier >= .42)
                or ui.nav_gate_at(100000, p)
                or _floor(self.walk.mesh, p) is None):
            return None
        if countdown:
            from tasks.explore.minigames.escort import OCR_HERD, OCR_HERD_SCORE

            # Wave 11 14:58:45: the same start read 22.4 with the icon-free cone reader
            # (c58cdf0c); the start camera varies by a few degrees between runs.
            if (not relock or math.dist(p, FENCE_START) > .20 or abs(angle_diff(fix.camera, 27.3)) > 9.
                    or not (fix.similarity >= .90 and fix.inlier >= .70)):
                logger.info(f'T26 pl=12054: unexpected countdown fix at {p}, camera={fix.camera:.1f}, '
                            f'sim={fix.similarity:.3f}, inlier={fix.inlier:.3f}, lock={locked}')
                return None
            left = OCR_HERD.ocr_single_line(image)
            score = OCR_HERD_SCORE.ocr_single_line(image)
            logger.info(f'T26 pl=12054: opening at {p}, lock={locked}, left={left}, score={score}, '
                        f'fence={math.dist(p, FENCE):.2f}m')
            if (left != (0, 3, 3) or score not in ((0, 0, 0), (0, 3, 3))
                    or image is not ui.device.image or self.expired()):
                return None
            # The counter on the left leads the central score. A positive
            # lock can only discard a frame, never authorise movement.
            if locked or score != (0, 3, 3):
                return False
        return fix

    def fresh(self):
        sample = self.ui.device.image[120:540:8, 240:1060:8]
        if self.previous is not None and np.count_nonzero(cv2.absdiff(self.previous, sample).max(axis=2) > 20) < 8:
            return False
        self.previous = sample.copy()
        return True


def _safe_pad(ui, walk, centre, props):
    height = _floor(walk.mesh, centre)
    if height is None:
        return False
    for i in range(16):
        angle = math.tau * i / 16
        rim = centre[0] + 1.5 * math.sin(angle), centre[1] + 1.5 * math.cos(angle)
        if (not _dry_lane(ui, walk, centre, rim)
                or abs(_floor(walk.mesh, rim) - height) > 1.
                or dulu._flank_clearance(centre, rim, ANIMALS) < 6.75
                or dulu._flank_clearance(centre, rim, props) < 1.65):
            return False
    return True


def _path(view, a, b, props):
    return dulu._rear_lane(view.ui, view.walk, a, b, props, ANIMALS, 1.5)


def _blocked_view(view, fix, props):
    """23:03:02–06: facing changed from 188 to 223 degrees but the player moved under 5cm."""
    p = fix.position
    if (math.dist(p, BLOCKED) > .12 or not 21. <= fix.camera <= 30. or getattr(fix, 'rotation', None) is None
            or not abs(angle_diff(fix.rotation, bearing(p, FLANK))) <= 9.
            or not (fix.similarity >= .9 and fix.inlier >= .65)
            or not .5 <= math.dist(p, POST) <= .85 or dulu._flank_clearance(p, FLANK, [POST]) > .2
            or not _path(view, p, FLANK, props)):
        return False
    markers = sorted(dulu.marker_centres(view.ui.device.image))
    return (len(markers) == 2 and math.dist(markers[0], (239, 294)) <= 8.
            and math.dist(markers[1], (1039, 423)) <= 8.)


def _outward_lane(view, start, end, props):
    """Only the starting fence is already inside the normal prop margin."""
    dx, dz = end[0] - start[0], end[1] - start[1]
    span = dx*dx + dz*dz
    if not .20**2 <= span <= .91**2:
        return False
    # A positive derivative here stays positive along the entire chord.
    # The radial line from the fence itself would walk into Guagua.
    if any((start[0]-x)*dx + (start[1]-z)*dz <= 0. for x, z in (FENCE, GUAGUA, NPC_PAD)):
        return False
    # _lane_clearance ignores chords shorter than 1m. Include every
    # perpendicular foot on this short step, including its walking coast.
    obstacles = [(p, 1.65) for p in props if p != FENCE]
    obstacles.extend((p, 6.75) for p in ANIMALS)
    obstacles.append((POST, .90))
    for (x, z), margin in obstacles:
        t = min(1., max(0., ((x-start[0])*dx + (z-start[1])*dz) / span))
        if math.hypot(start[0]+t*dx-x, start[1]+t*dz-z) < margin:
            return False
    ui, walk = view.ui, view.walk
    if not _dry_lane(ui, walk, start, end):
        return False
    for p in (start, *_samples(start, end, .10)):
        height = _floor(walk.mesh, p)
        if height is None or not abs(height - 122.60) <= .20 or ui.nav_gate_at(100000, p):
            return False
    plan = walk.plan(start, end, radius=.10, heights=(_floor(walk.mesh, start), height))
    return plan.status == 'straight' and plan.points == [end]


def _fence_exit(view, p, props):
    """The normal lane still needs 1.65 m, plus room between Guagua and the entrance post."""
    return (math.dist(p, START) <= .85 and min(math.dist(p, q) for q in props) >= 1.65
            and dulu._flank_clearance(p, FLANK, [POST, GUAGUA, NPC_PAD]) >= .40
            and _path(view, p, FLANK, props))


def _leave_fence(view, first, props):
    """05:14:22: two further stationary readings before a single outward walking pulse."""
    from tasks.explore.minigames.escort import OCR_HERD, OCR_HERD_SCORE, _herd_count

    ui = view.ui
    origin = first.position
    spec = minigame_spec(12054)
    if (math.dist(origin, FENCE_STOP) > .055 or not 1.56 <= math.dist(origin, FENCE) < 1.65
            or [spec.object_world_pos(o)[:2] for o in spec.objects_by_spawner(6040808)] != [POST]
            or [spec.object_world_pos(o)[:2] for o in spec.objects_by_tag('npc')] != [GUAGUA]
            or [spec.object_world_pos(o)[:2] for o in spec.objects_by_spawner(171058)] != [NPC_PAD]
            or abs(angle_diff(first.camera, 24.7)) > 7. or not view.fresh()):
        return None
    for moved in (False, True):
        prior = None
        for _ in ui.loop(skip_first=False, timeout=Timer(3.5, count=2)):
            now, image = time.monotonic(), ui.device.image
            fix = view.frame(rotation=not moved)
            if (not fix or view.hp < .98 or ui.appear(GET_REWARD) or _start_banner(image)
                    or not (fix.similarity >= .93 and fix.inlier >= .75)
                    or abs(angle_diff(fix.camera, first.camera)) > 3.
                    or OCR_HERD.ocr_single_line(image) != (0, 3, 3)
                    or OCR_HERD_SCORE.ocr_single_line(image) != (0, 3, 3)):
                return None
            here = fix.position
            tracked = ui.nav_height_here(here)
            if tracked is not None and not abs(tracked - 122.60) <= 1.25:
                return None
            if not moved:
                markers = sorted(dulu.marker_centres(image))
                if (math.dist(here, origin) > .10 or math.dist(here, FENCE_STOP) > .12
                        or getattr(fix, 'rotation', None) is None or not abs(angle_diff(fix.rotation, 173.)) <= 6.
                        or len(markers) != 2 or math.dist(markers[0], (243, 287)) > 7.
                        or math.dist(markers[1], (1037, 427)) > 7.):
                    return None
            else:
                if math.dist(here, FENCE) < math.dist(prior.position if prior else origin, FENCE):
                    return None
                if math.dist(here, origin) <= .05 and prior is None:
                    continue
                if (not _outward_lane(view, origin, here, props)
                        or abs(angle_diff(bearing(origin, here), bearing(origin, EAST))) > 6.
                        or not _fence_exit(view, here, props)):
                    return None
            if image is not ui.device.image or view.expired() or time.monotonic() - now > 1.2:
                return None
            if not view.fresh():
                continue
            if (not prior or math.dist(here, prior.position) > .06
                    or abs(angle_diff(fix.camera, prior.camera)) > 2.
                    or (math.dist(here, FENCE) < 1.65) != (math.dist(prior.position, FENCE) < 1.65)):
                prior = fix
                continue
            if (_herd_count(ui, 3) != 0 or ui.is_field_locked_on() or ui.joystick.is_down
                    or image is not ui.device.image or view.expired() or time.monotonic() - now > 1.2):
                return None
            if moved:
                logger.info(f'T26 pl=12054: clear of fence at {here}, gap={math.dist(here, FENCE):.2f}m')
                return fix
            if math.dist(here, FENCE) >= 1.65:
                return fix if _path(view, here, FLANK, props) else None
            origin = here
            if math.dist(origin, FENCE_STOP) > .055 or math.dist(origin, FENCE) < 1.56:
                return None
            heading = bearing(origin, EAST)
            for offset in (-6., 0., 6.):
                angle = math.radians(heading + offset)
                for distance in (.38, .90):
                    end = origin[0]+distance*math.sin(angle), origin[1]+distance*math.cos(angle)
                    if (not _outward_lane(view, origin, end, props)
                            or (distance == .38 and not _fence_exit(view, end, props))):
                        return None
            if (image is not ui.device.image or view.expired() or time.monotonic() - now > 1.2
                    or ui.is_field_locked_on() or ui.joystick.is_down):
                return None
            logger.info(f'T26 pl=12054: short step away from the fence at {origin}, bearing {heading:.1f}°')
            walk_pulse(ui.device, heading - fix.camera - GotoController.CONE_OFFSET,
                       round((.38-.22)*1000/MotionModel.WALK_SPEED))
            break
        else:
            return None
    return None


def _pair(view, props, start=None, end=None, limit=None, *, first_run=False):
    from tasks.explore.minigames.escort import _herd_count

    prior = still = None
    view.blocked = None
    count = 0
    near_fence = start is None and FENCE in props and math.dist(view.ui.minimap.position, FENCE_START) <= .15
    countdown = False
    for _ in view.ui.loop(skip_first=False, timeout=Timer(6. if near_fence else 4., count=3)):
        image = view.ui.device.image
        banner = near_fence and _start_banner(image)
        if banner and not countdown:
            logger.info('T26 pl=12054: wait at the fence for the countdown, lock and both counters')
        countdown = countdown or banner
        fix = view.frame(relock=start is None, rotation=first_run, countdown=countdown)
        if fix is None:
            logger.info('T26 pl=12054: stopped on an unverified HUD, health, safety or local floor check')
            return None
        if fix is False or banner:
            prior = None
            if countdown:
                view.fresh()
            continue
        here = fix.position
        if countdown and math.dist(here, FENCE) < 1.65:
            return _leave_fence(view, fix, props)
        if (min(math.dist(here, p) for p in ANIMALS) < 6.75 or min(math.dist(here, p) for p in props) < 1.65):
            logger.info(f'T26 pl=12054: stopped at {here}, insufficient space beside a Dulu or prop')
            return None
        if start is None:
            if math.dist(here, START) > .85:
                return None
        else:
            delta = math.dist(here, start)
            gap = math.dist(start, end)
            if delta > limit or math.dist(here, end) > gap + .25:
                logger.info(f'T26 pl=12054: displaced {delta:.2f}m from {start} towards {end}, limit={limit:.2f}m')
                return None
            if (not _dry_lane(view.ui, view.walk, start, here)
                    or dulu._flank_clearance(start, here, ANIMALS) < 6.75
                    or dulu._flank_clearance(start, here, props) < 1.65):
                logger.info(f'T26 pl=12054: first approach left the checked lane {start} -> {here}')
                return None
            if math.dist(here, end) > gap - .35:
                prior = None
                if first_run and delta <= .14 and _blocked_view(view, fix, props) and view.fresh():
                    now = time.monotonic()
                    image = view.ui.device.image
                    if not still:
                        still = now, here, fix.camera
                    if (math.dist(still[1], here) > .12 or abs(angle_diff(still[2], fix.camera)) > 4.
                            or _herd_count(view.ui, 3) != 0 or image is not view.ui.device.image or view.expired()):
                        return None
                    count += 1
                    if count >= 3 and .75 <= now-still[0] <= 3.5:
                        logger.info(f'T26 pl=12054: first run stopped at the entrance post at {here}')
                        view.blocked = fix
                        return None
                else:
                    still, count = None, 0
                continue
        if not view.fresh():
            continue
        if (prior and math.dist(prior.position, here) <= .3 and abs(angle_diff(prior.camera, fix.camera)) < 6.):
            if (_herd_count(view.ui, 3) != 0 or view.expired()
                    or (countdown and (view.ui.is_field_locked_on() or image is not view.ui.device.image))):
                logger.info(f'T26 pl=12054: no fresh 0/3 or time remaining at {here}')
                return None
            return fix
        prior = fix
    if countdown:
        logger.info('T26 pl=12054: no two fresh unlocked 0/3 views after the countdown')
    else:
        logger.info(f'T26 pl=12054: no fresh settled pair on {start} -> {end}')
    return None


def _run(ui, heading, gap):
    # The ordinary sprint coasted past the turn into water. Queue
    # release before waiting for a frame. No jump, dash or detour.
    if gap < 2.7:
        walk_pulse(ui.device, heading, min(950, round(1000 * (gap - .85) / MotionModel.WALK_SPEED)))
        return
    touch = TouchBuilder(ui.device, contact=CONTACT_JOYSTICK)
    touch.down(*JOYSTICK_CENTER).commit().wait(30)
    for scale in (.35, .7, 1.):
        touch.move(*angle_to_point(heading, scale * RADIUS_RUN)).commit().wait(15)
    travel = min(3.9, gap - 1.65)
    touch.wait(round(1000 * travel / MotionModel.RUN_SPEED)).up().commit().send()
    ui.device.stuck_record_clear()


def _leave_post(view, fix, props):
    """Leave the post radially, then approach the original western flank from the south."""
    ui, p = view.ui, fix.position
    distance = math.dist(p, EAST)
    if not 2.3 <= distance <= 2.7:
        return None
    limit = 3.
    beyond = tuple(a + (b-a)*limit/distance for a, b in zip(p, EAST))
    for q in (POST, GUAGUA):
        if sum((a-c)*(b-a) for a, b, c in zip(p, EAST, q)) <= 0.:
            return None
    protected = [*props, POST, GUAGUA]
    if (not _path(view, p, EAST, props) or not _path(view, p, beyond, props)
            or not _path(view, EAST, TURN, protected) or not _path(view, TURN, FLANK, protected)
            or view.expired()):
        return None
    yaw = bearing(p, EAST) - fix.camera - GotoController.CONE_OFFSET
    logger.info(f'T26 pl=12054: leave the post from {p} via {EAST} before turning towards {FLANK}')
    walk_pulse(ui.device, yaw, round((distance-.22)*1000/MotionModel.WALK_SPEED))
    side = _pair(view, props, p, EAST, limit)
    if (not side or math.dist(side.position, EAST) > .4
            or not _path(view, side.position, TURN, protected)):
        return None
    return _leg(view, side, TURN, protected)


def _leg(view, fix, end, props, *, check_post=False):
    ui, walk = view.ui, view.walk
    for index in range(7):
        here = fix.position
        gap = math.dist(here, end)
        if gap <= 1.5:
            return fix
        limit = min(6., gap + .95)
        extended = tuple(a + (b - a) * limit / gap for a, b in zip(here, end))
        if (not _path(view, here, end, props) or not _dry_lane(ui, walk, here, extended)
                or dulu._flank_clearance(here, extended, ANIMALS) < 6.75
                or dulu._flank_clearance(here, extended, props) < 1.65 or view.expired()):
            logger.info(f'T26 pl=12054: no verified lane or coast from {here} towards {end}')
            return None
        logger.info(f'T26 pl=12054: measured run from {here} towards {end}')
        _run(ui, bearing(here, end) - fix.camera - GotoController.CONE_OFFSET, gap)
        check = check_post and not index and math.dist(here, BLOCKED) <= .12 and end == FLANK
        fix = _pair(view, props, here, end, limit, first_run=check)
        if check and view.blocked is not None:
            fix = _leave_post(view, view.blocked, props)
            props = [*props, POST, GUAGUA]
        if fix is None:
            return None
    return fix if math.dist(fix.position, end) <= 1.5 else None


def approach_first(ui, spec, animal, pen, props, side, behind, budget):
    """None leaves unrelated routes untouched. A failed check ends this approach."""
    if (not layout(spec, animal, pen) or not ui._has_nav_context() or ui.minimap.plane != spec.plane
            or ui.minimap.position is None or math.dist(ui.minimap.position, START) > .85
            or math.dist(side[:2], (-12.565, -507.119)) > .05 or math.dist(behind[:2], REAR) > .05):
        return None
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if (not props or list(props) != [spec.object_world_pos(o)[:2] for o in spec.objects_by_spawner(6040750, 6021850)]
            or mesh is None or mesh.tags is None or mesh.vertex_y is None):
        return False
    view = HerdView(ui, walk, budget, 42.)
    end = behind[:2]
    if (not _safe_pad(ui, walk, FLANK, props) or not _safe_pad(ui, walk, end, props)
            or not _path(view, FLANK, end, props)):
        return False
    with ui.joystick:
        first = _pair(view, props)
        if not first:
            return False
        check = ([spec.object_world_pos(o)[:2] for o in spec.objects_by_spawner(6040808)] == [POST]
                 and [spec.object_world_pos(o)[:2] for o in spec.objects_by_tag('npc')] == [GUAGUA])
        stopped = _leg(view, first, FLANK, props, check_post=check)
        if not stopped or not _path(view, stopped.position, end, props):
            return False
        arrived = _leg(view, stopped, end, props)
        if not arrived or view.expired():
            return False
        ui.map_camera = (arrived.camera + GotoController.CONE_OFFSET) % 360.
        ui.nav_height_set(_floor(mesh, arrived.position), arrived.position)
        return True
