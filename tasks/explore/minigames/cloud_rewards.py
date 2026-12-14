"""Avoid walking the three T41 reward positions again on a confirmed lower result."""
import math

import cv2
import numpy as np
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import MG_RACE_CRYSTAL
from module.base.lang import game_lang
from tasks.chest.chest import CHEST_INTERACTIONS
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.record import RouteRecord
from tasks.map.world.world import DONE, FAILED

_BOARDS = {20403: (4, 7, 11, 14), 20406: (7, 14, 21, 27)}


def last_cloud_chest(ui, spec, positions):
    """Two lower chests were claimed before the gold run. Never replay it to recover the last one."""
    from tasks.chest.indicator import chest_indicators
    from tasks.combat.enemy import enemy_bars
    from tasks.explore.minigames.camps import _close_plate, _protected
    from tasks.explore.minigames.rewards import OCR_RACE_CRYSTALS

    record = getattr(ui, '_active_route_record', None)
    if (game_lang() != 'cn' or spec != minigame_spec(20403) or not isinstance(record, RouteRecord)
            or spec.reward != '6001303|6001203|6001103'):
        return None
    entry = record.entries.get(spec.to_route_target().key, {})
    progress = entry.get('rewards') or {}
    if (entry.get('taken') or entry.get('status') == DONE or progress.get('gold') is not True
            or type(progress.get('opened')) is not int or progress['opened'] != 2):
        return None
    gold = positions['chest_2']
    if (ui.minimap.plane != spec.plane or not ui._has_nav_context() or ui.appear(POPUP_CONFIRM)
            or ui.appear(GET_REWARD) or ui.appear(MG_RACE_CRYSTAL) or ui.is_field_combat()):
        return FAILED
    # 00:31:39. The global search after the final camera sweep lost the
    # player for 53 s. A local search recovered (209.18,1089.74) at .98.
    # Use the NPC only as a prior. Never steer or tap from the prior itself.
    ui.minimap.set_plane(spec.plane, position=spec.pos[:2], radius=22.)
    fixed = False
    try:
        previous = tapped = None
        rewarded = moved = False
        for _ in ui.loop(skip_first=False, timeout=24.):
            if ui.appear(POPUP_CONFIRM) or ui.is_field_combat():
                return FAILED
            if ui.appear(GET_REWARD):
                if tapped is None:
                    return FAILED
                rewarded = True
                previous = None
                ui.appear_then_click(GET_REWARD, interval=1.5)
                continue
            if not ui.is_in_main():
                previous = None
                continue
            image = ui.device.image
            here = _at_site(ui, spec, spec.pos, 7.)
            if (here is None or ui.is_world_dead() or ui.joystick.is_down or not ui.is_hp_bar()
                    or not .45 < ui.hp_ratio() <= 1. or ui.nav_gate_at(spec.plane, here)
                    or _protected(ui) or _close_plate(image) or enemy_bars(image) or image is not ui.device.image):
                return FAILED
            if tapped is not None and math.dist(tapped, here) > .4:
                return FAILED
            if ui.appear(MG_RACE_CRYSTAL):
                if tapped is None:
                    return FAILED
                amount = OCR_RACE_CRYSTALS.ocr_single_line(image).strip()
                if amount.isdecimal() and amount != '15':
                    return FAILED
                if amount == '15':
                    rewarded = True
                previous = None
                continue
            rows = ui.interact_rows(CHEST_INTERACTIONS)
            near = [i for i in chest_indicators(ui) if i.distance is not None and i.distance <= 5]
            if len(rows) > 1 or len(near) > 1 or ui.device.image is not image:
                return FAILED
            sample = image[120:540:8, 240:1060:8]
            prev, previous = previous, (here, sample.copy(), rows[0].center if rows else None,
                                        near[0].distance if near else None)
            if (not prev or math.dist(prev[0], here) > .25
                    or np.count_nonzero(cv2.absdiff(sample, prev[1]).max(axis=2) > 18) < 10):
                continue
            fixed = True
            if tapped is not None:
                if rewarded and not rows and not near and prev[2] is None and prev[3] is None:
                    logger.info('T41 pl=20403: confirmed the final gold drop and two clear views')
                    ui.chest_count += 1
                    return DONE
                if near:
                    previous = None
                continue
            gap = math.dist(here, gold[:2])
            isolated = all(math.dist(here, positions[key][:2]) > 2.5 for key in ('chest_0', 'chest_1'))
            if (rows and near and isolated and .55 <= gap <= 2.55 and 1 <= near[0].distance <= 3
                    and abs(near[0].distance-gap) <= .85 and prev[2] is not None and prev[3] == near[0].distance
                    and math.dist(rows[0].center, prev[2]) <= 5.
                    and math.dist(rows[0].center, (809, 364)) <= 12.):
                from tasks.explore.minigames.cage_delivery import _row

                row = _row(ui)
                if not row or image is not ui.device.image or ui.appear(POPUP_CONFIRM):
                    return FAILED
                logger.info(f'T41 pl=20403: one isolated chest at {gap:.2f}m after two lower rewards')
                ui.device.click(row.button)
                tapped = here
                previous = None
                continue
            if moved or (rows and near and isolated and .55 <= gap <= 2.55):
                continue
            # Approach from the side facing the NPC. Both other lids are
            # farther than 3m from this stopping point.
            if (not ui.nav_flight_clear_of_gates(spec.plane, here, gold[:2])
                    or ui.nav_gate_at(spec.plane, gold[:2])):
                return FAILED
            target = tuple(a + (b-a) * 1.35/math.dist(spec.pos[:2], gold[:2]) for a, b in zip(gold, spec.pos))
            if (ui.nav_gate_at(spec.plane, target[:2])
                    or not ui.nav_flight_clear_of_gates(spec.plane, here, target[:2])):
                return FAILED
            moved = True
            previous = None
            ui._mg_move_to(spec.plane, target, threshold=.45, speed='walk', allow_fly=False, timeout=8.)
        return FAILED
    finally:
        if not fixed:
            ui.minimap.set_plane(spec.plane)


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
