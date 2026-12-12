"""T24 starts at a sign. Keep the countdown separate from the active, timed game."""
import math

from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import MG_CHALLENGE_CHECK, MG_EXIT, MG_SUBMAP_CHALLENGE_CHECK
from tasks.map.world.world import FAILED, SKIP


def _protected(ui):
    return ui.field_special_kibo() is not None or bool(ui.field_kibo_plates())


def _at_sign(ui, pos):
    fix = ui.minimap.update(ui.device.image, rotation=False)
    return (fix.position is not None and fix.similarity >= 0.68 and fix.inlier >= 0.42
            and math.dist(fix.position, pos[:2]) <= 2.0)


def observe_mole(ui, spec):
    """Only start on a known entry. A world-space yellow patch cannot identify a live target."""
    from tasks.explore.minigames.runner import find_safe_interact_row

    entries = spec.objects_by_spawner(6040761)
    holes = spec.objects_by_spawner(6040770)
    if len(entries) != 1 or not holes or not spec.objects_by_spawner(6040760, 6040780):
        return SKIP
    sign = spec.object_world_pos(entries[0])
    ui._mg_dismount()
    if not ui.is_in_main() or ui.is_field_combat() or _protected(ui):
        return SKIP
    if not ui._mg_move_to(spec.plane, sign, threshold=1.65, allow_fly=False, timeout=18.):
        return FAILED
    previous = False
    for _ in ui.loop(skip_first=False, timeout=5.):
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat():
            return FAILED
        if _protected(ui):
            return SKIP
        row = find_safe_interact_row(ui.device.image, keywords=('阅读',))
        valid = bool(row and row[0] == '阅读' and _at_sign(ui, sign))
        if previous and valid:
            ui.device.click(row[1])
            break
        previous = valid
    else:
        return FAILED

    # PL12055: the normal menu and quest list are still visible during the 3-2-1 banner.
    # The active target and the decoy are separate prefabs. Neither has a validated screen
    # detector yet, so observe the actual challenge HUD without moving or using an attack.
    frames = 0
    for _ in ui.loop(skip_first=False, timeout=17.):
        if ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or ui.is_field_combat():
            return FAILED
        if _protected(ui):
            return SKIP
        active = (ui.appear(MG_CHALLENGE_CHECK) and ui.appear(MG_EXIT)) or ui.appear(MG_SUBMAP_CHALLENGE_CHECK)
        frames = frames + 1 if active else 0
        if frames == 2:
            logger.info(f'T24 pl={spec.id}: challenge HUD after reading sign, {len(holes)} holes')
            ui._mg_diag(spec, 'mole_hud')
    return FAILED
