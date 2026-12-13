"""T05 变身菜鸡. Only advance through the seed course on observed collection progress."""
import math
import re

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_CHALLENGE_CHECK, MG_EXIT, MG_SUBMAP_CHALLENGE_CHECK, MG_SUBMAP_RESTART
from assets.explore.chick.asset import CHICK_FLIGHT, CHICK_SEED_LABEL
from assets.story.asset import STORY_AUTO, STORY_HIDE, STORY_SKIP
from module.ocr.ocr import DigitCounter, Ocr
from tasks.explore.minigames.data import MinigameSpec
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.keywords import WorldInteraction_4101, WorldInteraction_4104
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.world.world import FAILED, SKIP

OCR_REPLIES = Ocr((790, 255, 1250, 492), name='OCR_T05_REPLIES')
OCR_SEEDS = DigitCounter((22, 120, 236, 148), name='OCR_T05_SEEDS')
OCR_WORLD_SEEDS = Ocr((112, 247, 181, 274), name='OCR_T05_WORLD_SEEDS')
OCR_CHICK_TIME = Ocr((559, 35, 656, 73), name='OCR_T05_TIME')


def _active(ui):
    return (ui.appear(CHICK_SEED_LABEL) and ui.appear(CHICK_FLIGHT)
            and (ui.appear(MG_SUBMAP_RESTART) or ui.appear(MG_SUBMAP_CHALLENGE_CHECK)))


def _parse_seeds(text, total):
    # PL10101 0/18 reads as 0118 or 0718 on the moving background.
    # Only repair the slash immediately before the exact goal from this course.
    match = re.fullmatch(rf'(0|[1-9]\d?)[/／17]{total}', text.replace(' ', ''))
    if match and int(match[1]) <= total:
        return int(match[1])
    return None


def _score(ui, total):
    if _active(ui):
        return _parse_seeds(OCR_WORLD_SEEDS.ocr_single_line(ui.device.image), total)
    elif ui.appear(MG_EXIT) and ui.appear(MG_CHALLENGE_CHECK):
        counter = OCR_SEEDS
    else:
        return None
    count, _, expected = counter.ocr_single_line(ui.device.image)
    return count if expected == total and 0 <= count <= total else None


def _tap_transform(ui, spec):
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(2.6)):
        if not ui.is_in_main():
            return False
        rows = ui.interact_rows([WorldInteraction_4101, WorldInteraction_4104])
        if len(rows) != 1:
            previous = None
            continue
        row = rows[0]
        if previous is not None and math.dist(previous, row.center) < 8:
            logger.info(f'T05 pl={spec.id}: starting 奇波变身')
            ui.device.click(row.button)
            return True
        previous = row.center
    return False


def _entry_pose(npc, chick):
    """Stand on Guagua's side of the pair, facing both within the interaction cone."""
    dx, dz = npc[0] - chick[0], npc[1] - chick[1]
    distance = math.hypot(dx, dz)
    if not .5 < distance < WorldInteraction_4101.range:
        return None
    ux, uz = dx / distance, dz / distance
    # 10101: the observed working pose was 0.67 m beyond Guagua, 2.43 m from the chick.
    # The opposite pose left the chick behind the player and gave no row for seven frames.
    offset = min(.8, WorldInteraction_4101.range - distance - .25)
    if offset < .45:
        return None
    outside = (npc[0] + offset * ux, npc[1] + offset * uz, npc[2])
    face = (npc[0] - .25 * ux, npc[1] - .25 * uz, npc[2])
    return outside, face


