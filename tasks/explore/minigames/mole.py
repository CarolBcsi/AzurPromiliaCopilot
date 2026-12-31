"""T24 阻止捣乱的地息灵: stand among the holes, strike a mole that shows its question mark twice in a row.

The reading is in mole_sight (question mark, the mound under it, the one hole that explains both), what she does in the
round in mole_pilot. A decoy sapling has no question mark and costs 2 points: it is never a target.
"""
import math
import re
import time
from functools import lru_cache

import cv2
import numpy as np
from alasio.base.exception import GameStuckError
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import (
    MG_CHALLENGE_CHECK,
    MG_CLOUD_RESULT_EXIT,
    MG_EXIT,
    MG_LINK_RESULT_HEADER,
    MG_SUBMAP_CHALLENGE_CHECK,
)
from assets.explore.mole.asset import (
    MG_MOLE_COMPLETE,
    MG_MOLE_GOAL,
    MG_MOLE_RESULT_EXIT,
    MG_MOLE_TIMER,
    MG_MOLE_UNLOCKED,
)
from module.base.button import ClickButton, get_button
from module.base.lang import game_lang
from module.ocr.ocr import DigitCounter, Ocr
from tasks.combat.enemy import enemy_bars
from tasks.combat.field import FIGHT_LOCKON, KIBO_GUARD_HUD, KIBO_GUARD_MINIMAP
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.camps import _close_plate
from tasks.explore.minigames.cloud_readings import StableDigits
from tasks.kibo.plate import guard_levels, kibo_plates_fast
from tasks.explore.minigames.look_time import EXIT_AGAIN, SinceTouch
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.mole_pilot import Pilot, Post, holes_left, post_for
from tasks.explore.minigames.scarecrow import _wild_places
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import bearing
from tasks.map.world.world import FAILED, SKIP


class MoleCounter(DigitCounter):
    def format_result(self, result):
        # MG_MOLE_TIMER already matched the slash. PL12055 and PL12056
        # read the two panel edges as "11" in 001110 and 001115.
        # PL20016: the translucent slash in 00/08 read as 1 in
        # the evening and 11 in daylight. Keep both digits on each side.
        # PL12056 22:13 at night: 02/15 read as 02115 on 35 frames in a row.
        # The panel is the same in Japanese: until 12-31 this was left to the Chinese game, and three rounds there
        # (12056, 20267, 20505) read 192 of 192 pictures as nothing, the score stayed 0.
        match = re.fullmatch(r'([0-9]{2})(?:11(08|10|15)|1(08|10|15))', result.replace(' ', ''))
        if match:
            current, total = int(match[1]), int(match[2] or match[3])
            if current <= total:
                return current, total - current, total
        return super().format_result(result)


# The left objective is translucent. PL12055 had a villager behind it, making
# 0/10 read as 0110 or 0/-10. The opaque centre counter showed 00/10 throughout.
OCR_MOLE_GOAL = MoleCounter((566, 111, 710, 152), name='OCR_MOLE_GOAL')
OCR_MOLE_CLOCK = Ocr((564, 36, 717, 75), name='OCR_MOLE_CLOCK')
_Y, _X = np.ogrid[-30:30, -30:30]
_R2 = _X * _X + _Y * _Y
_RIM = (26**2 <= _R2) & (_R2 <= 28**2)
_FILL = (20**2 <= _R2) & (_R2 <= 23**2)


class _MoleScore(StableDigits):
    """Compare both opaque panels. Only reuse a twice-read, unchanged score between strikes."""

    def _marks(self, image):
        if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
            return None
        # Ignore the separator, which shows the moving world through its background.
        digits = np.hstack((image[111:152, 566:625], image[111:152, 652:711])).min(axis=2)
        strokes = cv2.inRange(digits, 0, 150)
        for side in (slice(None, 59), slice(59, None)):
            if digits[:, side].std() < 45. or not 320 <= cv2.countNonZero(strokes[:, side]) <= 1000:
                return None
        return digits, strokes

    def current(self, image, now, score, goal, attempted):
        if attempted:
            self.clear()
            return OCR_MOLE_GOAL.ocr_single_line(image)
        result = self.read(image, now, lambda: OCR_MOLE_GOAL.ocr_single_line(image))
        if result != (score, goal - score, goal):
            # Invalid reads and a potential point always need a fresh confirmation.
            self.clear()
        return result


