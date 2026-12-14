"""Verify the investigation at PL10202's first pillar before looking for its guards."""
import math
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.combat.enemy import enemy_bars
from tasks.combat.field import FIELD_ENGAGE
from tasks.explore.minigames import altar
from tasks.explore.minigames.cage_route import _clear_flight, _clear_pad, _floor, _samples
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.solvers_extra import child_playable_spec
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel, Waypoint
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.objects import load_objects
from tasks.map.world.world import DONE, FAILED, SKIP

STANCE = (250.97, 239.37)
WEST_PAD = (248., 241.)


def _isolated_pillar(child, pillar):
    """The measured 1 m marker belongs to the single challenge object. Reject competing prompts."""
    nearby = []
    for kind, objects in load_objects(child.plane).objects.items():
        for x, z, y, _, spawner, *_ in objects:
            if math.dist((x, z), STANCE) <= 8. and abs(y - pillar[2]) <= 4.:
                nearby.append((kind, spawner, (x, z, y)))
    return (len(nearby) == 1 and nearby[0][:2] == ('challenge', 6040000)
            and math.dist(nearby[0][2], pillar) <= .1)


def _western_path(ui, walk, plane, here):
    """Keep the last few metres on the dry approach west of the pillar."""
    if not ui.nav_flight_clear_of_gates(plane, here, STANCE):
        return False
    line = walk.line(here, STANCE)
    if line.water or line.steep or line.is_blocked:
        return False
    height = _floor(walk.mesh, here)
    if height is None:
        return False
    last = height
    for p in (here, *_samples(here, STANCE, .25)):
        y = _floor(walk.mesh, p)
        if (y is None or not 199.55 <= y <= 201.25 or abs(y - last) > .35 or ui.nav_gate_at(plane, p)
                or p[0] > STANCE[0] + .1):
            return False
        last = y
    route = walk.mesh.route(here, STANCE, heights=(height, last), radius=.35)
    return (route.status == 'mesh' and bool(route.points) and route.points[-1] == STANCE
            and not any(hasattr(q, 'kind') for q in route.points)
            and walk.length(here, route.points) <= math.dist(here, STANCE) + .25)


class _Approach:
    """Navigation only. A single warning or lost objective ends this attempt, even before a landing."""

    def __init__(self, ui, walk, plane):
        self.ui, self.walk, self.plane = ui, walk, plane
        self.deadline = time.monotonic() + 75.
        self.peak = 0.
        self.stopped = False
        self.last = None

    def interrupted(self):
        ui = self.ui
        image = ui.device.image
        if self.stopped:
            return True
        if (time.monotonic() >= self.deadline or getattr(image, 'shape', None) != (720, 1280, 3)
                or not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or not altar._active(ui)
                or ui.is_field_combat() or ui.is_auto_fighting() or ui.is_combo() or ui.is_field_locked_on()
                or enemy_bars(image) or boss_hp_ratio(image) is not None or boss_active_layer_ratio(image) is not None
                or _protected(ui) or _close_plate(image) or not ui.is_hp_bar()):
            self.stopped = True
        else:
            hp = ui.hp_ratio()
            if not .45 < hp <= 1. or hp < self.peak:
                self.stopped = True
            self.peak = hp
        return self.stopped

    def pair(self, centre, radius, level, *, moved=False):
        ui = self.ui
        previous = None
        for _ in ui.loop(skip_first=False, timeout=Timer(5., count=2)):
            if self.interrupted() or ui.is_flying() or ui.is_mounted():
                return None
            image = ui.device.image
            fix = ui.minimap.update(image, rotation=True)
            p = fix.position
            if (not fix.local or fix.plane != self.plane or p is None or not all(map(math.isfinite, p))
                    or not (fix.similarity >= .68 and fix.inlier >= .42) or fix.camera is None
                    or not math.isfinite(fix.camera) or math.dist(p, centre) > radius
                    or ui.nav_gate_at(self.plane, p) or _protected(ui)):
                return None
            y = _floor(self.walk.mesh, p)
            tracked = ui.nav_height_here(p)
            if (y is None or not abs(y - level) <= 1.25 or tracked is None or not abs(tracked - y) <= 1.25):
                return None
            if moved:
                gain = math.dist(centre, STANCE) - math.dist(p, STANCE)
                if gain < -.1 or math.dist(centre, p) > gain + .2:
                    return None
                if gain < .10:
                    previous = None
                    continue
            view = image[120:540:8, 240:1060:8]
            if self.last is not None and np.count_nonzero(cv2.absdiff(view, self.last).max(axis=2) > 20) < 8:
                continue
            self.last = view.copy()
            if (previous and math.dist(previous.position, p) <= .18
                    and abs(angle_diff(previous.camera, fix.camera)) < 7.):
                ui.nav_height_track(p)
                return fix
            previous = fix
        return None

    def walk_in(self, fix):
        ui = self.ui
        for _ in range(10):
            p = fix.position
            gap = math.dist(p, STANCE)
            if gap <= .35:
                break
            if not _western_path(ui, self.walk, self.plane, p) or self.interrupted():
                return False
            ms = min(570, max(90, round(1000 * (gap - .19) / MotionModel.WALK_SPEED)))
            heading = angle_diff(bearing(p, STANCE), fix.camera + GotoController.CONE_OFFSET)
            walk_pulse(ui.device, heading, ms)
            fix = self.pair(p, min(ms * .0025 + .2, gap + .25), 200.6, moved=True)
            if not fix:
                return False
        else:
            return False
        # Match the surveyed investigation view, not the angle of the incoming flight.
        for _ in range(3):
            error = angle_diff(80., fix.camera)
            if abs(error) <= 12.:
                return not self.interrupted()
            if abs(error) > 85. or self.interrupted():
                return False
            ui.joystick.camera_turn(.55 * error)
            fix = self.pair(STANCE, .45, 200.96)
            if not fix or abs(angle_diff(80., fix.camera)) >= abs(error) - 2.:
                return False
        return abs(angle_diff(80., fix.camera)) <= 12. and not self.interrupted()


