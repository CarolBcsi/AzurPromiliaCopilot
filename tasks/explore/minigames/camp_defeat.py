"""
守卫金质宝箱 guarded by wild kibo (camp_roster.KIBO, KIBO_CHASER): defeat them. No card is ever thrown.

Live 12-15 08:50 / 08:53 (wave cl): the star-link catch of camp_catch.py was no way: PL20288's Lv.66/68 guards and
PL20307's Lv.57 ones showed a 0.7 % / 0.4 % rate with the cheapest card, both throws missed and the chests stayed
sealed. Coordinator's decision (2026-12-15): the guards are defeated, as the game's own guide allows for guarded
treasure (击败或者星结); the owner's rule forbids only 异色 / 星彩 / 珍迹 / special kibo, ordinary wild kibo may be
fought. Before every bout:

1. The tags in view name only the camp's guard species from the tables, on two screenshots (camp_labels), every plate
   with its own tag. Tags too small or blank to read are allowed only where the plate's line of sight crosses the
   camp's spawn corridor (stronghold_provoke.PATROL, SPAWN_M); passive guards are walked up to first for a larger tag.
2. The census and a fresh big-map view: a special or rare kibo marker within 40 m ends the visit and is recorded.
3. The tags again, then the camera faces a guard and FieldCombat provokes the bout (field_fight(provoke=True)).
   During it a special kibo near ends it at once (WorldMinigames.field_special_kibo), and the plate gate keeps the
   plate of any other kibo in every check, so nothing is pressed beside it.

The chest state is logged before and after every bout, as for the catch path.

PL20286 has a member that attacks by itself (KIBO_CHASER). Menus do not open in a fight, so step 2 comes first, from a
place outside its alarm (watch_target), then she goes to the chest and answers it. A wild 辣鸡 of level 70 has its
territory 15 m from the spawn: the visit ends when it joins (_guards_alone). The camp had a fight of its own until
12-26, that ended when she was 12 m from the spawn or near that territory, after 3 to 18 s with all guards alive.
"""
import math
import time
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from functools import lru_cache

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.frames import save_frame
from tasks.chest.chest import CHEST_INTERACTIONS
from tasks.combat.elite_hold import ProvenEnemy
from tasks.combat.field import FIELD_REFUSED
from tasks.combat.state import JOYSTICK_RADIUS
from tasks.explore.minigames.camp_catch import (
    CATCH_FROM, CLOSE_ENOUGH, CLOSER, COMBAT, _busy, chest_state, read_guards, special_near)
from tasks.explore.minigames.camp_labels import CONFIRMED, EMPTY, TAG_PX, CampLabels
from tasks.explore.minigames.camp_roster import camp_roster
from tasks.explore.minigames.data import minigame_spec
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.plate import plate_scale
from tasks.kibo.plate_view import plate_metres
from tasks.map.control.camera_drag import TURN_SECONDS
from tasks.map.control.waypoint import MotionModel
from tasks.map.resource.const import CAMERA_FOCAL
from tasks.map.resource.resource import angle_diff, bearing, view_shown, view_spot, view_turn
from tasks.map.route.objects import load_objects
from tasks.map.world.world import DONE, FAILED, SKIP

