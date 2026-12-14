"""PL10194: observe its first guard pillar without searching the neighbouring levels."""
import math
import re
import time
from collections import Counter

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import MG_STRONGHOLD_TREASURE, MG_SUBMAP_CHALLENGE_CHECK
from module.base.lang import game_lang
from module.ocr.ocr import Ocr
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.combat.enemy import enemy_bars
from tasks.combat.field import FAR_BAR_HEIGHT, FIELD_ENGAGE
from tasks.explore.minigames import altar
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.camp_boundary import PursuitStopped
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.chick_camera import _cones
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.photo_arrow import _arrow
from tasks.explore.minigames.solvers_extra import child_playable_spec
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.route.objects import load_objects
from tasks.map.world.world import DONE, FAILED, SKIP

# The bundled child coordinates omit the group IDs. CN playable_object
# 10216/1 and /2 point to 1760 (310001) and 1772 (310010), respectively.
# The two reused pet portraits do not identify a target.
GUARDS = {'厄卒': (253.91, -316.06), '谜狼': (253.78, -318.64)}
INVESTIGATION = (247.63, -313.68)
OCR_SHELF_GUARD = Ocr((380, 95, 900, 420), name='OCR_SHELF_GUARD')


def _upper(mesh, p):
    # At the pillar, the lower layer is 139.42 m and the upper one 275.87 m.
    # An upper-layer fix alone cannot distinguish the two.
    layers = [t for t in mesh.candidates(p) if mesh.contains(t, p) and abs(mesh.height(t, p) - 276.) <= 1.]
    return bool(layers) and all(mesh.tags[t] != WATER_TAG for t in layers)


def _safe_fix(ui, walk, pillar, *, rotation=False):
    image = ui.device.image
    if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
            or ui.appear(MG_STRONGHOLD_TREASURE) or ui.is_mounted() or ui.is_flying() or not ui.is_hp_bar()
            or not .45 < ui.hp_ratio() <= 1. or boss_hp_ratio(image) is not None
            or boss_active_layer_ratio(image) is not None):
        return FAILED
    fix = ui.minimap.update(image, rotation=rotation)
    if _protected(ui) or _close_plate(image):
        return SKIP
    p = fix.position
    if (fix.plane != 100000 or not fix.local or p is None or not all(map(math.isfinite, p))
            or not (fix.similarity >= .68 and fix.inlier >= .42) or math.dist(p, pillar[:2]) > 2.8
            or ui.nav_gate_at(100000, p) or not ui.nav_flight_clear_of_gates(100000, p, pillar[:2])):
        return FAILED
    tracked = ui.nav_height_here(p)
    if tracked is None or not abs(tracked - pillar[2]) <= 1.:
        return FAILED
    if not all(_upper(walk.mesh, q) for q in (p, *_samples(p, pillar[:2], .35))):
        return FAILED
    if not (altar._active(ui) or ui.match_white(MG_SUBMAP_CHALLENGE_CHECK, threshold=215, similarity=.89)):
        return FAILED
    return fix


def _isolated(pillar):
    """Only the challenge pillar is interactable on this part of the upper shelf."""
    nearby = [(kind, ident, spawner, (x, z, y)) for kind, objects in load_objects(100000).objects.items()
              for x, z, y, ident, spawner, *_ in objects
              if abs(y - pillar[2]) <= 3. and math.dist((x, z), INVESTIGATION) <= 3.6]
    return (len(nearby) == 1 and nearby[0][:3] == ('challenge', 1200239, 6040000)
            and math.dist(nearby[0][3], pillar) <= .1)


def _next_pillar(pin, position, tracked, centre):
    child = child_playable_spec(minigame_spec(10194), 10217)
    if not child or len(child.objects_by_spawner(30100)) != 1:
        return False
    dest = child.object_world_pos(child.objects_by_spawner(30100)[0])
    return ((pin.ocr_text or '').strip() == '109m' and pin.score >= .95
            and math.dist(pin.center, centre) <= 5. and abs(math.dist((*position, tracked), dest) - 109.) <= 1.)