def approach_guard(ui, child, pillar):
    """PL10213: avoid coasting past the pillar to the other side. The parent still verifies every objective."""
    if game_lang() != 'cn' or child.id != 10213:
        return None
    parent = minigame_spec(10202)
    if not parent or child != child_playable_spec(parent, 10213) or child.plane != 100000:
        return False
    pillars = child.objects_by_spawner(30100)
    if (len(pillars) != 1 or pillar != child.object_world_pos(pillars[0]) or not _isolated_pillar(child, pillar)
            or math.dist(pillar, (252.41, 238.668, 201.215)) > .05):
        return False
    plane = child.plane
    # Already by the pillar: leave it to the unchanged on-site checks.
    if ui.minimap.position is not None and math.dist(ui.minimap.position, pillar[:2]) <= 2.5:
        return None
    if (not ui._has_nav_context() or parent.forbid_fly or parent.forbid_mount
            or ui.nav_gate_at(plane, pillar[:2])):
        return False
    walk = ui.nav_walk(plane)
    mesh = getattr(walk, 'mesh', None)
    if (mesh is None or mesh.tags is None or mesh.vertex_y is None or ui.nav_fly_has_stamina is not False
            or plane not in ui._fly_plane_confirmed_set() or not ui.collectible_flight_enabled(plane)
            or not ui.nav_fly_allowed(plane) or not _western_path(ui, walk, plane, WEST_PAD)):
        return False
    approach = _Approach(ui, walk, plane)
    origin = parent.object_world_pos(parent.objects_by_tag('main')[0])
    fix = approach.pair(origin[:2], 2.7, origin[2])
    if not fix:
        return False
    pad_y = _floor(mesh, WEST_PAD)
    if (pad_y is None or not abs(pad_y - 200.26) <= .35 or not _clear_pad(walk, WEST_PAD, pad_y)
            or ui._nav_target_has_roof(plane, WEST_PAD, height=pad_y)
            or not _clear_flight(ui, plane, mesh, fix.position, WEST_PAD, pad_y)
            or not ui._should_fly_shortcut(fix.position, WEST_PAD, [WEST_PAD], walk=walk, height=pad_y)
            or approach.interrupted()):
        return False
    waypoint = Waypoint(WEST_PAD, threshold=1.5, height=pad_y, timeout=40., precise=True,
                        expected_end=[approach.interrupted])
    logger.info(f'T14 pl=10202: approach first pillar from the west at {WEST_PAD}')
    with ui._brake_before_landing(72.):
        result = ui._goto_fly(waypoint, end=True)
    if result != ['arrive'] or approach.interrupted():
        return False
    ui._mg_dismount()
    fix = approach.pair(WEST_PAD, 1.75, pad_y)
    return bool(fix and approach.walk_in(fix))