# Provoked bouts per visit (answering ones last while the guards attack), and seconds of one
BOUTS = 4
BOUT_SECONDS = 90.
# Camera steps of the look for guards out of view, degrees, and how many
LOOK_STEP = 84.
LOOK_STEPS = 6
# Metres to a guard under which its direction is not told by its tag: at 35 px in the middle of the screen (PL20288) the
# turn came out as 116 to 167 degrees
BESIDE = 1.5
# Degrees of a turn to a guard after which the tags are read once more before the bout: half the screen is 46
WIDE_TURN = 45.
# Metres from her within which a guard is provoked, by the size of his plate (PL20288: 14 to 20 px tags out of reach, 30
# to 35 px beside her; 24 px is 1.7 m). Up to CLOSE_TRIES walks to one, each followed by a reading of up to CLOSE_READ s
REACH_M = 2.2
CLOSE_TRIES = 3
CLOSE_READ = 5.
# Seconds of one walk
FOLLOW_SECONDS = 15.
# Metres from him where a push of the walk ends, up to which it is a run, and the longest one, seconds
BESIDE_M = 1.5
RUN_M = 3.7
PUSH_SECONDS = 1.2
# Seconds after a push until she stands
STAND_SECONDS = .4
# Pictures and seconds without his plate after which the walk ends, and how far aside it may be from where it should be,
# px and px per second: he walks 1.5 m in one, that is 130 px where the plate is of normal size
LOST_PICTURES = 3
LOST_SECONDS = 1.
PLATE_MOVES = 60, 150
PLATE_SECONDS = 2.
# Metres a second a kibo that nobody attacks walks at most: .9 at PL10307
KIBO_SPEED = 1.2
# Degrees to a guard from which the view is turned to him before the walk: at 30 his plate is at the edge of what is not
# covered by buttons
FACE_FIRST = 20.
# Looks from another angle at a view whose tags were not read, before it ends the visit
UNKNOWN_LOOKS = 2
# Metres from the chest beyond which she goes back to it before she looks around: the guards stay around it
LOOK_FROM = 2.5
# Seconds without a guard in view, once a bout was fought, after which the visit ends with the circle she looks around
LOOK_SECONDS = 60.
# Points around the guard spawn walked to when a full look finds no guard: the passive members patrol 6 m around it
SEARCH = ((6., 0.), (0., 6.), (-6., 0.), (0., -6.))
# Metres from the chest beyond which an answering bout first goes back to it
FIGHT_FROM = 6.
# Metres from this challenge's chest within which its row is pressed whatever the fix's exact distance
ROW_FROM = 4.
# Metres a patrol search point's floor may be from the spawn's height
FLOOR_M = 1.5
# Walks back to the camp after a bout that carried the character farther than CATCH_FROM, up to this far
RETURNS = 3
RETURN_FROM = 45.
# Where the big map is asked from before a camp with a member that attacks by itself, metres from its spawn: it notices
# her within 10 m and patrols 6 m around the spawn, and a flight lands up to 7 m off (12-23 23:44)
WATCH_M = 24.
# Metres from it to any other challenge, whose sign or chest is not to be in reach
CLEAR_M = 8.
# Metres its floor may be above or below that of the chest
WATCH_FLOOR_M = 4.
# Seconds between two readings of the name of a boss bar that stays
BAR_READ_SECONDS = 1.5
# Result of a bout that somebody joined who is not fought, and of one that lost the camp
LEAVE = 'leave'
STRAYED = 'strayed'
# Metres from the guards beyond which a bout without an enemy on the screen for so many seconds is over, and seconds
# between two looks at the map for it
STRAY_FROM = 22.
STRAY_QUIET = 3.
STRAY_EVERY = .8
# Seconds a clear special-kibo scan (census and big map) covers the following bouts
SCAN_FRESH = 60.


def watch_target(target):
    """
    Where to land for a camp with a member that attacks by itself: out of its alarm, with a straight way to the chest.

    Returns:
        RouteTarget: With another position, or `target` itself for any other camp
    """
    spec = minigame_spec(target.ref)
    roster = camp_roster(spec) if target.spawner == 12 else None
    if roster is None or not (roster.catchable and roster.fights):
        return target
    place = _watch_place(spec.id)
    return target if place is None else replace(target, position=place[0], height=place[1])


@lru_cache(maxsize=None)
def _watch_place(pl):
    """
    Returns:
        tuple | None: (x, z) and height of the place nearest to the chest, None if there is none. Some seconds of work,
            and every planning asks
    """
    from tasks.explore.minigames.cage_route import _clear_pad
    from tasks.explore.minigames.stronghold import _dry_height
    from tasks.map.route.walk import load_walk

    spec = minigame_spec(pl)
    walk = load_walk(spec.plane)
    if walk.mesh is None or walk.mesh.vertex_y is None or walk.mesh.tags is None:
        return None
    guard = spec.object_world_pos(spec.objects_by_spawner(99010, 99016)[0])
    others = [(x, z) for x, z, y, ident, *_ in load_objects(spec.plane).rows('challenge') if ident != spec.wm_id]
    places = []
    for deg in range(0, 360, 15):
        angle = math.radians(deg)
        place = round(guard[0] + WATCH_M * math.sin(angle), 1), round(guard[1] + WATCH_M * math.cos(angle), 1)
        if any(math.dist(place, other) < CLEAR_M for other in others):
            continue
        height = _dry_height(walk.mesh, place)
        if height is None or abs(height - spec.pos[2]) > WATCH_FLOOR_M or not _clear_pad(walk, place, height):
            continue
        line = walk.line(place, spec.pos[:2])
        if not (line.water or line.steep or line.is_blocked):
            places.append((math.dist(place, spec.pos[:2]), place, height))
    return min(places)[1:] if places else None


def tag_bearing(camera, tag):
    """
    World bearing from her to the kibo under a level tag (x, y, height): its body sits 1.5 tag heights right of the tag,
    and the height tells how far it is. The camera stands behind her: the 覆甲犰 beside her at PL10307 (JP 12-26
    18:25), at the left edge, was 37 degrees off on the screen and 85 for her. What stands within BESIDE of her is in
    the picture whichever way she looks, and half a metre decides on which side of her it is: then by the screen
    """
    x, _, h = tag
    body, metres = x + 1.5 * h, plate_metres(h / TAG_PX)
    if math.hypot(*view_spot(body, metres)) < BESIDE:
        return (camera + math.degrees(math.atan((body - 640) / CAMERA_FOCAL))) % 360
    return (camera + view_turn(body, metres)) % 360


def _metres_to(body, size):
    """
    Args:
        body (float): x of a kibo on the screen
        size (float): Of its plate

    Returns:
        float: From her
    """
    return math.hypot(*view_spot(body, plate_metres(size)))


