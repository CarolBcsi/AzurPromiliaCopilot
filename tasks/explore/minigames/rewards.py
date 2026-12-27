"""Claim the specified challenge reward, keeping bronze and silver distinct from gold."""
from __future__ import annotations

import math
import time
from typing import TYPE_CHECKING

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from module.base.lang import game_lang
from module.ocr.ocr import Ocr
from tasks.chest.chest import CHEST_INTERACTIONS
from tasks.explore.minigames.chests_left import note, remember_left
from tasks.explore.minigames.data import MinigameSpec
from tasks.map.route.record import RouteRecord
from tasks.map.world.world import DONE, FAILED, SKIP

if TYPE_CHECKING:
    from tasks.explore.minigames.runner import WorldMinigames

# Metres on the map from which a row 宝箱 is one of the reward chests: it shows from about 4 m in space
ROW = 5.
# Challenges whose round can end anywhere on their ground. Their chests stand at known places and come by the count of
# the game, so it is no walk to a chest that may not be there
ON_THE_MAP = (5,)
OCR_RACE_CRYSTALS = Ocr((612, 407, 668, 433), name='OCR_RACE_CRYSTALS')


def _cluster_size(ui, positions, here):
    """Two consistent lists of distinct chest rows at the tier locations (PL20357)."""
    # PL20278 showed all three rows with the two outer centres 3.05 and 3.22 m away.
    # The interaction volume extends past the mesh centre of the chest.
    nearby = sum(math.dist(here, point[:2]) <= 3.5 for point in positions)
    if nearby < 2:
        return 1
    previous = None
    for _ in ui.loop(skip_first=False, timeout=2.):
        if not ui.is_in_main() or ui.is_field_combat():
            return 1
        rows = ui.interact_rows(CHEST_INTERACTIONS)
        if not 2 <= len(rows) <= nearby:
            return 1
        ys = sorted(row.center[1] for row in rows)
        if any(b - a < 25 for a, b in zip(ys, ys[1:])):
            return 1
        if previous and len(previous) == len(ys) and all(abs(a - b) <= 6 for a, b in zip(previous, ys)):
            return len(ys)
        previous = ys
    return 1


def _collect_cluster(ui, size, here):
    """Open one row at a time. Reward animation or lost OCR must not count as several taps."""
    retry = Timer(2.6)
    remaining = size
    tapped = False
    attempts = 0
    previous = None
    dismissed = False
    for _ in ui.loop(skip_first=False, timeout=9. * size):
        # PL20275: the silver reward appeared over the still-visible chest list.
        # The final tap landed on the animation. Do not treat the covered row as gone.
        if ui.appear(POPUP_CONFIRM):
            return False
        if ui.appear(GET_REWARD):
            if not tapped:
                return False
            ui.appear_then_click(GET_REWARD, interval=1.5)
            previous = None
            dismissed = True
            continue
        # A first reward can obscure the final interaction before GET_REWARD is
        # visible (PL20404). Keep reading without tapping through that transition.
        if (dismissed or tapped) and not ui.is_in_main():
            previous = None
            continue
        dismissed = False
        if not ui.is_in_main() or ui.is_field_combat():
            return False
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if fix.position is None or fix.similarity < .68 or fix.inlier < .42:
            previous = None
            continue
        if math.dist(here, fix.position) > .6:
            return False
        rows = ui.interact_rows(CHEST_INTERACTIONS)
        ys = sorted(row.center[1] for row in rows)
        stable = (previous is not None and len(ys) == len(previous)
                  and all(abs(a - b) <= 6 for a, b in zip(previous, ys)))
        previous = ys
        if not stable or any(b - a < 25 for a, b in zip(ys, ys[1:])):
            continue
        if len(rows) == remaining - 1 and tapped:
            remaining -= 1
            ui.chest_count += 1
            logger.info(f'Challenge rewards: {remaining}/{size} chest rows left')
            if remaining == 0:
                return True
            tapped = False
            attempts = 0
        if len(rows) != remaining or (tapped and not retry.reached()):
            continue
        if attempts >= 2:
            return False
        ui.device.click(rows[0].button)
        tapped = True
        attempts += 1
        retry.reset()
        previous = None
    return False