def _clock_sample(image, limit):
    """MM:SS:hundredths, independent of the static centre slash and the 0/10 goal."""
    text = OCR_MOLE_CLOCK.ocr_single_line(image).replace(' ', '').replace('：', ':')
    if not re.fullmatch(r'\d{2}:[0-5]\d:\d{2}', text):
        return None
    minutes, seconds, hundredths = map(int, text.split(':'))
    left = minutes * 60 + seconds + hundredths / 100
    return left if 0 < left <= limit else None


# Plates are searched wherever the mark of a mole is read (mole_sight.VIEW_X)
PLATE_BAND = (30, 60, 1250, 600)
# The text of a plate stands left of its icon, the band cuts it at the left edge: nothing told on three looks in a row
# (20268 12-28). A look of its own, as a border of the band moved by a few px tells some other plates no more
PLATE_EDGE = (0, 60, 120, 600)
PLATE_EVERY = 2.
PLATE_RECHECK = .6
# This share of the holes has to be far enough from the wild kibo (mole_pilot.WILD_OFF) for a round. 20268 and 20016
# have one hole of 5 and 6 beside one, 20015 has four of 5
HOLES_FREE = .6
# Wild kibo live near these, 2.5 to 6.9 m from a hole, and they walk up to 20 m about: whatever holes are left out, only
# the look for plates protects them. Not played before a watched visit showed if they go away for the round, as they do
# for the scarecrow defence. At the others they live 11 m away and more
NOT_WATCHED = (12055, 20016, 20268)
# Seconds without a swing after a plate
PLATE_QUIET = 2.5


def _plates_near(image):
    """
    Kibo plates wherever a mole may be struck at, with their icon or without it, as a species never caught has only its
    「Lv.」. The icon is not looked for on the buttons and the minimap (FieldCombat.field_kibo_plates), the text is.
    """
    def on(area, plate):
        return area[0] <= plate.icon[0] <= area[2] and area[1] <= plate.icon[1] <= area[3]

    plates = [plate for plate in kibo_plates_fast(image, area=PLATE_BAND)
              if not on(KIBO_GUARD_HUD, plate) and not on(KIBO_GUARD_MINIMAP, plate)]
    # In a round the clock of the challenge stands where the quests have their tracker
    for area in (PLATE_BAND, PLATE_EDGE):
        plates += guard_levels(image, area=area, known=plates, tracker=False)
    return plates


class _Guard:
    """
    The owner's rule on kibo stands above any round: no swing while one that does not fight may stand there. One look
    may miss a plate that the look before had, so she is quiet for a while after each.
    """

    def __init__(self, ui):
        self.ui, self.seen = ui, -math.inf

    def plates(self, image):
        found = bool(_plates_near(image))
        if found:
            self.seen = time.monotonic()
        return found

    def clear(self, image):
        """Right before a swing: no plate on this picture nor on one shortly before, no sign of a special kibo"""
        if time.monotonic() - self.seen < PLATE_QUIET or self.plates(image):
            return False
        # field_special_kibo() looks once a second only. If a first sign was one the next look tells
        if self.ui._special_hits or self.ui.special_look(interval=0., fight=True) or self.ui._special_hits:
            self.seen = time.monotonic()
            return False
        return True


def _protected(ui):
    return ui.field_special_kibo() is not None or bool(ui.field_kibo_plates()) or _close_plate(ui.device.image)


def _arrow_mask():
    return get_button(MG_MOLE_UNLOCKED).templates[0].image.min(axis=2) > 200


def _reticle_idle(image):
    """The idle lock button: four pure white arrow heads and the bright rim of its translucent disc.

    PL12056 19:14 and PL20015 19:11 stopped two seconds into the round on yellow grass and sand behind the
    disc. The luma template of the button scored below .91 on every recorded frame, the arrow heads kept
    81-100% of their pixels white and the rim stayed 7-25 levels brighter than the fill (7-10 over the pale
    wheat of PL20505 07:25). A selected target darkens the rim against a golden fill.
    """
    mask = _arrow_mask()
    x1, y1, x2, y2 = get_button(MG_MOLE_UNLOCKED).templates[0].area
    white = 0.
    for dy in (-2, -1, 0, 1, 2):
        for dx in (-2, -1, 0, 1, 2):
            patch = image[y1 + dy:y2 + dy, x1 + dx:x2 + dx]
            low = patch.min(axis=2)
            pixels = (low > 205) & (patch.max(axis=2) - low < 40)
            white = max(white, float(pixels[mask].mean()))
    if white < .6:
        return False
    patch = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_RGB2GRAY).astype(np.float32)
    return patch[_RIM].mean() - patch[_FILL].mean() >= 0.


