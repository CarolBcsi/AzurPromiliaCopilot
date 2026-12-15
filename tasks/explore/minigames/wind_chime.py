"""Wind chimes. Follow the short segments between the actual flowers, on foot."""
import math
import time
from types import SimpleNamespace

import cv2
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_STRONGHOLD_TREASURE, MG_SUBMAP_CHALLENGE_CHECK, MG_SUBMAP_RESTART
from module.base.lang import game_lang
from tasks.chest.chest import CHEST_INTERACTIONS
from tasks.combat.enemy import enemy_bars
from tasks.combat.field import FIGHT_KIBO
from tasks.explore.minigames.camps import _close_plate
from tasks.explore.minigames.race import crossed
from tasks.map.control.waypoint import GotoController, Waypoint
from tasks.map.resource.resource import bearing
from tasks.map.world.world import DONE, FAILED, SKIP

ENTRY_ROWS = ('风铃草', '光点群息灵', '调查', '調べる')


def flowers(spec):
    """The melody has one note per flc. des is a controller, up to 100 m from the real finish."""
    nodes = sorted(spec.objects_by_spawner(6021140), key=lambda o: o.idx)
    notes = spec.parsed_params().get('FlowerTriggerMelody', '').split('*')
    if not nodes or len(nodes) != len(notes) or len({o.idx for o in nodes}) != len(nodes):
        return []
    return [spec.object_world_pos(o) for o in nodes]


def _active(ui):
    # PL10191 overlaps the 11025 stronghold. All nine previous failure frames
    # show its treasure objective, including seven with the shared header.
    return not ui.appear(MG_STRONGHOLD_TREASURE) and (
        ui._mg_is_challenge_hud() or ui.match_white(MG_SUBMAP_CHALLENGE_CHECK, similarity=.83)
        or ui.appear(MG_SUBMAP_RESTART, similarity=.78))


def _position(ui):
    fix = ui.minimap.update(ui.device.image, rotation=False)
    if fix.position is None or not fix.local or fix.similarity < .68 or fix.inlier < .42:
        return None
    return fix


def _sprite_badge(image):
    """Track the red-and-white world marker above the sprite. Its disappearance only buys time."""
    if getattr(image, 'shape', ()) != (720, 1280, 3):
        return False
    area = image[125:300, 360:920]
    r, g, b = cv2.split(area)
    red = (r > 141) & (cv2.subtract(r, g) > 47) & (cv2.subtract(r, b) > 44)
    white = area.min(axis=2) > 180

    def density(mask):
        return cv2.boxFilter(mask.astype('uint8'), cv2.CV_32F, (50, 50), normalize=False,
                             borderType=cv2.BORDER_CONSTANT)

    return bool(((density(red) >= 450) & (density(white) >= 550)).any())


def safe_sprite_action(ui, start):
    """A missing interaction alone does not permit a throw in combat or near a wild Kibo."""
    if not ui.is_in_main() or ui.is_field_combat() or ui.is_combo() or ui.appear(POPUP_CONFIRM):
        return False
    if ui.appear(MG_STRONGHOLD_TREASURE) or _active(ui):
        return False
    fix = _position(ui)
    if not fix or math.dist(fix.position, start[:2]) > 2.5:
        return False
    if (ui.field_special_kibo() is not None or ui.field_kibo_plates()
            or _close_plate(ui.device.image) or enemy_bars(ui.device.image)):
        return False
    height = ui.nav_height_here(fix.position)
    return height is None or abs(height - start[2]) <= 3


