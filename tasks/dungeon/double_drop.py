"""
Double-drop stamina chest event (event_staminachestup) mapping, priority picker,
and catalog OCR badge detector for DailyDungeon stages.

Data source: AzurPromiliaData tables-3325092/tables/event_staminachestup.json
(64 rows across groupIds 1000..6000).
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, Iterable, NamedTuple, Optional, Sequence, Tuple, Union

from module.ocr.ocr import BoxedResult, Ocr
from tasks.dungeon.keywords import DailyDungeon
from tasks.dungeon.keywords.classes import DailyStage

# Catalog region scanned for double-drop banners / card badges / tab badges
# Excludes top header (title + stamina) so unrelated counters are never read
OCR_DOUBLE_DROP_AREA = (40, 90, 1250, 700)

# Default daily double-drop attempt cap when an event badge does not print a counter
DEFAULT_DOUBLE_DROP_DAILY_CAP = 3

# Badge text markers on the dungeon catalog
# 今日剩余双倍次数：, JP 本日の残り2倍回数：
_DOUBLE_DROP_MARKERS = ('双倍', '2倍掉落', '倍掉落', '双倍掉落', '双倍次数', 'DROPUP', '残り2倍')
_REMAINING_MARKERS = ('剩余次数', '双倍剩余', '今日剩余', '残り2倍')


@dataclass(frozen=True)
class DoubleDropGroup:
    """One event_staminachestup groupId mapped to DailyDungeon stages."""
    group_id: int
    name: str
    tab: int
    stages: Tuple[str, ...]
    event_dungeon_ids: Tuple[int, ...]
    drop_up_ids: Tuple[int, ...]


class DoubleDropPick(NamedTuple):
    """Priority pick returned by pick_double_drop_stage()."""
    stage: DailyDungeon
    remaining: int
    group_id: int


@dataclass(frozen=True)
class DoubleDropBadge:
    """OCR detection result for double-drop markers on the dungeon catalog."""
    active: bool
    remaining: Optional[int] = None
    total: Optional[int] = None
    text: str = ''
    area: Optional[Tuple[int, int, int, int]] = None


# Self-contained mapping of all 64 rows of event_staminachestup.json (groupIds 1000..6000)
DOUBLE_DROP_GROUPS: Dict[int, DoubleDropGroup] = {
    1000: DoubleDropGroup(
        group_id=1000,
        name='基础材料-尤尼',
        tab=1,
        stages=('DailyDungeon_101',),
        event_dungeon_ids=(3000, 3001, 3002, 3003, 3004),
        drop_up_ids=(10101, 10102, 10103, 10104, 10105),
    ),
    2000: DoubleDropGroup(
        group_id=2000,
        name='基础材料-经验',
        tab=1,
        stages=('DailyDungeon_102',),
        event_dungeon_ids=(3010, 3011, 3012, 3013, 3014),
        drop_up_ids=(10201, 10202, 10203, 10204, 10205),
    ),
    3000: DoubleDropGroup(
        group_id=3000,
        name='基础材料-强化',
        tab=1,
        stages=('DailyDungeon_103',),
        event_dungeon_ids=(3020, 3021, 3022, 3023, 3024),
        drop_up_ids=(10301, 10302, 10303, 10304, 10305),
    ),
    4000: DoubleDropGroup(
        group_id=4000,
        name='首领挑战',
        tab=2,
        stages=(
            'DailyDungeon_201',
            'DailyDungeon_202',
            'DailyDungeon_203',
            'DailyDungeon_204',
            'DailyDungeon_205',
            'DailyDungeon_206',
            'DailyDungeon_207',
        ),
        event_dungeon_ids=(
            3100, 3101, 3102, 3103, 3104, 3105,
            3120, 3121, 3122, 3123, 3124, 3125,
            3140, 3141, 3142, 3143, 3144, 3145,
        ),
        drop_up_ids=(
            11101, 11102, 11103, 11104, 11105, 11106,
            11201, 11202, 11203, 11204, 11205, 11206,
            11301, 11302, 11303, 11304, 11305, 11306,
        ),
    ),
    5000: DoubleDropGroup(
        group_id=5000,
        name='武备获取',
        tab=3,
        stages=(
            'DailyDungeon_301',
            'DailyDungeon_302',
            'DailyDungeon_303',
            'DailyDungeon_304',
            'DailyDungeon_305',
            'DailyDungeon_306',
            'DailyDungeon_307',
            'DailyDungeon_308',
            'DailyDungeon_309',
            'DailyDungeon_310',
        ),
        event_dungeon_ids=(
            3200, 3201, 3202, 3203, 3204,
            3210, 3211, 3212, 3213, 3214,
            3220, 3221, 3222, 3223, 3224,
            3230, 3231, 3232, 3233, 3234,
            3240, 3241, 3242, 3243, 3244,
        ),
        drop_up_ids=(
            12101, 12102, 12103, 12104, 12105,
            12201, 12202, 12203, 12204, 12205,
            12301, 12302, 12303, 12304, 12305,
            12401, 12402, 12403, 12404, 12405,
            12501, 12502, 12503, 12504, 12505,
        ),
    ),
    6000: DoubleDropGroup(
        group_id=6000,
        name='基础材料-综合',
        tab=1,
        stages=('DailyDungeon_101', 'DailyDungeon_102', 'DailyDungeon_103'),
        event_dungeon_ids=(3300, 3301, 3302, 3303, 3304, 3305),
        drop_up_ids=(10101, 10102, 10103, 10104, 10105, 10105),
    ),
}

StageRef = Union[DailyDungeon, DailyStage, str, int]
GroupRef = Union[int, DoubleDropGroup]


def _resolve_daily_dungeon(stage: StageRef) -> Optional[DailyDungeon]:
    """Resolve a DailyDungeon from a keyword object, keyword name, CN name, or id."""
    if isinstance(stage, DailyDungeon):
        return stage
    if isinstance(stage, DailyStage):
        for dd in DailyDungeon.all():
            if any(s.stage_id == stage.stage_id for s in dd.stages):
                return dd
        return None
    if isinstance(stage, int):
        for dd in DailyDungeon.all():
            if dd.id == stage:
                return dd
            if any(s.stage_id == stage or s.dungeon_id == stage for s in dd.stages):
                return dd
        return None
    if isinstance(stage, str):
        for dd in DailyDungeon.all():
            if dd.name == stage or dd.cn == stage:
                return dd
    return None


def _normalize_groups(active_groups: Optional[Iterable[GroupRef]]) -> Tuple[DoubleDropGroup, ...]:
    """Normalize active group IDs or DoubleDropGroup objects into ordered DoubleDropGroups."""
    if active_groups is None:
        return tuple(DOUBLE_DROP_GROUPS.values())
    out = []
    seen = set()
    for item in active_groups:
        if isinstance(item, DoubleDropGroup):
            gid = item.group_id
            grp = item
        else:
            gid = int(item)
            grp = DOUBLE_DROP_GROUPS.get(gid)
        if grp is not None and gid not in seen:
            seen.add(gid)
            out.append(grp)
    return tuple(out)


def _group_matches_stage(group: DoubleDropGroup, stage: StageRef, resolved: Optional[DailyDungeon]) -> bool:
    if resolved is not None and resolved.name in group.stages:
        return True
    if isinstance(stage, DailyStage):
        return stage.dungeon_id in group.event_dungeon_ids or stage.stage_id in group.drop_up_ids
    if isinstance(stage, int):
        return stage in group.event_dungeon_ids or stage in group.drop_up_ids
    return False


def double_drop_groups_for_stage(stage: StageRef) -> Tuple[int, ...]:
    """
    Return all event_staminachestup groupIds that apply to `stage`.
    """
    resolved = _resolve_daily_dungeon(stage)
    return tuple(
        grp.group_id
        for grp in DOUBLE_DROP_GROUPS.values()
        if _group_matches_stage(grp, stage, resolved)
    )


def stage_supports_double_drop(
    stage: StageRef,
    active_groups: Optional[Iterable[GroupRef]] = None,
) -> bool:
    """
    Check whether a DailyDungeon stage (or event dungeonID / stage_id) supports double drop,
    either across all defined event groups (when `active_groups` is None) or within `active_groups`.
    """
    groups = _normalize_groups(active_groups)
    if not groups:
        return False
    resolved = _resolve_daily_dungeon(stage)
    return any(_group_matches_stage(grp, stage, resolved) for grp in groups)


def pick_double_drop_stage(
    active_groups: Iterable[GroupRef],
    available_stages: Sequence[StageRef],
    daily_used: int = 0,
    daily_cap: int = DEFAULT_DOUBLE_DROP_DAILY_CAP,
) -> Optional[DoubleDropPick]:
    """
    Choose the highest-priority available stage covered by an active double-drop event group.
    Preserves caller ordering of `available_stages` (so a preferred/planned stage wins ties).

    Args:
        active_groups: Active event_staminachestup group IDs (e.g. [1000, 2000])
        available_stages: Unlocked/candidate DailyDungeon objects or names in priority order
        daily_used: Double-drop claims already spent today
        daily_cap: Daily double-drop attempt cap (default 3)

    Returns:
        DoubleDropPick | None: Picked (stage, remaining, group_id), or None if cap exhausted or no match
    """
    remaining = int(daily_cap) - max(int(daily_used), 0)
    if remaining <= 0:
        return None
    groups = _normalize_groups(active_groups)
    if not groups or not available_stages:
        return None

    for candidate in available_stages:
        resolved = _resolve_daily_dungeon(candidate)
        if resolved is None:
            continue
        for grp in groups:
            if resolved.name in grp.stages:
                return DoubleDropPick(stage=resolved, remaining=remaining, group_id=grp.group_id)
    return None


def parse_double_drop_texts(items: Sequence[Union[BoxedResult, str]]) -> DoubleDropBadge:
    """
    Parse OCR results (BoxedResult or raw strings) from the dungeon catalog for double-drop badges
    such as '双倍掉落', '双倍', or '双倍剩余次数 3/3'.

    Returns:
        DoubleDropBadge: active=True when a double-drop marker is present and remaining != 0
    """
    found_marker = False
    remaining = None
    total = None
    matched_texts = []
    matched_area = None

    for item in items:
        if isinstance(item, BoxedResult):
            raw = item.ocr_text
            box = item.box
        else:
            raw = str(item)
            box = None
        cleaned = raw.replace(' ', '').replace('：', ':')
        upper = cleaned.upper()

        has_double = any(marker in upper for marker in _DOUBLE_DROP_MARKERS)
        has_remain = any(marker in cleaned for marker in _REMAINING_MARKERS)
        if not (has_double or has_remain):
            continue

        found_marker = True
        matched_texts.append(raw.strip())
        if matched_area is None and box is not None:
            matched_area = box

        counter = re.search(r'(\d+)\s*/\s*(\d+)', cleaned)
        if counter:
            rem_val, tot_val = int(counter.group(1)), int(counter.group(2))
            if tot_val > 0 and rem_val <= tot_val:
                remaining = rem_val
                total = tot_val
                continue
        if has_remain:
            single = re.search(r'(?:剩余次数|双倍剩余|今日剩余|残り2倍)\D*(\d+)', cleaned)
            if single:
                remaining = int(single.group(1))

    if not found_marker:
        return DoubleDropBadge(active=False)

    # A 0/N remaining counter explicitly indicates today's double-drop bonus is exhausted
    active = remaining is None or remaining > 0
    return DoubleDropBadge(
        active=active,
        remaining=remaining,
        total=total,
        text=' '.join(matched_texts),
        area=matched_area,
    )


def detect_double_drop_badge(
    image,
    area: Tuple[int, int, int, int] = OCR_DOUBLE_DROP_AREA,
) -> DoubleDropBadge:
    """
    Detect a '双倍' / '剩余次数' double-drop event badge on a dungeon catalog screenshot via OCR.

    Args:
        image (np.ndarray): RGB screenshot of page_dungeon_daily
        area (tuple[int, int, int, int]): Region to scan (defaults to OCR_DOUBLE_DROP_AREA)

    Returns:
        DoubleDropBadge:
    """
    results = Ocr(area, name='DoubleDropBadge').detect_and_ocr(image)
    return parse_double_drop_texts(results)
