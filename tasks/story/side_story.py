"""Advance accepted 长路余音 side quests, deferring blocked quests until the next server day."""
import math
import re
import time
from dataclasses import dataclass, field

from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.map.bigmap.asset import BIGMAP_GOTO_WORLD
from assets.story.quest.asset import QUEST_TRACK_TARGET
from assets.story.time.asset import TIME_CANCEL, TIME_CONFIRM
from module.base.button import ClickButton
from module.base.lang import game_lang
from module.base.server_day import server_day
from module.base.words import has_any_word
from module.config.config_file import ConfigFile
from module.exception import GameTooManyClickError
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from module.ui.draggable_list import DragList
from tasks.base.page import page_main, page_quest, page_time
from tasks.story.game_time import PX_PER_HOUR, TIMELINE_X, TIMELINE_Y, hours_ahead, window_hour
from tasks.story.journal import JOURNAL_EMPTY, OCR_JOURNAL_EMPTY, QUEST_TAB
from tasks.story.keywords import Quest
from tasks.story.marker import tracker_image
from tasks.story.objective import form_name, step_objectives
from tasks.story.side_quests import SIDE_QUEST_TYPE, get_side_quest_graph
from tasks.story.story import (
    STORY_SCENE_DARK,
    STORY_SCENE_LINE,
    STORY_SCENE_TAP,
    STORY_SCENE_TIMEOUT,
    STORY_STEP_TRIES,
    StoryQuest,
    StoryScene,
)
from tasks.story.tracker import (
    OCR_TRACKER,
    QuestState,
    match_target,
    parse_window,
    same_text,
    text_count,
    tracker_entries,
)

# Side quests handled by WorldTrial (群星的试炼 ·一 .. ·六)
EXCLUDED_SIDE_QUESTS = frozenset({400201, 400202, 400203, 400204, 400205, 400206})
# config/<config name>.side_story.json: quests skipped today (reset at 04:00 server day)
SIDE_STORY_FILE = 'side_story'
# Red minus blue of 长路余音 blue quest names on HUD tracker (~ -124)
SIDE_COLOUR = -40
# Brief dark grace period before tapping black-screen narration cutscenes
SIDE_SCENE_DARK_GRACE = 6
# Timeline drag settings: CloudWeb drag has a ~50 px activation deadzone before the timeline scrolls
SIDE_TIME_DRAGS = 8
SIDE_TIME_DEADZONE = 55.0
SIDE_NEXT_DAY_WORDS = ('第二天', '次日', '明日')
# Side quest list on tab 长路余音 (same area as tasks/trial/trial.py)
OCR_SIDE_QUESTS = Ocr((80, 88, 400, 570), name='OCR_SIDE_QUESTS')
SIDE_QUEST_LIST = DragList('SIDE_QUEST_LIST', area=(40, 85, 405, 565))


def match_side_quest(name):
    """Match an OCR string strictly against type=2 (长路余音) side quests."""
    candidates = [q for q in Quest.instances.values() if q.cn and q.type == SIDE_QUEST_TYPE]
    return Quest.find_ocr(name, candidates=candidates)


# Scene noise (nearby monster/kibo nameplates) that can bleed into OCR_TRACKER under the last target line
_TRACKER_NOISE_RE = re.compile(r'Lv\.?\s*\d+.*$', re.IGNORECASE)


def _match_side_target(quest, entry, text):
    """
    Match a side-quest tracker line to its QuestTarget, tolerating nearby monster/kibo nameplates
    (e.g. '寻找贝雷特Lv.77呼姆猴', '与拉琳交谈赛罗罗') that overlap OCR_TRACKER.
    """
    target = match_target(quest, text)
    if target is not None:
        return target, text

    cleaned = _TRACKER_NOISE_RE.sub('', text).strip()
    if cleaned and cleaned != text:
        target = match_target(quest, cleaned)
        if target is not None:
            return target, cleaned

    for line in entry.lines:
        line_text, _ = parse_window(line)
        line_clean = _TRACKER_NOISE_RE.sub('', line_text).strip()
        for candidate_text in (line_text, line_clean):
            if not candidate_text or candidate_text == text:
                continue
            target = match_target(quest, candidate_text)
            if target is not None:
                return target, candidate_text

    # Prefix match when an NPC/kibo name is concatenated right after the target text
    key = normalize(cleaned or text)
    if key:
        matched = [
            t for t in quest.target_keywords
            if t.cn and len(normalize(t.cn)) >= 3 and key.startswith(normalize(t.cn))
        ]
        if matched:
            best = max(matched, key=lambda t: len(normalize(t.cn)))
            return best, best.cn

    return None, text