def _in_reach(ui, places):
    """
    Opens what has a row, wherever she stands. 10105 12-26: the way to the chests ended below their ledge, twice with a
    row 宝箱 on screen, and nobody pressed it since she had not arrived.

    Returns:
        int: Chests opened
    """
    before = ui.chest_count
    shown = Timer(.8, count=2)
    for _ in ui.loop(skip_first=False, timeout=Timer(2., count=3)):
        if not ui.is_in_main() or ui.is_field_combat():
            break
        rows = ui.interact_rows(CHEST_INTERACTIONS)
        if not rows:
            if shown.start().reached():
                break
            continue
        here = ui.minimap.update(ui.device.image, rotation=False).position
        if here is None:
            continue
        if min(math.dist(here, p[:2]) for p in places) <= ROW:
            _collect_cluster(ui, len(rows), here)
        break
    return ui.chest_count - before


def _turn_to(ui, pos):
    """
    She stands at a closed chest and has no row: on its lid, or with her back to it (10105 12-26, .7 m behind it for
    4 s). Off it and towards it again, as at the chests of the world (ChestOpen.chest_open).
    """
    from tasks.chest.indicator import chest_indicators
    from tasks.map.resource.resource import bearing

    if getattr(ui.device.image, 'shape', None) != (720, 1280, 3):
        return False
    here = ui.minimap.update(ui.device.image, rotation=False).position
    if (here is None or not .15 < math.dist(here, pos[:2]) <= 1.8
            or not any(i.distance <= 2 for i in chest_indicators(ui))):
        return False
    toward = bearing(here, pos)
    with ui.joystick:
        ui.joystick.hold((toward + 180.) % 360., .55, run=False)
        ui.joystick.hold(toward, .3, run=False)
    return ui.interact_until_gone(CHEST_INTERACTIONS, wait=2.2, settle=.6)


def _face_isolated_chest(ui, pos, others):
    """PL20102: the approach beyond the gold lid left the chest behind the player."""
    from tasks.map.resource.resource import bearing

    if not ui.is_in_main() or ui.is_field_combat() or ui.appear(POPUP_CONFIRM):
        return False
    fix = ui.minimap.update(ui.device.image, rotation=False)
    if (fix.position is None or fix.similarity < .68 or fix.inlier < .42 or not fix.local
            or not .55 <= math.dist(fix.position, pos[:2]) <= 2.4):
        return False
    ui.camera_set(bearing(fix.position, pos), threshold=15, trials=2)
    if not ui.is_in_main() or ui.is_field_combat() or ui.appear(POPUP_CONFIRM):
        return False
    fix = ui.minimap.update(ui.device.image, rotation=False)
    if (fix.position is None or fix.similarity < .68 or fix.inlier < .42 or not fix.local
            or math.dist(fix.position, pos[:2]) > 2.4):
        return False
    if math.dist(fix.position, pos[:2]) > 1.6:
        # PL62067: looking at the last gold chest from 1.82m still left the
        # character facing away. _mg_face_nearby only steps within 1.6m.
        from tasks.map.control.joystick import walk_pulse
        from tasks.map.control.waypoint import GotoController

        if fix.camera is None:
            return False
        heading = bearing(fix.position, pos) - fix.camera - GotoController.CONE_OFFSET
        walk_pulse(ui.device, heading, 280)
        ui._mg_settle(.5)
    else:
        ui._mg_face_nearby(pos)
    previous = None
    for _ in ui.loop(skip_first=False, timeout=4.):
        if not ui.is_in_main() or ui.is_field_combat() or ui.appear(POPUP_CONFIRM):
            return False
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if (fix.position is None or fix.similarity < .68 or fix.inlier < .42 or not fix.local
                or math.dist(fix.position, pos[:2]) > 1.8
                or any(math.dist(fix.position, other) <= 2.3 for other in others)):
            previous = None
            continue
        rows = ui.interact_rows(CHEST_INTERACTIONS)
        if len(rows) != 1:
            previous = None
            continue
        if previous is not None and math.dist(previous, fix.position) <= .3:
            return ui.interact_until_gone(CHEST_INTERACTIONS, wait=2., settle=.6)
        previous = fix.position
    return False


