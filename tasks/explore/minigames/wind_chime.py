"""Wind chimes. Follow the short segments between the actual flowers, on foot."""
import math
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
    """A missing interaction alone does not permit a throw in combat or next to a wild Kibo.

    PL10113 12-15 06:37: the only plate was a Lv.12 加多利 far up the meadow (a 0.75 small plate at y=190),
    and the throw was refused. A far plate is not in the throw's way; a close ring, a special kibo or an
    enemy bar still stop it.
    """
    if not ui.is_in_main() or ui.is_field_combat() or ui.is_combo() or ui.appear(POPUP_CONFIRM):
        return False
    if ui.appear(MG_STRONGHOLD_TREASURE) or _active(ui):
        return False
    fix = _position(ui)
    if not fix or math.dist(fix.position, start[:2]) > 2.5:
        return False
    image = ui.device.image
    if ui.field_special_kibo() is not None or _close_plate(image) or enemy_bars(image):
        return False
    if ui.field_kibo_plates():
        logger.info('T06: far wild kibo plate, throwing at the sprite only')
    height = ui.nav_height_here(fix.position)
    return height is None or abs(height - start[2]) <= 3


def _read_entry(ui, spec, start, timeout):
    """Tap the sign's row after two identical reads at the sprite."""
    from tasks.explore.minigames.runner import find_safe_interact_row
    from tasks.explore.minigames.wind_contact import entry_risk

    previous = None
    glimpsed = False
    for _ in ui.loop(skip_first=False, timeout=timeout):
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM):
            return FAILED
        if ui.appear(MG_STRONGHOLD_TREASURE) or ui.is_field_combat() or ui.is_combo() or _active(ui):
            return SKIP
        fix = _position(ui)
        if not fix or math.dist(fix.position, start[:2]) > 2.5:
            previous = None
            continue
        height = ui.nav_height_here(fix.position)
        if height is not None and abs(height - start[2]) > 3.:
            return FAILED
        hit = find_safe_interact_row(ui.device.image, keywords=ENTRY_ROWS)
        if not hit:
            previous = None
            continue
        if hit[0] not in ENTRY_ROWS:
            return SKIP
        glimpsed = True
        if previous == hit[0]:
            if entry_risk(ui):
                return SKIP
            logger.info(f'T06 pl={spec.id}: {hit[0]} at {fix.position}')
            ui.device.click(hit[1])
            return True
        previous = hit[0]
    # A flickering interaction can mean the follower is already in place.
    # Never substitute a throw when the sign was visible but not confirmed.
    return FAILED if glimpsed else None


def start_trail(ui, spec, starter):
    """Several signs offer 调查 on arrival. Try that row before repositioning or using a follower."""
    start = spec.object_world_pos(starter)
    if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat():
        return FAILED
    if ui.appear(MG_STRONGHOLD_TREASURE) or _active(ui) or ui.is_combo():
        logger.info(f'T06 pl={spec.id}: other challenge or combat at the entrance')
        return SKIP
    row = _read_entry(ui, spec, start, 2.5)
    if row is not None:
        return row
    if spec.id == 10191 and game_lang() == 'cn':
        # The road and the floating island share the same horizontal
        # coordinates. Missing the upper prompt cannot authorise a cast.
        from tasks.explore.minigames.wind_ledge import under_island

        fix = _position(ui)
        if fix and under_island(ui.device.image, fix.position):
            logger.warning(f'T06 pl=10191: under the island at {fix.position}, the sign is 142 m above')
            return FAILED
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
    logger.info(f'T06 pl={spec.id}: throwing the follower at the sprite')
    ui.device.click(FIGHT_KIBO)
    ui._mg_settle(1.2)
    row = _read_entry(ui, spec, start, 4.)
    if row is None:
        ui._mg_diag(spec, 'no_trigger')
        logger.info(f'T06 pl={spec.id}: no interaction after the follower')
        return FAILED
    return row


def accepted(ui, spec):
    """The sign's row goes away when the sprite takes off. There is no challenge header for this type.

    12-10..12-11 (13 boards cleared): tap 调查, run the flowers in board order, open the chest. Every later
    attempt that waited for a timed header (12-13..12-15, 20215/20219/10114) or for each flower's beam stood
    still while the sprite played the melody, and failed.
    """
    from tasks.explore.minigames.runner import find_safe_interact_row

    gone = 0
    retapped = False
    seen = Timer(1.5).start()
    for _ in ui.loop(skip_first=False, timeout=Timer(5.)):
        if ui.appear(POPUP_CONFIRM) or ui.appear(MG_STRONGHOLD_TREASURE) or ui.is_field_combat():
            return False
        if not ui.is_in_main():
            ui.handle_guide_card()
            gone = 0
            continue
        if _active(ui):
            return True
        hit = find_safe_interact_row(ui.device.image, keywords=ENTRY_ROWS)
        if hit is None:
            gone += 1
            if gone >= 2:
                return True
            continue
        gone = 0
        if hit[0] in ('调查', '調べる') and seen.reached() and not retapped:
            logger.info(f'T06 pl={spec.id}: the row is still there, tapping it again')
            ui.device.click(hit[1])
            retapped = True
            seen.reset()
    logger.info(f'T06 pl={spec.id}: the sign row never went away')
    ui._mg_diag(spec, 'after_investigate')
    return False


def climb_gap(walk, a, b):
    """PL20215 rises 4.6 m across a 3.7 m blocked gap. PL10169 climbs a continuous slope."""
    if walk is None or b[2] - a[2] < 3.5 or walk.line(a[:2], b[:2]).blocked < 2:
        return False
    route = walk.mesh_route(a[:2], b[:2], radius=1.2, heights=(a[2], b[2]))
    return route is not None and route.status == 'no_route'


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


def _run(ui, spec, batch):
    """The proven sprint: one multi-waypoint pass on foot, no braking at each flower."""
    mount = ui.map_mount
    try:
        ui.map_mount = False
        return ui._mg_sprint_batch(spec.plane, [(p, 1.45) for p in batch], timeout=12.)
    finally:
        ui.map_mount = mount


def run_trail(ui, spec, start, path):
    if not accepted(ui, spec):
        return FAILED
    logger.info(f'T06 pl={spec.id}: following {len(path)} flowers in board order')
    walk = ui.nav_walk(spec.plane)
    batch = []
    previous = start
    for pos in path:
        if climb_gap(walk, previous, pos):
            if batch and not _run(ui, spec, batch):
                return FAILED
            batch.clear()
            if spec.forbid_fly or not ui.is_in_main() or not ui.collectible_flight_enabled(spec.plane):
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
    if batch and not _run(ui, spec, batch):
        logger.info(f'T06 pl={spec.id}: the flower run stopped')
        return FAILED
    return _reward(ui, spec)