def in_corridor(ui, spec, guard, plate):
    """A plate whose line of sight from the current fix crosses the patrol corridor of the camp's spawn."""
    from tasks.explore.minigames.stronghold_provoke import PATROL, SPAWN_M, ray_gap

    fix = ui.minimap.update(ui.device.image, rotation=False)
    if (fix.position is None or fix.camera is None or not fix.local or fix.plane != spec.plane
            or fix.similarity < .68 or fix.inlier < .42 or math.dist(fix.position, guard[:2]) > SPAWN_M):
        return False
    heading = (fix.camera + math.degrees(math.atan((plate.body[0] - 640) / CAMERA_FOCAL))) % 360
    return ray_gap(fix.position, fix.camera, heading, guard) <= PATROL


def defeat_camp_guards(ui, spec, roster, reward, guard, deadline):
    """
    Args:
        ui (WorldMinigames):
        spec (MinigameSpec): A T12 challenge with camp_roster(spec).catchable
        roster (CampRoster):
        reward (tuple): The chest, world (x, z, y)
        guard (tuple): The guard object, world (x, z, y)
        deadline (float):

    Returns:
        str | None: DONE, FAILED or SKIP; None when no guard was in view and the chest was not reached, for the
            ordinary approach of camps.clear_camp to go on

    Pages:
        in: page_main, in the camp
        out: page_main
    """
    from tasks.explore.minigames.challenge_plates import challenge_gate

    with challenge_gate(ui, spec) as gate:
        # The corridor picks what may be provoked (read_guards). Inside the fight an untagged "plate" does not block,
        # as in T03 / T29: PL20288 12-15 11:45-11:47 paused four times on .70-.71 hits that were the follower's glow
        # outline, background and HUD edges, and the first bout ran into its 90 s timeout
        corridor = lambda plate: in_corridor(ui, spec, guard, plate)  # noqa: E731
        # The follower kibo is put away for the visit, its glow outline was taken for a plate
        follower = ui.follower_state()
        if follower == 'out':
            ui.follower_set(False)
        try:
            return _defeat(ui, spec, roster, reward, guard, deadline, gate, corridor)
        finally:
            if follower == 'out' and ui.is_in_main():
                ui.follower_set(True)