def _locked(ui):
    """Distinguish a golden target lock from sunlight behind the transparent reticle.

    PL12055 09:43: the sand under the white icon matched the field gold threshold
    before the sign opened. The idle button keeps its white arrows and bright rim,
    the rim of a real lock is dark against the gold fill.
    """
    if not ui.is_field_locked_on():
        return False
    image = ui.device.image
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return True
    return not _reticle_idle(image)


def _at_sign(ui, spec, pos):
    fix = ui.minimap.update(ui.device.image, rotation=False)
    return (getattr(fix, 'local', True) and getattr(fix, 'plane', spec.plane) == spec.plane
            and fix.position is not None and fix.similarity >= 0.68 and fix.inlier >= 0.42
            and math.dist(fix.position, pos[:2]) <= 2.0)


def _failure_exit(image):
    """
    The failed round shifts the common CHALLENGE title and exit door down (PL12055).

    12056 22:19: over the blurred night forest the title matched .838 (below its .85) for 40 s while the door
    matched .966, and the round was left on the panel. Both have to match at their failure places, the title at .8.
    """
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    header = get_button(MG_LINK_RESULT_HEADER).templates[0].match(image, similarity=.8, search=(547, 233, 733, 272))
    if not header:
        return None
    door = get_button(MG_CLOUD_RESULT_EXIT).templates[0].match(image, search=(342, 575, 435, 659))
    return tuple(door.button) if door else None


# Stars over the finished round panel, left to right
_STARS = ((540, 145), (640, 137), (737, 145))


def _lit_stars(image):
    """12055 09:15 at 4/10 (tier1 3): the left star gold (53% of its box), the other two dark (0%)."""
    lit = 0
    for x, y in _STARS:
        r, g, b = cv2.split(image[y - 22:y + 22, x - 22:x + 22].astype(np.int16))
        lit += np.count_nonzero((r > 220) & (g > 170) & (b < 150)) >= .25 * 44 * 44
    return lit


def _complete_exit(image):
    """
    The finished round: COMPLETE!! with 1-3 stars, 退出 and 重新开始 below. Reaching tier1 completes the round.

    12055 09:15 (4/10) showed it for 60 s while the round waited for a failure panel or the world: neither the
    failure layout (label and door 45 px lower) nor the generic door template (.73) matched. The door is
    translucent over the blurred field: 12055 00:07 (4/10) matched it at .779 for 50 s while the banner read
    .97-.98, so the banner alone stands for the panel and 退出 is where it always is.

    Returns:
        tuple: (exit button, lit stars), None without the panel
    """
    if getattr(image, 'shape', None) != (720, 1280, 3) or not get_button(MG_MOLE_COMPLETE).match(image):
        return None
    return tuple(get_button(MG_MOLE_RESULT_EXIT).button), _lit_stars(image)


def _after_complete(ui, spec, stars):
    """Back in the world, open the chests of the earned tiers. Only three stars are gold."""
    from tasks.explore.minigames.rewards import collect_result

    # Two stars or three stood on the page of the result
    ui._mg_stars, ui._mg_proven = stars, True
    frames = Timer(1., count=1)
    again = SinceTouch(ui.device, EXIT_AGAIN).start()
    for _ in ui.loop(skip_first=False, timeout=10.):
        if ui.appear(POPUP_CONFIRM):
            return FAILED
        if not ui.is_in_main() or ui._mg_is_challenge_hud():
            frames.clear()
            if again.reached() and (page := _complete_exit(ui.device.image)):
                ui.device.click(ClickButton(page[0], name='T24_RESULT_EXIT'))
                again.reset()
        elif frames.start().reached():
            return collect_result(ui, spec, gold=stars == 3)
    return FAILED


