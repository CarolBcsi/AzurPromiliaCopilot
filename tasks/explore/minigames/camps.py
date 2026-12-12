"""苏亚净化 and guarded golden chests. A pause between waves does not unlock the chest."""
import math
import time

import cv2

from alasio.logger import logger

from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK
from module.ocr.ocr import Ocr
from tasks.chest.chest import CHEST_INTERACTIONS
from tasks.combat.enemy import enemy_bars
from tasks.map.resource.resource import bearing
from tasks.map.world.world import DONE, FAILED, SKIP

# 清除凶兽波次 2/3. The narrow slash frequently reads as a 1 on the grey screen (PL10096, PL20122).
OCR_WAVE_CURRENT = Ocr((128, 247, 146, 276), name='OCR_WAVE_CURRENT')
OCR_WAVE_TOTAL = Ocr((154, 247, 173, 276), name='OCR_WAVE_TOTAL')


def _protected(ui):
    if ui.field_special_kibo() is not None:
        logger.warning('Camp: special kibo in the protection radius, leaving')
        return True
    if ui.field_kibo_plates():
        logger.warning('Camp: wild kibo plate visible, leaving')
        return True
    return False


def _observe(ui, waves, opening=False):
    """Wait for two agreeing HUD reads. Return the number of waves cleared, or None off the challenge."""
    previous = None
    started = time.monotonic()
    turns = 0
    for _ in ui.loop(skip_first=False, timeout=18. if opening else 5.):
        if not ui.is_in_main():
            previous = None
            continue
        if _protected(ui):
            return SKIP, None
        combat = bool(ui.is_auto_fighting() or ui.is_combo() or enemy_bars(ui.device.image))
        cleared = None
        if waves and ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=0.75):
            current = OCR_WAVE_CURRENT.ocr_single_line(ui.device.image).strip()
            total = OCR_WAVE_TOTAL.ocr_single_line(ui.device.image).strip()
            if total != str(waves) or not current.isdecimal() or int(current) > waves:
                # Never interpret a lost digit as the end of the challenge.
                previous = None
                continue
            cleared = int(current)
            if not combat and ui.device.image is not None:
                # The grey purification field compresses the contrast of enemy health bars.
                # Only enhance the detector's input inside a verified wave HUD. The plate
                # guards and FieldCombat always use the untouched screenshot.
                enhanced = cv2.addWeighted(ui.device.image, 1.5, ui.device.image, 0., -85.)
                combat = bool(enemy_bars(enhanced))
        elif waves and combat:
            # A nearby encounter with a red bar is not evidence that the camp has started
            # (PL10044, revisited after opening its chest). Wait for the wave objective.
            previous = None
            continue
        state = ('combat' if combat else 'quiet', cleared)
        if previous == state:
            elapsed = time.monotonic() - started
            if opening and not combat and cleared == 0 and elapsed < 14.:
                # PL20122 still showed 0/3 after 8.27 s. Its first spawn is at the player's
                # feet, so facing the spawn point does not look behind the shield.
                if turns < 2 and elapsed >= 4. + turns * 5.:
                    fix = ui.minimap.update(ui.device.image, rotation=False)
                    if (fix.position is not None and fix.camera is not None
                            and fix.similarity >= 0.68 and fix.inlier >= 0.42):
                        turns += 1
                        logger.info(f'Camp: quiet opening after {elapsed:.1f}s, look around ({turns}/2)')
                        ui.camera_set((fix.camera + 120.) % 360., threshold=20, trials=2)
                        previous = None
                continue
            return state
        previous = state
    return FAILED, None


def _position(ui):
    fix = ui.minimap.update(ui.device.image, rotation=False)
    if fix.position is None or fix.similarity < 0.68 or fix.inlier < 0.42:
        return None
    return fix.position


def _guards(spec):
    if spec.type == 12:
        return [spec.object_world_pos(o) for o in spec.objects_by_spawner(99010, 99016)]
    # PL10044 also has untagged copies of the spawn groups. Use the ordered tags only.
    guards = []
    for tag in spec.parsed_params().get('waveTags', '').split(','):
        group = spec.objects_by_tag(tag)
        if not tag or len(group) != 1 or group[0].spawner not in (99010, 99016):
            return []
        guards.append(spec.object_world_pos(group[0]))
    return guards