def _defeat(ui, spec, roster, reward, guard, deadline, gate, corridor):
    from tasks.explore.minigames.camps import _position

    reader = CampLabels(roster)
    if not reader.names:
        return FAILED
    chest = chest_state(ui)
    logger.info(f'T12 pl={spec.id}: {roster.members} wild kibo guard the chest, defeating them; chest {chest}')
    # If this visit cannot say any more that nobody is here
    met = bool(chest.rows) or chest.near is not None
    if met:
        ui._mg_nobody = False
    bouts = provoked = turns = closer = returns = searched = unknowns = 0
    # (species id, level) of the guards whose names were read twice on their own plates in this visit
    seen = set()
    # PL20307 12-15 13:57: the deer were seen, then lost during the 35 s big-map look that followed. The scan comes
    # first now and covers SCAN_FRESH seconds of bouts; a stale one is renewed before the next provoke
    if roster.fights and _busy(ui):
        # One picture without the main page is no attack
        ui._mg_settle(.5)
        if _busy(ui):
            logger.warning(f'T12 pl={spec.id}: attacked before the big map could be asked for special kibo, leaving')
            return SKIP
    reason = special_near(ui, spec, guard)
    if reason:
        logger.warning(f'T12 pl={spec.id}: leaving the camp, {reason}')
        return SKIP
    scanned = time.monotonic()
    back, empty, fought = False, None, False
    if roster.fights:
        # From here on an attack is the guards'
        gate.confirmed = True
        ui._mg_move_to(spec.plane, reward, threshold=2.5, speed='run', allow_fly=False, timeout=20.)
    while time.monotonic() < deadline - 20.:
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM):
            return FAILED
        # PL20307 12-15 19:13:25: the chest offered its row on arrival (rows=1, no ring) and the visit went looking
        # for guards instead. A row at hand is taken first
        if ui.interact_rows(CHEST_INTERACTIONS):
            if ui.interact_until_gone(CHEST_INTERACTIONS, wait=2., settle=.6):
                logger.info(f'T12 pl={spec.id}: chest opened after {bouts} bouts')
                ui.chest_count += 1
                return DONE
            return FAILED
        # Live 08:51:39: the first fix after the star-link HUD closed was unreadable. Give it three frames
        here = None
        for _ in range(3):
            here = _position(ui)
            if here is not None:
                break
            ui._mg_settle(.5)
            ui.device.screenshot()
        if (here is not None and bouts and returns < RETURNS
                and CATCH_FROM < math.dist(here, guard[:2]) <= RETURN_FROM):
            # PL20307 11:51:32: the bout carried the character 29 m off after a fleeing deer
            returns += 1
            logger.info(f'T12 pl={spec.id}: back to the camp from {here} ({returns}/{RETURNS})')
            ui._mg_move_to(spec.plane, reward, threshold=2., speed='run', allow_fly=False, timeout=25.)
            after = _position(ui)
            if after is not None and math.dist(after, here) < 1. and not spec.forbid_fly:
                # PL20313 12-16 11:30:52: the bout ended 20 m off on a lower layer, 'no way to its layer' three
                # times on foot. The camp's challenge allows flight: fly back
                logger.info(f'T12 pl={spec.id}: no way back on foot from {here}, flying to the chest')
                ui._mg_move_to(spec.plane, reward, threshold=2., allow_fly=True, timeout=40.)
            turns = 0
            continue
        if here is None or math.dist(here, guard[:2]) > CATCH_FROM:
            logger.info(f'T12 pl={spec.id}: no position within {CATCH_FROM:.0f} m of the guards ({here})')
            return FAILED
        # PL20283 12-16 14:00-14:06: four bouts each carried the character off; the three walks back were used up by
        # the third and the last bout ended 36 m away. A walk back that arrived counts for nothing
        returns = 0
        if turns:
            ui.joystick.camera_turn(LOOK_STEP)
        elif math.dist(here, guard[:2]) > 1.:
            ui.camera_set(bearing(here, guard), threshold=20, trials=2)
        reading = read_guards(ui, reader, corridor=corridor)
        met = met or reading.status != EMPTY or ui._mg_nobody is False
        if reading.guards or reading.status == COMBAT:
            ui._mg_nobody = False
        if reading.status != EMPTY:
            back, empty = False, None
        elif empty is None:
            empty = time.monotonic()
        if reading.status == COMBAT:
            # PL20288 10:20:31 / 10:20:57: after bout 1 the Lv.68 蓝羽西格尼 ELITE kept attacking (HP 4887 -> 3736),
            # the reading came back unknown, a walk to the spawn ran through the fight and the visit was left.
            # Once a bout started, an attack at the camp is the remaining guards': answer it.
            if not gate.confirmed:
                logger.warning(f'T12 pl={spec.id}: a fight before any bout, not the guards\' doing, leaving')
                return SKIP
            if math.dist(here, reward[:2]) > FIGHT_FROM:
                # PL20288 12-15 21:59-22:01: the answering bouts were fought from the river 10-11 m off while the
                # Lv.66 布鲁达 and the Lv.68 ELITE hovered at the chest; each bout ended 'win' or 'timeout' with
                # both alive. Go back to the chest, where the guards stay, before fighting on
                logger.info(f'T12 pl={spec.id}: fighting {math.dist(here, reward[:2]):.0f} m off, back to the chest')
                ui._mg_move_to(spec.plane, reward, threshold=3., speed='run', allow_fly=False, timeout=12.)
            bouts += 1
            fought = True
            outcome = _bout(ui, spec, guard, bouts, provoke=False, deadline=deadline, proven=_proven(seen, guard))
            if outcome is not None:
                return outcome
            # PL20288 11:46-11:47: three answering bouts came back 'win' with the Lv.68 ELITE still fighting at 75 %,
            # and the old limit of four bouts ended the visit at a sealed chest. Answering bouts last while the
            # guards attack and time remains
            continue
        if (reading.status == EMPTY and fought and turns >= LOOK_STEPS
                and time.monotonic() - empty > LOOK_SECONDS):
            logger.warning(f'T12 pl={spec.id}: the guards were here, no plate of them in view for '
                           f'{time.monotonic() - empty:.0f} s, no more looks')
            break
        if reading.status == EMPTY and not back and math.dist(here, reward[:2]) > LOOK_FROM:
            # JP 12-27 11:25 PL10307: 5 m down the slope both guards stood at the upper edge of the picture, their
            # plates outside, and six looks around took 80 s
            back = True
            logger.info(f'T12 pl={spec.id}: no guard tag in view {math.dist(here, reward[:2]):.0f} m from the chest, '
                        f'back to it')
            ui._mg_move_to(spec.plane, reward, threshold=1.5, speed='run', allow_fly=False, timeout=12.)
            turns = 0
            continue
        if reading.status == EMPTY:
            if turns >= LOOK_STEPS:
                # PL20307 12-15 16:34 (no deer in six looks from the chest) and PL20288 16:32-16:33 (sealed after two
                # bouts, nobody in view): the guards wander their patrol out of sight behind trees and rocks. Walk
                # around the spawn at PATROL_M before giving up, looking around at each point
                point = None
                while searched < len(SEARCH) and point is None:
                    dx, dz = SEARCH[searched]
                    searched += 1
                    point = _search_point(ui, spec, guard, dx, dz)
                if point is not None:
                    logger.info(f'T12 pl={spec.id}: no guard in view, searching the patrol at {point[:2]} '
                                f'({searched}/{len(SEARCH)})')
                    ui._mg_move_to(spec.plane, point, threshold=1.5, speed='walk', allow_fly=False, timeout=12.)
                    turns = 0
                    continue
                if not met:
                    # All round from the chest and from every point of the patrol
                    ui._mg_nobody = True
                break
            turns += 1
            logger.info(f'T12 pl={spec.id}: no guard tag in view, looking around ({turns}/{LOOK_STEPS})')
            continue
        if reading.status != CONFIRMED:
            if closer < CLOSER and math.dist(here, guard[:2]) > CLOSE_ENOUGH and time.monotonic() < deadline - 60.:
                closer += 1
                logger.info(f'T12 pl={spec.id}: tags not read as guards ({reading.status}), closer to the spawn '
                            f'({closer}/{CLOSER})')
                ui._mg_move_to(spec.plane, guard, threshold=CLOSE_ENOUGH, speed='walk', allow_fly=False, timeout=10.)
                continue
            if unknowns < UNKNOWN_LOOKS:
                # PL10168 12-16 09:35-09:36: the 柔风鹰's tag up in a tree, behind the chest's chains, read as 0v.21;
                # an unread view is looked at again from another angle before it ends the visit
                unknowns += 1
                logger.info(f'T12 pl={spec.id}: tags not read as guards ({reading.status}), another look '
                            f'({unknowns}/{UNKNOWN_LOOKS})')
                ui.joystick.camera_turn(LOOK_STEP)
                continue
            logger.warning(f'T12 pl={spec.id}: a tag in view is not a known guard ({reading.status}), no bout')
            return SKIP
        if scanned is None or time.monotonic() - scanned > SCAN_FRESH:
            reason = special_near(ui, spec, guard)
            if reason:
                logger.warning(f'T12 pl={spec.id}: leaving the camp, {reason}')
                return SKIP
            scanned = time.monotonic()
            # PL20307 10:22:52: the deer stood beside the character after the big map, its tag outside the
            # view. Read again, looking around as needed, while the scan stays fresh
            turns = 0
            continue
        if provoked >= BOUTS:
            break
        turns = 0
        bouts += 1
        provoked += 1
        seen.update(reading.twice)
        # The guards' plates are attackers from now on, any other kibo's keeps every check (challenge_plates.py)
        gate.confirmed = True
        reading = _close_in(ui, spec, reader, corridor, reading)
        if reading.status == CONFIRMED and _face(ui, max(reading.guards, key=lambda tag: tag[4])[2:]) > WIDE_TURN:
            # What stands on that side was on no picture yet. The guard's own tag may be over the edge so close to her
            again = read_guards(ui, reader, timeout=CLOSE_READ, corridor=corridor)
            if again.status == EMPTY:
                picture = save_frame(ui.device.image, 'minigames', f'T12_pl{spec.id}_turned', quick=True)
                logger.info(f'T12 pl={spec.id}: no tag in view after the turn, the bout goes by the reading before it, '
                            f'{reading.guards}: {picture}')
            else:
                reading = again
        if reading.status == COMBAT:
            # The approach woke the guards: answer them
            fought = True
            outcome = _bout(ui, spec, guard, bouts, provoke=False, deadline=deadline, proven=_proven(seen, guard))
            if outcome is not None:
                return outcome
            continue
        if reading.status != CONFIRMED:
            continue
        logger.info(f'T12 pl={spec.id}: guards {[tag[:2] for tag in reading.guards]}, provoked bout {provoked}/{BOUTS}')
        fought = True
        seen.update(reading.twice)
        outcome = _bout(ui, spec, guard, bouts, provoke=True, deadline=deadline, proven=_proven(seen, guard))
        if outcome is not None:
            return outcome
    if not bouts:
        return None
    return _open_after(ui, spec, reward, bouts, deadline)