def _check_countdown(ui, limit, now, previous):
    """Only a measured, advancing clock can keep a long T24 round alive."""
    left = _clock_sample(ui.device.image, limit)
    if left is None:
        return previous
    if previous and left < previous[1] and abs(now + left - sum(previous)) < 1.5:
        ui.device.stuck_record_clear()
    return now, left


def _counter_panel(image):
    """The opaque 00/10 counter under the round clock, two digits on each side of the slash."""
    return _MoleScore()._marks(image) is not None


def _round_hud(ui, spec):
    if not ui.appear(MG_MOLE_TIMER):
        return False
    if ui.appear(MG_MOLE_GOAL):
        return True
    # 12055 15:27: a villager and a brazier behind the translucent objective, the goal line scored .758 and
    # 挑战目标 .760 for the whole round while the clock (.996) and the opaque counter read every frame.
    if _counter_panel(ui.device.image):
        return True
    # PL20016: the field behind the objective stayed bright, scoring
    # .75–.78. Without the label even the countdown stopped updating.
    return (spec.id == 20016 and game_lang() == 'cn'
            and ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.75)
            and ui.match_white(MG_MOLE_GOAL, threshold=190, similarity=.86))


def _clock_only(ui):
    """PL20267: one frame at 37.49 s lost the entire goal line. It can only extend observation."""
    return ui.appear(MG_MOLE_TIMER) and ui.appear(MG_SUBMAP_CHALLENGE_CHECK)


def wait_mole_end(ui, spec):
    """T24 stays in the field while the menu is hidden. BACK opens the logout prompt."""
    # PL20016: there were two completely blank transition frames between
    # the last timer and the failed panel. Keep ownership across the fade.
    if getattr(ui, '_mole_sign_read', None) != spec.id and not _round_hud(ui, spec) and not _clock_only(ui):
        return None
    try:
        return _wait_result(ui, spec)
    except GameStuckError:
        # A frozen round has no reliable exit. Do not retry with the
        # generic overlay handler, which can return to the login screen.
        logger.warning(f'T24 pl={spec.id}: no verified clock progress or result, leaving controls idle')
        return False
    finally:
        ui._mole_sign_read = None
        if getattr(ui, '_mole_follower', False) and ui.is_in_main():
            ui.follower_set(True)
            ui._mole_follower = False


def _wait_result(ui, spec):
    logger.info(f'T24 pl={spec.id}: waiting for the active round to end without field inputs')
    limit = int(spec.parsed_params()['challengeTime'])
    next_sample = 0.
    clock = previous = None
    exited = getattr(ui, '_mole_exit_sent', None) == spec.id
    again = SinceTouch(ui.device, EXIT_AGAIN).start()
    sent_at = None
    stars = 0
    for _ in ui.loop(skip_first=False, timeout=8. if exited else limit + 14.):
        if ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD):
            return False
        if sent_at is not None and time.monotonic() - sent_at > 8.:
            return False
        if _round_hud(ui, spec) or _clock_only(ui):
            previous = None
            now = time.monotonic()
            if now >= next_sample:
                clock = _check_countdown(ui, limit, now, clock)
                next_sample = now + 4.
            continue
        if ui.is_in_main():
            if stars:
                # The chests of the earned tiers stand by the sign
                ui._mg_claim_all_rewards(spec, require_chest=True)
            return True
        if not exited or again.reached():
            page = _complete_exit(ui.device.image)
            button = page[0] if page else _failure_exit(ui.device.image)
            if button and previous == button:
                if page:
                    stars = page[1]
                    logger.info(f'T24 pl={spec.id}: round complete, {stars}/3 stars')
                ui._mole_exit_sent = spec.id
                ui.device.click(ClickButton(button, name='T24_RESULT_EXIT'))
                exited = True
                again.reset()
                sent_at = sent_at or time.monotonic()
            previous = button
    return False