def side_quest_state(entry):
    """Convert a HUD TrackerEntry into a QuestState for a type=2 side quest."""
    quest = match_side_quest(entry.name)
    if quest is None:
        return None
    text, window = parse_window(entry.text)
    target, text = _match_side_target(quest, entry, text)
    if target is not None and target.quest != quest.id:
        quest = Quest.instances.get(target.quest, quest)
    return QuestState(
        quest=quest,
        target=target,
        text=text,
        window=window,
        goto=entry.goto,
        candidates=same_text(quest, target),
    )


class SideQuestSkipStore:
    """
    Persist side quests that hit a blocker so they are not retried until the next 04:00 reset.
    Stored in config/<config name>.side_story.json.
    """

    def __init__(self, config, day=None):
        self.file = ConfigFile(config, SIDE_STORY_FILE)
        self.day = day or server_day()
        self.skipped = {}
        self.load()

    def load(self):
        if not self.file.exists():
            self.skipped = {}
            return
        data = self.file.load()
        if data.get('day') != self.day:
            logger.info(f'SideQuest skip store reset for new game day {self.day} (was {data.get("day")})')
            self.skipped = {}
            self.save()
            return
        raw = data.get('skipped')
        self.skipped = dict(raw) if isinstance(raw, dict) else {}

    def save(self):
        self.file.save({
            'day': self.day,
            'skipped': self.skipped,
        })

    def is_skipped(self, quest_id):
        return str(int(quest_id)) in self.skipped

    def mark_skipped(self, quest, target_id=0, reason=''):
        key = str(int(quest.id))
        self.skipped[key] = {
            'name': quest.cn,
            'target': int(target_id or 0),
            'reason': str(reason or 'blocked'),
        }
        self.save()
        logger.info(f'SideQuest skipped for today ({self.day}): {quest.cn} ({quest.id}), reason={reason}')


@dataclass
class SideQuestRun:
    """Summary of one SideQuest run."""
    steps: int = 0
    skipped: dict = field(default_factory=dict)
    end: str = ''
    indoors: str = ''
    started: float = field(default_factory=time.time)

    def __str__(self):
        minutes = (time.time() - self.started) / 60
        text = f'SideQuestRun(steps={self.steps}, {minutes:.1f} min'
        if self.skipped:
            text += f', skipped={self.skipped}'
        if self.end:
            text += f', end={self.end}'
        if self.indoors:
            text += f', indoors={self.indoors}'
        return text + ')'


def sort_side_candidates(quests):
    """
    Order accepted side quests: fully auto-completable first, then higher reward/exploration value,
    then fewer steps, then quest id.
    """
    graph = get_side_quest_graph()

    def key(quest):
        info = graph.get(quest.id)
        if info is None:
            return (2, 0.0, 999, quest.id)
        return (
            0 if info.auto_completable else 1,
            -info.exploration_value,
            info.step_count,
            quest.id,
        )

    return sorted(quests, key=key)