def _read_entry(ui, spec, start, timeout, *, turned=False):
    """Wait for two consecutive exact readings at the sprite before tapping."""
    from tasks.explore.minigames.runner import find_safe_interact_row
    from tasks.explore.minigames.wind_contact import entry_risk
    from tasks.explore.minigames.wind_shore import shore_badge

    previous = None
    high = None
    glimpsed = False
    for _ in ui.loop(skip_first=False, timeout=timeout):
        prior_high, high = high, None
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM):
            return FAILED
        if ui.appear(MG_STRONGHOLD_TREASURE) or ui.is_field_combat() or ui.is_combo():
            return SKIP
        if _active(ui):
            return SKIP
        fix = _position(ui)
        if spec.id in (10113, 10191, 10114, 20215, 20219) and game_lang() == 'cn' and entry_risk(ui):
            return SKIP
        if not fix or math.dist(fix.position, start[:2]) > 2.5:
            previous = None
            continue
        height = ui.nav_height_here(fix.position)
        if height is not None and abs(height - start[2]) > 3.:
            return FAILED
        image = ui.device.image
        stamp = time.monotonic()
        hit = find_safe_interact_row(image, keywords=ENTRY_ROWS)
        if not hit:
            previous = None
            continue
        if turned and (hit[0] != '调查' or not _sprite_badge(ui.device.image) or ui._has_nav_context() is not True):
            return SKIP
        if hit[0] not in ENTRY_ROWS:
            return SKIP
        glimpsed = True
        elevated = False
        if (not turned and hit[0] == '调查' and spec.id in (10114, 20215, 20219) and game_lang() == 'cn'
                and getattr(ui, '_has_nav_context', lambda: False)() is True):
            from tasks.explore.minigames.wind_contact import _fresh
            from tasks.explore.minigames.wind_high_badge import high_badge, high_pair

            badge = high_badge(image)
            if badge is not None:
                if image is not ui.device.image or time.monotonic() - stamp > 1.25:
                    return SKIP
                high = stamp, fix, badge, _fresh(image, None)
                if prior_high is None:
                    previous = hit[0]
                    continue
                if not high_pair(ui, spec, start, prior_high, fix, image, badge, stamp):
                    return SKIP
                elevated = True
            elif prior_high is not None:
                # Do not let a disappearing tent fall through to a direct click.
                return SKIP
        if previous == hit[0]:
            if (spec.id == 10191 and game_lang() == 'cn'
                    and getattr(ui, '_has_nav_context', lambda: False)() is True
                    and (hit[0] != '调查' or not _sprite_badge(ui.device.image))):
                return SKIP
            if (hit[0] == '调查' and spec.id in (10114, 10191, 20215, 20219) and game_lang() == 'cn'
                    and (elevated or _sprite_badge(ui.device.image)
                         or (spec.id == 20219 and shore_badge(ui.device.image)))):
                if fix.plane != spec.plane or entry_risk(ui):
                    return SKIP
                if getattr(ui, '_has_nav_context', lambda: False)() is True:
                    from tasks.explore.minigames.wind_melody import prepare

                    melody = prepare(ui, spec, start, fix.position, flowers(spec))
                    if melody is None:
                        return FAILED
                    ui._wind_melody = melody
                    return True
                ui._wind_investigation = spec.id, fix.position
            logger.info(f'T06 pl={spec.id}: {hit[0]} at {fix.position}')
            ui.device.click(hit[1])
            return True
        previous = hit[0]
    # A flickering interaction can mean the follower is already in place.
    # Never substitute a throw when the sign was visible but not confirmed.
    return FAILED if glimpsed else None


def start_trail(ui, spec, starter):
    """Several signs offer 调查 on arrival. Try that row before repositioning or using a follower."""
    from tasks.explore.minigames.wind_contact import entry_risk, face_ledge_sprite

    start = spec.object_world_pos(starter)
    ui._wind_investigation = None
    vars(ui).pop('_wind_melody', None)
    if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat():
        return FAILED
    if ui.appear(MG_STRONGHOLD_TREASURE) or _active(ui) or ui.is_combo():
        logger.info(f'T06 pl={spec.id}: other challenge or combat at the entrance')
        return SKIP
    # PL10114 had a valid row at 1 m. Walking right through the sprite first
    # lost it on another run. A local fix and two exact reads govern the tap.
    if spec.id == 10114 and game_lang() == 'cn':
        from tasks.explore.minigames.wind_forest import face_first

        turned = face_first(ui, spec, start)
        if turned is True:
            return _read_entry(ui, spec, start, 4., turned=True) or SKIP
        # 08:11:26: the one-turn check at the eastern landing refused on its first frame,
        # with the single 调查 row and the sprite on screen. Read the sign as on any arrival.
        if turned is not None:
            logger.info('T06 pl=10114: no turn from the eastern landing, reading the sign here')
    row = _read_entry(ui, spec, start, 2.5)
    if row is not None:
        return row
    if spec.id == 10191 and game_lang() == 'cn':
        fix = _position(ui)
        if fix and .85 <= math.dist(fix.position, start[:2]) <= 2.45:
            row = face_ledge_sprite(ui, spec, start)
            if row is not None:
                return row
        if getattr(ui, '_has_nav_context', lambda: False)() is True:
            # The road and the floating island share the same horizontal
            # coordinates. Missing the upper prompt cannot authorise a cast.
            from tasks.explore.minigames.wind_ledge import under_island

            if fix and under_island(ui.device.image, fix.position):
                logger.warning(f'T06 pl=10191: under the island at {fix.position}, the sign is 142 m above')
                return FAILED
            return SKIP
    ui._mg_move_to(spec.plane, start, threshold=1.05, allow_fly=False, speed='walk', timeout=10.)
    if not ui.is_in_main() or ui.is_field_combat() or ui.appear(POPUP_CONFIRM):
        return FAILED
    if ui.appear(MG_STRONGHOLD_TREASURE) or _active(ui) or ui.is_combo():
        return SKIP
    # An approach may time out within interaction range, or overshoot. Check
    # the fresh position before facing the sprite and before any follower input.
    fix = _position(ui)
    if not fix or math.dist(fix.position, start[:2]) > 2.5:
        return FAILED
    if spec.id in (10113, 10191, 10114, 20215, 20219) and game_lang() == 'cn' and entry_risk(ui):
        return SKIP
    ui._mg_face_nearby(start)
    row = _read_entry(ui, spec, start, 2.5)
    if row is not None:
        return row
    if starter.tag != 'qikbo' or not safe_sprite_action(ui, start):
        return SKIP
    if not ui.follower_set(True) or not safe_sprite_action(ui, start):
        return SKIP
    ui._aim_at_puzzle_target(SimpleNamespace(position=start[:2]))
    row = _read_entry(ui, spec, start, 2.)
    if row is not None:
        return row
    if not safe_sprite_action(ui, start):
        return SKIP
    # PL10114: the first successful prompt appeared two seconds after the
    # follower landed. Never repeat the cast when there is no response.
    ui.device.click(FIGHT_KIBO)
    ui._mg_settle(1.2)
    row = _read_entry(ui, spec, start, 4.)
    if row is None:
        ui._mg_diag(spec, 'no_trigger')
        logger.info(f'T06 pl={spec.id}: no interaction after the follower')
        return FAILED
    return row