class _Pace:
    """
    Where a frame of the running round goes, logged when it ends: the screenshot (from the end of one frame's
    decision to the start of the next) and the reading (from the frame to its decision).
    """

    def __init__(self, spec):
        self.spec = spec
        self.capture = []
        self.read = []
        # The search for kibo before each swing
        self.checks = []
        # Points gained and lost
        self.hits = self.decoys = 0

    def frames(self, loop):
        """`loop` with the time between the end of one frame and the start of the next recorded."""
        end = None
        for state in loop:
            if end is not None:
                self.capture.append(time.monotonic() - end)
            yield state
            end = time.monotonic()

    def add(self, start):
        self.read.append(time.monotonic() - start)

    @staticmethod
    def _summary(spent):
        spent = sorted(spent)
        n = len(spent)
        return (f'median {spent[n // 2]:.2f}s, 90% {spent[min(n - 1, n * 9 // 10)]:.2f}s, max {spent[-1]:.2f}s, '
                f'{sum(t > 1. for t in spent)} over 1 s')

    def report(self):
        if not self.read:
            return
        capture = self._summary(self.capture) if self.capture else '-'
        logger.info(f'T24 pl={self.spec.id}: {len(self.read)} frames read in {self._summary(self.read)}; '
                    f'screenshots {capture}')
        if self.checks:
            logger.info(f'T24 pl={self.spec.id}: {len(self.checks)} looks for kibo before a swing in '
                        f'{self._summary(self.checks)}')


def _play(ui, spec, holes, post):
    """The normal world menu disappears while the timed HUD owns the screen."""
    pace = _Pace(spec)
    try:
        return _rounds(ui, spec, holes, post, pace)
    finally:
        ui.joystick.release()
        pace.report()


