"""
Hero Trial (`角色试用` / `星芒预演`) catalog, reward-state tracker, and safe freebies mixin.

Distilled from AzurPromiliaData tables-3325092:
- `game_events_hero_trial.json` + `game_events_hero_trial_list.json` + `game_events_reward.json`
  + `train_task.json` (`110001 星芒预演`: 涂山小玉 / 枫糖 / 艾妮丝)
- `event_herotrial.json` + `event_herotrialinfo.json` (`第1期试用` / `第2期试用`)
"""
import json
import time
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.freebies.asset import EVENT_CHECK
from module.base.button import ClickButton
from module.base.words import has_any_word, variants
from module.config.config_file import ConfigFile
from module.ocr.ocr import Ocr
from tasks.base.ui import UI
from tasks.combat.keywords import CharacterKit

# Valid trial progression / reward states
TRIAL_STATUS_AVAILABLE = 'available'
TRIAL_STATUS_IN_PROGRESS = 'in_progress'
TRIAL_STATUS_CLAIMABLE = 'completed_unclaimed'
TRIAL_STATUS_CLAIMED = 'claimed'
TRIAL_STATUS_EXPIRED = 'expired'

VALID_TRIAL_STATUSES = frozenset({
    TRIAL_STATUS_AVAILABLE,
    TRIAL_STATUS_IN_PROGRESS,
    TRIAL_STATUS_CLAIMABLE,
    TRIAL_STATUS_CLAIMED,
    TRIAL_STATUS_EXPIRED,
})

# Event tab keywords that identify a Hero Trial page inside `page_event`
HERO_TRIAL_TAB_KEYWORDS = ('星芒预演', '角色试用', '角色试玩', '试用', '试玩')

# Event content region right of the left tab column (same layout envelope as tasks/freebies/event.py)
OCR_HERO_TRIAL_CONTENT = Ocr((320, 130, 1260, 700), name='OCR_HERO_TRIAL_CONTENT')

# Distilled Hero Trial entries from tables-3325092:
# (trial_id, event_id, event_name, hero_id, hero_name, train_task_id, dungeon_id,
#  reward_id, reward_raw, gacha_id, source_table)
DISTILLED_HERO_TRIALS = (
    # game_events_hero_trial 110001 (星芒预演)
    (
        'ge:110001:101010', 110001, '星芒预演', 101010, '涂山小玉', 308, 5011,
        1100011, '10#1#20|3#400001#2|10#2#2000', 1001, 'game_events_hero_trial',
    ),
    (
        'ge:110001:199008', 110001, '星芒预演', 199008, '枫糖', 323, 5026,
        1100012, '3#1520003#1|3#400001#2|10#2#2000', 1001, 'game_events_hero_trial',
    ),
    (
        'ge:110001:112002', 110001, '星芒预演', 112002, '艾妮丝', 316, 5019,
        1100013, '3#1520003#1|3#400001#2|10#2#2000', 1001, 'game_events_hero_trial',
    ),
    # event_herotrial 1 (第1期试用)
    ('eh:1:1', 1, '第1期试用', 101003, '寒悠悠', 0, 999999, 0, '', 0, 'event_herotrial'),
    ('eh:1:2', 1, '第1期试用', 101004, '角色101004', 0, 999999, 0, '', 0, 'event_herotrial'),
    ('eh:1:3', 1, '第1期试用', 101005, '角色101005', 0, 999999, 0, '', 0, 'event_herotrial'),
    # event_herotrial 2 (第2期试用)
    ('eh:2:1', 2, '第2期试用', 101003, '寒悠悠', 0, 999999, 0, '', 0, 'event_herotrial'),
    ('eh:2:2', 2, '第2期试用', 101004, '角色101004', 0, 999999, 0, '', 0, 'event_herotrial'),
    ('eh:2:3', 2, '第2期试用', 101005, '角色101005', 0, 999999, 0, '', 0, 'event_herotrial'),
    ('eh:2:4', 2, '第2期试用', 101006, '角色101006', 0, 999999, 0, '', 0, 'event_herotrial'),
    ('eh:2:5', 2, '第2期试用', 101007, '芃芃', 0, 999999, 0, '', 0, 'event_herotrial'),
)

_ITEM_TYPE_MAP = {
    3: 'common_item',
    10: 'currency',
}