def music_chest_side(spec, tag):
    """Keep the other two lids outside interaction range. PL62072 hides the silver row at 0m."""
    tags = ('chest_0', 'chest_1', 'chest_2')
    if spec.type != 18 or tag not in tags or any(len(spec.objects_by_tag(t)) != 1 for t in tags):
        return None
    places = {t: spec.object_world_pos(spec.objects_by_tag(t)[0]) for t in tags}
    x, z, y = places.pop(tag)
    if math.dist((x, z), spec.pos[:2]) < 1.:
        return None
    sides = [(x + 1.35 * math.cos(i * math.pi / 12), z + 1.35 * math.sin(i * math.pi / 12), y)
             for i in range(24)]
    return min((p for p in sides if all(math.dist(p[:2], other[:2]) >= 2.8 for other in places.values())),
               key=lambda p: math.dist(p[:2], spec.pos[:2]), default=None)


def open_music_remainder(ui, spec, tag):
    """Walk off the lid, then check position, row and separation again before collecting."""
    if tag not in ('chest_0', 'chest_1') or not ui.is_in_main() or ui.is_field_combat() or ui.appear(POPUP_CONFIRM):
        return False
    side = music_chest_side(spec, tag)
    if side is None:
        return False
    pos = spec.object_world_pos(spec.objects_by_tag(tag)[0])
    others = [spec.object_world_pos(o)[:2] for o in spec.objects_by_tag('chest_0', 'chest_1', 'chest_2')
              if o.tag != tag]
    logger.info(f'T18 pl={spec.id}: approach {tag} from {side[:2]}')
    ui._mg_move_to(spec.plane, side, threshold=.45, allow_fly=False, speed='walk', timeout=9.)
    if not _face_isolated_chest(ui, pos, others):
        return False
    ui.chest_count += 1
    return True


def _herd_lid(ui, spec, pos, others):
    """PL12039 coasted from 1.51m to 1.83m on the isolated side of the gold lid."""
    from tasks.chest.indicator import chest_indicators
    from tasks.explore.minigames.cage_route import _floor
    from tasks.explore.minigames.camps import _close_plate, _protected
    from tasks.explore.minigames.data import minigame_spec

    if (game_lang() != 'cn' or spec != minigame_spec(12039) or pos != (416.676, 209.259, 212.949)
            or not ui._has_nav_context() or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
            or ui._mg_is_challenge_hud() or ui.is_mounted() or ui.is_flying() or ui.is_combo()
            or ui.is_auto_fighting() or ui.is_field_combat() or ui.minimap.position is None
            or not .55 <= math.dist(ui.minimap.position, pos[:2]) <= 2.):
        return False
    walk = ui.nav_walk(spec.plane)
    if walk is None or walk.mesh is None or walk.mesh.tags is None or walk.mesh.vertex_y is None:
        return False
    fix = ui.minimap.update(ui.device.image, rotation=False)
    here = fix.position
    if (not fix.local or fix.plane != spec.plane or here is None or not (fix.similarity >= .68 and fix.inlier >= .42)
            or not 1.8 < math.dist(here, pos[:2]) <= 2. or any(math.dist(here, p) <= 3. for p in others)
            or ui.nav_gate_at(spec.plane, here) or not ui.nav_flight_clear_of_gates(spec.plane, here, pos[:2])
            or _protected(ui) or _close_plate(ui.device.image)):
        return False
    floor = _floor(walk.mesh, here)
    line = walk.line(here, pos[:2])
    if floor is None or abs(floor - pos[2]) > .6 or line.water or line.steep or line.is_blocked:
        return False
    near = [marker for marker in chest_indicators(ui) if marker.distance <= 2]
    return (len(near) == 1 and not near[0].side and near[0].distance in (1, 2)
            and _face_isolated_chest(ui, pos, others))