def _t12_lid_blocks_view(ui, here, reward, guard):
    """A closed chest can hide its own interact row and the guard directly behind it."""
    from tasks.chest.indicator import chest_indicators

    # PL10168: standing 1.1–1.3 m from the chest and 2.1 m from the guard left
    # the camera inside the lid. Only step away when the guard lies on our side
    # of the chest and the known approach is on this layer.
    chest_gap = math.dist(here, reward[:2])
    guard_gap = math.dist(here, guard[:2])
    separation = math.dist(reward[:2], guard[:2])
    if not (.4 <= chest_gap <= 1.8 and 1.3 < guard_gap <= 3.0 and separation > 2.8
            and abs(reward[2] - guard[2]) < 1.5 and separation > guard_gap):
        return False
    if ui.device.image is None or ui.is_field_combat():
        return False
    near = [marker for marker in chest_indicators(ui) if marker.distance <= 3]
    return len(near) == 1 and near[0].distance in (1, 2) and abs(near[0].distance - chest_gap) <= 1.


def clear_camp(ui, spec):
    guards = _guards(spec)
    chests = spec.objects_by_spawner(50030)
    if not guards or len(chests) != 1:
        return FAILED
    reward = spec.object_world_pos(chests[0])
    waves = len(guards) if spec.type == 3 else 0
    interval = float(spec.parsed_params().get('waveIntervals', 0))
    ui._mg_dismount()
    # PL10096 and PL20122 were still at 2/3 after 100 s. PL20323 was fighting an elite at 90 s.
    deadline = time.monotonic() + (300 if waves else 180)
    checked = set()
    fights = 0
    returned = False
    rechecked = False
    while time.monotonic() < deadline:
        state, cleared = _observe(ui, waves, bool(waves and not fights and not checked))
        progress = f', waves={cleared}/{waves}' if cleared is not None else ''
        logger.info(f'T{spec.type:02d} pl={spec.id}: {state}{progress}')
        if state in (FAILED, SKIP):
            return state
        if state == 'combat':
            if fights >= max(2, waves + 1):
                return FAILED
            remaining = deadline - time.monotonic()
            if remaining < 1:
                return FAILED
            fights += 1
            returned = False
            # No lock-on or speculative attack in an empty camp. FieldCombat rechecks special
            # kibo, plates and boss names during the fight and owns all combat actions.
            result = ui.field_fight(provoke=False, timeout=min(100, remaining), shiny_action='abort')
            if result in ('shiny', 'shiny_starlink', 'avoid'):
                return SKIP
            if result not in ('win', 'none', 'timeout'):
                return FAILED
            # PL20126: field_fight returned win at 1/3. Re-read the goal after the spawn gap.
            if result != 'timeout' and interval:
                ui._mg_settle(interval + 0.5)
            continue

        here = _position(ui)
        if here is None or math.dist(here, spec.pos[:2]) > spec.range:
            return FAILED
        incomplete = cleared is not None and cleared < waves
        if not incomplete and math.dist(here, reward[:2]) <= 1.8:
            if ui.interact_until_gone(CHEST_INTERACTIONS, wait=3., settle=0.6):
                ui.chest_count += 1
                return DONE
            # PL10254: combat began during the final 3s chest-row wait. The chest
            # was still sealed. Return to the ordinary two-frame guarded observation
            # instead of walking away from a fight or forcing a lock.
            if (spec.type == 12 and not rechecked and ui.is_in_main()
                    and (ui.is_field_combat() or ui.is_combo() or ui.is_auto_fighting())):
                rechecked = True
                continue
            if returned:
                return FAILED

        if incomplete or not fights:
            # Face the actual spawn, then recheck the battle state. If out of range take
            # one short approach per group. No flight into a different layer (PL10047).
            index = cleared if incomplete else 0
            if index not in checked:
                checked.add(index)
                point = guards[index]
                if abs(point[2] - reward[2]) > 4.:
                    return FAILED
                if not ui.is_in_main() or _protected(ui):
                    return SKIP
                if spec.type == 12 and _t12_lid_blocks_view(ui, here, reward, point):
                    logger.info(f'T12 pl={spec.id}: stepping away from the closed chest towards the guard')
                    ui._mg_move_to(spec.plane, point, threshold=.85, speed='walk', allow_fly=False, timeout=5.)
                    if not ui.is_in_main() or _protected(ui):
                        return SKIP
                elif math.dist(here, point[:2]) > 3.:
                    ui._mg_move_to(spec.plane, point, threshold=2.5, speed='walk', allow_fly=False, timeout=12.)
                elif math.dist(here, point[:2]) > 0.5:
                    ui.camera_set(bearing(here, point), threshold=25, trials=2)
                ui._mg_settle(max(1., interval))
                continue
            if incomplete:
                return FAILED

        if returned:
            return FAILED
        returned = True
        # T03 core 6021280 triggers by proximity (interaction 1007). Return directly to
        # the tagged golden chest. Unrelated 调查/开启 rows and distant loot do not count.
        if not ui.is_in_main() or _protected(ui):
            return SKIP
        ui._mg_move_to(spec.plane, reward, threshold=1.4, allow_fly=False, timeout=20.)
        if ui.is_in_main() and not ui.is_field_combat():
            ui._mg_face_nearby(reward)
    return FAILED
