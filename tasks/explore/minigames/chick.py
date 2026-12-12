"""T05 变身菜鸡. Only advance through the seed course on observed collection progress."""
import math

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_CHALLENGE_CHECK, MG_EXIT, MG_SUBMAP_CHALLENGE_CHECK
from assets.story.asset import STORY_AUTO, STORY_HIDE, STORY_SKIP
from module.ocr.ocr import DigitCounter, Ocr
from tasks.explore.minigames.data import MinigameSpec
from tasks.map.keywords import WorldInteraction_4101, WorldInteraction_4104
from tasks.map.world.world import FAILED, SKIP

OCR_REPLIES = Ocr((790, 255, 1250, 492), name='OCR_T05_REPLIES')
OCR_SEEDS = DigitCounter((22, 120, 236, 148), name='OCR_T05_SEEDS')
OCR_WORLD_SEEDS = DigitCounter((22, 247, 236, 274), name='OCR_T05_WORLD_SEEDS')


def _score(ui, total):
    if ui.is_in_main() and ui.appear(MG_SUBMAP_CHALLENGE_CHECK):
        counter = OCR_WORLD_SEEDS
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
        if started:
            score = _score(ui, total)
            if score == previous == 0:
                return True
            previous = score
        if ui.is_in_main() or ui.handle_guide_card(interval=1):
            reply_seen = False
            continue
        if ui.appear(STORY_SKIP) and (ui.appear(STORY_AUTO) or ui.appear(STORY_HIDE)):
            # 10101 goes through Guagua's dialogue before the actual challenge drawer.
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
    if not _engage(ui, spec, spec.object_world_pos(npc[0])) or not _start(ui, len(seeds)):
        logger.warning(f'T05 pl={spec.id}: missing transformation or confirmed seed counter 0/{len(seeds)}')
        return FAILED
    return _collect(ui, spec, seeds)


def _collect(ui, spec, seeds):
    # maxGoals and tier3 are counts, not seconds. This is a local watchdog, independent
    # of the live challenge timer. A missing HUD or non-increasing counter stops much earlier.
    budget = Timer(180).start()
    total = len(seeds)
    height = spec.pos[2]
    while seeds:
        if budget.reached() or not ui.is_in_main() or not ui.appear(MG_SUBMAP_CHALLENGE_CHECK):
            logger.info(f'T05 pl={spec.id}: cannot locate the next seed on the world HUD')
            return FAILED
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if fix.position is None or fix.similarity < .68 or fix.inlier < .42:
            return FAILED
        # 10101 has three vertical stacks, with the highest seed sometimes first in the
        # data. Pick the nearest layer instead of considering all three to be a single spot.
        here = (*fix.position, height)
        dest = min(seeds, key=lambda p: math.dist(here, p))
        if not ui._mg_move_to(spec.plane, dest, threshold=1.0, allow_fly=False, timeout=8.):
            return FAILED
        previous = None
        collected = total - len(seeds)
        for _ in ui.loop(skip_first=False, timeout=Timer(3.0)):
            if budget.reached():
                return FAILED
            count = _score(ui, total)
            if count is not None and count == previous and count > collected:
                # The HUD can advance by several seeds on one vertical pass. Do not remove
                # unrelated positions if the increment cannot be explained by this stack.
                stack = sorted((p for p in seeds if p[:2] == dest[:2]), key=lambda p: abs(p[2] - height))
                if count - collected > len(stack):
                    return FAILED
                for pickup in stack[:count - collected]:
                    seeds.remove(pickup)
                    height = pickup[2]
                logger.info(f'T05 pl={spec.id}: seeds {count}/{total}')
                break
            previous = count
        else:
            logger.warning(f'T05 pl={spec.id}: no verified seed after {dest} at {collected}/{total}')
            return FAILED
    returned = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(8)):
        if ui.is_in_main() and not ui._mg_is_challenge_hud():
            returned += 1
            if returned >= 2:
                return ui._mg_claim_all_rewards(spec, require_chest=True)
        else:
            returned = 0
    return FAILED
