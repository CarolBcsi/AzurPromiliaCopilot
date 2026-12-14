"""Avoid walking the three T41 reward positions again on a confirmed lower result."""
import math

from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import MG_RACE_CRYSTAL
from module.base.lang import game_lang
from tasks.chest.chest import CHEST_INTERACTIONS
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.record import RouteRecord
from tasks.map.world.world import FAILED

_BOARDS = {20403: (4, 7, 11, 14), 20406: (7, 14, 21, 27)}


def _lower_tier(spec, stable, result, taps):
    if (spec.id not in _BOARDS or spec.type != 41 or spec.plane != 101000 or game_lang() != 'cn'
            or spec != minigame_spec(spec.id) or spec.scores != (1, 2, 3)
            or spec.reward != '6001303|6001203|6001103' or not isinstance(result, tuple) or len(result) != 2
            or not all(type(value) is int for value in (stable, taps, *result))):
        return None
    bronze, silver, gold, total = _BOARDS[spec.id]
    params = spec.parsed_params()
    if tuple(params.get(f'tier{i}') for i in (1, 2, 3)) != (str(bronze), str(silver), str(gold)):
        return None
    for i, spawner in enumerate((50000, 50010, 50030)):
        rows = spec.objects_by_tag(f'chest_{i}')
        if len(rows) != 1 or rows[0].spawner != spawner:
            return None
    score, denominator = result
    if (denominator != total or not bronze <= min(stable, score) <= max(stable, score) < gold
            or max(stable, score) > taps or (stable >= silver) != (score >= silver)):
        return None
    return 2 if score >= silver else 1


def _at_site(ui, spec, position, radius):
    if (not ui.is_in_main() or ui.is_field_combat() or ui._mg_is_challenge_hud() or ui.appear(POPUP_CONFIRM)
            or ui.is_flying() or ui.is_mounted() or ui.is_auto_fighting() or ui.is_combo()):
        return None
    fix = ui.minimap.update(ui.device.image, rotation=False)
    if (fix.local and fix.plane == spec.plane and fix.position is not None
            and fix.similarity >= .68 and fix.inlier >= .42 and math.dist(fix.position, position[:2]) <= radius):
        return fix.position
    return None


def _one_lower_chest(ui, spec):
    """The two low lids are only 1.6 m apart. A row near silver cannot identify its tier."""
    silver = spec.object_world_pos(spec.objects_by_tag('chest_1')[0])
    ui._mg_settle(1.)
    if (ui.appear(GET_REWARD) or ui.appear(MG_RACE_CRYSTAL) or _at_site(ui, spec, spec.pos, 8.) is None
            or not ui._mg_move_to(spec.plane, silver, threshold=.8, allow_fly=False, speed='walk', timeout=12.)):
        return False
    previous = tapped = None
    rewarded = False
    for _ in ui.loop(skip_first=False, timeout=9.):
        if ui.appear(POPUP_CONFIRM) or ui.is_field_combat():
            return False
        if ui.appear(GET_REWARD):
            if tapped is None:
                return False
            previous = None
            rewarded = True
            ui.appear_then_click(GET_REWARD, interval=1.5)
            continue
        if tapped is not None and not ui.is_in_main():
            previous = None
            continue
        here = _at_site(ui, spec, silver, .9)
        if here is None:
            return False
        if ui.appear(MG_RACE_CRYSTAL):
            if tapped is None or math.dist(tapped, here) > .3:
                return False
            previous = None
            rewarded = True
            continue
        rows = ui.interact_rows(CHEST_INTERACTIONS)
        if len(rows) > 1:
            return False
        if tapped is not None:
            if math.dist(tapped, here) > .3:
                return False
            if rows or not rewarded:
                previous = None
            elif previous is not None and math.dist(previous, here) <= .3:
                return True
            else:
                previous = here
            continue
        if not rows:
            previous = None
            continue
        row = rows[0]
        if previous and math.dist(previous[0], here) <= .3 and math.dist(previous[1], row.center) <= 6.:
            ui.device.click(row.button)
            tapped = here
            previous = None
        else:
            previous = here, row.center
    return False


def collect_lower_rewards(ui, spec, stable, result, taps):
    """Called after leaving a stable result and returning to the world twice. None keeps normal handling."""
    tier = _lower_tier(spec, stable, result, taps)
    record = getattr(ui, '_active_route_record', None)
    if not tier or not isinstance(record, RouteRecord):
        return None
    entry = record.entries.get(spec.to_route_target().key)
    if not isinstance(entry, dict) or entry.get('status') not in ('failed', 'skipped') or entry.get('taken'):
        return None
    progress = entry.get('rewards')
    if not isinstance(progress, dict) or set(progress) != {'opened'} or type(progress['opened']) is not int:
        return None
    if progress['opened'] == 2:
        logger.info(f'T41 pl={spec.id}: both lower chests already confirmed, no new tier at {result[0]}/{result[1]}')
        return FAILED
    if progress['opened'] == 1 and tier == 2:
        before = ui.chest_count
        if (_one_lower_chest(ui, spec) and ui.chest_count == before and progress == {'opened': 1}
                and record.entries.get(spec.to_route_target().key) is entry and entry.get('rewards') is progress):
            ui.chest_count += 1
            progress['opened'] = 2
            record.save()
            logger.info(f'T41 pl={spec.id}: confirmed the second lower chest')
        return FAILED
    return None