def _engage(ui, spec, npc):
    ui._mg_dismount()
    here = ui.minimap.position
    if here is not None and math.dist(here, npc[:2]) <= 4:
        height = ui.nav_height_here(here)
        if height is not None and abs(height - npc[2]) > 3:
            logger.info(f'T05 pl={spec.id}: wrong height for the transformation row')
            return False
    if not ui._mg_move_to(spec.plane, npc, threshold=2.3, allow_fly=False, timeout=10):
        return False
    if _tap_transform(ui, spec):
        return True

    chicks = spec.objects_by_tag('qb')
    if len(chicks) != 1 or not ui.is_in_main() or ui.is_field_combat():
        return False
    pose = _entry_pose(npc, spec.object_world_pos(chicks[0]))
    fix = ui.minimap.update(ui.device.image, rotation=False)
    if (pose is None or fix.position is None or fix.similarity < .68 or fix.inlier < .42
            or math.dist(fix.position, npc[:2]) > 3.0):
        return False
    height = ui.nav_height_here(fix.position)
    if height is not None and abs(height - npc[2]) > 3:
        return False
    outside, face = pose
    logger.info(f'T05 pl={spec.id}: no transformation row, approaching Guagua from {outside[:2]}')
    if math.dist(fix.position, outside[:2]) > .45:
        ui._mg_move_to(spec.plane, outside, threshold=.45, speed='walk', allow_fly=False, timeout=4.5)
    if not ui.is_in_main() or ui.is_field_combat():
        return False
    ui._mg_face_nearby(face)
    return _tap_transform(ui, spec)


def _start(ui, total):
    from tasks.story.story import STORY_SCENE_LINE

    started = False
    previous = None
    reply_seen = False
    for _ in ui.loop(skip_first=False, timeout=Timer(45.0)):
        if ui.appear(POPUP_CONFIRM):
            return False
        if started or _active(ui):
            score = _score(ui, total)
            if score == previous == 0:
                return True
            previous = score
            if _active(ui):
                continue
        else:
            previous = None
        if ui.is_in_main() or ui.handle_guide_card(interval=1):
            reply_seen = False
            continue
        if ui.appear(STORY_SKIP) and (ui.appear(STORY_AUTO) or ui.appear(STORY_HIDE)):
            # 10101 goes directly from Guagua's dialogue into the transformation.
            # Advance the dialogue line only, never click SKIP or an unrecognised reply.
            rows = OCR_REPLIES.detect_and_ocr(ui.device.image)
            choices = {r.ocr_text.replace(' ', '').replace('，', ',').rstrip('。.…'): r for r in rows}
            # story_convenient 90001504. The first reply leads to 90001505.
            accept = '我就不能辜负菜鸡的期待了'
            if len(rows) == 2 and set(choices) == {accept, '抱歉,我还有点事'}:
                if reply_seen:
                    ui.click_interval(choices[accept].button, interval=2)
                reply_seen = True
            else:
                reply_seen = False
                if not rows:
                    ui.click_interval(STORY_SCENE_LINE, interval=1.8)
            continue
        reply_seen = False
        if not started and ui._mg_try_start_intro_drawer():
            started = True
    return False


def chick_seeds(ui, spec: MinigameSpec):
    params = spec.parsed_params()
    seeds = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz') if o.spawner == 6021410]
    npc = spec.objects_by_tag('npc')
    if (len(npc) != 1 or not seeds or len(set(seeds)) != len(seeds) or not params.get('tier3', '').isdigit()
            or params.get('maxGoals') != str(len(seeds)) or int(params['tier3']) != len(seeds)):
        return SKIP
    if not _engage(ui, spec, spec.object_world_pos(npc[0])):
        return FAILED
    if not _start(ui, len(seeds)):
        logger.warning(f'T05 pl={spec.id}: missing transformation or confirmed seed counter 0/{len(seeds)}')
        if ui.appear(CHICK_SEED_LABEL):
            _wait_for_end(ui)
        return FAILED
    ui.device.screenshot_interval_set(0.1)
    try:
        result = _collect(ui, spec, seeds)
    finally:
        ui.device.screenshot_interval_set()
    if result == FAILED and ui.appear(CHICK_SEED_LABEL):
        _wait_for_end(ui)
    return result


