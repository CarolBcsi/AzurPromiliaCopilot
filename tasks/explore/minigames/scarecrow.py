"""T23 守护稻草人. The scarecrow must survive multiple waves until the timer runs out."""
import math
import re
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK, MG_SUBMAP_RESTART
from module.base.lang import game_lang
from module.device.control import TouchBuilder
from module.ocr.ocr import Ocr
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.combat.enemy import EnemyBar, enemy_bars
from tasks.combat.field import FIELD_RETREAT_HP
from tasks.explore.minigames.camps import _close_plate, _position, _protected
from tasks.explore.minigames.rewards import open_reward
from tasks.map.control.joystick import CONTACT_JOYSTICK, JOYSTICK_CENTER, RADIUS_RUN, angle_to_point
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.world.world import DONE, FAILED, SKIP

OCR_GUARD_TIMER = Ocr((548, 12, 716, 50), name='OCR_T23_TIMER')
OCR_GUARD_HP = Ocr((59, 270, 111, 292), name='OCR_T23_HP')


def _edge_bars(image, mask):
    """PL20396: a Lv.51 attacker crossed the left HUD below the minimap.

    The regular field reader masks that entire rectangle. Only accept a thin
    framed gradient, with its own bright level text above the left half.
    """
    strip = cv2.morphologyEx(mask[85:325, :350], cv2.MORPH_OPEN, np.ones((1, 24), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(strip)
    for x, y, w, h, area in stats[1:].tolist():
        y += 85
        if not (2 <= h <= 10 and 24 <= w <= 245 and area >= .85 * w * h):
            continue
        if y <= 190 and x < 180:  # Never read inside the map disc.
            continue
        fill = image[y:y+h, x:x+w]
        # 09:46:58: the last 30 pixels of red were still visible behind
        # the objective. Its full secondary gauge was white for two frames.
        # Recognise that pair before moving the camera away from a near kill.
        if w < 40:
            if y < 205 or y + h + 10 >= len(image) or x < 160:
                continue
            band = image[y+h-1:y+h+10, x:x+72].min(axis=2)
            light = band.mean(axis=1)
            peak = int(light.argmax())
            if (2 <= peak <= 7 and light[peak] >= 210 and (band[peak] > 170).mean() > .83
                    and light[peak] - max(light[peak-2:peak].min(), light[peak+1:peak+3].min()) >= 60.):
                yield EnemyBar(x, y, w, h)
            continue
        if fill[0, :, 1].mean() - fill[-1, :, 1].mean() < 32:
            continue
        above = image[y-3:y-1, x:x+w, 0].mean()
        below = image[y+h+1:y+h+3, x:x+w, 0].mean()
        if fill[..., 0].mean() - max(above, below) < 40:
            continue
        text = image[y-max(22, h*5):y-3, x:x+w//2].min(axis=2)
        if (text > 175).sum() >= 10:
            yield EnemyBar(x, y, w, h)


def _right_bars(image, mask):
    """PL20396: the right flank crosses the portrait mask as the birds approach."""
    strip = cv2.morphologyEx(mask[100:318, 785:1120], cv2.MORPH_OPEN, np.ones((1, 35), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(strip)
    for x, y, w, h, area in stats[1:].tolist():
        x, y = x + 785, y + 100
        if not (800 <= x <= 1040 and 3 <= h <= 14 and 40 <= w <= 240 and area >= .88 * w * h):
            continue
        fill = image[y:y+h, x:x+w]
        # A red effect is not the vertical gradient of a framed health bar.
        border = max(image[y-3:y-1, x:x+w, 0].mean(), image[y+h+1:y+h+3, x:x+w, 0].mean())
        if (fill[..., 0].mean() - border < 60 or fill[0, :, 1].mean() - fill[-1, :, 1].mean() < 55
                or fill[..., 0].mean() < 170):
            continue
        # In the recorded wave the orange element disc spans 7..38 px, with
        # its own pale glyph and a separate white Lv.51 label to the right.
        size = max(20, h * 5)
        above = image[y-size:y-2, x:x+min(w, 3 * size)]
        warm = cv2.inRange(cv2.cvtColor(above, cv2.COLOR_RGB2HSV), (7, 78, 129), (25, 255, 255))
        icon = warm[:, :int(.75 * size)]
        _, _, parts, _ = cv2.connectedComponentsWithStats(icon)
        if not any(px <= 3 and .28 * size <= a <= .72 * size and .25 * size <= b <= .8 * size
                   and .60 <= a / b <= 1.4 and count >= .4 * a * b for px, _, a, b, count in parts[1:].tolist()):
            continue
        light = above.min(axis=2)
        split = int(.75 * size)
        # The distant Lv.51 behind the wheat (10:42:04) has nine light
        # pixels on a dark background. A bright sky alone is not a label.
        label = light[:, split:]
        if (light[:, :split] > 175).sum() >= 8 and (label > 155).sum() >= 8 and (label < 140).mean() > .65:
            yield EnemyBar(x, y, w, h)


def _wave_bars(image):
    """The airborne elite has a white secondary gauge even when the timer hides its level."""
    bars = enemy_bars(image)
    if bars:
        return bars
    top = image[:330]
    r, g, b = cv2.split(top)
    mask = ((r > 130) & (cv2.subtract(r, g) > 51) & (cv2.subtract(r, b) > 32)).astype(np.uint8)
    bars.extend(_edge_bars(top, mask))
    bars.extend(_right_bars(top, mask))
    mask[:65, 472:802] = 0  # Orange timer. PL20396's red gauge starts at y=65.
    mask[:205, :240] = mask[205:, :330] = mask[160:, 1080:] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((1, 27), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    for x, y, w, h, area in stats[1:].tolist():
        if y < 10 or y + h + 10 >= 330 or not (2 <= h <= 10 and w >= max(30, 8 * h) and area >= .75 * w * h):
            continue
        fill = top[y:y+h, x:x+w]
        if fill[..., 0].max(axis=0).mean() < 165:
            continue
        # A nearby regular enemy's red bar can be 10 px tall, with the Lv. text
        # above it and a pronounced light-to-dark vertical gradient in the fill.
        if 9 <= h <= 10 and w >= 80 and area >= .9 * w * h:
            text = top[max(0, y-38):y-4, x:x+w//2]
            gradient = fill[:2, :, 1].mean() - fill[-2:, :, 1].mean()
            if gradient > 55 and (text.min(axis=2) > 210).sum() >= 32:
                bars.append(EnemyBar(x, y, w, h))
                continue
        # A streak from a skill lacks the narrow white gauge between darker rows.
        band = top[y+h-1:y+h+10, x:x+w].min(axis=2)
        light = band.mean(axis=1)
        peak = int(light.argmax())
        if not 2 <= peak <= 7 or light[peak] < 147 or (band[peak] > 145).mean() < .58:
            continue
        if light[peak] - max(light[peak-2:peak].min(), light[peak+1:peak+3].min()) >= 45:
            bars.append(EnemyBar(x, y, w, h))
    # The sides overlap the central search. PL20396 returned one bar twice
    # at (252,176) and (253,176), incorrectly suggesting a group to the controller.
    distinct = []
    for bar in sorted(bars, key=lambda b: -b.w):
        if not any(abs(b.y - bar.y) <= 2 and abs(b.x - bar.x) <= 3 for b in distinct):
            distinct.append(bar)
    return distinct


def _wheat_pair(image):
    """Recover two approaching birds whose red bars blend into sunlit wheat on PL20396."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return []
    crop = image[160:365, 470:1110]
    r, g, b = cv2.split(crop)
    red = ((r > 130) & (cv2.subtract(r, g) > 51) & (cv2.subtract(r, b) > 32)).astype(np.uint8)
    strip = cv2.morphologyEx(red, cv2.MORPH_OPEN, np.ones((1, 27), np.uint8))
    stats = cv2.connectedComponentsWithStats(strip)[2]
    hits = []
    for x, y, w, h, area in stats[1:].tolist():
        if not (4 <= h <= 13 and 62 <= w <= 222 and 14 <= w / h <= 20 and area >= .79 * w * h):
            continue
        x, y = x + 470, y + 160
        # A skill flash brightens the ground and the frame, but the
        # red fill retains its bright upper edge and a shaded lower edge.
        fill = image[y:y+h, x+4:x+w-4]
        rows = fill.mean(axis=1)
        upper = rows[:h//2, 1].argmax()
        lower = h//2 + rows[h//2:, 1].argmin()
        if (rows[upper, 0] < (205 if w < 80 else 222)
                or rows[upper, 2] < 102 or rows[upper, 1] - rows[lower, 1] < 51
                or rows[lower, 0] - rows[lower, 1] < 83 or rows[lower, 1] > 98
                or (fill[upper, :, 1].astype(float) - fill[lower, :, 1] > 40).mean() < .72):
            continue
        # The white emblem and level glyphs occupy separate parts of
        # the label. Reject a bright patch without the intervening shadow.
        label = image[y-4*h:y-2, x:x+w//2].min(axis=2)
        icon, text = label[:, :3*h], label[:, 3*h:]
        if ((icon > 175).sum() < 7 or (text > 175).sum() < 6
                or (text < 150).mean() < .5 or (text > 175).mean() > .40):
            continue
        hits.append(EnemyBar(x, y, w, h))
    if len(hits) != 2:
        return []
    a, b = sorted(hits, key=lambda bar: bar.y)
    # In both distant and near views the second bar is lower, larger
    # and to the right. A lone red line can never extend a sighting.
    if (1.2 <= b.w / a.w <= 1.55 and .20 <= (b.y - a.y) / b.w <= .40
            and .8 <= (b.center[0] - a.center[0]) / b.w <= 1.35):
        return [a, b]
    return []


def _opening_view(anchor, spawns):
    """Look between the first and last spawn lanes, never walk to a spawn.

    PL20396: both earlier runs saw the first flier at 357°. In the third
    and fourth runs the player was 1.2 m from the dummy and turning to its
    centre swung the view 170° away from the same incoming flock.
    """
    a, b = bearing(anchor, spawns[0]), bearing(anchor, spawns[-1])
    return (a + angle_diff(b, a) / 2) % 360.


def _first_lane_view(fix, opening, first_lane):
    """Keep the incoming side of the first lane clear of the right-hand portrait column."""
    # All ten fields have the same four lanes. Starting at 296–340°, the
    # first bars on 20394–6 appeared at x=949–1191. Aiming halfway from
    # the opening toward the first lane puts the 20–35° group in view.
    # Keep a settled northerly view and the original long turn from the east.
    if (fix.camera is not None and 15. < angle_diff(opening, fix.camera) <= 80.
            and 40. <= angle_diff(first_lane, opening) <= 46.
            and fix.similarity >= .9 and fix.inlier >= .5):
        return (opening + angle_diff(first_lane, opening) / 2.) % 360.
    return opening


def _view_turn(fix, anchor, distance, opening, quiet, previous):
    """Do not chase a changing camera reading or reverse a pan on the next frame."""
    if fix.camera is None or previous is None or abs(angle_diff(fix.camera, previous)) > 12.:
        return None
    if opening is not None and distance <= 2.:
        direction = opening
    elif distance >= 1.6:
        direction = bearing(fix.position, anchor)
    elif quiet >= 4:
        # Too close to the dummy for a reliable bearing. Search one sector
        # at a time instead of turning back towards the position we just left.
        return 58.
    else:
        return None
    delta = angle_diff(direction, fix.camera)
    if abs(delta) < 35.:
        return None
    return max(-72., min(72., delta * .62))


def _crossed_guard(previous, now, here, anchor, radius):
    """A skill can carry the character through the centre and out the other side."""
    if previous is None or not .1 <= now - previous[0] <= 1.8:
        return False
    before = previous[1]
    distance = math.dist(here, anchor[:2])
    if not .65 * radius <= distance <= radius or math.dist(before, anchor[:2]) > radius:
        return False
    # PL20396: (592.2,724.4) -> (594.0,729.2) in 1.23s. A switch on
    # this frame put the player 5.4m away and cost three return steps.
    heading = abs(angle_diff(bearing(before, here), bearing(anchor, here)))
    return (math.dist(before, here) >= radius and heading <= 25.
            and distance - math.dist(before, anchor[:2]) >= .5)


def _return_step(ui, fix, anchor, distance):
    """Run only toward the protected point, with the release queued before the next screenshot."""
    heading = bearing(fix.position, anchor) - (fix.camera + GotoController.CONE_OFFSET)
    # PL20396: a .2 s joystick.hold waited for the next cloud frame before
    # release. Three corrections took six seconds. Account for residual motion
    # and keep 1.5 m clear of the solid centre, even on a longer displacement.
    seconds = (distance - 1.5 - MotionModel.COAST_RUN) / MotionModel.RUN_SPEED
    duration = max(160, min(650, round(seconds * 1000)))
    touch = TouchBuilder(ui.device, contact=CONTACT_JOYSTICK)
    touch.down(*JOYSTICK_CENTER).commit().wait(30)
    for scale in (.35, .7, 1.):
        touch.move(*angle_to_point(heading, scale * RADIUS_RUN)).commit().wait(15)
    touch.wait(duration).up().commit().send()
    ui.device.stuck_record_clear()
    logger.info(f'T23: back to guard from {distance:.1f}m, {duration}ms at {heading % 360:.0f}°')


def _remaining(ui):
    """MM:SS:hundredths. PL20396 froze at 00:53:04 after the scarecrow's HP disappeared."""
    timer = OCR_GUARD_TIMER.ocr_single_line(ui.device.image).replace(' ', '')
    if not re.fullmatch(r'(?:00:[0-5]\d|01:[0-2]\d):\d{2}', timer) or timer == '00:00:00':
        return None
    hp = OCR_GUARD_HP.ocr_single_line(ui.device.image).replace(' ', '')
    if not re.fullmatch(r'(?:[1-9]\d?|100)%', hp):
        return None
    minutes, seconds, hundredths = map(int, timer.split(':'))
    return minutes * 60 + seconds + hundredths / 100


def _active(ui):
    if ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.75) or ui.appear(MG_SUBMAP_RESTART, similarity=.78):
        return True
    # PL20351: on yellow wheat the objective header scored .746 and there was no restart
    # row. The timer appears before the objective, so require both live numbers as well.
    return ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.68) and _remaining(ui) is not None


def _start(ui, spec, dummy):
    from tasks.explore.minigames.runner import find_safe_interact_row

    ui._mg_dismount()
    # PL20396: running to the solid centre from 2.02m left the
    # character on the far side facing 124° instead of 60°. A readable
    # prompt was seen at 1.34m on the north side. Slow the last step
    # without moving through a prompt that is already in reach.
    here = getattr(ui.minimap, 'position', None)
    near = here is not None and 1.65 < math.dist(here, dummy[:2]) <= 3.5
    if not ui._mg_move_to(spec.plane, dummy, threshold=1.6 if near else 2., allow_fly=False,
                          speed='walk' if near else 'run', timeout=10.):
        return FAILED
    # PL20396: the first four frames already offered 调查 at 1.35 m.
    # Turning the character first put the dummy behind it and lost the row.
    faced = False
    empty = 0
    previous = None
    actions = ('修复', '修复稻草人', '守护稻草人', '调查', '坚守之志', '开始挑战')
    for _ in ui.loop(skip_first=False, timeout=Timer(7., count=4)):
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM):
            return FAILED
        if _protected(ui) or _close_plate(ui.device.image):
            return SKIP
        here = _position(ui)
        if here is None or math.dist(here, dummy[:2]) > 3.:
            previous = None
            empty = 0
            continue
        if _active(ui):
            return 'active'
        if ui.is_field_combat() or ui.is_auto_fighting() or ui.is_combo() or enemy_bars(ui.device.image):
            return FAILED
        if spec.id in (20354, 20393) and game_lang() == 'cn' and isinstance(ui.device.image, np.ndarray):
            from tasks.explore.minigames.scarecrow_plate import meadow_plate, wheat_plate

            if (meadow_plate if spec.id == 20393 else wheat_plate)(ui.device.image):
                return SKIP
        row = find_safe_interact_row(ui.device.image, keywords=actions)
        name = row[0] if row and row[0] in actions else None
        if name and previous == name:
            logger.info(f'T23 pl={spec.id}: {name}')
            ui.device.click(row[1])
            return 'triggered'
        empty = empty + 1 if not row else 0
        if empty == 2 and not faced:
            if spec.id == 20396 and game_lang() == 'cn':
                from tasks.explore.minigames.scarecrow_entry import face_and_verify

                result = face_and_verify(ui, spec, dummy, here)
                if result is not None:
                    return result
            ui._mg_face_nearby(dummy)
            faced = True
        previous = name
    return FAILED


def defend_scarecrow(ui, spec):
    from tasks.explore.minigames.scarecrow_pace import GuardPace
    from tasks.explore.minigames.scarecrow_wheat import same_bar, wheat_bar

    dummy = spec.objects_by_tag('dummy')
    chest = spec.objects_by_tag('chest')
    if len(dummy) != 1 or dummy[0].spawner != 6040891 or len(chest) != 1 or chest[0].spawner != 50030:
        return SKIP
    params = spec.parsed_params()
    # world_enemy_group: 23108 is the friendly objective, 23110 is one hostile trio.
    friendly = spec.objects_by_tag('guard')
    if len(friendly) != 1 or friendly[0].spawner != 99010 or friendly[0].expand_id != 23108:
        return SKIP
    indexes = params.get('MonsterGroupIndexes', '').split(',')
    attackers = [o for idx in indexes for o in spec.objects if str(o.idx) == idx]
    if (len(attackers) != 4 or len(indexes) != 4 or len({o.idx for o in attackers}) != 4
            or any(o.spawner != 99010 or o.expand_id != 23110 for o in attackers)):
        return SKIP
    if not all(params.get(k, '').isdecimal() and int(params[k]) > 0 for k in ('GuardTime', 'SpawnIntervals')):
        return SKIP
    guard, interval = int(params['GuardTime']), int(params['SpawnIntervals'])
    anchor = spec.object_world_pos(dummy[0])
    # Stay in the central quarter of the distance to the nearest spawn (~4.2 m).
    spawns = [spec.object_world_pos(o) for o in attackers]
    radius = min(math.dist(p[:2], anchor[:2]) for p in spawns) / 4
    if radius <= 2 or math.dist(spec.object_world_pos(friendly[0])[:2], anchor[:2]) > 1:
        return SKIP
    state = _start(ui, spec, anchor)
    if state in (FAILED, SKIP):
        return state

    start = time.monotonic()
    deadline = previous = None
    manual = False
    missing = seen = 0
    next_step = start
    lost_at = None
    last_bar = None
    quiet = 0
    next_turn = start
    last_camera = None
    opening = _opening_view(anchor, spawns)
    first_lane = bearing(anchor, spawns[0])
    last_fix = None
    check_drift = spec.id == 20396 and game_lang() == 'cn'
    pace = GuardPace(spec, anchor, radius)
    check_wheat = spec.id == 20356 and pace.layout and game_lang() == 'cn'
    wheat = None
    returned_at = None
    waited = False
    try:
        for _ in ui.loop(skip_first=False, timeout=guard + interval + 24):
            now = time.monotonic()
            prior_wheat, wheat = wheat, None
            prior_fix, last_fix = last_fix, None
            if prior_fix is None:
                pace.interrupt_return()
            if ui.appear(POPUP_CONFIRM) or (deadline is None and now - start > 20):
                return FAILED
            if not ui.is_in_main():
                if manual:
                    ui.control_release()
                if deadline is None:
                    previous = None
                missing = seen = quiet = 0
                last_bar = last_camera = None
                if manual:
                    # The ultimate cuts away from the minimap. Do not pan on
                    # the first returning frame while its camera is still moving.
                    next_turn = now + 2.
                if deadline is None and not ui.handle_guide_card(interval=1):
                    ui._mg_try_start_intro_drawer()
                continue
            # Refresh the census position once, before both kibo guards, using the
            # same screenshot that will be inspected for a possible controller step.
            frame = ui.device.image
            fix = ui.minimap.update(frame, rotation=False)
            if (manual and returned_at is not None and spec.id in (20395, 20396)
                    and (ui.field_special_kibo() is not None or _close_plate(frame))):
                return SKIP
            if _protected(ui) or _close_plate(frame):
                if not manual or waited or returned_at is None or spec.id not in (20395, 20396):
                    return SKIP
                from tasks.explore.minigames.scarecrow_plate import wait_after_return

                ui.control_release()
                verified = wait_after_return(ui, spec, fix, anchor, deadline, returned_at, previous)
                if not verified:
                    return SKIP
                previous = verified
                waited = True
                returned_at = last_fix = last_camera = last_bar = None
                seen = quiet = missing = 0
                next_turn = time.monotonic() + 2.
                pace = GuardPace(spec, anchor, radius)
                continue
            returned_at = None
            if not _active(ui):
                if manual:
                    ui.control_release()
                if deadline is None:
                    previous = None
                seen = quiet = 0
                last_bar = last_camera = None
                if deadline is not None:
                    if not missing:
                        lost_at = now
                    missing += 1
                    if missing >= 3:
                        if lost_at < deadline:
                            logger.warning(f'T23 pl={spec.id}: guard lost with {deadline - lost_at:.1f}s left')
                            return FAILED
                        break
                continue
            missing = 0
            if deadline is None or now - previous[0] >= interval:
                # Require the defence HP and a ticking clock before the first input. Also
                # permits resuming a defence already in progress when arriving at the dummy.
                left = _remaining(ui)
                if left is None or left > guard:
                    if deadline is None:
                        previous = None
                    if manual:
                        ui.control_release()
                    seen = quiet = 0
                    last_bar = None
                    continue
                valid = previous and left < previous[1] and abs(now + left - (previous[0] + previous[1])) <= 2.
                previous = (now, left)
                if not valid:
                    if deadline is not None:
                        logger.warning(f'T23 pl={spec.id}: clock no longer consistent')
                        return FAILED
                    continue
                if deadline is None:
                    deadline = max(now + left, start + guard) if state == 'triggered' else now + left
                    logger.info(f'T23 pl={spec.id}: guarding for {left:.1f}s, spawn interval {interval}s')
                # The guard lasts longer than the ordinary stuck timer. Only reset it
                # when the actual countdown has advanced and HP is still positive.
                ui.device.stuck_record_clear()

            # PL20396: field_fight pursued a distant bird, then continued for 12 seconds
            # after FAILED. Use the same team controller for one verified frame at a time.
            if boss_hp_ratio(frame) is not None or boss_active_layer_ratio(frame) is not None:
                return SKIP
            if (fix.position is None or not fix.local or fix.plane != spec.plane
                    or fix.similarity < .68 or fix.inlier < .42 or not ui.is_hp_bar()
                    or time.monotonic() >= deadline):
                seen = quiet = 0
                last_bar = last_camera = None
                if manual:
                    ui.control_release()
                continue
            if ui.hp_ratio() < FIELD_RETREAT_HP:
                return FAILED
            if time.monotonic() >= deadline:
                if manual:
                    ui.control_release()
                continue
            distance = math.dist(fix.position, anchor[:2])
            last_fix = now, fix.position
            if distance > spec.range:
                return FAILED
            if distance > radius:
                seen = quiet = 0
                last_bar = last_camera = None
                if manual:
                    ui.control_release()
                if fix.camera is not None and now >= next_step and time.monotonic() - now < .7:
                    returning = pace.returning(fix, frame, now)
                    if returning is None:
                        logger.info(f'T23 pl={spec.id}: no verified return direction at {distance:.1f}m')
                        return FAILED
                    if not returning:
                        continue
                    _return_step(ui, fix, anchor, distance)
                    # The next frame may have been captured during the return.
                    returned_at = time.monotonic()
                    next_step = returned_at + .55
                else:
                    pace.interrupt_return()
                continue
            pace.reset_return()
            auto = ui.is_auto_fighting()
            bars = [] if auto else _wave_bars(frame)
            if (not auto and not bars and check_drift and manual
                    and last_bar is not None and now - last_bar <= 2.):
                bars = _wheat_pair(frame)
            # 00:57:08: a flier crossed behind the party column and
            # subsequent bars vanished against the wheat. Only resume a
            # live combo after two independent sightings under the lock.
            if (check_wheat and manual and not auto and not bars
                    and getattr(frame, 'shape', None) == (720, 1280, 3)
                    and fix.similarity >= .85 and fix.inlier >= .5 and ui.is_combo() and ui.is_field_locked_on()):
                bar = wheat_bar(frame)
                if bar is not None and frame is ui.device.image and time.monotonic() - now <= .7:
                    wheat = now, bar, frame[120:540:8, 240:1060:8].copy()
                    if not same_bar(prior_wheat, wheat):
                        ui.control_release()
                        seen = quiet = 0
                        last_bar = last_camera = None
                        continue
                    if not seen:
                        logger.info(f'T23 pl=20356: confirmed fire bar over the wheat at {bar.center}')
                    bars = [bar]
            prior_camera, last_camera = last_camera, fix.camera
            if not bars:
                seen = 0
                if manual:
                    ui.control_release()
                if auto:
                    quiet = 0
                    last_bar = None
                    continue
                quiet += 1
                # The ring can vanish for one frame behind a skill effect.
                # A combo delays the next camera move, never authorises input.
                if manual and last_bar is not None and now - last_bar < 2. and ui.is_combo():
                    continue
                first_wave = not manual and guard - (deadline - now) < interval
                aim = opening if first_wave else None
                if (first_wave and distance <= 2. and last_bar is None and game_lang() == 'cn'
                        and not ui.is_combo() and time.monotonic() - now < .7):
                    aim = _first_lane_view(fix, opening, first_lane)
                turn = _view_turn(fix, anchor, distance, aim, quiet, prior_camera)
                if turn is not None and now >= next_turn and quiet >= 2:
                    logger.info(f'T23 pl={spec.id}: view {fix.camera:.0f}°, turn {turn:+.0f}° at {distance:.1f}m')
                    ui.joystick.camera_turn(turn)
                    quiet = 0
                    last_camera = None
                    next_turn = now + 2.
                continue
            quiet = 0
            seen += 1
            # A brief flash can cover one frame. A live combo only connects two
            # recent bar sightings, and can never authorise input without a bar.
            linked = seen == 1 and manual and last_bar is not None and now - last_bar <= 2. and ui.is_combo()
            last_bar = now
            if seen < 2 and not linked and wheat is None:
                continue
            if not manual:
                manual = True
                ui.control_reset(keep_team=True, record_ocr=False)
            if (check_drift and _crossed_guard(prior_fix, now, fix.position, anchor, radius)
                    and ui.is_combo()):
                # Avoid chaining an offensive switch into the displacement.
                # Keep the controller's low-HP behaviour and only limit this frame.
                action = ui.control_step(bars, throttle=True)
                logger.info(f'T23 pl={spec.id}: crossed guard at {distance:.1f}m, limited input to {action}')
            elif (game_lang() == 'cn' and guard - (deadline - now) < interval
                  and (pace.distant_opening(ui, prior_fix, now, fix, bars) or pace.incoming_flier(ui, fix, bars))):
                action = ui.control_step(bars, throttle=True)
                logger.info(f'T23 pl={spec.id}: distant first wave, hold position with {action}')
            elif game_lang() == 'cn' and pace.limit(ui, prior_fix, now, fix, bars):
                action = ui.control_step(bars, throttle=True)
                logger.info(f'T23 pl={spec.id}: spacing input at {distance:.1f}m, limited input to {action}')
            else:
                action = ui.control_step(bars)
            pace.record(now, action)
            if action in ('switch', 'ultimate', 'skill'):
                logger.info(f'T23 pl={spec.id}: {action}, {len(bars)} visible bars, {distance:.1f}m from guard')
        else:
            return FAILED
    finally:
        if manual:
            ui.control_end()
            ui.device.screenshot_interval_set()

    here = _position(ui)
    if (here is None or math.dist(here, anchor[:2]) > spec.range or ui.is_field_combat()
            or enemy_bars(ui.device.image)):
        return FAILED
    return DONE if open_reward(ui, spec, 'chest') else FAILED