def open_reward(ui: WorldMinigames, spec: MinigameSpec, tag: str, *, cluster=()) -> bool:
    """Only credit the row at this reward slot. A nearby field chest cannot complete the challenge."""
    matches = spec.objects_by_tag(tag)
    if len(matches) != 1:
        return False
    pos = spec.object_world_pos(matches[0])
    dest = pos
    if tag == 'chest_2':
        # All three rows say 宝箱. They can be as close as 1.76 m, and gold can be in the
        # middle. Stand on the side furthest from both lower tiers and verify separation.
        others = [spec.object_world_pos(obj)[:2] for obj in spec.objects_by_tag('chest_1', 'chest_0')]
        if len(others) != 2:
            return False
        ring = [(pos[0] + 1.4 * math.cos(i * math.pi / 12), pos[1] + 1.4 * math.sin(i * math.pi / 12), pos[2])
                for i in range(24)]
        dest = max(ring, key=lambda p: min(math.dist(p[:2], other) for other in others))
    # PL11006 grants the chest at 1.5 m. Its solid centre stops the player before 0.8 m.
    # Scored challenges keep tighter separation from adjacent lower-tier chests.
    radius = 1.6 if spec.type == 28 else (0.5 if tag == 'chest_2' else 0.8)
    arrived = ui._mg_move_to(spec.plane, dest, threshold=radius, allow_fly=False, speed='walk', timeout=12.0)
    if not arrived and not (spec.type in (23, 28) or spec.is_three_star):
        return False
    here = ui.minimap.position
    if not arrived or tag == 'chest_2' or cluster:
        # The last walking fix can be a full stride behind the player after release.
        # PL20357: a lower tier was interactable from the presumed gold approach.
        previous = None
        for _ in ui.loop(skip_first=False, timeout=3.0):
            if not ui.is_in_main() or ui.is_field_combat():
                return False
            fix = ui.minimap.update(ui.device.image, rotation=False)
            if fix.position is not None and fix.similarity >= 0.68 and fix.inlier >= 0.42:
                here = fix.position
                if previous is not None and math.dist(previous, here) <= 0.3:
                    break
                previous = here
            else:
                previous = None
        else:
            return False
    if here is None:
        return False
    if math.dist(here, pos[:2]) > 1.8:
        if tag == 'chest_2' and spec.id == 12039 and _herd_lid(ui, spec, pos, others):
            ui.chest_count += 1
            return True
        if tag == 'chest_2' and spec.type == 18 and _face_isolated_chest(ui, pos, others):
            ui.chest_count += 1
            return True
        return False
    quantity = _cluster_size(ui, cluster, here) if cluster else 1
    if tag == 'chest_2' and quantity == 1 and any(math.dist(here, other) <= 2.3 for other in others):
        return False
    # Each successful tap can leave another identical row. On PL20278 the second
    # input landed during the first opening animation. Allow a retry per row.
    if quantity > 1:
        # PL20213: two rows were visible before a move onto the lid made both
        # disappear. Collect in place. Two rows alone do not identify the gold tier.
        cleared = _collect_cluster(ui, quantity, here)
        return cleared and (tag != 'chest_2' or quantity == 3)
    if (not ui.interact_until_gone(CHEST_INTERACTIONS, wait=4.0, settle=0.6)
            and not (tag == 'chest_2' and spec.type == 18 and _face_isolated_chest(ui, pos, others))):
        if spec.type == 18 and tag in ('chest_0', 'chest_1') and math.dist(here, pos[:2]) < .65:
            from tasks.chest.indicator import chest_indicators

            if ui.is_in_main() and any(i.distance == 0 for i in chest_indicators(ui)):
                return open_music_remainder(ui, spec, tag)
        if not ui.is_in_main() or ui.is_field_combat():
            return False
        if spec.type != 28:
            if not _turn_to(ui, pos):
                return False
            ui.chest_count += quantity
            return True
        # A route can arrive on the lid with the character facing away (0 m indicator,
        # no row). Approach from the safe zone, where the chest spawned during delivery.
        end = spec.object_world_pos(spec.objects_by_tag('trigger03')[0])
        distance = math.dist(pos[:2], end[:2])
        if distance < 1:
            return False
        side = tuple(a + (b - a) * 2.4 / distance for a, b in zip(pos, end))
        if not ui._mg_move_to(spec.plane, side, threshold=0.65, speed='walk', allow_fly=False, timeout=7.):
            return False
        ui._mg_move_to(spec.plane, pos, threshold=1.35, speed='walk', allow_fly=False, timeout=6.)
        if not ui.is_in_main():
            return False
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if (fix.position is None or fix.similarity < 0.68 or fix.inlier < 0.42
                or math.dist(fix.position, pos[:2]) > 1.8):
            return False
        if not ui.interact_until_gone(CHEST_INTERACTIONS, wait=3.0, settle=0.6):
            return False
    ui.chest_count += quantity
    return True