class _FacePillar:
    """Reacquire the verified view if only the next objective's distance is visible."""

    def __init__(self):
        self.panned = self.finished = False
        self.origin = None
        self.previous = None

    def observe(self, ui, walk, pillar, fix, image, stamp, deadline):
        from tasks.explore.minigames.runner import OCR_MG_INTERACT

        prior, self.previous = self.previous, None
        p = fix.position
        # 17:40:05: facing west at 271 degrees, while the nearby pillar is southeast.
        # The 109m marker shifted to (966,528). No action was present in the strip.
        yaw, centre = (263.1, (954, 535)) if self.panned else (276.1, (966, 528))
        if self.origin is not None and math.dist(p, self.origin) > .18:
            self.finished = True
        if (self.finished or fix.camera is None or not abs(angle_diff(fix.camera, yaw)) <= 5.
                or not (fix.similarity >= .92 and fix.inlier >= .60)
                or not math.dist(p, INVESTIGATION) <= .22 or not 1.33 <= math.dist(p, pillar[:2]) <= 1.6
                or not .98 <= ui.hp_ratio() <= 1. or ui.joystick.is_down or ui.appear(GET_REWARD)
                or ui.is_world_dead() or ui.is_fly_up_visible() or image is not ui.device.image):
            return False
        tracked = ui.nav_height_here(p)
        if tracked is None or not abs(tracked - pillar[2]) <= .55:
            return False
        rotation = _arrow(ui.minimap, image)
        if (rotation is None or not abs(angle_diff(rotation, 271.)) <= 8.
                or not abs(angle_diff(rotation, bearing(p, pillar))) >= 134.
                or (fix.rotation is not None and not abs(angle_diff(fix.rotation, rotation)) <= 6.)):
            return False
        inner, _ = _cones(ui.minimap, image, fix)
        if inner is None or not abs(angle_diff(inner, fix.camera)) <= 4.:
            return False
        rows = OCR_MG_INTERACT.detect_and_ocr(image)
        if len(rows) != 1 or not _next_pillar(rows[0], p, tracked, centre):
            if rows:
                self.finished = True
            return False
        line = walk.line(p, pillar[:2])
        path = walk.mesh.route(p, pillar[:2], heights=(tracked, pillar[2]), radius=.2)
        if (line.water or line.steep or line.is_blocked or path.status != 'mesh' or path.points != [pillar[:2]]
                or hasattr(path.points[0], 'kind') or ui.nav_gate_at(100000, pillar[:2])
                or ui.device.image is not image or time.monotonic() >= min(stamp + 2.5, deadline)):
            return False
        view = cv2.resize(image[120:540, 240:1060], (103, 53), interpolation=cv2.INTER_AREA)
        if (prior and .15 <= stamp-prior[0] <= 3.5 and math.dist(prior[1], p) <= .15
                and abs(angle_diff(prior[2], fix.camera)) <= 4. and abs(angle_diff(prior[3], rotation)) <= 5.
                and math.dist(prior[4], rows[0].center) <= 4.
                and 10 <= np.count_nonzero(cv2.absdiff(view, prior[5]).max(axis=2) > 10) <= 450):
            if not self.panned:
                ui.joystick.camera_turn(.7 * angle_diff(263.1, fix.camera))
                self.panned = True
                self.origin = p
            else:
                # One short facing correction. Only _investigation can return a button.
                heading = angle_diff(bearing(p, pillar), fix.camera + GotoController.CONE_OFFSET)
                walk_pulse(ui.device, heading, 85)
                self.finished = True
            return True
        self.previous = stamp, p, fix.camera, rotation, rows[0].center, view
        return False