def parse_reward_string(raw: str) -> Tuple[Tuple[str, int, int], ...]:
    """Parse game reward strings like `'10#1#20|3#400001#2|10#2#2000'` into typed tuples."""
    if not raw:
        return ()
    out: List[Tuple[str, int, int]] = []
    for part in str(raw).split('|'):
        tokens = part.strip().split('#')
        if len(tokens) == 3 and all(tok.isdigit() for tok in tokens):
            t_id, item_id, count = int(tokens[0]), int(tokens[1]), int(tokens[2])
            out.append((_ITEM_TYPE_MAP.get(t_id, f'type_{t_id}'), item_id, count))
    return tuple(out)


def _hero_display_name(hero_id: int, fallback: str = '') -> str:
    kit = CharacterKit.instances.get(int(hero_id))
    if kit is not None and kit.cn:
        return kit.cn
    return fallback or f'角色{hero_id}'


@dataclass(frozen=True)
class HeroTrialEntry:
    trial_id: str
    event_id: int
    event_name: str
    hero_id: int
    hero_name: str
    train_task_id: int = 0
    dungeon_id: int = 0
    reward_id: int = 0
    rewards: Tuple[Tuple[str, int, int], ...] = ()
    gacha_id: int = 0
    source_table: str = 'game_events_hero_trial'


@dataclass
class HeroTrialState:
    trial_id: str
    event_id: int
    event_name: str
    hero_id: int
    hero_name: str
    status: str = TRIAL_STATUS_AVAILABLE
    reward_id: int = 0
    rewards: Tuple[Tuple[str, int, int], ...] = ()
    source_table: str = 'game_events_hero_trial'
    updated_at: int = 0
    claimed_at: int = 0

    def to_dict(self) -> dict:
        data = asdict(self)
        data['rewards'] = [list(r) for r in self.rewards]
        return data

    @classmethod
    def from_dict(cls, data: dict) -> 'HeroTrialState':
        rewards = tuple((str(r[0]), int(r[1]), int(r[2])) for r in (data.get('rewards') or ()) if len(r) == 3)
        status = str(data.get('status', TRIAL_STATUS_AVAILABLE))
        if status not in VALID_TRIAL_STATUSES:
            status = TRIAL_STATUS_AVAILABLE
        return cls(
            trial_id=str(data['trial_id']),
            event_id=int(data.get('event_id', 0)),
            event_name=str(data.get('event_name', '')),
            hero_id=int(data.get('hero_id', 0)),
            hero_name=str(data.get('hero_name', '')),
            status=status,
            reward_id=int(data.get('reward_id', 0)),
            rewards=rewards,
            source_table=str(data.get('source_table', 'game_events_hero_trial')),
            updated_at=int(data.get('updated_at', 0)),
            claimed_at=int(data.get('claimed_at', 0)),
        )


@lru_cache(maxsize=1)
def builtin_hero_trial_catalog() -> Tuple[HeroTrialEntry, ...]:
    return tuple(
        HeroTrialEntry(
            trial_id=row[0],
            event_id=row[1],
            event_name=row[2],
            hero_id=row[3],
            hero_name=row[4],
            train_task_id=row[5],
            dungeon_id=row[6],
            reward_id=row[7],
            rewards=parse_reward_string(row[8]),
            gacha_id=row[9],
            source_table=row[10],
        )
        for row in DISTILLED_HERO_TRIALS
    )