def _music_finish_position(ui, spec):
    """Reacquire the minimap after a minute with no world HUD. Only measured positions count."""
    finish = spec.objects_by_tag('movePos')
    if len(finish) != 1:
        return None
    # PL20102 moves the player 18.8m to a stage. Global search failed on the
    # patterned floor. A local search recovered the stage at .969 similarity.
    prior = spec.object_world_pos(finish[0])[:2]
    ui.minimap.set_plane(spec.plane, position=prior, radius=24.)
    last = None
    for _ in ui.loop(skip_first=False, timeout=4.):
        if not ui.is_in_main() or ui.is_field_combat() or ui.appear(POPUP_CONFIRM):
            break
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if (fix.position is None or not fix.local or fix.similarity < .68 or fix.inlier < .42
                or math.dist(fix.position, prior) > 24.):
            last = None
            continue
        if last is not None and math.dist(fix.position, last) <= .45:
            return fix.position
        last = fix.position
    ui.minimap.set_plane(spec.plane)
    return None


def _resume_at_entrance(spec):
    """Some transformed-chick courses end far from the entrance. Leave their normal approach intact."""
    if spec.type in (14, 16, 18, 35, 41):
        return True
    if spec.type not in (5, 19, 24) or not spec.is_three_star:
        return False
    gold = spec.objects_by_tag('chest_2')
    if len(gold) != 1 or gold[0].spawner != 50030:
        return False
    pos = spec.object_world_pos(gold[0])
    return math.dist(pos[:2], spec.pos[:2]) <= 16. and abs(pos[2] - spec.pos[2]) <= 2.5


def has_pending_gold(ui, spec):
    """Only games with a verified result and a reward site close to the start can resume in place."""
    return is_gold_pending(getattr(ui, '_active_route_record', None), spec)


def is_gold_pending(record, spec):
    """has_pending_gold() from the record alone, where no route runs"""
    if not isinstance(record, RouteRecord) or not _resume_at_entrance(spec):
        return False
    entry = record.entries.get(spec.to_route_target().key, {})
    return entry.get('status') != DONE and entry.get('rewards', {}).get('gold') is True


def remember_gold(ui, spec, *, finished=False):
    """
    Keep a verified top-tier result through a failed walk back to a local reward site.
    `finished`: a T14 altar's parent 获取 finished the challenge; only such a flag survives a resume without a chest
    (see forget_gold).
    """
    record = getattr(ui, '_active_route_record', None)
    if not isinstance(record, RouteRecord) or not _resume_at_entrance(spec):
        return
    key = spec.to_route_target().key
    entry = record.entries.setdefault(key, {'status': 'skipped', 'time': int(time.time()), 'until': 0})
    if entry.get('status') == DONE:
        return
    rewards = entry.setdefault('rewards', {})
    if rewards.get('gold') is True and (not finished or rewards.get('finished')):
        return
    rewards['gold'] = True
    if finished:
        rewards['finished'] = True
    record.save()