def _search_point(ui, spec, guard, dx, dz):
    """
    A patrol point around the spawn on the chest's own floor, None if there is none.

    PL20290 12-16 07:29-07:31: one search point lay off the chest's terrace; back from it the walk to the chest stuck
    at 13 m three times and the visit failed. Only points with a single dry floor within FLOOR_M of the spawn's height
    are walked to.
    """
    from tasks.explore.minigames.stronghold import _dry_height

    point = (guard[0] + dx, guard[1] + dz, guard[2])
    if not ui._has_nav_context():
        return point
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return point
    y = _dry_height(mesh, point[:2])
    if y is None or abs(y - guard[2]) > FLOOR_M:
        logger.info(f'T12 pl={spec.id}: patrol point {point[:2]} is off the camp floor ({y}), not searched')
        return None
    return point[0], point[1], y


def _face(ui, tag):
    """
    Turn the view to a guard before a bout: the lock-on takes what stands in front of her. JP 12-26 18:25 PL10307: the
    tags took 13 s to read on a busy host, the map had to find her anew for one picture, nobody turned, and the lock-on
    took nothing with the guard 4 m off at the left edge. The turn needs no map, only the picture the tag was read on.

    Returns:
        float: Degrees it was turned by, either way
    """
    fix = ui.minimap.update(ui.device.image, rotation=False)
    turn = angle_diff(tag_bearing(0., tag), 0.)
    logger.info(f'T12: facing the guard under {tag}, {plate_metres(tag[2] / TAG_PX):.1f} m by its tag, {turn:.0f}°'
                f'{"" if fix.camera is None else f" from {fix.camera:.0f}°"}')
    if fix.camera is not None:
        ui.camera_set((fix.camera + turn) % 360, threshold=10, trials=2)
    elif abs(turn) > 10. and ui.joystick.camera_turn(turn):
        ui._mg_settle(TURN_SECONDS)
    return abs(turn)