def _rounds(ui, spec, holes, post, pace):
    """The round from its first frame to its result page."""
    params = spec.parsed_params()
    goal = int(params['tier3'])
    limit = int(params['challengeTime'])
    tiers = [int(params[key]) for key in ('tier1', 'tier2', 'tier3') if params.get(key, '').isdigit()]
    score = 0
    # When the result panel first showed
    panel = None
    digits = _MoleScore()
    walk, guard = ui.nav_walk(spec.plane), _Guard(ui)
    mesh = getattr(walk, 'mesh', None)
    pilot = Pilot(ui, spec, holes, post, floor=None if mesh is None else lambda here: _floor(mesh, here),
                  free=None if walk is None else lambda here, hole: straight(walk, here, hole),
                  wild=_wild_places(spec, spec.pos))
    previous = None
    # Since when a kibo plate, an enemy bar, a mount or a flight shows
    blocked = None
    locked = None
    releases = 0
    plate = False
    plates_due = 0.
    next_sample = time.monotonic() + 4.
    clock = None
    end_frames = Timer(1., count=1)
    # The panel shows up to 10 s after the clock ends, the round started a few seconds before this
    for _ in pace.frames(ui.loop(skip_first=False, timeout=limit + 20)):
        if ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or ui.is_field_combat():
            return FAILED
        if not _round_hud(ui, spec):
            digits.clear()
            pilot.halt()
            if _clock_only(ui):
                previous = None
                end_frames.clear()
                now = time.monotonic()
                if now >= next_sample:
                    clock = _check_countdown(ui, limit, now, clock)
                    next_sample = now + 4.
                continue
            page = _complete_exit(ui.device.image)
            if page:
                panel = panel or time.monotonic()
                # 20016 09:12: the stars light one after another, two readings of 0 came before them at 6/8
                if page[1] == 0 and time.monotonic() - panel < 3.:
                    previous = None
                    continue
                if previous == ('complete', page):
                    button, stars = page
                    stars = max(stars, sum(score >= tier for tier in tiers))
                    logger.info(f'T24 pl={spec.id}: round complete at {score}/{goal}, {stars}/3 stars '
                                f'after {pilot.strikes} strikes')
                    ui._mole_exit_sent = spec.id
                    ui.device.click(ClickButton(button, name='T24_RESULT_EXIT'))
                    return _after_complete(ui, spec, stars)
                previous = ('complete', page)
                continue
            button = _failure_exit(ui.device.image)
            if button and previous == ('failed', button):
                logger.info(f'T24 pl={spec.id}: failed round at {score}/{goal} after {pilot.strikes} strikes, '
                            f'exiting without retry')
                ui._mole_exit_sent = spec.id
                ui.device.click(ClickButton(button, name='T24_RESULT_EXIT'))
                ui._mg_settle(.8)
                return FAILED
            previous = ('failed', button) if button else None
            if not ui.is_in_main() or ui._mg_is_challenge_hud():
                end_frames.clear()
            elif end_frames.start().reached():
                if score >= goal:
                    from tasks.explore.minigames.rewards import collect_result

                    return collect_result(ui, spec, gold=True)
                return FAILED
            continue
        end_frames.clear()
        now = time.monotonic()
        if now >= next_sample:
            # The 70–90 s round outlasts the device's 60 s wait limit. Require real
            # countdown progress at wall-clock speed even while waiting for a score.
            next_sample = now + 4.
            clock = _check_countdown(ui, limit, now, clock)
        image = ui.device.image
        # The arrow is not needed here: 59 ms instead of 316 ms on the 12055 16:11 frames
        fix = ui.minimap.update(image, rotation=False)
        # The view stands, so a picture without its cone is a good one: 20015 12-16 had none for 19 s in a row
        if (fix.position is None or fix.similarity < .68 or fix.inlier < .42
                or not getattr(fix, 'local', True) or getattr(fix, 'plane', spec.plane) != spec.plane):
            # She runs on for a look or two, not where nobody knows
            if pilot.lost():
                pilot.halt()
            continue
        if ui.field_special_kibo() is not None or _close_plate(image):
            return SKIP
        # The plate search took 262 ms a frame (12055 16:11), 123 ms on 12056 18:42 with a frame every 0.6-0.8 s.
        # Look in the band around the character every 2 s, again after 0.6 s while one shows; a special kibo or a
        # close ring still ends the round on sight.
        if now >= plates_due:
            plate = guard.plates(image)
            plates_due = now + (PLATE_RECHECK if plate else PLATE_EVERY)
        # PL12055 01:53: a firefly in the night forest matched the plate icon at .70-.72 for about a second and
        # ended the round. 16:11: two seconds after a strike, among slash effects and a red -2, an enemy, mount
        # or flight check fired once and ended a running round. Hold every input while one shows, end the round
        # on one that stays 2 s.
        alarm = ('kibo plate' if plate else 'enemy bar' if enemy_bars(image) else 'mount' if ui.is_mounted()
                 else 'flight' if ui.is_flying() else None)
        if alarm:
            pilot.halt()
            blocked = blocked or now
            if now - blocked > 2.:
                logger.info(f'T24 pl={spec.id}: {alarm} for 2 s, stopping without a strike')
                return SKIP
            continue
        blocked = None
        lock = _locked(ui)
        if lock and not pilot.swung_within(2.5):
            # Our own strike may lock on to the mole it hit. 20016 07:07: the golden quest marker (778m) drifted over
            # the lock button for one frame and ended the round; hold, end on a lock that stays.
            pilot.halt()
            locked = locked or now
            if now - locked > 2.:
                # 20015 11:41: the lock showed from before the reading on, no plate, enemy bar or kibo in view, and
                # ended the round 3 s in. A tap on the lock button lets it go; one that stays after two ends it.
                if releases < 2:
                    logger.info(f'T24 pl={spec.id}: target lock for 2 s with nothing in view, releasing it')
                    ui.field_tap(FIGHT_LOCKON)
                    releases += 1
                    locked = now
                    continue
                logger.info(f'T24 pl={spec.id}: target lock for 2 s without a strike, stopping')
                return SKIP
            continue
        locked = None
        if score < goal:
            pilot.look(image, fix, time.time(), getattr(ui.device, 'frame_time', None))
            pace.add(now)
            strikes = pilot.strikes

            def clear(image=image):
                start = time.monotonic()
                try:
                    return guard.clear(image)
                finally:
                    pace.checks.append(time.monotonic() - start)

            pilot.act(clear)
            if lock and pilot.strikes > strikes:
                # It goes to what is locked: the mole of the swing before, or what else?
                logger.info(f'T24 pl={spec.id}: that strike was under a target lock')
        else:
            pilot.halt()
        current, _, total = digits.current(image, now, score, goal, pilot.swung_within(2.))
        if total != goal or current > goal:
            # An unread counter says nothing about the moles: 12056 22:13 read it wrong for 35 s and never
            # looked for one again. Keep the score and play on.
            previous = None
        elif current == score:
            previous = None
        elif previous == ('score', current):
            # A decoy hit takes 2 points off. Two equal readings in a row move the score either way.
            logger.info(f'T24 pl={spec.id}: score {score} -> {current}/{goal}')
            if current > score:
                pace.hits += 1
                pilot.scored()
            else:
                pace.decoys += 1
            ui.device.stuck_record_clear()
            score = current
            previous = None
        else:
            previous = ('score', current)
    return FAILED