def _read(ui, child, pillar, goals):
    """Return a live local fix and the parent objective. Never accept a different child's progress."""
    image = ui.device.image
    if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
            or not altar._active(ui) or ui.is_flying() or ui.is_mounted()
            or boss_hp_ratio(image) is not None or boss_active_layer_ratio(image) is not None):
        return FAILED
    fix = ui.minimap.update(image, rotation=True)
    here = fix.position
    if (here is None or not fix.local or fix.plane != child.plane or not (fix.similarity >= .68 and fix.inlier >= .42)
            or math.dist(here, pillar[:2]) > 12. or ui.nav_gate_at(child.plane, here)):
        return FAILED
    if _protected(ui) or _close_plate(image):
        return SKIP
    mesh = getattr(ui.nav_walk(child.plane), 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return FAILED
    height, tracked = _floor(mesh, here), ui.nav_height_here(here)
    if (height is None or abs(height - pillar[2]) > 2. or (tracked is not None and abs(tracked - height) > 1.25)
            or not ui.nav_flight_clear_of_gates(child.plane, here, pillar[:2])):
        return FAILED
    rows = altar.OCR_ALTAR_ROWS_CN.detect_and_ocr(image)
    objectives = list(altar._goal_rows(rows, goals_known=True))
    state = altar.repair_progress(rows, goals)
    if (len(objectives) != 3 or {title for title, _, total, _ in objectives if total == 1} != set(goals)
            or state not in ((0, frozenset()), (1, frozenset({0})))):
        return FAILED
    return fix, state[0]


def _action(ui, fix, pillar):
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    # 22:14:05–10: at (250.97,239.37) the hero faced 126°, the
    # camera 80°. The only other text in the strip was the 1m pin.
    if (math.dist(fix.position, STANCE) > .6 or not 1. <= math.dist(fix.position, pillar[:2]) <= 2.
            or fix.rotation is None or abs(angle_diff(bearing(fix.position, pillar), fix.rotation)) > 22.
            or fix.camera is None or abs(angle_diff(fix.camera, 80.)) > 12.):
        return None
    rows = OCR_MG_INTERACT.detect_and_ocr(ui.device.image)
    if len(rows) != 2:
        return None
    action, pin = sorted(rows, key=lambda row: row.center[1])
    if (action.ocr_text.strip() != '调查' or math.dist(action.center, (809, 364)) > 8.
            or pin.ocr_text.strip() != '1m' or math.dist(pin.center, (767, 491)) > 6.):
        return None
    return action


def guard_child(ui, child, before, goals):
    """Investigate once, then require live guard evidence or the actual repair before returning to the parent."""
    parent = minigame_spec(10202)
    if (game_lang() != 'cn' or before != 0 or child.id != 10213 or child.plane != 100000 or not parent
            or child != child_playable_spec(parent, 10213) or goals != altar.repair_goals(parent)
            or not ui._has_nav_context()):
        return FAILED
    pillars = child.objects_by_spawner(30100)
    if len(pillars) != 1 or len(child.objects_by_spawner(99010)) != 2:
        return FAILED
    pillar = child.object_world_pos(pillars[0])
    if not _isolated_pillar(child, pillar):
        return FAILED
    previous = None
    tapped = fought = False
    deadline = time.monotonic() + 90.
    quiet_until = time.monotonic() + 12.
    for _ in ui.loop(skip_first=False, timeout=Timer(90., count=2)):
        if time.monotonic() >= min(quiet_until, deadline):
            return FAILED
        read = _read(ui, child, pillar, goals)
        if isinstance(read, str):
            return read
        fix, cleared = read
        image = ui.device.image
        bars = enemy_bars(image)
        engaged = ui.is_field_combat() or ui.is_auto_fighting() or ui.is_combo()
        if not tapped and (cleared or engaged or bars):
            return FAILED
        if cleared:
            if engaged or bars:
                return FAILED
            signal = 'cleared'
        elif engaged or bars:
            if not (engaged and bars):
                previous = None
                continue
            signal = 'guards'
        elif tapped:
            # Only a precise repair row can send a quiet fight back to
            # the parent's ordinary double-read repair routine.
            from tasks.explore.minigames.runner import OCR_MG_INTERACT

            if not fought:
                previous = None
                continue
            rows = OCR_MG_INTERACT.detect_and_ocr(image)
            if (math.dist(fix.position, pillar[:2]) > 2.8 or len(rows) != 1
                    or rows[0].ocr_text.strip() != '修复' or math.dist(rows[0].center, (809, 364)) > 10.):
                previous = None
                continue
            signal = 'repair'
        else:
            row = _action(ui, fix, pillar)
            if row is None:
                previous = None
                continue
            signal = 'investigate'
        view = image[120:540:8, 240:1060:8]
        if (previous is None or previous[0] != signal or math.dist(previous[1], fix.position) > .35
                or (signal == 'investigate' and math.dist(previous[3], row.center) > 6.)):
            previous = signal, fix.position, view.copy(), row.center if signal == 'investigate' else None
            continue
        if np.count_nonzero(cv2.absdiff(view, previous[2]).max(axis=2) > 20) < 8:
            continue
        if time.monotonic() >= min(quiet_until, deadline):
            return FAILED
        previous = None
        if signal in ('repair', 'cleared'):
            return DONE
        if signal == 'investigate':
            logger.info(f'T14 pl=10202: investigate first guard pillar once at {fix.position}')
            ui.device.click(row.button)
            tapped = True
        else:
            # FieldCombat starts a search walk at FIELD_ENGAGE. Return
            # to the parent objective and check the guards before then.
            remaining = deadline - time.monotonic()
            if remaining < 1:
                return FAILED
            result = ui.field_fight(provoke=False, timeout=min(FIELD_ENGAGE - 1., remaining),
                                    shiny_action='abort')
            fought = True
            if result in ('shiny', 'shiny_starlink', 'avoid'):
                return SKIP
            if result not in ('win', 'none', 'timeout'):
                return FAILED
        quiet_until = time.monotonic() + 12.
    return FAILED