def forget_gold(ui, spec):
    """
    A reward visit that opened nothing, on a flag of a round that was no win. T14: recorded before the parent's
    获取 finish (an older order wrote it there; 12-16 12:09 PL12062 was then abandoned and reset). The others: nothing
    stands at the site (_nothing_there). The flag is dropped and the challenge is played. A flag written after the
    finish of an altar (rewards.finished) stays: its tier chests are still at the reward site and a reload resumes
    there. True if the flag was dropped.
    """
    record = getattr(ui, '_active_route_record', None)
    if not isinstance(record, RouteRecord):
        return False
    rewards = record.entries.get(spec.to_route_target().key, {}).get('rewards', {})
    # A flag with chests already opened (12-16 17:15 PL12062: 2/3, gold chest still to find) was finished too.
    if rewards.get('finished') or rewards.get('opened', 0) or rewards.pop('gold', None) is None:
        return False
    # Those of the same round
    if record.entries[spec.to_route_target().key].get('stars') == 3:
        del record.entries[spec.to_route_target().key]['stars']
    logger.info(f'T{spec.type:02d} pl={spec.id}: no reward at the site, the round recorded as three stars was none')
    record.save()
    return True


def collect_result(ui, spec, *, gold, verified=None):
    """
    Keep the earned tier separate from the count of actual chest openings across visits.

    Args:
        verified (bool): If the game showed the result of the round. None: by what the solver saw of it (_mg_proven),
            or by the chests, that only stand there after one
    """
    by_chests = verified is None
    if by_chests:
        verified = ui._mg_proven
    record = getattr(ui, '_active_route_record', None)
    if not isinstance(record, RouteRecord):
        reward = ui._mg_claim_all_rewards(spec, require_chest=True)
        return reward if gold and (verified or by_chests) else FAILED

    if gold and verified:
        remember_gold(ui, spec)
    before = ui.chest_count
    ui._mg_nothing_there = ui._mg_chests = None
    reward = ui._mg_claim_all_rewards(spec, require_chest=True)
    opened = ui.chest_count - before
    if opened <= 0:
        # An altar decides by its own finish mark (WorldMinigames.collect_minigame)
        if ui._mg_nothing_there == spec.id:
            if spec.type != 14:
                forget_gold(ui, spec)
        elif gold and verified and ui._mg_chests != 0 and not has_pending_gold(ui, spec):
            # Three stars, where the record had fewer or the chests are far from the tent. They are fetched later
            ui._mg_chests = ui._mg_chests or 1
            remember_left(ui, spec, ui._mg_chests, stars=3)
            return DONE
        return FAILED
    key = spec.to_route_target().key
    entry = record.entries.setdefault(key, {'status': 'skipped', 'time': int(time.time()), 'until': 0})
    progress = entry.setdefault('rewards', {})
    # These three chests do not respawn. A lower result cannot confirm gold,
    # even if a generic 宝箱 prompt was in reach near the gold position.
    total = progress.get('opened', 0) + opened
    if gold and verified and ui._mg_chests == 0:
        # The HUD shows none any more: the others were opened before (12035 12-26: 2 of 3, and the tent had its tick)
        return DONE
    if opened <= total <= 3:
        if gold and (verified or by_chests) and (reward == DONE or total == 3):
            return DONE
        if total < 3:
            progress['opened'] = total
            logger.info(f'T{spec.type:02d} pl={spec.id}: {total}/3 confirmed reward chests across visits')
    return FAILED


def _nothing_there(ui, pos):
    """If she stands where a reward chest would be, and the HUD shows no closed chest near either"""
    from tasks.chest.indicator import chest_indicators

    if getattr(ui.device.image, 'shape', None) != (720, 1280, 3):
        return False
    fix = ui.minimap.update(ui.device.image, rotation=False)
    return (fix.position is not None and fix.similarity >= .68 and fix.inlier >= .42
            and math.dist(fix.position, pos[:2]) <= .6 and ui.is_in_main() and not ui.is_field_combat()
            and all(i.distance > 8 for i in chest_indicators(ui)))