def straight(walk, here, hole):
    """If she can run from one place to the other without a detour"""
    line = walk.line(here, hole)
    return not line.is_blocked and not line.water


def _front(sign, holes):
    """Without a plan for the field: from the front of the board over the middle of it"""
    centre = (sum(h[0] for h in holes) / len(holes), sum(h[1] for h in holes) / len(holes))
    away = max(math.dist(sign[:2], centre), .1)
    return Post(point=tuple(a + 1.5 * (b - a) / away for a, b in zip(sign[:2], centre)), view=bearing(sign, centre))


def _step_off_sign(ui, spec, sign, holes):
    """
    Walk to the place in front of the board where 阅读 showed before, 1.2 m from it towards the field.

    Every 12055 arrival was a flight with a drop landing. 阅读 showed at 1.1 m west (09:13) and 1.5 m north of the
    board (10:04); not at 0.3 m (12:04) nor at 1.5 m east (14:14), where the first version of this step then
    walked 1.2 m on towards the field, 2.3 m from the board and out of the 2 m the reading allows.
    """
    fix = ui.minimap.update(ui.device.image, rotation=False)
    if (fix.position is None or fix.camera is None or fix.similarity < .68 or fix.inlier < .42
            or math.dist(fix.position, sign[:2]) > 2.):
        return False
    centre = (sum(h[0] for h in holes) / len(holes), sum(h[1] for h in holes) / len(holes))
    away = math.dist(sign[:2], centre)
    front = (sign[0] + 1.2 * (centre[0] - sign[0]) / away, sign[1] + 1.2 * (centre[1] - sign[1]) / away)
    gap = math.dist(fix.position, front)
    if gap < .3:
        return False
    heading = bearing(fix.position, front) - fix.camera - GotoController.CONE_OFFSET
    logger.info(f'T24 pl={spec.id}: no 阅读 at the board from {fix.position}, to its front {front}, {gap:.1f}m')
    seconds = max(.12, (gap - MotionModel.COAST_WALK) / MotionModel.WALK_SPEED)
    walk_pulse(ui.device, heading, round(seconds * 1000))
    return True


@lru_cache(maxsize=None)
def wild_beside(plid):
    """
    Returns:
        bool: If a field is left out for the wild kibo beside its holes
    """
    if plid in NOT_WATCHED:
        return True
    spec = minigame_spec(plid)
    holes = [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]
    return len(holes_left(holes, _wild_places(spec, spec.pos))) > (1. - HOLES_FREE) * len(holes)


def held_back_log(ids):
    logger.info(f'阻止捣乱的地息灵 {ids}：洞边几米内有野生奇波，怕误伤特殊奇波，先不打 / '
                f'T24 {ids}: wild kibo live beside the holes, left out for now so that no special one is hit')


def observe_mole(ui, spec):
    """Only start on a known entry. A world-space yellow patch cannot identify a live target."""
    if wild_beside(spec.id):
        held_back_log([spec.id])
        return SKIP
    ui._mole_sign_read = ui._mole_exit_sent = None
    entries = spec.objects_by_spawner(6040761)
    holes = spec.objects_by_spawner(6040770)
    params = spec.parsed_params()
    if (len(entries) != 1 or not holes or not spec.objects_by_spawner(6040760)
            or not all(params.get(key, '').isdigit() for key in ('tier3', 'challengeTime'))):
        return SKIP
    sign = spec.object_world_pos(entries[0])
    ui._mg_dismount()
    if not ui.is_in_main() or ui.is_field_combat() or _protected(ui):
        return SKIP
    if not ui._mg_move_to(spec.plane, sign, threshold=1.65, allow_fly=False, timeout=18.):
        return FAILED
    # 12056 00:11-00:12: the follower kibo hovered right of the character over the near holes and hid their
    # question marks. Put it away for the round, as the camp visits do.
    follower = ui.follower_state() == 'out'
    if follower:
        ui.follower_set(False)
    try:
        return _read_and_play(ui, spec, sign, holes)
    finally:
        if follower:
            _follower_back(ui, spec)


def _follower_back(ui, spec):
    """Bring the follower back in the world; a round still on leaves it to the wait after it, an attack to leave()"""
    from tasks.explore.minigames import attacked

    if attacked.noticed(ui):
        ui._mg_follower_waits = True
        return
    if ui.is_in_main() and not _round_hud(ui, spec):
        ui.follower_set(True)
        ui._mole_follower = False
    else:
        ui._mole_follower = True