def load_hero_trial_catalog(tables_dir: Optional[Union[str, Path]] = None) -> List[HeroTrialEntry]:
    """
    Load available hero trials from `game_events_hero_trial.json` / `event_herotrial.json`
    (and companion tables) inside `tables_dir`, or return the distilled offline catalog
    when `tables_dir` is omitted.
    """
    if tables_dir is None:
        return list(builtin_hero_trial_catalog())

    root = Path(tables_dir)

    def _read(name: str) -> dict:
        p = root / name
        return json.loads(p.read_text(encoding='utf-8')) if p.exists() else {'rows': [], 'texts': {}}

    ge_ht = _read('game_events_hero_trial.json')
    ge_htl = _read('game_events_hero_trial_list.json')
    ge_rew = _read('game_events_reward.json')
    ge_main = _read('game_events.json')
    train_task = _read('train_task.json')
    eh = _read('event_herotrial.json')
    ehi = _read('event_herotrialinfo.json')

    ge_names = {
        int(r['id']): ge_main.get('texts', {}).get('zh-CN', {}).get(str(r.get('name', '')), '')
        for r in ge_main.get('rows', ())
    }
    htl_map = {int(r['id']): r for r in ge_htl.get('rows', ())}
    rew_map = {int(r['id']): r for r in ge_rew.get('rows', ())}
    tt_key = train_task['columns'][0]['name'] if train_task.get('columns') else 'taskid'
    tt_map = {int(r[tt_key]): r for r in train_task.get('rows', ())}
    tt_texts = train_task.get('texts', {}).get('zh-CN', {})
    ehi_map = {int(r['id']): r for r in ehi.get('rows', ())}
    eh_texts = eh.get('texts', {}).get('zh-CN', {})

    entries: List[HeroTrialEntry] = []

    for row in ge_ht.get('rows', ()):
        event_id = int(row['id'])
        event_name = ge_names.get(event_id, f'试玩活动{event_id}')
        list_ids = [int(x) for x in (row.get('listId') or '').split('|') if x.isdigit()]
        reward_ids = [int(x) for x in (row.get('reward') or '').split('|') if x.isdigit()]
        gacha_ids = [int(x) for x in (row.get('gachalist') or '').split('|') if x.isdigit()]

        for idx, inst_id in enumerate(list_ids):
            inst = htl_map.get(inst_id, {})
            task_id = int(inst.get('trainTaskId', 0) or 0)
            tt = tt_map.get(task_id, {})
            hero_id = int(tt.get('heroId', inst_id) or inst_id)
            hero_name = _hero_display_name(hero_id, tt_texts.get(str(tt.get('taskName', '')), ''))
            rew_id = reward_ids[idx] if idx < len(reward_ids) else 0
            rew_row = rew_map.get(rew_id, {})
            entries.append(
                HeroTrialEntry(
                    trial_id=f'ge:{event_id}:{inst_id}',
                    event_id=event_id,
                    event_name=event_name,
                    hero_id=hero_id,
                    hero_name=hero_name,
                    train_task_id=task_id,
                    dungeon_id=int(tt.get('dungeonId', 0) or 0),
                    reward_id=rew_id,
                    rewards=parse_reward_string(rew_row.get('rewardShow', '') or rew_row.get('reward', '')),
                    gacha_id=gacha_ids[idx] if idx < len(gacha_ids) else 0,
                    source_table='game_events_hero_trial',
                )
            )

    for row in eh.get('rows', ()):
        event_id = int(row['id'])
        event_name = eh_texts.get(str(row.get('eventName', '')), f'试用活动{event_id}')
        trail_ids = [int(x) for x in (row.get('trailId') or '').split('|') if x.isdigit()]
        for tid in trail_ids:
            info = ehi_map.get(tid)
            if not info:
                continue
            hero_id = int(info.get('heroId', 0) or 0)
            battle_raw = str(info.get('heroBattle', '0') or '0')
            dungeon_id = int(battle_raw) if battle_raw.isdigit() else 0
            entries.append(
                HeroTrialEntry(
                    trial_id=f'eh:{event_id}:{tid}',
                    event_id=event_id,
                    event_name=event_name,
                    hero_id=hero_id,
                    hero_name=_hero_display_name(hero_id),
                    train_task_id=0,
                    dungeon_id=dungeon_id,
                    reward_id=0,
                    rewards=parse_reward_string(info.get('heroReward', '')),
                    gacha_id=0,
                    source_table='event_herotrial',
                )
            )

    return entries


def parse_trial_status_text(text: str) -> Optional[str]:
    """Map the text of a trial button / badge, CN or JP, to a canonical `TRIAL_STATUS_*` constant."""
    t = (text or '').strip()
    if not t:
        return None
    if has_any_word(t, '已领取', '已完成', '已通关'):
        return TRIAL_STATUS_CLAIMED
    if t in variants('领取') or has_any_word(t, '领取奖励', '可领取'):
        return TRIAL_STATUS_CLAIMABLE
    if has_any_word(t, '进行中', '继续'):
        return TRIAL_STATUS_IN_PROGRESS
    if has_any_word(t, '已结束', '过期', '期限切れ'):
        return TRIAL_STATUS_EXPIRED
    if has_any_word(t, '前往', '试玩', '试用', '挑战', '开始', '挑戦', 'チャレンジ', '開始'):
        return TRIAL_STATUS_AVAILABLE
    return None


def is_hero_trial_tab(title: str) -> bool:
    """Return True if an event tab title corresponds to a Hero Trial event."""
    t = (title or '').strip()
    return any(kw in t for kw in HERO_TRIAL_TAB_KEYWORDS)


