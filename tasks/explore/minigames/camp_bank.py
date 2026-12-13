"""Keep PL20286's quiet check on the dry strip between group 6418 and its chest."""
import math
import time
from dataclasses import replace

import cv2
import numpy as np

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.chest.chest import CHEST_INTERACTIONS
from tasks.chest.indicator import chest_indicators
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _clear_pad, _floor, _samples
from tasks.explore.minigames.camp_boundary import TERRITORY
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.keywords import WorldInteraction_23
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.target import select_targets
from tasks.map.world.world import DONE, FAILED, SKIP

BANK = (741., 2.5)


def _layout(spec):
    if (game_lang() != 'cn' or not spec or spec.id != 20286 or spec.type != 12 or spec.plane != 101000
            or spec.is_three_star or spec != minigame_spec(20286)):
        return None
    guards = spec.objects_by_spawner(99010, 99016)
    chests = spec.objects_by_spawner(50030)
    if len(guards) != 1 or guards[0].expand_id != 6418 or len(chests) != 1:
        return None
    guard, reward = spec.object_world_pos(guards[0]), spec.object_world_pos(chests[0])
    if (math.dist(guard, (736.675, 2.209, 240.555)) > .1 or reward != spec.pos
            or math.dist(reward, (744.333, 3.783, 241.15)) > .1):
        return None
    return guard, reward


def _clear(ui, spec, walk, start, end, guard):
    mesh = getattr(walk, 'mesh', None)
    if (mesh is None or mesh.tags is None or mesh.vertex_y is None
            or not ui.nav_flight_clear_of_gates(spec.plane, start, end)):
        return False
    line = walk.line(start, end)
    if line.water or line.steep or line.is_blocked:
        return False
    for p in (start, *_samples(start, end, .3)):
        y = _floor(mesh, p)
        if (y is None or abs(y - spec.pos[2]) > .8 or math.dist(p, guard[:2]) > 12.
                or math.dist(p, TERRITORY) <= 8. or ui.nav_gate_at(spec.plane, p)):
            return False
    path = mesh.route(start, end, heights=(_floor(mesh, start), _floor(mesh, end)), radius=.6)
    return path.status == 'mesh' and path.points == [end]


