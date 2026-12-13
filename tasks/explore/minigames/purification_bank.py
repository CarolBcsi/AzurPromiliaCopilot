"""PL20127: stop at the edge of the purification fight and recheck the first wave in place."""
import math
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.combat.field import ENEMY_TOP_BAR_Y, FAR_BAR_HEIGHT
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.camp_boundary import PursuitStopped
from tasks.explore.minigames.camps import OCR_WAVE_CURRENT, OCR_WAVE_TOTAL, _close_plate, _guards, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.world.world import FAILED

NEIGHBOUR = (-175.4, 432.8)  # fixed group 5236


class _BlockedApproach(PursuitStopped):
    """Only a measured outward step can lead to another look at the same guard."""


def _outside(mesh, here, guards):
    # At 15:23:09 the player had followed a target to within 4.1 m
    # of a different spawn. Dry land alone cannot verify its identity.
    if (math.dist(here, NEIGHBOUR) <= 8.
            and all(math.dist(here, g[:2]) > 8. for g in guards)):
        return True
    # PL20127: at z=422.33 even a close attack could carry the player
    # into the water. At z=420.7 there was no ground under the fix.
    if here[1] < 430.:
        return (_floor(mesh, here) is None
                or any(mesh.tags[t] == WATER_TAG for _, t in mesh._bucket_candidates(here, 4.)))
    return False


class _BankGuard:
    def __init__(self, spec):
        self.spec = spec
        self.guards = _guards(spec)
        self.blocked_at = None
        self.holds = 0

    def hold(self, ui, bars):
        """Decline unsafe actions only. The existing dry-route and field checks still run otherwise."""
        stamp = time.monotonic()
        if (not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_mounted() or ui.is_flying()):
            ui.control_release()
            raise PursuitStopped('unexpected HUD at the bank')
        fix = ui.minimap.update(ui.device.image, rotation=False)
        here = fix.position
        if (here is None or not fix.local or fix.plane != self.spec.plane
                or not (fix.similarity >= .68 and fix.inlier >= .42)
                or math.dist(here, self.spec.pos[:2]) > self.spec.range):
            ui.control_release()
            raise PursuitStopped('lost the local position')
        if _protected(ui) or _close_plate(ui.device.image):
            ui.control_release()
            raise PursuitStopped('protected kibo or plate', 'avoid')
        mesh = getattr(ui.nav_walk(self.spec.plane), 'mesh', None)
        if (mesh is None or mesh.tags is None or mesh.vertex_y is None or _outside(mesh, here, self.guards)):
            ui.control_release()
            raise PursuitStopped('outside the verified bank')
        far = bars and all(ENEMY_TOP_BAR_Y < b.y < 300 and b.h <= FAR_BAR_HEIGHT for b in bars)
        if not far:
            return False
        if fix.camera is None or not math.isfinite(fix.camera):
            ui.control_release()
            raise PursuitStopped('missing pursuit heading')
        # Match the 0.6s field walk plus coast. Both observed headings
        # (252°, 229°) had dry ground but led into the neighbouring group.
        dx = max(-1., min(1., (bars[0].center[0] - 640) / 320.))
        angle = math.radians(fix.camera + GotoController.CONE_OFFSET) + math.atan(dx)
        end = here[0] + 5. * math.sin(angle), here[1] + 5. * math.cos(angle)
        unsafe = _outside(mesh, end, self.guards)
        if not unsafe and time.monotonic() - stamp <= .5:
            self.blocked_at = None
            return False
        ui.control_release()
        if self.blocked_at is None:
            logger.info(f'T03 pl=20127: holding at {here} before leaving the guard area')
            self.blocked_at = here
            self.since = stamp
        self.holds += 1
        if self.holds >= 4 or stamp - self.since >= 2.5:
            if unsafe and math.dist(here, self.blocked_at) <= .55:
                raise _BlockedApproach('outward approach blocked')
            raise PursuitStopped('no safe pursuit at the bank')
        return True