def _read_and_play(ui, spec, sign, holes):
    from tasks.explore.minigames import attacked
    from tasks.explore.minigames.runner import find_safe_interact_row

    positions = [spec.object_world_pos(o) for o in holes]
    post = post_for(spec.plane, tuple(sign), tuple(positions)) if ui._has_nav_context() else None
    post = post or _front(sign, positions)
    logger.info(f'T24 pl={spec.id}: post {post.point}, view {post.view:.0f}')
    # The view stands for the whole round. Before it begins there is time to turn it
    ui.camera_set((post.view - GotoController.CONE_OFFSET) % 360., threshold=10)
    previous = False
    quiet = time.monotonic()
    stepped = False
    plate = None
    for _ in ui.loop(skip_first=False, timeout=9.):
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM):
            return FAILED
        attacked.watch(ui, spec)
        if ui.field_special_kibo() is not None or _close_plate(ui.device.image):
            return SKIP
        if ui.is_field_combat():
            previous = False
            continue
        # 12-16 11:38 and 11:40: at 20505 and 12056 sparkles by blue crystals and the 阅读 row matched the plate
        # icon at .71 on one frame each and the round was given up. Read nothing while a plate shows, give up on
        # one that stays 2 s.
        if ui.field_kibo_plates():
            plate = plate or time.monotonic()
            if time.monotonic() - plate > 2.:
                logger.info(f'T24 pl={spec.id}: kibo plate at the board for 2 s, skipping')
                return SKIP
            previous = False
            continue
        plate = None
        row = find_safe_interact_row(ui.device.image, keywords=('阅读',))
        valid = bool(row and row[0] == '阅读' and _at_sign(ui, spec, sign))
        if previous and valid:
            ui._mole_sign_read = spec.id
            ui.device.click(row[1])
            break
        previous = valid
        if row:
            quiet = time.monotonic()
        elif not stepped and time.monotonic() - quiet > 2.5 and _step_off_sign(ui, spec, sign, positions):
            stepped = True
            previous = False
            quiet = time.monotonic()
    else:
        # 12:04 and 14:14: next to the board, no interaction row at all. 12-21 23:59:23 20268: 阅读 came once, then
        # a wild Lv.51 kibo hit the character off the board. Go round it for the row; what attacks is left, not fought.
        from tasks.explore.minigames.prompt import open_prompt

        if not open_prompt(ui, spec, sign, ('阅读',)):
            logger.warning(f'T24 pl={spec.id}: the board offers no 阅读')
            ui._mg_diag(spec, 'no_read')
            return FAILED
        ui._mole_sign_read = spec.id

    # PL12055: the normal menu and quest list are still visible during the 3-2-1 banner.
    frames = 0
    blocked = False
    for _ in ui.loop(skip_first=False, timeout=17.):
        if ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD):
            return FAILED
        attacked.watch(ui, spec)
        if ui.field_special_kibo() is not None:
            return SKIP
        if ui.is_field_combat() or ui.field_kibo_plates() or _close_plate(ui.device.image):
            # Do not move or strike on a plate, even a single frame. A transient
            # plate during the countdown must not hand the game to overlay recovery.
            if not blocked:
                logger.info(f'T24 pl={spec.id}: waiting for a clear field after reading')
            blocked = True
            frames = 0
            continue
        blocked = False
        active = ((ui.appear(MG_CHALLENGE_CHECK) and ui.appear(MG_EXIT)) or ui.appear(MG_SUBMAP_CHALLENGE_CHECK)
                  or (ui.appear(MG_MOLE_TIMER) and _counter_panel(ui.device.image)))
        frames = frames + 1 if active else 0
        if frames == 2:
            logger.info(f'T24 pl={spec.id}: challenge HUD after reading sign, {len(holes)} holes')
            ui._mg_diag(spec, 'mole_hud')
        if frames >= 2 and _round_hud(ui, spec):
            # A mole shows its question for about 2 s: read every 0.1 s, not the default 0.3 s
            ui.device.screenshot_interval_set(.1)
            try:
                return _play(ui, spec, positions, post)
            finally:
                ui.device.screenshot_interval_set()
    return SKIP if blocked else FAILED