class HeroTrialTracker:
    """
    Persistent tracker for available Hero Trial events and per-hero reward claim states.
    """

    def __init__(self, states: Optional[Dict[str, HeroTrialState]] = None):
        self.states: Dict[str, HeroTrialState] = dict(states or {})

    def sync_catalog(
        self,
        entries: Optional[Sequence[HeroTrialEntry]] = None,
        *,
        active_event_ids: Optional[Iterable[int]] = None,
        expire_missing: bool = False,
        now: Optional[int] = None,
    ) -> List[HeroTrialState]:
        """
        Register catalog entries without overwriting already-claimed states.
        Optionally filters by `active_event_ids` and marks removed events expired.
        """
        ts = int(time.time()) if now is None else int(now)
        catalog = list(entries) if entries is not None else load_hero_trial_catalog()
        active_set = {int(e) for e in active_event_ids} if active_event_ids is not None else None

        seen_ids = set()
        for entry in catalog:
            if active_set is not None and entry.event_id not in active_set:
                continue
            seen_ids.add(entry.trial_id)
            existing = self.states.get(entry.trial_id)
            if existing is None:
                self.states[entry.trial_id] = HeroTrialState(
                    trial_id=entry.trial_id,
                    event_id=entry.event_id,
                    event_name=entry.event_name,
                    hero_id=entry.hero_id,
                    hero_name=entry.hero_name,
                    status=TRIAL_STATUS_AVAILABLE,
                    reward_id=entry.reward_id,
                    rewards=entry.rewards,
                    source_table=entry.source_table,
                    updated_at=ts,
                )
            else:
                existing.event_name = entry.event_name
                existing.hero_name = entry.hero_name
                if entry.reward_id:
                    existing.reward_id = entry.reward_id
                if entry.rewards:
                    existing.rewards = entry.rewards
                if existing.status == TRIAL_STATUS_EXPIRED:
                    existing.status = TRIAL_STATUS_AVAILABLE
                existing.updated_at = ts

        if expire_missing:
            for tid, st in self.states.items():
                if tid not in seen_ids and st.status != TRIAL_STATUS_CLAIMED:
                    st.status = TRIAL_STATUS_EXPIRED
                    st.updated_at = ts

        return list(self.states.values())

    def get(self, trial_id: str) -> Optional[HeroTrialState]:
        return self.states.get(trial_id)

    def find_by_hero(
        self,
        hero_id_or_name: Union[int, str],
        *,
        event_id: Optional[int] = None,
        source_table: Optional[str] = None,
    ) -> List[HeroTrialState]:
        matches = []
        for st in self.states.values():
            if event_id is not None and st.event_id != int(event_id):
                continue
            if source_table is not None and st.source_table != source_table:
                continue
            if isinstance(hero_id_or_name, int):
                if st.hero_id == hero_id_or_name:
                    matches.append(st)
            else:
                q = str(hero_id_or_name).strip()
                if q and (st.hero_name == q or q in st.hero_name or st.hero_name in q):
                    matches.append(st)
        return matches

    def _set_status(self, trial_id: str, status: str, now: Optional[int] = None) -> HeroTrialState:
        if status not in VALID_TRIAL_STATUSES:
            raise ValueError(f'Invalid trial status: {status!r}')
        st = self.states.get(trial_id)
        if st is None:
            raise KeyError(f'Unknown trial_id: {trial_id}')
        ts = int(time.time()) if now is None else int(now)
        st.status = status
        st.updated_at = ts
        if status == TRIAL_STATUS_CLAIMED:
            st.claimed_at = ts
        return st

    def mark_in_progress(self, trial_id: str, now: Optional[int] = None) -> HeroTrialState:
        return self._set_status(trial_id, TRIAL_STATUS_IN_PROGRESS, now=now)

    def mark_completed(self, trial_id: str, now: Optional[int] = None) -> HeroTrialState:
        return self._set_status(trial_id, TRIAL_STATUS_CLAIMABLE, now=now)

    def mark_claimed(self, trial_id: str, now: Optional[int] = None) -> HeroTrialState:
        return self._set_status(trial_id, TRIAL_STATUS_CLAIMED, now=now)

    def update_from_ui(
        self,
        hero_id_or_name: Union[int, str],
        status_text: str,
        *,
        event_id: Optional[int] = None,
        now: Optional[int] = None,
    ) -> Optional[HeroTrialState]:
        """Update a tracked trial state from live OCR status text (`领取` / `已领取` / `前往` ...)."""
        parsed = parse_trial_status_text(status_text)
        if parsed is None:
            return None
        matches = self.find_by_hero(hero_id_or_name, event_id=event_id)
        if not matches:
            return None
        # Prefer active `game_events_hero_trial` entries over legacy `event_herotrial`
        matches.sort(key=lambda s: (0 if s.source_table == 'game_events_hero_trial' else 1, s.trial_id))
        target = matches[0]
        # Never regress an already-claimed trial back to available from stale UI text
        if target.status == TRIAL_STATUS_CLAIMED and parsed in (TRIAL_STATUS_AVAILABLE, TRIAL_STATUS_IN_PROGRESS):
            return target
        return self._set_status(target.trial_id, parsed, now=now)

    def available_trials(self) -> List[HeroTrialState]:
        return [s for s in self.states.values() if s.status == TRIAL_STATUS_AVAILABLE]

    def claimable_trials(self) -> List[HeroTrialState]:
        return [s for s in self.states.values() if s.status == TRIAL_STATUS_CLAIMABLE]

    def claimed_trials(self) -> List[HeroTrialState]:
        return [s for s in self.states.values() if s.status == TRIAL_STATUS_CLAIMED]

    def pending_trials(self) -> List[HeroTrialState]:
        return [
            s for s in self.states.values()
            if s.status in (TRIAL_STATUS_AVAILABLE, TRIAL_STATUS_IN_PROGRESS, TRIAL_STATUS_CLAIMABLE)
        ]

    def summary(self) -> Dict[str, Any]:
        return {
            'total': len(self.states),
            'available': len(self.available_trials()),
            'claimable': len(self.claimable_trials()),
            'claimed': len(self.claimed_trials()),
            'pending_heroes': [s.hero_name for s in self.pending_trials()],
            'claimable_heroes': [s.hero_name for s in self.claimable_trials()],
        }

    def to_dict(self) -> dict:
        return {
            'version': 1,
            'trials': {tid: st.to_dict() for tid, st in sorted(self.states.items())},
        }

    @classmethod
    def from_dict(cls, data: Optional[dict]) -> 'HeroTrialTracker':
        if not data:
            return cls()
        raw = data.get('trials') or {}
        return cls({tid: HeroTrialState.from_dict(st) for tid, st in raw.items()})

    @classmethod
    def load(cls, config) -> 'HeroTrialTracker':
        return cls.from_dict(ConfigFile(config, 'hero_trial').load())

    def save(self, config):
        ConfigFile(config, 'hero_trial').save(self.to_dict())