class SideQuest(StoryQuest):
    """
    Advance side quests 长路余音 (type 2) one by one, skipping any quest that hits a blocker today.

    Pages:
        in: Any
        out: page_main
    """
    quest_type = SIDE_QUEST_TYPE
    side_active_quest = None

    def journal_side_empty(self):
        text = OCR_JOURNAL_EMPTY.ocr_single_line(self.device.image)
        return has_any_word(text, *JOURNAL_EMPTY)

    def journal_side_list(self, skip_first_screenshot=True):
        """
        Scan tab 长路余音 from top to bottom and return all currently accepted side quests (type=2).

        Pages:
            in: Any
            out: page_quest, tab side
        """
        logger.hr('Quest journal side list', level=3)
        self.ui_ensure(page_quest)
        QUEST_TAB.set('side', main=self)
        if not skip_first_screenshot or not self.device.has_cached_screenshot():
            self.device.screenshot()
        if self.journal_side_empty():
            logger.info('No side quest in 长路余音')
            return []

        found = []
        seen = set()

        def collect():
            for result in OCR_SIDE_QUESTS.detect_and_ocr(self.device.image):
                quest = match_side_quest(result.ocr_text)
                if quest is not None and quest.id not in seen:
                    seen.add(quest.id)
                    found.append(quest)
            return None

        SIDE_QUEST_LIST.drag_to_start(self, skip_first_screenshot=True)
        SIDE_QUEST_LIST.insight(self, find=collect, forward=True, skip_first_screenshot=True)
        logger.attr('JournalSideQuests', [f'{q.cn}({q.id})' for q in found])
        return found

    def journal_side_track(self, quest, skip_first_screenshot=True):
        """
        Select and track a side quest on tab 长路余音.

        Pages:
            in: Any
            out: page_main
        """
        logger.hr(f'Track side quest {quest.cn} ({quest.id})', level=3)
        self.ui_ensure(page_quest)
        QUEST_TAB.set('side', main=self)
        if not skip_first_screenshot or not self.device.has_cached_screenshot():
            self.device.screenshot()
        if self.journal_side_empty():
            self.ui_goto_main()
            return False

        lang = game_lang()
        expected = normalize(quest.text(lang))

        def find():
            for result in OCR_SIDE_QUESTS.detect_and_ocr(self.device.image):
                if normalize(result.ocr_text) == expected:
                    return result.button
                matched = match_side_quest(result.ocr_text)
                if matched is not None and matched.id == quest.id:
                    return result.button
            return None

        SIDE_QUEST_LIST.drag_to_start(self, skip_first_screenshot=True)
        row = SIDE_QUEST_LIST.insight(self, find=find, forward=True, skip_first_screenshot=True)
        if row is None:
            logger.info(f'Side quest {quest.cn} ({quest.id}) is not in 长路余音')
            self.ui_goto_main()
            return False

        self.device.click(row)
        shown = Timer(1.5, count=3).start()
        clicked = False
        for _ in self.loop(timeout=15):
            if clicked and not self.ui_page_appear(page_quest):
                break
            if not shown.reached():
                continue
            if self.appear_then_click(QUEST_TRACK_TARGET, interval=3):
                clicked = True
                continue
            if not clicked:
                logger.info(f'Side quest {quest.cn} ({quest.id}) is tracked already')
                break
        self.ui_goto_main()
        return True

    def story_tracker_box(self, state):
        """
        Returns:
            tuple | None: Area of the side quest's name in the HUD tracker, None if it is not there
        """
        image = tracker_image(self.device.image, self.quest_type)
        for entry in tracker_entries(image, OCR_TRACKER.detect_and_ocr(image)):
            read = side_quest_state(entry)
            if read is not None and read.quest == state.quest and entry.box:
                return entry.box
        return None

    def story_tracker(self, skip_first_screenshot=True):
        """
        Read the currently tracked side quest on the HUD tracker until two reads agree.

        Returns:
            QuestState | None: None if the tracker does not show the active side quest
        """
        last = None
        misses = 0
        timeout = Timer(8, count=8).start()
        for _ in self.loop(skip_first=skip_first_screenshot):
            if timeout.reached():
                logger.warning('Side quest tracker not readable')
                return None
            if not self.is_in_main():
                if self.ui_additional():
                    continue
                continue
            image = tracker_image(self.device.image, self.quest_type)
            entries = tracker_entries(image, OCR_TRACKER.detect_and_ocr(image))
            state = None
            # Blue entries of 长路余音 first
            for entry in sorted(entries, key=lambda e: not (e.colour <= SIDE_COLOUR)):
                candidate = side_quest_state(entry)
                if candidate is None:
                    continue
                if self.side_active_quest is not None and candidate.quest.id != self.side_active_quest.id:
                    continue
                state = candidate
                break
            if state is None:
                misses += 1
                if misses >= 2:
                    logger.info(f'Active side quest not on tracker: {entries}')
                    return None
                continue
            misses = 0
            if state.target is None and not state.text:
                last = None
                continue
            if state.same(last):
                state = self.story_resolve(state)
                logger.attr('SideTracker', state)
                return state
            last = state

    def story_state(self):
        """
        Read the active side quest from the HUD tracker without touching main-story progress (apc.story.json).
        """
        self.ui_ensure(page_main)
        return self.story_tracker()

    def story_target(self, state):
        """
        Open the big map on the side quest's target by tapping its entry in the HUD tracker,
        mirroring StoryQuest.story_target for steps without coordinates in game data.
        """
        logger.hr(f'Side target {state.quest.cn}', level=3)
        self.ui_ensure(page_main)
        opened = False
        timeout = Timer(12, count=12).start()
        for _ in self.loop():
            if timeout.reached():
                logger.warning('Side target: tracker tap opened nothing')
                break
            if self.appear(BIGMAP_GOTO_WORLD):
                opened = True
                break
            if self.handle_quest_popup():
                self.ui_ensure(page_main)
                return None
            if self.is_in_main():
                box = self.story_tracker_box(state)
                if box is not None:
                    self.click_interval(ClickButton(box, name='SIDE_TRACKER_QUEST'), interval=3)
                continue
            if self.ui_additional():
                continue
        if not opened:
            self.ui_goto_main()
            return None
        plane = self.bigmap_plane_read()
        view = None
        last = None
        for _ in self.loop(timeout=10):
            view = self.bigmap_locate(prior=last, labels=last is None)
            if view is not None and last is not None and math.dist(view.origin, last.origin) <= 2:
                break
            last = view
        else:
            view = None
        self.ui_goto_main()
        if plane is None or view is None:
            logger.warning('Side target: big map not localised')
            return None
        position = view.centre
        logger.attr('SideTarget', f'{plane.cn} ({position[0]:.1f}, {position[1]:.1f})')
        return plane, position

    def handle_story_scene(self):
        """
        Play a scene that keeps the world HUD away, including black-screen narration cutscenes
        (white text on black background whose mean brightness is below STORY_SCENE_DARK).
        """
        logger.info('Story scene: the world HUD is away')
        idle = Timer(STORY_SCENE_TAP).start()
        dark_grace = Timer(SIDE_SCENE_DARK_GRACE)
        kept = False
        for _ in self.loop(timeout=STORY_SCENE_TIMEOUT):
            if self.is_in_main():
                self._scene_timer.clear()
                return True
            if self.ui_additional():
                idle.reset()
                dark_grace.clear()
                continue
            if self.device.image.mean() < STORY_SCENE_DARK:
                if not dark_grace.started():
                    dark_grace.start()
                if not dark_grace.reached():
                    # Brief loading screen between places: wait before tapping
                    idle.reset()
                    continue
                # Dark screen lasted past grace period: black-screen narration cutscene, advance it by tapping
            else:
                dark_grace.clear()
            if idle.reached():
                if not kept:
                    self.story_capture('scene')
                    kept = True
                logger.info('Story scene: tap the line')
                self.device.click_record_remove(STORY_SCENE_LINE)
                self.device.stuck_record_clear()
                self.device.click(STORY_SCENE_LINE)
                idle.reset()
        logger.warning('Story scene: the world HUD did not come back')
        raise StoryScene('handle_story_scene')

    def game_time_set(self, hour, force_advance=False, window=None):
        """
        Move the game clock on to a whole hour with deadzone compensation and direction locking so
        small 1-hour adjustments do not oscillate.

        Args:
            hour (int): 0 to 23
            force_advance (bool): If True, still advance forward even when int(now) == hour % 24
            window (TimeWindow | None): Optional acceptable window; if chosen already lands inside it
                (and past midnight when force_advance is True), confirm immediately.

        Returns:
            bool: True if the clock was set to it, False otherwise
        """
        logger.hr(f'Game time set {hour}:00', level=2)
        self.ui_ensure(page_time)
        # Timeline scrolls under the fixed knob: negative dx (drag left) moves time forward
        gain = -PX_PER_HOUR
        deadzone = SIDE_TIME_DEADZONE
        direction_known = False
        for _ in range(SIDE_TIME_DRAGS):
            read = self.game_time_read()
            if read is None:
                break
            now, chosen, x = read
            if not force_advance and int(now) == hour % 24:
                logger.info(f'Game time is {now:.2f} already')
                self.game_time_close(TIME_CANCEL)
                return False
            chosen_ahead = hours_ahead(chosen, now)
            if window is not None and chosen_ahead >= 0.5 and window.contains(chosen):
                # For next-day steps, require crossing midnight (now + chosen_ahead >= 24)
                if not force_advance or (now + chosen_ahead) >= 24.0 - 1e-3:
                    self.game_time_close(TIME_CONFIRM)
                    logger.info(f'Game time set to {chosen:.0f}:00 (in window {window})')
                    return True
            target_ahead = hours_ahead(hour, now)
            if force_advance and target_ahead < 0.5:
                target_ahead = 24.0
            left = target_ahead - chosen_ahead
            if abs(left) < 0.5:
                self.game_time_close(TIME_CONFIRM)
                logger.info(f'Game time set to {hour}:00')
                return True
            raw_dx = left * gain
            dx = raw_dx + math.copysign(deadzone, raw_dx)
            end = min(max(x + dx, TIMELINE_X[0]), TIMELINE_X[1])
            actual_dx = end - x
            self.device.drag((x, TIMELINE_Y), (end, TIMELINE_Y), point_random=(0, 0, 0, 0), name='TIME_DRAG')
            moved = self.game_time_read()
            if moved is None:
                break
            change = hours_ahead(moved[1], now) - hours_ahead(chosen, now)
            if abs(change) >= 0.5:
                direction_known = True
                eff_dx = actual_dx - math.copysign(min(deadzone, abs(actual_dx) * 0.5), actual_dx)
                measured = eff_dx / change
                sign = -1.0 if measured < 0 else 1.0
                gain = sign * min(max(abs(measured), 30.0), 120.0)
            elif not direction_known:
                # Direction not yet established: try the opposite direction
                gain = -gain
            else:
                # Direction is already known, drag was too short to overcome snap/deadzone: push further
                deadzone = min(deadzone + 45.0, 180.0)
            logger.attr('TimeDrag', f'{actual_dx:+.0f} px: {change:+.1f} h, {gain:.1f} px/h, dz={deadzone:.0f}')
        logger.warning(f'Game time could not be set to {hour}:00')
        self.game_time_close(TIME_CANCEL)
        return False

    def story_time(self, window):
        """
        Move the clock into the window of a step, including '等到第二天' (next_day / 0-24h) steps.
        """
        state = self.story_progress
        objective = None
        form = ''
        if state is not None:
            objectives = step_objectives(state.quest, state.step, state.target)
            if objectives:
                objective = objectives[0]
                form = form_name(objective.form)
        next_day = bool(
            (objective is not None and objective.next_day)
            or (window is not None and getattr(window, 'days', 0))
            or (state is not None and any(w in (state.text or '') for w in SIDE_NEXT_DAY_WORDS))
        )

        self.ui_ensure(page_time)
        read = self.game_time_read()
        if read is None:
            self.ui_goto_main()
            if form == 'time':
                self.story_blocker = 'time_adjust'
                return True
            return False

        now = read[0]
        if next_day:
            if window.start == 0 and window.end == 24:
                hour = 0
            else:
                hour = window.start % 24
                if int(now) == hour and window.contains((hour + 1) % 24):
                    hour = (hour + 1) % 24
        else:
            hour = window_hour(window, now)

        if hour is None:
            logger.info(f'Game time {now:.2f} is in the window {window}')
            self.ui_goto_main()
            return False

        done = self.game_time_set(hour, force_advance=next_day, window=window)
        self.ui_goto_main()
        if not done and form == 'time':
            self.story_blocker = 'time_adjust'
            return True
        return done

    def side_run_quest(self, quest, deadline, skip_store, run):
        """
        Track and advance one side quest until it finishes, hits a blocker, or reaches the deadline.

        Returns:
            str: 'skipped' for a blocker, 'retry' if the quest cannot be read, 'time' at the deadline.
        """
        logger.hr(f'Side quest: {quest.cn} ({quest.id})', level=1)
        try:
            if not self.journal_side_track(quest):
                return 'retry'
        except GameTooManyClickError as e:
            logger.warning(f'Side quest {quest.cn} ({quest.id}) track failed: {e}')
            self.device.click_record_clear()
            self.ui_goto_main()
            skip_store.mark_skipped(quest, 0, 'ui_error')
            run.skipped[quest.cn] = 'ui_error'
            return 'skipped'

        self.side_active_quest = quest
        self.story_progress = None
        self.story_blocker = ''
        self.story_retry = False
        self.story_indoors = None
        tries = {}

        state = self.story_state()
        if state is None:
            if self.journal_side_track(quest):
                state = self.story_state()
        if state is None:
            self.story_capture(f'side_untracked_{quest.id}')
            return 'retry'

        while True:
            if time.time() >= deadline:
                return 'time'
            if state.target is None:
                logger.warning(f'Side quest step not in data: {state}')
                self.story_capture(f'side_unread_{quest.id}')
                skip_store.mark_skipped(quest, 0, 'unread')
                run.skipped[quest.cn] = 'unread'
                return 'skipped'
            key = (state.target.id, text_count(state.text))
            if tries.get(key, 0) >= STORY_STEP_TRIES or self.story_blocker:
                reason = self.story_blocker or 'no_progress'
                self.story_capture(f'side_blocked_{state.target.name}')
                skip_store.mark_skipped(quest, state.target.id, reason)
                run.skipped[quest.cn] = f'{state.target.cn}:{reason}'
                return 'skipped'

            tries[key] = tries.get(key, 0) + 1
            self.story_retry = tries[key] > 1
            self.story_blocker = ''
            try:
                self.story_step(state)
            except StoryScene:
                self.story_capture(f'side_scene_{state.target.name}')
                self.story_blocker = 'scene'
            except GameTooManyClickError as e:
                logger.warning(f'Side quest {quest.cn} ({quest.id}) hit UI click loop: {e}')
                self.device.click_record_clear()
                self.story_capture(f'side_ui_{state.target.name}')
                try:
                    self.ui_goto_main()
                except Exception:
                    pass
                self.story_blocker = 'ui_error'
            if self.story_blocker:
                continue
            new = self.story_state()
            if new is None and time.time() < deadline:
                new = self.story_state()
            if new is None:
                logger.info(f'Side quest left the tracker: {quest.cn} ({quest.id})')
                return 'retry'
            if new.same(state):
                continue
            run.steps += 1
            logger.info(f'Side quest advanced: {state} -> {new}')
            state = new

    def side_run(self, deadline):
        """
        Advance all available side quests in 长路余音 until time is up or none remain unskipped for today.

        Returns:
            SideQuestRun:
        """
        logger.hr('Side quest run', level=1)
        run = SideQuestRun()
        skip_store = SideQuestSkipStore(self.config)
        pending = []
        attempted = set()
        need_scan = True
        retry = False

        while time.time() < deadline:
            if need_scan:
                accepted = self.journal_side_list()
                candidates = [
                    q for q in accepted
                    if q.id not in EXCLUDED_SIDE_QUESTS and q.id not in attempted
                    and not skip_store.is_skipped(q.id)
                ]
                pending = sort_side_candidates(candidates)
                logger.attr('SideQuestQueue', [f'{q.cn}({q.id})' for q in pending])
                need_scan = False

            if not pending:
                run.end = 'retry' if retry else 'done'
                break

            quest = pending.pop(0)
            attempted.add(quest.id)

            outcome = self.side_run_quest(quest, deadline, skip_store, run)
            # A scene can outlast the task deadline without reaching the usual skip path.
            check_hud = outcome == 'skipped' or (outcome == 'time' and self.story_blocker == 'scene')
            if check_hud and not self.is_in_main():
                self.ui_rescue_main()
                if not self.is_in_main():
                    logger.warning(f'SideQuest: world HUD still unavailable after {quest.cn} ({quest.id})')
                    run.end = 'scene'
                    break
            if outcome == 'time':
                run.end = 'time'
                break
            if outcome == 'retry':
                retry = True
                need_scan = True
        else:
            run.end = 'time'

        if run.end != 'scene' and self.story_indoors is not None and self.world_locate(timeout=2) is None:
            plane = self.story_indoors
            run.indoors = plane.cn
            logger.warning(f'SideQuest: character left indoors in {plane.cn} ({plane.id}), '
                           'the next World task takes her out')
        self.side_active_quest = None
        logger.attr('SideQuestRun', run)
        return run

    @alasio_task('SideQuest')
    def run(self):
        deadline = time.time() + self.config.SideQuest.TimeLimit * 60
        run = self.side_run(deadline)
        if run.end == 'scene' and not self.is_in_main():
            self.config.task_call('RestartGame')
        else:
            self.ui_goto_main()
        if run.steps:
            self.config.task_call('DailyQuest')
            self.config.task_call('BattlePass')
        if run.end in ('time', 'retry', 'scene'):
            self.config.task_delay(minute=30)
        else:
            self.config.task_delay(server_update=True)