def _investigation(ui, walk, pillar, fix):
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    p = fix.position
    rotation = getattr(fix, 'rotation', None)
    if (rotation is None or fix.camera is None or not all(map(math.isfinite, (rotation, fix.camera)))
            or math.dist(p, INVESTIGATION) > .40 or not 1.05 <= math.dist(p, pillar[:2]) <= 1.85
            or abs(angle_diff(bearing(p, pillar), rotation)) > 20. or abs(angle_diff(fix.camera, 263.1)) > 10.
            or not .98 <= ui.hp_ratio() <= 1.):
        return None
    tracked = ui.nav_height_here(p)
    if tracked is None or not abs(tracked - pillar[2]) <= .55:
        return None
    line = walk.line(p, pillar[:2])
    if line.water or line.steep or line.is_blocked:
        return None
    route = walk.mesh.route(p, pillar[:2], heights=(tracked, pillar[2]), radius=.2)
    if route.status != 'mesh' or route.points != [pillar[:2]] or hasattr(route.points[0], 'kind'):
        return None
    rows = sorted(OCR_MG_INTERACT.detect_and_ocr(ui.device.image), key=lambda r: r.center[1])
    if len(rows) not in (1, 2):
        return None
    action = rows[0]
    if ((action.ocr_text or '').strip() != '调查' or not action.score >= .95
            or math.dist(action.center, (808, 364)) > 6.):
        return None
    # 11:25:49 also showed 109m at (954,535), 171 px below the
    # action. The next pillar is 109.52 m away in 3D. A distance never
    # establishes an action, and no other extra row is accepted.
    if len(rows) == 2 and not _next_pillar(rows[1], p, tracked, (954, 535)):
        return None
    return action, len(rows)


def _objective(ui, goals):
    rows = altar.OCR_ALTAR_GOALS.detect_and_ocr(ui.device.image)
    decoded = list(altar._goal_rows(rows, goals_known=True))
    if len(decoded) != 3 or Counter(title for title, _, limit, _ in decoded if limit == 1) != Counter(goals):
        return None
    return altar.repair_progress(rows, goals)


def _threat(ui, walk, fix, bars):
    """Only a single named threat already in combat can identify a guard. Never choose by exclusion."""
    if (len(bars) != 1 or not (ui.is_field_combat() or ui.is_combo()) or not ui.is_field_locked_on()
            or fix.camera is None or not math.isfinite(fix.camera)):
        return None
    bar = bars[0]
    if not (bar.h > FAR_BAR_HEIGHT and 160 <= bar.y <= 390 and 480 <= bar.center[0] <= 800):
        return None
    rows = OCR_SHELF_GUARD.detect_and_ocr(ui.device.image)
    if len(rows) != 1:
        return None
    row = rows[0]
    name = re.fullmatch(r'Lv[.][1-9][0-9]?(厄卒|谜狼)', ''.join((row.ocr_text or '').split()))
    if (not name or row.score < .95 or not 3 <= bar.y - row.center[1] <= 21
            or not bar.x - 6 <= row.center[0] <= bar.x + bar.w):
        return None
    p = fix.position
    direction = fix.camera + GotoController.CONE_OFFSET + math.degrees(math.atan2(bar.center[0] - 640., 915.))
    candidates = [label for label, point in GUARDS.items() if abs(angle_diff(bearing(p, point), direction)) <= 10.]
    dest = GUARDS[name[1]]
    if (candidates != [name[1]] or math.dist(p, dest) > 8.
            or not ui.nav_flight_clear_of_gates(100000, p, dest)
            or not all(_upper(walk.mesh, q) for q in _samples(p, dest, .35))):
        return None
    return name[1]


class _GuardOnly:
    """Veto each field action if the original threat, height or objective is lost."""

    def __init__(self, walk, pillar, goals, state, name, deadline):
        self.walk, self.pillar = walk, pillar
        self.goals, self.state, self.name, self.deadline = goals, state, name, deadline

    def hold(self, ui, bars):
        now = time.monotonic()
        fix = _safe_fix(ui, self.walk, self.pillar)
        if (isinstance(fix, str) or _objective(ui, self.goals) != self.state
                or _threat(ui, self.walk, fix, bars) != self.name
                or time.monotonic() > min(self.deadline, now + .65)):
            ui.control_release()
            raise PursuitStopped('unconfirmed upper guard', 'avoid' if fix == SKIP else FAILED)
        return False


def _brief_encounter(ui, watcher):
    if getattr(ui, '_mg_camp_pursuit', None) is not None:
        return FAILED
    remaining = min(FIELD_ENGAGE - 1., watcher.deadline - time.monotonic())
    if remaining < 1.:
        return FAILED
    ui._mg_camp_pursuit = watcher
    try:
        # Stop before the field controller's search walk. An encounter
        # result cannot substitute for the guard objective changing.
        result = ui.field_fight(provoke=False, timeout=remaining, shiny_action='abort')
    except PursuitStopped as exc:
        ui.device.screenshot_interval_set()
        return SKIP if exc.result == 'avoid' else FAILED
    finally:
        ui._mg_camp_pursuit = None
    if result in ('avoid', 'shiny', 'shiny_starlink'):
        return SKIP
    if result not in ('win', 'none', 'timeout'):
        return FAILED
    return None