def _wait_for_end(ui):
    # On a transformed character, BACK can open the account's exit-to-login dialog.
    # Let the game clock expire. Reset the no-progress timer only on a real decrement.
    previous = None
    sample = Timer(3.)
    for _ in ui.loop(skip_first=False, timeout=165.):
        if ui.appear(POPUP_CONFIRM) or not ui.appear(CHICK_SEED_LABEL):
            return
        if not sample.reached():
            continue
        sample.reset()
        text = OCR_CHICK_TIME.ocr_single_line(ui.device.image).replace(' ', '')
        match = re.fullmatch(r'0?([0-2])[:：]([0-5]\d)', text)
        if match:
            seconds = int(match[1]) * 60 + int(match[2])
            if previous is not None and seconds < previous:
                ui.device.stuck_record_clear()
            previous = seconds


def _bypass_pair(spec, origin, destination):
    """Keep the stick clear of Guagua and the original chick when returning from the first seed."""
    dx, dz = destination[0] - origin[0], destination[1] - origin[1]
    distance = math.hypot(dx, dz)
    if distance < 5:
        return []
    ux, uz = dx / distance, dz / distance
    pair = [spec.object_world_pos(o) for o in spec.objects_by_tag('npc', 'qb')]
    obstacles = []
    for x, z, _ in pair:
        x -= origin[0]
        z -= origin[1]
        forward = x * ux + z * uz
        lateral = z * ux - x * uz
        if 1.5 < forward < distance - 1.5 and abs(lateral) < 2.:
            obstacles.append((forward, lateral))
    if not obstacles:
        return []
    # PL10101: both characters block the direct segment to the low stack. With
    # that stack ahead, the screen-left side is open, the market stall is right.
    left = max(v for _, v in obstacles) + 2.9
    right = min(v for _, v in obstacles) - 2.9
    offset = left if left <= abs(right) or (spec.id == 10101 and dz < 0 and dx < 0) else right
    first = min(t for t, _ in obstacles)
    last = max(t for t, _ in obstacles)
    points = [first] if last - first < 1.2 else [first, last + .6]
    return [(origin[0] + ux * t - uz * offset, origin[1] + uz * t + ux * offset) for t in points]


def _crossed_seed(origin, here, target, duration):
    """Verify a short movement through the seed when the chick coasts past it."""
    if origin is None or duration <= 0. or math.dist(here, target[:2]) > 3.2:
        return False
    dx, dz = here[0] - origin[0], here[1] - origin[1]
    span = math.hypot(dx, dz)
    if not 1. <= span <= min(8., duration * 7.5 + .6):
        return False
    tx, tz = target[0] - origin[0], target[1] - origin[1]
    return 0 < (tx * dx + tz * dz) / span < span and abs(tx * dz - tz * dx) / span <= .85


