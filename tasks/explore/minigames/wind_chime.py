"""Wind chimes. Follow the short segments between the actual flowers, on foot."""
import math

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK, MG_SUBMAP_RESTART
from tasks.chest.chest import CHEST_INTERACTIONS
from tasks.explore.minigames.race import crossed
from tasks.map.control.waypoint import GotoController, Waypoint
from tasks.map.world.world import DONE, FAILED


def flowers(spec):
    """The melody has one note per flc. des is a controller, up to 100 m from the real finish."""
    nodes = sorted(spec.objects_by_spawner(6021140), key=lambda o: o.idx)
    notes = spec.parsed_params().get('FlowerTriggerMelody', '').split('*')
    if not nodes or len(nodes) != len(notes) or len({o.idx for o in nodes}) != len(nodes):
        return []
    return [spec.object_world_pos(o) for o in nodes]


def _active(ui):
    return (ui._mg_is_challenge_hud() or ui.match_white(MG_SUBMAP_CHALLENGE_CHECK, similarity=.83)
            or ui.appear(MG_SUBMAP_RESTART, similarity=.78))


def _position(ui):
    fix = ui.minimap.update(ui.device.image, rotation=False)
    if fix.position is None or fix.similarity < .68 or fix.inlier < .42:
        return None
    return fix


def safe_sprite_action(ui, start):
    """A missing interaction alone does not permit a throw in combat or near a wild Kibo."""
    if not ui.is_in_main() or ui.is_field_combat() or ui.field_special_kibo() is not None or ui.field_kibo_plates():
        return False
    fix = _position(ui)
    if not fix or math.dist(fix.position, start[:2]) > 2.5:
        return False
    height = ui.nav_height_here(fix.position)
    return height is None or abs(height - start[2]) <= 3


def wait_started(ui, spec, start):
    """A tap on 调查 by itself does not establish that the flower trail has started."""
    active = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(5)):
        if not ui.is_in_main():
            active = 0
            ui.handle_guide_card()
            continue
        if _active(ui):
            active += 1
            if active >= 2:
                return True
        else:
            active = 0
    logger.info(f'T06 pl={spec.id}: no challenge HUD after 调查 at {start[:2]}')
    return False


def climb_gap(walk, a, b):
    """PL20215 rises 4.6 m across a 3.7 m blocked gap. PL10169 climbs a continuous slope."""
    if walk is None or b[2] - a[2] < 3.5 or walk.line(a[:2], b[:2]).blocked < 2:
        return False
    route = walk.mesh_route(a[:2], b[:2], radius=1.2, heights=(a[2], b[2]))
    return route is not None and route.status == 'no_route'


def _sprint(ui, path, budget):
    """Direct minimap steering. A 5.9 m leg at PL10114 previously expanded into 12 via points."""
    previous = None
    index = 0
    controller = None
    lost = Timer(2.5)
    missing = 0
    ui.device.screenshot_interval_set(ui.GOTO_SCREENSHOT_INTERVAL)
    try:
        with ui.joystick as stick:
            for _ in ui.loop(skip_first=False):
                if budget.reached() or not ui.is_in_main() or ui.is_mounted() or ui.is_field_combat():
                    return False
                active = _active(ui)
                missing = 0 if active else missing + 1
                if missing >= 2:
                    logger.info(f'T06: challenge ended before flower {index + 1}/{len(path)}')
                    return False
                fix = _position(ui)
                if fix is None or fix.camera is None:
                    stick.release()
                    previous = controller = None
                    if lost.start().reached():
                        return False
                    continue
                lost.clear()
                here = fix.position
                ui.nav_height_track(here)
                if not fix.local:
                    previous = None
                if crossed(previous, here, path[index], radius=1.45):
                    index += 1
                    controller = None
                    logger.info(f'T06: crossed flower {index}/{len(path)} at {here}')
                    if index == len(path):
                        return True
                if not active:
                    stick.release()
                    previous = controller = None
                    continue
                previous = here
                target = path[index]
                if controller is None:
                    waypoint = Waypoint(target[:2], threshold=1.45, height=target[2], precise=True, timeout=9.)
                    controller = GotoController(waypoint, end=False)
                controller.camera_hint(fix.camera)
                command = controller.step(here, budget.current_time(), local=fix.local)
                if command.action in ('steer', 'jump'):
                    stick.camera = command.camera
                    stick.steer(command.bearing, run=True)
                    if command.action == 'jump':
                        stick.jump()
                elif command.action == 'release':
                    stick.release()
                elif command.is_end:
                    logger.info(f'T06: flower {index + 1} {command.action} at {here}')
                    return False
                ui.device.stuck_record_clear()
    finally:
        ui.device.screenshot_interval_set()
    return False


def _reward(ui, spec):
    """Only the chest at this challenge's finish is evidence. Never harvest an unrelated field chest."""
    chests = spec.objects_by_spawner(50030)
    if len(chests) != 1:
        return FAILED
    pos = spec.object_world_pos(chests[0])
    ui._mg_settle(.7)
    if not ui.is_in_main() or ui.is_field_combat():
        return FAILED
    ui._mg_move_to(spec.plane, pos, threshold=1.45, allow_fly=False, timeout=12.)
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(5.)):
        if not ui.is_in_main() or ui.is_field_combat() or _active(ui):
            previous = None
            continue
        fix = _position(ui)
        if not fix or math.dist(fix.position, pos[:2]) > 2.2:
            previous = None
            continue
        if previous is not None and math.dist(previous, fix.position) <= .45:
            if ui.interact_until_gone(CHEST_INTERACTIONS, wait=3., settle=.6):
                ui.chest_count += 1
                return DONE
            return FAILED
        previous = fix.position
    return FAILED


def run_trail(ui, spec, start, path):
    if not wait_started(ui, spec, start):
        return FAILED
    budget = Timer(100.).start()
    walk = ui.nav_walk(spec.plane)
    batch = []
    previous = start
    for pos in path:
        if climb_gap(walk, previous, pos):
            if batch and not _sprint(ui, batch, budget):
                return FAILED
            batch.clear()
            if (budget.reached() or spec.forbid_fly or not ui.is_in_main() or not _active(ui)
                    or not ui.collectible_flight_enabled(spec.plane)):
                return FAILED
            # Reuse the normal climb and landing checks only for the confirmed gap.
            logger.info(f'T06 pl={spec.id}: climbing the disconnected ledge at {pos}')
            if not ui._mg_move_to(spec.plane, pos, threshold=1.4, allow_fly=True, timeout=12.):
                return FAILED
            ui._mg_dismount()
        else:
            batch.append(pos)
        previous = pos
    if batch and not _sprint(ui, batch, budget):
        return FAILED
    return _reward(ui, spec)