def _follow(ui, spec, tag):
    """_walk_to_plate() with the places it began and ended at: it has no map under it, 8 s of running go 40 m"""
    begin = ui.minimap.position
    there = _walk_to_plate(ui, spec, tag)
    fix = ui.minimap.update(ui.device.image, rotation=False)
    logger.info(f'T12 pl={spec.id}: walked from {begin} to {fix.position}')
    return there


def _walk_to_plate(ui, spec, tag):
    """
    Walk to a guard with the eye on his plate, wherever he walks meanwhile. Nothing is read on the way. JP 12-27 08:27
    PL10307: after each second of a run the tags were read for 5 to 36 s, and he was gone.
    She goes in pushes no longer than the way to him, their end is part of the touch, and looks standing. 11:24:55: a
    picture took 1.1 s, she ran on through it and stood 5 m behind him, down a slope where no plate was in the picture.

    Args:
        tag (tuple): His level tag, x, y, height

    Returns:
        tuple[bool, bool]: If he is in reach, and if no other plate stood where his could be on the way
    """
    x, _, h = tag
    size = h / TAG_PX
    body = x + 1.5 * h
    turn = view_turn(body, plate_metres(size))
    # Metres to the right of her and ahead of her, in the view
    spot = view_spot(body, plate_metres(size))
    logger.info(f'T12 pl={spec.id}: going to the guard under {tag}, {math.hypot(*spot):.1f} m off by its tag, '
                f'{turn:.0f}°')
    if abs(turn) > FACE_FIRST and ui.joystick.camera_turn(turn):
        ui._mg_settle(TURN_SECONDS)
        spot = 0., math.hypot(*spot)
    # The tag was read on an older picture than the first one here
    seen = time.monotonic() - LOST_SECONDS
    alone, lost, pushes, pace, stand = True, 0, 0, (0., 0.), 0.
    with ui.joystick:
        for _ in ui.loop(skip_first=False, timeout=Timer(FOLLOW_SECONDS, count=6)):
            now = time.monotonic()
            if _busy(ui):
                return False, False
            if now < stand:
                continue
            # Aside only: on a slope the plate is up to 150 px higher or lower than on level ground (11:26:35)
            due = view_shown(spot)
            due = 640. if due is None else due[0]
            aside = PLATE_MOVES[0] + PLATE_MOVES[1] * min(now - seen, PLATE_SECONDS)
            shown = ui.field_plates_shown()
            plates = [plate for plate in shown if abs(plate.body[0] - due) <= aside]
            if not plates:
                lost += 1
                if lost >= LOST_PICTURES and now - seen > LOST_SECONDS:
                    logger.info(f'T12 pl={spec.id}: his plate is not in view any more, due at {due:.0f}')
                    return False, False
                continue
            # Another one near enough to be taken for him, or one that came while he was hidden
            widest = PLATE_MOVES[0] + PLATE_MOVES[1] * PLATE_SECONDS
            alone = alone and not lost and sum(abs(plate.body[0] - due) <= widest for plate in shown) == 1
            plate = min(plates, key=lambda plate: abs(plate.body[0] - due))
            size = plate_scale(ui.device.image, plate) or size
            place = view_spot(plate.body[0], plate_metres(size))
            metres = math.hypot(*place)
            if metres <= REACH_M:
                logger.info(f'T12 pl={spec.id}: in reach of the guard at {plate.icon}, {metres:.1f} m by his plate')
                return True, alone
            # Before his pace is known he may come to meet her while a picture is judged
            spare = 0. if pushes else KIBO_SPEED * (time.monotonic() - now)
            if pushes:
                # What he is off the place he would have standing still is his own way
                pace = [(new - old) / max(now - seen, .1) for new, old in zip(place, spot)]
                pace = [value * min(1., KIBO_SPEED / max(math.hypot(*pace), .01)) for value in pace]
            seen, lost, pushes = now, 0, pushes + 1
            seconds, run = 0., False
            for _ in range(3):
                # Where he is when the push ends
                ahead = time.monotonic() - now + seconds
                aim = [value + step * ahead for value, step in zip(place, pace)]
                way = max(math.hypot(*aim) - BESIDE_M - spare, .1)
                # Once a walk would not catch up with him it stays a run, however short
                run = run or way > RUN_M - BESIDE_M
                speed, coast = ((MotionModel.RUN_SPEED, MotionModel.COAST_RUN) if run
                                else (MotionModel.WALK_SPEED, MotionModel.COAST_WALK))
                seconds = min(max((way - coast) / speed, 0.) + MotionModel.INPUT_LAG, PUSH_SECONDS)
            toward = math.degrees(math.atan2(*aim))
            logger.info(f'T12 pl={spec.id}: {metres:.1f} m off, {"run" if run else "walk"} {seconds:.1f} s at '
                        f'{toward:.0f}°, he walks {math.hypot(*pace):.1f} m/s, picture read in '
                        f'{time.monotonic() - now:.1f} s')
            ui.joystick.steer(ui.joystick.camera + toward, run=run)
            ui.joystick.release(after=seconds)
            stand = time.monotonic() + STAND_SECONDS
            gone = min(((seconds - MotionModel.INPUT_LAG) * speed + coast) / max(math.hypot(*aim), .1), 1.)
            spot = place[0] - aim[0] * gone, place[1] - aim[1] * gone
    return False, False