def _pick_up(ui, spec, target, total, collected, height, budget, *, via=()):
    """Use only the transformed HUD. A pulse has its own release, even if a frame stalls."""
    last = None
    origin = None
    duration = 0.
    # 10101: a clean 1.15 s pulse travelled 4.8 m. Start slightly conservatively.
    speed = 4.2
    settling = None
    ascending = False
    pulses = 0
    blocked = 0
    waypoints = list(via)
    for _ in ui.loop(skip_first=False, timeout=24. if via else 16.):
        if budget.reached() or ui.appear(POPUP_CONFIRM):
            return None
        if settling is not None and not settling.reached():
            continue
        if not _active(ui):
            last = None
            continue
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if (fix.position is None or fix.plane != spec.plane or not fix.local
                or fix.similarity < .68 or fix.inlier < .42):
            last = None
            continue
        count = _score(ui, total)
        if count is None or count < collected:
            last = None
            continue
        prior, last = last, (fix, count)
        if prior is None or prior[1] != count or math.dist(prior[0].position, fix.position) > .5:
            continue
        distance = math.dist(fix.position, target[:2])
        if count > collected:
            # PL10101 08:37: the counter became 1/18 at 1.36m. By the time
            # the two stable samples agreed the chick was 2.67m beyond the seed.
            if distance <= 2.0 or (not waypoints and count == collected + 1
                                   and _crossed_seed(origin, fix.position, target, duration)):
                return count
            return None
        if pulses >= 6 + 2 * len(via) or ascending:
            return None
        if distance <= .7:
            if target[2] <= height + 1.3:
                # Close on the right layer: let a delayed pickup settle without moving.
                continue
            # Guide 7002 confirms chick flight. Ascend once at the measured column
            # only, then require a fresh score increase before another input.
            if budget.reached() or not ui.appear(CHICK_FLIGHT):
                return None
            logger.info(f'T05 pl={spec.id}: rising at {fix.position}, target={target}')
            ui.device.click(CHICK_FLIGHT)
            ascending = True
            last = None
            settling = Timer(.65).start()
            continue
        if fix.camera is None or prior[0].camera is None or abs(angle_diff(fix.camera, prior[0].camera)) > 15.:
            continue
        if waypoints and math.dist(waypoints[0], fix.position) <= 1.0:
            waypoints.pop(0)
            origin = None
            blocked = 0
        aim = waypoints[0] if waypoints else target[:2]
        remaining = math.dist(fix.position, aim)
        if origin is not None:
            moved = math.dist(origin, fix.position)
            gain = math.dist(origin, aim) - remaining
            if moved > .65 and gain > .5:
                # Do not learn speed from a collision or a short turn in place.
                speed = max(2.5, min(7.5, (speed + moved / duration) / 2))
            blocked = blocked + 1 if gain < .2 else 0
            if blocked >= 2:
                logger.info(f'T05 pl={spec.id}: stalled at {fix.position}, next waypoint {aim}')
                return None
        heading = bearing(fix.position, aim) - fix.camera - GotoController.CONE_OFFSET
        if budget.reached():
            return None
        duration = min(.45 if not pulses and not collected else 1.15, max(.10, (remaining - .25) / speed))
        if not collected and pulses and remaining < 5.:
            duration = min(duration, max(.10, (remaining - .25) / 5.3))
        logger.info(f'T05 pl={spec.id}: {fix.position} -> {aim}, {remaining:.2f}m, '
                    f'camera={fix.camera:.0f}, stick={heading:.0f}, duration={duration:.2f}s')
        walk_pulse(ui.device, heading, round(duration * 1000))
        pulses += 1
        origin, last = fix.position, None
        settling = Timer(.4).start()
    return None


def _collect(ui, spec, seeds):
    budget = Timer(150).start()
    total = len(seeds)
    height = spec.pos[2]
    while seeds:
        if budget.reached() or ui.appear(POPUP_CONFIRM) or not _active(ui):
            return FAILED
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if (fix.position is None or fix.plane != spec.plane or not fix.local
                or fix.similarity < .68 or fix.inlier < .42):
            # The opening dialogue can last long enough to force a global fix.
            # Wait for the next local frame before choosing the first destination.
            for _ in ui.loop(skip_first=False, timeout=4.):
                if ui.appear(POPUP_CONFIRM) or not _active(ui):
                    return FAILED
                fix = ui.minimap.update(ui.device.image, rotation=False)
                if (fix.position is not None and fix.plane == spec.plane and fix.local
                        and fix.similarity >= .68 and fix.inlier >= .42):
                    break
            else:
                return FAILED
        here = (*fix.position, height)
        dest = min(seeds, key=lambda p: math.dist(here, p))
        collected = total - len(seeds)
        via = _bypass_pair(spec, fix.position, dest) if collected else []
        if via:
            logger.info(f'T05 pl={spec.id}: bypassing transformation pair via {via}')
        count = _pick_up(ui, spec, dest, total, collected, height, budget, via=via)
        stack = sorted((p for p in seeds if p[:2] == dest[:2]), key=lambda p: abs(p[2] - height))
        if count is None or not 1 <= count - collected <= len(stack):
            logger.warning(f'T05 pl={spec.id}: no verified seed after {dest} at {collected}/{total}')
            return FAILED
        for pickup in stack[:count - collected]:
            seeds.remove(pickup)
            height = pickup[2]
        logger.info(f'T05 pl={spec.id}: seeds {count}/{total}')
    returned = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(8)):
        if ui.is_in_main() and not ui._mg_is_challenge_hud():
            returned += 1
            if returned >= 2:
                return ui._mg_claim_all_rewards(spec, require_chest=True)
        else:
            returned = 0
    return FAILED