def bank_route_target(ui, target):
    """Keep the original key and both gate checks. The old landing was east of the chest."""
    if target.ref != 20286 or target.plane != 101000 or target.spawner != 12:
        return target
    spec = minigame_spec(target.ref)
    layout = _layout(spec)
    if (not layout or target != spec.to_route_target() or spec.forbid_fly or spec.forbid_mount
            or ui.nav_fly_has_stamina is not False or ui.nav_gate_at(spec.plane, target.position)):
        return target
    guard, reward = layout
    walk = ui.nav_walk(spec.plane)
    if not all(_clear(ui, spec, walk, BANK, dest[:2], guard) for dest in (guard, reward)):
        return target
    height = _floor(walk.mesh, BANK)
    if (not _clear_pad(walk, BANK, height) or ui._nav_target_has_roof(spec.plane, BANK, height=height)
            or any(math.dist(obj.position, BANK) < 12. for obj in select_targets(
                spec.plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo']))):
        return target
    return replace(target, position=BANK, height=height)


def _observe(ui, spec, mesh, guard, deadline, *, chest=False):
    """Two fresh, stationary views. Contact only hands off to the existing combat observation."""
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(5., count=3)):
        image = ui.device.image
        if (time.monotonic() >= deadline or getattr(image, 'shape', None) != (720, 1280, 3)
                or not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui._mg_is_challenge_hud()
                or ui.is_mounted() or ui.is_flying() or boss_hp_ratio(image) is not None
                or boss_active_layer_ratio(image) is not None):
            return FAILED
        fix = ui.minimap.update(image, rotation=False)
        here = fix.position
        if (not fix.local or fix.plane != spec.plane or here is None or fix.camera is None
                or not (fix.similarity >= .68 and fix.inlier >= .42) or math.dist(here, guard[:2]) > 12.
                or math.dist(here, TERRITORY) <= 8. or ui.nav_gate_at(spec.plane, here)):
            return FAILED
        height, tracked = _floor(mesh, here), ui.nav_height_here(here)
        if (height is None or abs(height - spec.pos[2]) > .8
                or (tracked is not None and abs(height - tracked) > 1.25)):
            return FAILED
        if _protected(ui) or _close_plate(image):
            return SKIP
        if ui.is_field_combat() or ui.is_auto_fighting() or ui.is_combo() or enemy_bars(image):
            return 'combat'
        view = image[60:600:8, 150:1100:8]
        if previous is not None and np.count_nonzero(cv2.absdiff(previous[2], view).max(axis=2) > 20) < 8:
            continue
        centre = None
        if chest:
            markers = chest_indicators(ui)
            if (not .6 <= math.dist(here, spec.pos[:2]) <= 1.8 or len(markers) != 1
                    or markers[0].distance != 1 or markers[0].side):
                return FAILED
            rows = ui.interact_rows(CHEST_INTERACTIONS)
            if rows:
                if (len(rows) != 1 or rows[0].matched_keyword != WorldInteraction_23
                        or rows[0].ocr_text != WorldInteraction_23.cn or math.dist(rows[0].center, (809, 364)) > 10.):
                    return FAILED
                centre = rows[0].center
        if (previous is not None and math.dist(previous[0], here) <= .3
                and abs(angle_diff(previous[1], fix.camera)) <= 8. and (previous[3] is None) == (centre is None)):
            if centre is not None:
                if math.dist(centre, previous[3]) > 6. or time.monotonic() >= deadline:
                    return FAILED
                if not ui.interact_until_gone(CHEST_INTERACTIONS, wait=1., taps=1, settle=.6):
                    return FAILED
                ui.chest_count += 1
                return DONE
            return fix
        previous = here, fix.camera, view.copy(), centre
    return FAILED


def quiet_bank_visit(ui, spec, here, reward, deadline, *, after_fight=False):
    """No blind replans. The 02:05 westward walk went east and the return ended in water 60 m away."""
    layout = _layout(spec)
    if not layout or layout[1] != reward or not ui._has_nav_context():
        return FAILED
    guard = layout[0]
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return FAILED
    fix = _observe(ui, spec, mesh, guard, deadline)
    if isinstance(fix, str):
        return fix
    if math.dist(here, fix.position) > .6:
        return FAILED
    stages = [reward] if after_fight or math.dist(fix.position, reward[:2]) <= 1.8 else [guard, reward]
    for dest in stages:
        goal = dest[:2]
        threshold = 2.5 if dest == guard else 1.5
        for _ in range(10):
            here = fix.position
            gap = math.dist(here, goal)
            if gap <= threshold:
                break
            if (time.monotonic() >= deadline or not _clear(ui, spec, walk, here, goal, guard)
                    or not _clear_pad(walk, here, _floor(mesh, here))):
                return FAILED
            heading = bearing(here, goal) - fix.camera - GotoController.CONE_OFFSET
            duration = min(1050, max(150, round((gap - threshold + .25) * 1000 / MotionModel.WALK_SPEED)))
            walk_pulse(ui.device, heading, duration)
            ui._mg_settle(.5)
            fix = _observe(ui, spec, mesh, guard, deadline)
            if isinstance(fix, str):
                return fix
            if math.dist(fix.position, here) > 2.25 or math.dist(fix.position, goal) >= gap - .08:
                logger.info(f'T12 pl=20286: stop after unconfirmed step from {here} to {fix.position}')
                return FAILED
        if math.dist(fix.position, goal) > threshold or time.monotonic() >= deadline:
            return FAILED
        if dest == reward:
            fix = _observe(ui, spec, mesh, guard, deadline, chest=True)
            if isinstance(fix, str):
                return fix
        direction = bearing(fix.position, goal)
        if math.dist(fix.position, goal) >= .5 and abs(angle_diff(direction, fix.camera)) > 15.:
            ui.camera_set(direction, threshold=12, trials=2)
        fix = _observe(ui, spec, mesh, guard, deadline, chest=dest == reward)
        if isinstance(fix, str):
            return fix
    return FAILED