def wait_started(ui, spec, start):
    """A tap on 调查 by itself does not establish that the flower trail has started."""
    pending = vars(ui).pop('_wind_investigation', None)
    if pending and pending[0] == spec.id and game_lang() == 'cn':
        return _wait_for_melody(ui, spec, start, pending[1])
    active = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(5)):
        if ui.appear(POPUP_CONFIRM) or ui.appear(MG_STRONGHOLD_TREASURE) or ui.is_field_combat():
            return False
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
    ui._mg_diag(spec, 'after_investigate')
    return False


def _wait_for_melody(ui, spec, start, origin):
    """PL20215 lit the first flower 3.3s after 调查. The sprite was still moving at 5.2s."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    # Give a visible transition time for the rest of the notes. Neither
    # the particles nor the disappearing row ever authorize a sprint.
    initial = Timer(5.).start()
    extended = False
    active = missing = 0
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(min(35., 5. + 2. * len(flowers(spec))))):
        if not extended and initial.reached():
            break
        image = ui.device.image
        if (not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.appear(MG_STRONGHOLD_TREASURE)
                or ui.is_mounted() or ui.is_flying() or ui.is_field_combat() or ui.is_combo()
                or ui.is_auto_fighting() or enemy_bars(image)):
            return False
        fix = _position(ui)
        if (not fix or fix.plane != spec.plane or math.dist(fix.position, start[:2]) > 2.5
                or math.dist(fix.position, origin) > .5 or ui.field_special_kibo() is not None
                or ui.field_kibo_plates() or _close_plate(image)):
            return False
        sample = image[120:540:8, 240:1060:8].tobytes()
        if sample == previous:
            continue
        previous = sample
        if _active(ui):
            active += 1
            if active >= 2:
                return True
            continue
        active = 0
        if extended:
            continue
        if _sprite_badge(image):
            missing = 0
            continue
        rows = [r for r in OCR_MG_INTERACT.detect_and_ocr(image)
                if 775 <= r.center[0] <= 915 and 310 <= r.center[1] <= 415]
        if rows:
            return False
        missing += 1
        if missing >= 2:
            logger.info(f'T06 pl={spec.id}: sprite marker and row gone, waiting for the melody HUD')
            extended = True
    logger.info(f'T06 pl={spec.id}: no verified challenge HUD after investigation')
    ui._mg_diag(spec, 'after_investigate')
    return False


def climb_gap(walk, a, b):
    """PL20215 rises 4.6 m across a 3.7 m blocked gap. PL10169 climbs a continuous slope."""
    if walk is None or b[2] - a[2] < 3.5 or walk.line(a[:2], b[:2]).blocked < 2:
        return False
    route = walk.mesh_route(a[:2], b[:2], radius=1.2, heights=(a[2], b[2]))
    return route is not None and route.status == 'no_route'


def _crossings(previous, here, path, index):
    """A slow frame can span two short legs. Only advance in observed travel order."""
    if not crossed(previous, here, path[index], radius=1.45):
        return index
    index += 1
    if previous is None or index >= len(path):
        return index
    dx, dz = here[0] - previous[0], here[1] - previous[1]
    length = math.hypot(dx, dz)
    if not .5 < length <= 12.:
        return index

    def along(point):
        return ((point[0] - previous[0]) * dx + (point[1] - previous[1]) * dz) / length

    # PL10113's opening sequence is spaced 4.0, 4.2 and 3.9 m apart.
    # A flower behind the last crossing can be close on a hairpin turn.
    while (index < len(path) and along(path[index]) > max(0., along(path[index - 1]))
           and crossed(previous, here, path[index], radius=1.45)):
        index += 1
    return index


def _running_aim(previous, here, target, elapsed):
    """Aim from the estimated position when the turn takes effect, never use it to count a flower."""
    if previous is None or not .18 <= elapsed <= 1.15:
        return None
    drift = math.dist(previous, here)
    gap = math.dist(here, target[:2])
    if not (1. <= drift <= 8. and 3. <= drift / elapsed <= 8. and gap >= 2.):
        return None
    # PL10113: 4 m flower spacing. Continuing the old input through
    # the next turn can carry us across the chord but outside the flower.
    ratio = min(.18 / elapsed, .5 * gap / drift)
    ahead = tuple(a + (a - b) * ratio for a, b in zip(here, previous))
    return bearing(ahead, target)


def _sprint(ui, path, budget):
    """Direct minimap steering. A 5.9 m leg at PL10114 previously expanded into 12 via points."""
    previous = None
    index = 0
    controller = None
    lost = Timer(2.5)
    missing = 0
    last_time = 0.
    ui.device.screenshot_interval_set(ui.GOTO_SCREENSHOT_INTERVAL)
    try:
        with ui.joystick as stick:
            for _ in ui.loop(skip_first=False):
                if (budget.reached() or not ui.is_in_main() or ui.is_mounted() or ui.is_field_combat()
                        or ui.appear(POPUP_CONFIRM) or ui.appear(MG_STRONGHOLD_TREASURE)):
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
                reached = _crossings(previous, here, path, index)
                if reached != index:
                    index = reached
                    controller = None
                    logger.info(f'T06: crossed flower {index}/{len(path)} at {here}')
                    if index == len(path):
                        return True
                if not active:
                    stick.release()
                    previous = controller = None
                    continue
                target = path[index]
                now = budget.current_time()
                aim = _running_aim(previous, here, target, now - last_time)
                previous, last_time = here, now
                if controller is None:
                    waypoint = Waypoint(target[:2], threshold=1.45, height=target[2], precise=True, timeout=9.)
                    controller = GotoController(waypoint, end=False)
                controller.camera_hint(fix.camera)
                command = controller.step(here, now, local=fix.local)
                if command.action in ('steer', 'jump'):
                    stick.camera = command.camera
                    stick.steer(aim if aim is not None and command.action == 'steer' else command.bearing, run=True)
                    if command.action == 'jump':
                        stick.jump()
                elif command.action == 'release':
                    stick.release()
                    previous = None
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
    if (not ui.is_in_main() or ui.is_field_combat() or ui.appear(POPUP_CONFIRM)
            or ui.appear(MG_STRONGHOLD_TREASURE)):
        return FAILED
    ui._mg_move_to(spec.plane, pos, threshold=1.45, allow_fly=False, timeout=12.)
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(5.)):
        if (not ui.is_in_main() or ui.is_field_combat() or _active(ui) or ui.appear(POPUP_CONFIRM)
                or ui.appear(MG_STRONGHOLD_TREASURE)):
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
    melody = vars(ui).pop('_wind_melody', None)
    if melody is not None:
        if melody.spec != spec or path != melody.path or game_lang() != 'cn':
            return FAILED
        if spec.id == 10191:
            sprites = spec.objects_by_tag('qikbo')
            if len(sprites) != 1 or sprites[0].spawner != 6021220 or start != spec.object_world_pos(sprites[0]):
                return FAILED
        elif start != spec.pos:
            return FAILED
        return DONE if melody.follow() == DONE else FAILED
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
            # Landing can carry the character beyond the ledge. Verify the last
            # flower again before starting the upper segment on foot.
            landed = _position(ui)
            if not landed or math.dist(landed.position, pos[:2]) > 1.45:
                return FAILED
            height = ui.nav_height_here(landed.position)
            if height is not None and abs(height - pos[2]) > 2.:
                return FAILED
        else:
            batch.append(pos)
        previous = pos
    if batch and not _sprint(ui, batch, budget):
        return FAILED
    return _reward(ui, spec)