class HeroTrialReward(UI):
    """
    Freebies UI mixin for tracking Hero Trial states and safely claiming ready rewards
    (`领取`) on `page_event` without entering manual trial combat.
    """

    def trial_scan_ocr_texts(
        self,
        texts: Sequence[str],
        tracker: Optional[HeroTrialTracker] = None,
        *,
        event_id: Optional[int] = None,
        now: Optional[int] = None,
    ) -> HeroTrialTracker:
        """
        Sync hero trial reward states from a flat sequence of OCR strings read off a trial tab.
        Associates each recognized hero name with the nearest subsequent status token.
        """
        trk = tracker if tracker is not None else HeroTrialTracker()
        if not trk.states:
            trk.sync_catalog(now=now)

        known_heroes = sorted({st.hero_name for st in trk.states.values() if st.hero_name}, key=len, reverse=True)
        current_hero: Optional[str] = None
        for token in texts:
            clean = (token or '').strip()
            if not clean:
                continue
            matched_hero = next((h for h in known_heroes if h in clean), None)
            if matched_hero is not None:
                current_hero = matched_hero
            status = parse_trial_status_text(clean)
            if status is not None and current_hero is not None:
                trk.update_from_ui(current_hero, clean, event_id=event_id, now=now)
        return trk

    def trial_claim_visible(self, tracker: Optional[HeroTrialTracker] = None) -> int:
        """
        Claim any visible `领取` buttons on the currently opened Hero Trial event tab
        and sync state into `tracker`.
        """
        claimed = 0
        confirm = Timer(1.5, count=2)
        for _ in self.loop(timeout=30):
            if self.handle_reward():
                confirm.clear()
                continue
            if not self.appear(EVENT_CHECK):
                confirm.clear()
                continue
            results = OCR_HERO_TRIAL_CONTENT.detect_and_ocr(self.device.image)
            if tracker is not None:
                self.trial_scan_ocr_texts([r.ocr_text for r in results], tracker=tracker)
            claim_btns = [
                ClickButton((r.center[0] - 30, r.center[1] - 15, r.center[0] + 30, r.center[1] + 15),
                            name=f'TRIAL_CLAIM_{r.center[0]}_{r.center[1]}')
                for r in results
                if r.ocr_text.strip() in variants('领取') + variants('领取奖励')
            ]
            if claim_btns:
                confirm.clear()
                if self.click_interval(claim_btns[0], interval=3):
                    claimed += 1
                continue
            confirm.start()
            if confirm.reached():
                break
        if claimed and tracker is not None:
            for st in tracker.claimable_trials():
                tracker.mark_claimed(st.trial_id)
        logger.attr('HeroTrialClaimed', claimed)
        return claimed
