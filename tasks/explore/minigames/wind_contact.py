"""The investigation prompt of the wind signs, and the tent of the lower one of two at the same place."""
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_STRONGHOLD_TREASURE
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.camps import _close_plate
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.marker import MarkerConfirmation


def entry_risk(ui):
    """Whether tapping the 调查 row of a wind sign is unsafe now.

    The tap only interacts with the sign. A passive wild kibo near the sign
    (PL10113 Lv.12 加多利, PL20215 Lv.66 雷咚咚 on 12-15 06:02/06:07) is not
    touched by it, so its plate is logged and the entry goes on. A special
    kibo or an aggroed enemy still stops the entry. The follower throw in
    wind_chime.safe_sprite_action refuses on a close ring.
    """
    if ui.field_special_kibo() is not None:
        logger.warning('T06: special kibo in the protection radius, leaving')
        return True
    if enemy_bars(ui.device.image):
        logger.warning('T06: enemy bar at the sign, leaving')
        return True
    if ui.field_kibo_plates() or _close_plate(ui.device.image):
        logger.info('T06: passive wild kibo plate near the sign, interaction only')
    return False


def _quiet(ui):
    from tasks.explore.minigames.wind_chime import _active

    return (getattr(ui.device.image, 'shape', None) == (720, 1280, 3) and ui.is_in_main()
            and not ui.appear(POPUP_CONFIRM) and not ui.appear(MG_STRONGHOLD_TREASURE)
            and not _active(ui) and not ui.is_field_combat() and not ui.is_combo() and not ui.is_auto_fighting()
            and not ui.is_mounted() and not ui.is_flying() and not ui.is_field_locked_on()
            and ui.is_hp_bar() and .45 < ui.hp_ratio() <= 1.)


def read_lower_tick(ui):
    """
    The tent of 10113 from where she stands: the landing of the 倚风林地 node, 22 m from the sign.

    The upper ledge's 10194 has its tent 9.8 pixels west of it. That one covers no part of the tick, and a tent is
    looked for within two pixels of its place.

    12-16 19:51: read right after the teleport landing, it gave nothing in 3 s; allow 6 s.

    Returns:
        bool | None: If it has a tick, two looks with the same answer. None: not clear
    """
    spec = minigame_spec(10113)
    marker, fix = MarkerConfirmation(spec), None
    for _ in ui.loop(skip_first=False, timeout=Timer(6., count=8)):
        image = ui.device.image
        if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
                or ui.is_field_combat()):
            marker = MarkerConfirmation(spec)
            continue
        fix = ui.minimap.update(image, rotation=False)
        value = marker.observe(image, fix)
        if value is not None:
            return value
    logger.info(f'T06 pl=10113: the tent is not clear, last fix {getattr(fix, "position", None)} '
                f'local={getattr(fix, "local", None)} sim={getattr(fix, "similarity", None)}')
    if hasattr(ui, '_mg_diag'):
        ui._mg_diag(spec, 'two_tents')
    return None