def _close_in(ui, spec, reader, corridor, reading):
    """
    PL20288 12-15 13:54-13:55: two provoked bouts at a 布鲁达 and the 蓝羽西格尼 under 14-20 px tags, out of reach:
    the lock-on and attacks hit nothing, FieldCombat's two search walks found nothing ('none') and carried the
    character 15 m off. Walk up to the nearest guard first, and read once more there who stands around.

    Returns:
        Reading: The last reading, CONFIRMED to provoke, COMBAT if the guards fight
    """
    for _ in range(CLOSE_TRIES):
        target = max(reading.guards, key=lambda tag: tag[4])
        if _metres_to(target[2] + 1.5 * target[4], target[4] / TAG_PX) <= REACH_M:
            break
        reached, alone = _follow(ui, spec, target[2:])
        # His plate was the only one there all the way: one look more at every plate there confirms it
        known = reading.guards if reached and alone else ()
        reading = read_guards(ui, reader, timeout=CLOSE_READ, corridor=corridor, known=known)
        if reached or reading.status != CONFIRMED:
            break
    return reading


@contextmanager
def _guards_alone(ui):
    """
    Ends the bout when the bar at the top names something else than a guard, as the 辣鸡 beside PL20286. `Lv.63ELITE` is
    the plate over an elite's head, boss_bar() takes it for the bar when only one end shows: no name, it ends nothing.
    The bar is read when it is new, when other letters stand over it, and now and then. Letters that are no kibo's name
    end it when the next picture shows a stranger too: 7 of the 3,877 names in the logs until 12-26 had a letter too
    many.
    A special one is left to field_fight(), which presses nothing, tells the player and ends the fight.
    """
    from tasks.combat.boss_catch import boss_bar, boss_name_ocr, boss_name_says_special, is_boss_name
    from tasks.combat.boss_name import BossLetters
    from tasks.explore.minigames.camp_boundary import PursuitStopped

    again = Timer(BAR_READ_SECONDS)
    lives = 0
    letters = None
    doubt = False

    def look(image):
        nonlocal lives, letters, doubt
        bar = boss_bar(image)
        if bar is None:
            lives, doubt = 0, False
            return
        if doubt or not lives or bar.lives > lives or letters and not letters.same(image) or again.reached():
            again.reset()
            name = boss_name_ocr(image)
            letters = BossLetters(image)
            gate, sure = ui._mg_plate_gate, doubt
            doubt = is_boss_name(name) and not boss_name_says_special(name) and not gate.resolves(name)
            if doubt and (sure or name in gate.known):
                ui.control_release()
                if ui.is_auto_fighting():
                    # The game's own auto battle hits on, a push of the stick takes over from it
                    ui.joystick_hold(dx=0, dy=JOYSTICK_RADIUS, duration=.1)
                raise PursuitStopped(f'a wild {name} joined, not one of the guards', LEAVE)
        # At least 1, also where the dots under the bar are not read
        lives = max(bar.lives, 1)

    ui._mg_stranger = look
    try:
        yield
    finally:
        ui._mg_stranger = None


@contextmanager
def _near_camp(ui, spec, guard):
    """
    Ends the bout when she is far from the guards and nothing fights her. JP 01-01 15:56:11 PL20313: after the turn to
    the guard she ran ahead with no finger on the stick, 50 m in 12 s, until the search pushed it. Nobody was there, and
    the visit ended 64 m off the camp.
    A chase of a guard that flees goes on, his bar is in the picture.
    """
    from tasks.combat.boss_catch import boss_bar
    from tasks.combat.enemy import enemy_bars
    from tasks.explore.minigames.camp_boundary import PursuitStopped

    inner = ui._mg_stranger
    calm = Timer(STRAY_QUIET).start()
    again = Timer(STRAY_EVERY).start()

    def look(image):
        if inner is not None:
            inner(image)
        if enemy_bars(image, near=True) or boss_bar(image) is not None:
            calm.reset()
            return
        if not calm.reached() or not again.reached():
            return
        again.reset()
        fix = ui.minimap.update(image, rotation=False)
        if fix.position is None or not fix.local or fix.plane != spec.plane:
            return
        metres = math.dist(fix.position, guard[:2])
        if metres > STRAY_FROM:
            raise PursuitStopped(f'{metres:.0f} m from the guards and nobody fights', STRAYED)

    ui._mg_stranger = look
    try:
        yield
    finally:
        ui._mg_stranger = inner