def shelf_guard(ui, child, before, goals):
    """Investigate only the surveyed sign. The row cannot identify a guard or count a repair."""
    parent = minigame_spec(10194)
    if (game_lang() != 'cn' or not parent or child != child_playable_spec(parent, 10216)
            or before not in (0, 2) or goals != altar.repair_goals(parent) or not ui._has_nav_context()):
        return FAILED
    pillars = child.objects_by_spawner(30100)
    groups = child.objects_by_spawner(99010)
    if (len(pillars) != 1 or len(groups) != 2
            or [child.object_world_pos(o)[:2] for o in groups] != list(GUARDS.values())):
        return FAILED
    pillar = child.object_world_pos(pillars[0])
    walk = ui.nav_walk(child.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None or ui.nav_gate_at(child.plane, pillar[:2]):
        return FAILED
    start = (before, frozenset((1, 2) if before else ()))
    success = (before + 1, start[1] | {0})
    deadline = time.monotonic() + 90.
    quiet = time.monotonic() + 9.
    previous = None
    can_investigate = before == 0 and _isolated(pillar)
    facing = _FacePillar()
    tapped = fought = False
    for _ in ui.loop(skip_first=False, timeout=Timer(90., count=2)):
        stamp = time.monotonic()
        image = ui.device.image
        if stamp >= min(quiet, deadline):
            return FAILED
        fix = _safe_fix(ui, walk, pillar, rotation=can_investigate)
        if isinstance(fix, str):
            return fix
        state = _objective(ui, goals)
        bars = enemy_bars(ui.device.image)
        engaged = ui.is_field_combat() or ui.is_auto_fighting() or ui.is_combo()
        if bars or engaged or ui.is_field_locked_on():
            can_investigate = False
        if state == success and not bars and not engaged:
            if tapped and not fought:
                return FAILED
            signal = 'repaired'
        elif state == start and can_investigate:
            result = _investigation(ui, walk, pillar, fix)
            if ui.device.image is not image or (facing.panned and ui.joystick.is_down):
                return FAILED
            if result is None:
                previous = None
                if facing.observe(ui, walk, pillar, fix, image, stamp, min(quiet, deadline)):
                    quiet = time.monotonic() + 9.
                continue
            facing.previous = None
            row, count = result
            signal = 'investigate', count
        elif state == start:
            signal = _threat(ui, walk, fix, bars)
            if not signal:
                previous = None
                continue
        else:
            return FAILED
        view = ui.device.image[120:540:8, 240:1060:8]
        if previous and previous[0] == signal and math.dist(previous[1], fix.position) <= .35:
            if np.count_nonzero(cv2.absdiff(view, previous[2]).max(axis=2) > 20) < 8:
                continue
            if time.monotonic() >= min(quiet, deadline):
                return FAILED
            if signal == 'repaired':
                return DONE
            if can_investigate:
                if (math.dist(previous[3], row.center) > 4. or abs(angle_diff(fix.camera, previous[4])) > 5.
                        or time.monotonic() - previous[5] > 3.5 or ui.is_field_locked_on()
                        or ui.is_field_combat() or ui.is_auto_fighting() or ui.is_combo()
                        or enemy_bars(ui.device.image)):
                    return FAILED
                if _protected(ui) or _close_plate(ui.device.image):
                    return SKIP
                logger.info(f'T14 pl=10194: investigate the first upper pillar once at {fix.position}')
                ui.device.click(row.button)
                tapped, can_investigate, previous = True, False, None
                quiet = time.monotonic() + 9.
                continue
            logger.info('T14 pl=10194: confirmed the named upper guard at the first pillar')
            watcher = _GuardOnly(walk, pillar, goals, start, signal, deadline)
            result = _brief_encounter(ui, watcher)
            if result is not None:
                return result
            fought = True
            quiet = time.monotonic() + 9.
            previous = None
            continue
        previous = (signal, fix.position, view.copy(), row.center if can_investigate and state == start else None,
                    fix.camera, time.monotonic())
    return FAILED