def _return_path(ui, spec, walk, here, guard):
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None or math.dist(here, guard[:2]) > 12.:
        return False
    y = _floor(mesh, here)
    if y is None or abs(y - guard[2]) > .8:
        return False
    path = mesh.route(here, guard[:2], heights=(y, guard[2]), radius=1.5)
    if (path.status != 'mesh' or not path.points or math.dist(path.points[-1], guard[:2]) > .5
            or walk.length(here, path.points) > 13.):
        return False
    for end in path.points:
        if hasattr(end, 'kind') or not ui.nav_flight_clear_of_gates(spec.plane, here, end):
            return False
        line = walk.line(here, end)
        if line.is_blocked or line.water or line.steep:
            return False
        for p in _samples(here, end, .3):
            floor = _floor(mesh, p)
            if floor is None or abs(floor - y) > .5 or abs(floor - guard[2]) > .8:
                return False
            y = floor
        here = end
    return True


def _look_back(ui, spec, anchor, deadline):
    """Only turn toward the original first group. Leave the decision to the next wave observation."""
    guard = _guards(spec)[0]
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(4., count=3)):
        image = ui.device.image
        if (deadline - time.monotonic() < 3. or getattr(image, 'shape', None) != (720, 1280, 3)
                or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
                or not ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.75)
                or ui.is_flying() or ui.is_mounted() or ui.is_field_combat() or ui.is_auto_fighting()):
            return FAILED
        fix = ui.minimap.update(image, rotation=False)
        here = fix.position
        if (here is None or not fix.local or fix.plane != spec.plane or fix.camera is None
                or not (fix.similarity >= .68 and fix.inlier >= .42) or math.dist(here, anchor) > .55):
            return FAILED
        if _protected(ui) or _close_plate(image):
            return 'avoid'
        if ui.is_combo() or enemy_bars(image) or enemy_bars(cv2.addWeighted(image, 1.5, image, 0., -85.)):
            previous = None
            continue
        if (OCR_WAVE_CURRENT.ocr_single_line(image).strip() != '0'
                or OCR_WAVE_TOTAL.ocr_single_line(image).strip() != '3'):
            return FAILED
        sample = image[60:600:8, 150:1100:8]
        if (previous and math.dist(previous[0], here) <= .35 and abs(angle_diff(previous[1], fix.camera)) < 8.
                and np.count_nonzero(cv2.absdiff(sample, previous[2]).max(axis=2) > 20) >= 8):
            if (not _return_path(ui, spec, ui.nav_walk(spec.plane), here, guard)
                    or deadline - time.monotonic() < 3.
                    or not ui.camera_set(bearing(here, guard), threshold=15, trials=1)):
                return FAILED
            logger.info(f'T03 pl=20127: recheck wave 0/3 from the same bank at {here}')
            return 'none'
        previous = here, fix.camera, sample.copy()
    return FAILED


def fight_on_bank(ui, spec, timeout, *, review=False):
    """Reuse the existing FieldCombat hook for one encounter, restoring it even on an interruption."""
    if game_lang() != 'cn' or spec.id != 20127 or spec.type != 3 or spec.plane != 101000:
        return ui.field_fight(provoke=False, timeout=timeout, shiny_action='abort')
    first = spec.objects_by_tag('monster_1')
    if spec != minigame_spec(20127) or len(first) != 1 or first[0].expand_id != 1761:
        return FAILED
    guard = _BankGuard(spec)
    previous = getattr(ui, '_mg_camp_pursuit', None)
    deadline = time.monotonic() + timeout
    ui._mg_camp_pursuit = guard
    try:
        return ui.field_fight(provoke=False, timeout=timeout, shiny_action='abort')
    except PursuitStopped as exc:
        ui.device.screenshot_interval_set()
        logger.info(f'T03 pl=20127: stopped the encounter, {exc}')
        if (review and isinstance(exc, _BlockedApproach) and guard.blocked_at is not None
                and math.dist(guard.blocked_at, (-167.39, 440.66)) <= .65):
            return _look_back(ui, spec, guard.blocked_at, deadline)
        return exc.result
    finally:
        ui._mg_camp_pursuit = previous