def _proven(seen, guard):
    """
    Args:
        seen (set[tuple[int, int]]): (species id, level) of guards read twice
        guard (tuple): The guard object, world (x, z, y)

    Returns:
        ProvenEnemy | None: For the plate `Lv.63ELITE` over a guard, that has no name. A guard never read is not proven:
            the camp may hold a special one
    """
    if not seen:
        return None
    return ProvenEnemy(names=tuple(sorted({KiboSpecies.instances[kibo].cn for kibo, _ in seen})),
                       levels=tuple(sorted({level for _, level in seen})), place=tuple(guard[:2]), metres=CATCH_FROM)


def _bout(ui, spec, guard, bouts, provoke, deadline, proven=None):
    """
    One FieldCombat bout, provoked at a verified guard or answering the guards' attack.

    Args:
        guard (tuple): The guard object, world (x, z, y)
        proven (ProvenEnemy | None): Guards whose names were read

    Returns:
        str | None: DONE, SKIP or FAILED to end the visit, None to look again
    """
    from tasks.explore.minigames.camp_boundary import PursuitStopped

    logger.info(f'T12 pl={spec.id}: bout {bouts} ({"provoked" if provoke else "answering"}); '
                f'chest before: {chest_state(ui)}')
    ui._mg_provoked = True
    try:
        with _guards_alone(ui) if camp_roster(spec).fights else nullcontext(), _near_camp(ui, spec, guard):
            result = ui.field_fight(provoke=provoke, timeout=min(BOUT_SECONDS, deadline - time.monotonic()),
                                    shiny_action='abort', proven=proven)
    except PursuitStopped as exc:
        ui.device.screenshot_interval_set()
        logger.warning(f'T12 pl={spec.id}: bout stopped, {exc}')
        if exc.result == STRAYED:
            # A push ends a run that goes on by itself. Back to the camp from here, as after any bout that led away
            ui.control_release()
            ui.joystick.rest()
            return None
        if exc.result == LEAVE:
            # Away at once: a menu does not open in a fight, and then what attacks is fought back, whoever it is
            # (field_leave_combat). If no teleport works, `_field_turned` keeps it from that until one does
            ui._mg_provoked, ui._field_turned = False, True
            ui.field_go_away()
        return SKIP
    finally:
        ui._mg_provoked = False
    ui._mg_settle(1.)
    logger.info(f'T12 pl={spec.id}: bout {bouts} {result}; chest after: {chest_state(ui)}')
    if result in FIELD_REFUSED:
        return SKIP
    if result == 'retreat':
        return FAILED
    if ui.interact_rows(CHEST_INTERACTIONS) and ui.interact_until_gone(CHEST_INTERACTIONS, wait=2., settle=.6):
        logger.info(f'T12 pl={spec.id}: chest opened after {bouts} bouts')
        ui.chest_count += 1
        return DONE
    return None


def _open_after(ui, spec, reward, bouts, deadline):
    """No guard left in view: walk to the chest and open it if it is unsealed."""
    from tasks.explore.minigames.camps import _position

    here = _position(ui)
    if here is not None and math.dist(here, reward[:2]) > 1.4 and time.monotonic() < deadline:
        far = math.dist(here, reward[:2]) > CATCH_FROM
        ui._mg_move_to(spec.plane, reward, threshold=1.4, speed='run' if far else 'walk', allow_fly=False,
                       timeout=25. if far else 15.)
        ui._mg_settle(1.)
        after = _position(ui)
        if after is not None and math.dist(after, reward[:2]) > 1.8 and not spec.forbid_fly:
            ui._mg_move_to(spec.plane, reward, threshold=1.4, allow_fly=True, timeout=40.)
            ui._mg_settle(1.)
            after = _position(ui)
        here = after
    state = chest_state(ui)
    logger.info(f'T12 pl={spec.id}: after {bouts} bouts no guard in view, at '
                f'{None if here is None else round(math.dist(here, reward[:2]), 2)} m from the chest: {state}')
    # 12-16 18:33:07 PL20316: the chest row showed with the fix 1.91 m off and the visit was left. The row is the
    # game's own word that the chest is in reach, taken only at this challenge's chest, never a neighbour's
    if here is None or math.dist(here, reward[:2]) > ROW_FROM:
        return None
    rows = ui.interact_rows(CHEST_INTERACTIONS)
    if not rows and math.dist(here, reward[:2]) > 1.8:
        return None
    if rows:
        if ui.interact_until_gone(CHEST_INTERACTIONS, wait=2., settle=.6):
            logger.info(f'T12 pl={spec.id}: chest opened after {bouts} bouts')
            ui.chest_count += 1
            return DONE
    return FAILED