def claim_scored_rewards(ui: WorldMinigames, spec: MinigameSpec) -> str:
    """Open gold from its isolated side first. A lower tier or a nearby field chest cannot certify three stars."""
    tags = ('chest_2', 'chest_1', 'chest_0')
    positions = {}
    for tag, spawner in zip(tags, (50030, 50010, 50000)):
        matches = spec.objects_by_tag(tag)
        if len(matches) != 1 or matches[0].spawner != spawner:
            logger.warning(f'T{spec.type:02d} pl={spec.id}: missing or ambiguous {tag}, no tier claim')
            return SKIP
        positions[tag] = spec.object_world_pos(matches[0])
    if not ui.is_in_main() or ui._mg_is_challenge_hud():
        return FAILED

    if spec.type == 41 and spec.id == 20403:
        from tasks.explore.minigames.cloud_rewards import last_cloud_chest

        recovered = last_cloud_chest(ui, spec, positions)
        if recovered is not None:
            return recovered

    # Race rewards can be several hundred metres from the start. Only approach a reward
    # after the course has actually carried us to its finish, never fly to an unspawned chest.
    here = _music_finish_position(ui, spec) if spec.type == 18 else ui.minimap.position
    if here is None or spec.type not in ON_THE_MAP and min(
            math.dist(here, pos[:2]) for pos in positions.values()) > 35.0:
        logger.info(f'T{spec.type:02d} pl={spec.id}: not at the finish, no tier claim')
        return FAILED
    ui._mg_dismount()
    before = ui.chest_count
    opened, ui._mg_nothing_there = [], None
    # A round of these ends anywhere on their ground, on the wrong side of a wall too
    near = (math.dist(here, positions['chest_2'][:2]) <= 7.0 or math.dist(here, positions['chest_2'][:2]) <= 35.0
            and ui._mg_move_to(spec.plane, positions['chest_2'], threshold=3.0, allow_fly=False, timeout=16.0))
    if near:
        _open_all(ui, spec, positions, opened)
    else:
        _in_reach(ui, positions.values())
    total = ui.chest_count - before
    if total < 3:
        left = note(ui, spec)
        if ((left or left is None and spec.type in ON_THE_MAP) and ui._mg_nothing_there != spec.id
                and ui.is_in_main() and not ui.is_field_combat()):
            # Up on an awning, below the ledge they stand on: the way a visit from the map takes (10105, 11027 12-26)
            logger.info(f'T{spec.type:02d} pl={spec.id}: no way to the reward chests from here, on from a landing')
            goal = positions['chest_2']
            if ui.world_goto(spec.plane, goal[:2], threshold=2.5, height=goal[2], landing=True):
                ui._mg_dismount()
                _open_all(ui, spec, positions, opened)
            total = ui.chest_count - before
            note(ui, spec)
    if total >= 3:
        ui._mg_chests = 0
        remember_left(ui, spec, 0)
    logger.info(f'T{spec.type:02d} pl={spec.id}: {total} chests opened from {opened}')
    return DONE if 'chest_2' in opened or total == 3 else FAILED


def _open_all(ui, spec, positions, opened):
    """
    Args:
        opened (list[str]): Takes the tags of those opened at their own place
    """
    empty, before = 0, ui.chest_count
    for tag, pos in positions.items():
        if not ui.is_in_main() or ui.is_field_combat():
            break
        # A single interact_until_gone() can clear two rows in succession. A partial
        # group cannot identify gold, but three verified chests account for every tier.
        if open_reward(ui, spec, tag, cluster=tuple(positions.values())):
            opened.append(tag)
        elif not _in_reach(ui, positions.values()) and not opened:
            empty += _nothing_there(ui, pos)
        if ui.chest_count - before >= 3:
            break
    if ui.chest_count == before and empty >= 2:
        # 20202 12-21 21:14: 8/10 barrels, then she rolled out of the area with the third roll, which loses the round.
        # She stood 0.3 and 0.4 m from two of the chest places, no chest. The kept gold sent production there again and
        # again, and the challenge was never played.
        ui._mg_nothing_there = spec.id
