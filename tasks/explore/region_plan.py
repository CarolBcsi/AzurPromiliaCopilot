"""
Intelligent, observable, and user-specifiable sub-region decision engine for open-world exploration & chests.

Responsibilities:
1. User-Specifiable Scope (`RegionMode = 'auto' | 'custom'`, `Regions` filter-order):
   - Supports all 9 open-world sub-regions (`倚风林地`, `雾叶密林`, `缘岩山地`, `狼嚎平原`, `迹影崖谷`,
     `丰饶谷地`, `融冬湖`, `迷迹森林`, `终战之痕`) plus `夏露露村` (`MapPlane_200000`).
2. Intelligent Prioritization (`RegionMode = 'auto'`):
   - Persists authoritative per-subregion counts read from the in-game `探索度` panel (`explore_panel.json`).
   - Automatically skips 100%-completed sub-regions & categories before flying a single metre.
   - Ranks incomplete sub-regions by fewest remaining items & highest official completion % ("收口优先") so
     regional `山谷秘藏 / 城邦秘藏` reward tiers unlock as early as possible, sorting route legs by sub-region.
3. Full Observability:
   - Emits structured `[ExploreRegionPlan]` / `[ChestRegionPlan]` decision logs explaining why each sub-region
     was prioritized or skipped.
   - Synchronizes all 8 Overview Dashboard cards (`ExploreOverall`, `ExploreChest`, `ExploreFacility`,
     `ExploreBoss`, `ExploreAstraxiom`, `ExploreWumi`, `ExploreScenic`, `ExplorePuzzle`) using authoritative
     in-game `探索度` totals whenever available.
"""
from __future__ import annotations

import time
from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from alasio.base.timer import getnow
from alasio.logger import logger

from module.config.config_file import ConfigFile
from tasks.map.keywords import MapPlane, MapRegion
from tasks.map.route.extra import (
    boss_chest_targets,
    boss_targets,
    facility_targets,
    scenic_targets,
    story_object_ids,
)
from tasks.map.route.target import select_targets

PUZZLE_KINDS = ('kibo_puzzle', 'spirit_puzzle', 'creature_puzzle')

ALL_REGION_TOKENS: Tuple[str, ...] = (
    'MapRegion_100001',
    'MapRegion_100002',
    'MapRegion_100003',
    'MapRegion_100004',
    'MapRegion_100005',
    'MapRegion_101001',
    'MapRegion_101002',
    'MapRegion_101003',
    'MapRegion_101004',
    'MapPlane_200000',
)

CATEGORY_CN: Dict[str, str] = {
    'astraxiom': '星律',
    'wumi': '乌咪',
    'readable': '书籍',
    'scenic': '拍照',
    'facility': '设施',
    'boss': '强敌',
    'puzzle': '解谜',
    'kibo_egg': '奇波蛋',
    'chest': '宝箱',
    'minigame': '挑战',
}


def canonical_category(kind: str) -> str:
    if kind in PUZZLE_KINDS:
        return 'puzzle'
    return kind


def plane_subregions(plane: int) -> List[Tuple[int, str]]:
    """Return ordered `(region_id, region_cn)` pairs belonging to `plane` (`region_id=0` for `200000`)."""
    pid = MapPlane.find(plane).id
    if pid == 200000:
        return [(0, MapPlane.find(200000).cn)]
    regs = sorted(
        (r for r in MapRegion.instances.values() if r.plane_id == pid),
        key=lambda r: r.id,
    )
    return [(r.id, r.cn) for r in regs]


def parse_region_tokens(tokens: Optional[Iterable]) -> List[Tuple[int, int, str]]:
    """
    Parse user-configured region tokens (e.g. `'MapRegion_100001'`, `'MapPlane_200000'`, `'倚风林地'`, `100001`)
    into deduplicated `(plane_id, region_id, display_cn)` tuples preserving caller order.
    """
    if tokens is None:
        return []
    if isinstance(tokens, str):
        raw_items = [t.strip() for t in tokens.replace('>', ',').split(',') if t.strip()]
    else:
        raw_items = list(tokens)

    out: List[Tuple[int, int, str]] = []
    seen: set[Tuple[int, int]] = set()
    for item in raw_items:
        if item is None:
            continue
        if isinstance(item, MapRegion):
            entry = (item.plane_id, item.id, item.cn)
        elif isinstance(item, MapPlane):
            if item.id == 200000:
                entry = (200000, 0, item.cn)
            else:
                for rid, rcn in plane_subregions(item.id):
                    if (item.id, rid) not in seen:
                        seen.add((item.id, rid))
                        out.append((item.id, rid, rcn))
                continue
        else:
            s = str(item).strip()
            if not s:
                continue
            entry = None
            if s == 'MapPlane_200000' or s == '200000' or s == '夏露露村':
                entry = (200000, 0, '夏露露村')
            elif s.startswith('MapRegion_') and s[10:].isdigit():
                reg = MapRegion.instances.get(int(s[10:]))
                if reg is not None:
                    entry = (reg.plane_id, reg.id, reg.cn)
            elif s.isdigit():
                val = int(s)
                reg = MapRegion.instances.get(val)
                if reg is not None:
                    entry = (reg.plane_id, reg.id, reg.cn)
            else:
                for reg in MapRegion.instances.values():
                    if s == reg.cn or reg.cn in s:
                        entry = (reg.plane_id, reg.id, reg.cn)
                        break
            if entry is None:
                logger.warning(f'ExploreRegionPlan: ignoring unknown region token {item!r}')
                continue
        key = (entry[0], entry[1])
        if key not in seen:
            seen.add(key)
            out.append(entry)
    return out


def resolve_active_planes(
    configured_planes: Iterable,
    region_mode: str = 'auto',
    configured_regions: Optional[Iterable] = None,
    allowed_planes: Sequence[int] = (100000, 101000, 200000),
) -> List[int]:
    """
    Determine ordered `plane_id`s to visit:
    - In `'custom'` mode (when `configured_regions` is non-empty): derives plane order directly from the
      user's specified sub-regions so selecting `弗利斯城邦 · 融冬湖` goes straight to `101000` without
      detouring through `100000`.
    - In `'auto'` mode: follows `configured_planes`, skipping any plane whose sub-regions were all unchecked
      in `configured_regions`.
    """
    parsed_regs = parse_region_tokens(configured_regions)
    reg_planes: List[int] = []
    for pid, _rid, _cn in parsed_regs:
        if pid in allowed_planes and pid not in reg_planes:
            reg_planes.append(pid)

    if str(region_mode or 'auto').lower() == 'custom' and reg_planes:
        return reg_planes

    out: List[int] = []
    for p in configured_planes or allowed_planes:
        pid = MapPlane.find(p).id
        if pid not in allowed_planes or pid in out:
            continue
        if parsed_regs and pid not in reg_planes:
            continue
        out.append(pid)
    return out


def filter_targets_by_regions(
    plane: int,
    targets: Iterable,
    region_mode: str = 'auto',
    configured_regions: Optional[Iterable] = None,
) -> list:
    """
    Filter `targets` on `plane` according to `region_mode` and `configured_regions`.
    When all sub-regions of `plane` are enabled in `'auto'` mode, keeps all targets on `plane`
    (including any boundary target with `region == 0`); when narrowed or in `'custom'` mode,
    keeps strictly targets belonging to the selected sub-regions.
    """
    items = list(targets)
    if configured_regions is None:
        return items
    parsed = parse_region_tokens(configured_regions)
    if not parsed:
        return [] if str(region_mode or 'auto').lower() == 'custom' else items

    pid = MapPlane.find(plane).id
    allowed_rids = {rid for p, rid, _cn in parsed if p == pid}
    if not allowed_rids:
        return []
    if pid == 200000:
        return items if 0 in allowed_rids else []

    all_plane_rids = {rid for rid, _cn in plane_subregions(pid)}
    is_custom = str(region_mode or 'auto').lower() == 'custom'
    if not is_custom and all_plane_rids.issubset(allowed_rids):
        return items
    return [t for t in items if int(getattr(t, 'region', 0) or 0) in allowed_rids]


class ExplorePanelStore:
    """
    Persistent store (`config/<name>.explore_panel.json`) for official in-game `探索度` sub-region snapshots.
    """

    def __init__(self, file: ConfigFile):
        self.file = file
        data = file.load()
        self.planes: Dict[str, dict] = data.get('planes', {}) if isinstance(data, dict) else {}

    @classmethod
    def for_config(cls, config_or_name) -> Optional['ExplorePanelStore']:
        if config_or_name is None:
            return None
        if isinstance(config_or_name, str):
            name = config_or_name
        else:
            if getattr(config_or_name, 'is_template_config', False):
                return None
            name = getattr(config_or_name, 'config_name', None)
        if not name:
            return None
        return cls(ConfigFile(name, 'explore_panel'))

    def save(self) -> None:
        self.file.save({'planes': self.planes})

    def save_plane_stats(self, plane: int, stats_list: Iterable, explore_lv: Optional[int] = None) -> None:
        pid = str(MapPlane.find(plane).id)
        reg_map: Dict[str, dict] = {}
        prev_regs = self.planes.get(pid, {}).get('regions', {})
        if isinstance(prev_regs, dict):
            reg_map.update(prev_regs)
        for st in stats_list or ():
            rid = getattr(st, 'region_id', None)
            if rid is None:
                continue
            entry = {
                'region_id': int(rid),
                'region_cn': str(getattr(st, 'region_cn', '') or ''),
                'percent': getattr(st, 'percent', None),
            }
            for key in (
                'puzzle', 'challenge', 'wumi', 'astraxiom',
                'kibo_catch', 'teleports', 'facilities', 'bosses', 'scenic',
            ):
                pair = getattr(st, key, None)
                entry[key] = [int(pair[0]), int(pair[1])] if pair is not None else None
            reg_map[str(int(rid))] = entry
        if not reg_map:
            return
        self.planes[pid] = {
            'updated_at': round(time.time(), 1),
            'explore_lv': explore_lv if explore_lv is not None else self.planes.get(pid, {}).get('explore_lv'),
            'regions': reg_map,
        }
        self.save()

    def plane_age(self, plane: int) -> Optional[float]:
        pid = str(MapPlane.find(plane).id)
        ts = self.planes.get(pid, {}).get('updated_at')
        if not isinstance(ts, (int, float)) or ts <= 0:
            return None
        return max(0.0, time.time() - float(ts))

    def has_plane(self, plane: int) -> bool:
        pid = str(MapPlane.find(plane).id)
        regs = self.planes.get(pid, {}).get('regions')
        return bool(isinstance(regs, dict) and regs)

    def region_dict(self, region_id: int) -> Optional[dict]:
        key = str(int(region_id))
        for pdata in self.planes.values():
            regs = pdata.get('regions', {})
            if isinstance(regs, dict) and key in regs:
                return regs[key]
        return None

    def plane_official_totals(self, plane: int) -> Dict[str, Tuple[int, int]]:
        """
        Sum authoritative `(done, total)` per category across all audited sub-regions of `plane`.
        Only returns categories where every expected sub-region of `plane` reported a valid ratio.
        """
        pid = MapPlane.find(plane).id
        expected = [rid for rid, _cn in plane_subregions(pid) if rid > 0]
        if not expected:
            return {}
        regs = self.planes.get(str(pid), {}).get('regions', {})
        if not isinstance(regs, dict) or any(str(rid) not in regs for rid in expected):
            return {}

        mapping = (
            ('astraxiom', 'astraxiom'),
            ('wumi', 'wumi'),
            ('scenic', 'scenic'),
            ('puzzle', 'puzzle'),
            ('facility', 'facilities'),
            ('boss', 'bosses'),
            ('challenge', 'challenge'),
        )
        out: Dict[str, Tuple[int, int]] = {}
        for cat, field_name in mapping:
            d_sum = 0
            t_sum = 0
            valid_any = False
            for rid in expected:
                pair = regs[str(rid)].get(field_name)
                if isinstance(pair, (list, tuple)) and len(pair) == 2 and int(pair[1]) > 0:
                    d_sum += int(pair[0])
                    t_sum += int(pair[1])
                    valid_any = True
            if valid_any and t_sum > 0:
                out[cat] = (d_sum, t_sum)
        return out

    def plane_average_percent(self, plane: int) -> Optional[int]:
        pid = MapPlane.find(plane).id
        regs = self.planes.get(str(pid), {}).get('regions', {})
        if not isinstance(regs, dict) or not regs:
            return None
        pcts = [int(r['percent']) for r in regs.values() if isinstance(r.get('percent'), (int, float))]
        return round(sum(pcts) / len(pcts)) if pcts else None


@dataclass(frozen=True)
class RegionDecision:
    plane: int
    region_id: int
    region_cn: str
    status: str  # 'selected' | 'done_100' | 'excluded'
    open_count: int = 0
    official_pct: Optional[int] = None
    by_category: Dict[str, int] = field(default_factory=dict)
    reason: str = ''

    def format_breakdown(self) -> str:
        if not self.by_category:
            return '0项'
        parts = [f'{CATEGORY_CN.get(k, k)}{v}' for k, v in self.by_category.items() if v > 0]
        return ' / '.join(parts) if parts else '0项'


def _distinct_open_count(targets: list) -> Tuple[int, Dict[str, int]]:
    by_cat: Dict[str, int] = {}
    fac_groups: set = set()
    for t in targets:
        cat = canonical_category(getattr(t, 'kind', ''))
        if cat == 'facility':
            gkey = getattr(t, 'ref', 0) or getattr(t, 'key', id(t))
            if gkey not in fac_groups:
                fac_groups.add(gkey)
                by_cat[cat] = by_cat.get(cat, 0) + 1
        else:
            by_cat[cat] = by_cat.get(cat, 0) + 1
    return sum(by_cat.values()), by_cat


def build_region_plan(
    plane: int,
    targets: Iterable,
    panel_store: Optional[ExplorePanelStore] = None,
    region_mode: str = 'auto',
    configured_regions: Optional[Iterable] = None,
) -> List[RegionDecision]:
    """
    Build an ordered, explainable sub-region execution plan for `plane`:
    - `'custom'` mode: strictly follows the user's configured `Regions` order.
    - `'auto'` mode: skips 100%-done sub-regions and ranks active sub-regions by
      `(open_count ASC, -(official_pct or 0), region_id ASC)` ("收口优先") so nearly-complete
      sub-regions reach 100% and unlock regional treasury chests first.
    """
    pid = MapPlane.find(plane).id
    all_items = list(targets)
    mode = str(region_mode or 'auto').lower()
    parsed = parse_region_tokens(configured_regions)
    subregs = plane_subregions(pid)
    all_rids = {rid for rid, _cn in subregs}

    if configured_regions is None:
        ordered_allowed = [rid for rid, _cn in subregs]
    else:
        ordered_allowed = [rid for p, rid, _cn in parsed if p == pid]
        if not ordered_allowed and mode != 'custom' and not parsed:
            ordered_allowed = [rid for rid, _cn in subregs]
    allowed_set = set(ordered_allowed)

    grouped: Dict[int, list] = {rid: [] for rid, _cn in subregs}
    unassigned: list = []
    for t in all_items:
        rid = int(getattr(t, 'region', 0) or 0)
        if pid == 200000:
            grouped[0].append(t)
        elif rid in grouped:
            grouped[rid].append(t)
        else:
            unassigned.append(t)

    # Attach any border target with region==0 to the first allowed sub-region when full-plane auto is active
    if unassigned and mode != 'custom' and all_rids.issubset(allowed_set) and subregs:
        grouped[subregs[0][0]].extend(unassigned)

    selected: List[RegionDecision] = []
    skipped: List[RegionDecision] = []
    cn_map = dict(subregs)

    for rid, rcn in subregs:
        rdict = panel_store.region_dict(rid) if (panel_store is not None and rid > 0) else None
        pct = int(rdict['percent']) if (rdict and isinstance(rdict.get('percent'), (int, float))) else None
        if rid not in allowed_set:
            skipped.append(RegionDecision(
                plane=pid,
                region_id=rid,
                region_cn=rcn,
                status='excluded',
                open_count=0,
                official_pct=pct,
                reason='未在指定区域列表中',
            ))
            continue
        open_n, by_cat = _distinct_open_count(grouped.get(rid, []))
        if open_n <= 0:
            skipped.append(RegionDecision(
                plane=pid,
                region_id=rid,
                region_cn=rcn,
                status='done_100',
                open_count=0,
                official_pct=pct,
                reason='所选类别已全部完成',
            ))
            continue
        selected.append(RegionDecision(
            plane=pid,
            region_id=rid,
            region_cn=rcn,
            status='selected',
            open_count=open_n,
            official_pct=pct,
            by_category=by_cat,
        ))

    if mode == 'custom':
        rank_map = {rid: idx for idx, rid in enumerate(ordered_allowed)}
        selected.sort(key=lambda d: rank_map.get(d.region_id, 999))
        selected = [
            RegionDecision(
                plane=d.plane,
                region_id=d.region_id,
                region_cn=d.region_cn or cn_map.get(d.region_id, ''),
                status='selected',
                open_count=d.open_count,
                official_pct=d.official_pct,
                by_category=d.by_category,
                reason=f'用户指定顺位 #{i + 1}',
            )
            for i, d in enumerate(selected)
        ]
    else:
        selected.sort(
            key=lambda d: (d.open_count, -(d.official_pct if d.official_pct is not None else -1), d.region_id)
        )
        selected = [
            RegionDecision(
                plane=d.plane,
                region_id=d.region_id,
                region_cn=d.region_cn,
                status='selected',
                open_count=d.open_count,
                official_pct=d.official_pct,
                by_category=d.by_category,
                reason=(
                    f'智能收口优先 (探索度{d.official_pct}% · 待收最少)'
                    if i == 0 and d.official_pct is not None
                    else ('智能收口优先 (待收最少)' if i == 0 else '按缺口梯度推进')
                ),
            )
            for i, d in enumerate(selected)
        ]

    return selected + skipped


def log_region_plan(
    task_label: str,
    plane: int,
    decisions: Sequence[RegionDecision],
    region_mode: str = 'auto',
) -> None:
    """Emit a concise, player-readable sub-region decision summary to the task log."""
    plane_cn = MapPlane.find(plane).cn
    active = [d for d in decisions if d.status == 'selected']
    done_regs = [d.region_cn for d in decisions if d.status == 'done_100']
    excl_regs = [d.region_cn for d in decisions if d.status == 'excluded']
    mode_cn = '指定子区域' if str(region_mode or 'auto').lower() == 'custom' else '智能规划'

    if active:
        chain = ' -> '.join(
            f'{d.region_cn}({d.official_pct}% 剩{d.open_count})' if d.official_pct is not None
            else f'{d.region_cn}(剩{d.open_count})'
            for d in active
        )
    else:
        chain = '无待收项'
    logger.attr(f'{task_label}Plan', f'{plane_cn} [{mode_cn}]: {chain}')
    for idx, d in enumerate(active, 1):
        pct_str = f'{d.official_pct}%' if d.official_pct is not None else '未读面板'
        logger.info(
            f'  #{idx} {plane_cn}·{d.region_cn} ({pct_str}): 待收 {d.open_count} 项 '
            f'[{d.format_breakdown()}] — {d.reason}'
        )
    if done_regs:
        logger.info(f'  跳过已完成/无待收项子区域: {", ".join(done_regs)}')
    if excl_regs:
        logger.info(f'  跳过未勾选子区域: {", ".join(excl_regs)}')


def group_targets_by_decisions(
    plane: int,
    targets: Iterable,
    decisions: Sequence[RegionDecision],
) -> List[Tuple[Optional[RegionDecision], list]]:
    """
    Partition `targets` into ordered `(decision, bucket_targets)` pairs strictly following
    selected `RegionDecision`s (`#1 -> #2 -> ...`).

    Planning routes per sub-region bucket prevents greedy TSP chaining from crossing sub-region
    borders (e.g. wandering from an 8-item收口 region into an adjacent 46-item region mid-leg).
    Any unassigned boundary/synthetic target (`region == 0` on multi-region planes) attaches to
    the first selected sub-region bucket so zero targets are dropped.
    """
    items = list(targets)
    if not items:
        return []
    pid = MapPlane.find(plane).id
    selected = [d for d in decisions if d.status == 'selected']
    if not selected:
        return [(None, items)]
    if pid == 200000:
        return [(selected[0], items)]

    buckets: Dict[int, list] = {d.region_id: [] for d in selected}
    unassigned: list = []
    for t in items:
        rid = int(getattr(t, 'region', 0) or 0)
        if rid in buckets:
            buckets[rid].append(t)
        else:
            unassigned.append(t)
    if unassigned:
        buckets[selected[0].region_id].extend(unassigned)

    return [(d, buckets[d.region_id]) for d in selected if buckets.get(d.region_id)]


def sort_legs_by_region_plan(
    legs: Iterable,
    decisions: Sequence[RegionDecision],
    leg_score_fn: Callable[[object], float],
) -> list:
    """
    Order `RouteLeg`s so sub-regions execute in `decisions` priority order (`#1 -> #2 -> ...`),
    breaking ties within the same sub-region by `leg_score_fn(leg)` descending.
    """
    rank_map = {
        d.region_id: idx
        for idx, d in enumerate(d for d in decisions if d.status == 'selected')
    }
    if not rank_map:
        return sorted(legs, key=leg_score_fn, reverse=True)

    def _leg_key(leg):
        rids = [int(getattr(t, 'region', 0) or 0) for t in getattr(leg, 'targets', ()) or ()]
        ranks = [rank_map[r] for r in rids if r in rank_map]
        best_rank = min(ranks) if ranks else len(rank_map)
        return (best_rank, -float(leg_score_fn(leg)))

    return sorted(legs, key=_leg_key)


def active_focus_text(plane: int, decisions: Sequence[RegionDecision]) -> str:
    """Build live Overview Dashboard subtitle for the currently executing plane & top sub-region."""
    plane_cn = MapPlane.find(plane).cn
    active = [d for d in decisions if d.status == 'selected']
    if not active:
        return f'{plane_cn}: 所选探索项已完成'
    top = active[0]
    pct = f'{top.official_pct}% ' if top.official_pct is not None else ''
    if len(active) > 1:
        return f'进行中: {top.region_cn}({pct}剩{top.open_count}项) → {active[1].region_cn}'
    return f'进行中: {top.region_cn}({pct}剩{top.open_count}项)'


def sync_explore_dashboard(
    config,
    record,
    panel_store: Optional[ExplorePanelStore] = None,
    focus_text: str = '',
) -> Dict[str, Tuple[int, int]]:
    """
    Synchronize all 8 Overview Dashboard exploration cards (`ExploreOverall`, `ExploreChest`,
    `ExploreFacility`, `ExploreBoss`, `ExploreAstraxiom`, `ExploreWumi`, `ExploreScenic`, `ExplorePuzzle`).
    Uses authoritative official `探索度` sums from `panel_store` on audited planes (`100000`, `101000`)
    and non-story `RouteRecord` progress elsewhere so Dashboard metrics match the game 1-for-1.
    """
    if panel_store is None and config is not None:
        panel_store = ExplorePanelStore.for_config(config)

    totals: Dict[str, List[int]] = {
        'astraxiom': [0, 0],
        'wumi': [0, 0],
        'scenic': [0, 0],
        'puzzle': [0, 0],
        'facility': [0, 0],
        'boss': [0, 0],
        'chest': [0, 0],
        'challenge': [0, 0],
    }

    for pid in (100000, 101000, 200000):
        story_ids = story_object_ids(pid)
        official = (
            panel_store.plane_official_totals(pid)
            if (panel_store is not None and pid in (100000, 101000))
            else {}
        )

        # 1. One-time non-story field chests + defeated-boss golden chests (83 + 27 = 110 total, or 83 field chests)
        field_chests = [t for t in select_targets(pid, categories=['chest']) if t.object_id not in story_ids]
        if field_chests:
            totals['chest'][0] += record.summary(field_chests)['known'] if record is not None else 0
            totals['chest'][1] += len(field_chests)

        # 2. Categories tracked by official 探索度 on 100000 & 101000 (plus village 200000 via RouteRecord)
        for cat in ('astraxiom', 'wumi'):
            if cat in official:
                totals[cat][0] += official[cat][0]
                totals[cat][1] += official[cat][1]
            else:
                ts = [t for t in select_targets(pid, categories=[cat]) if t.object_id not in story_ids]
                if ts:
                    totals[cat][0] += record.summary(ts)['known'] if record is not None else 0
                    totals[cat][1] += len(ts)

        if 'scenic' in official:
            totals['scenic'][0] += official['scenic'][0]
            totals['scenic'][1] += official['scenic'][1]
        else:
            sc = scenic_targets(pid)
            if sc:
                totals['scenic'][0] += record.summary(sc)['known'] if record is not None else 0
                totals['scenic'][1] += len(sc)

        if 'puzzle' in official:
            totals['puzzle'][0] += official['puzzle'][0]
            totals['puzzle'][1] += official['puzzle'][1]
        else:
            pz = [t for t in select_targets(pid, categories=list(PUZZLE_KINDS)) if t.object_id not in story_ids]
            if pz:
                totals['puzzle'][0] += record.summary(pz)['known'] if record is not None else 0
                totals['puzzle'][1] += len(pz)

        if 'facility' in official:
            totals['facility'][0] += official['facility'][0]
            totals['facility'][1] += official['facility'][1]
        elif pid in (100000, 101000):
            facs = facility_targets(pid)
            if facs:
                groups = {t.ref or t.key for t in facs}
                done_groups = {
                    (t.ref or t.key) for t in facs
                    if record is not None and not record.available(t)
                }
                totals['facility'][0] += min(len(done_groups), len(groups))
                totals['facility'][1] += len(groups)

        if 'boss' in official:
            totals['boss'][0] += official['boss'][0]
            totals['boss'][1] += official['boss'][1]
        elif pid in (100000, 101000):
            bs = boss_targets(pid)
            if bs:
                totals['boss'][0] += record.summary(bs)['known'] if record is not None else 0
                totals['boss'][1] += len(bs)

        if 'challenge' in official:
            totals['challenge'][0] += official['challenge'][0]
            totals['challenge'][1] += official['challenge'][1]
        elif pid in (100000, 101000):
            from tasks.explore.minigames.data import minigame_targets
            mgs = minigame_targets(pid)
            if mgs:
                totals['challenge'][0] += record.summary(mgs)['known'] if record is not None else 0
                totals['challenge'][1] += len(mgs)

        # Include any opened boss first-kill golden chests into chest visibility only when tracked separately
        _ = boss_chest_targets

    if config is not None:
        for cat, attr in (
            ('astraxiom', 'ExploreAstraxiom'),
            ('wumi', 'ExploreWumi'),
            ('scenic', 'ExploreScenic'),
            ('puzzle', 'ExplorePuzzle'),
            ('facility', 'ExploreFacility'),
            ('boss', 'ExploreBoss'),
            ('chest', 'ExploreChest'),
            ('challenge', 'ExploreChallenge'),
        ):
            card = getattr(config, attr, None)
            if card is not None and hasattr(card, 'set'):
                card.set(totals[cat][0], totals[cat][1])

        overall_card = getattr(config, 'ExploreOverall', None)
        if overall_card is not None:
            sum_done = sum(v[0] for v in totals.values())
            sum_tot = sum(v[1] for v in totals.values())
            prog = round(100 * sum_done / sum_tot) if sum_tot > 0 else 0
            eta = focus_text
            if not eta:
                p100 = panel_store.plane_average_percent(100000) if panel_store is not None else None
                p101 = panel_store.plane_average_percent(101000) if panel_store is not None else None
                if p100 is not None and p101 is not None:
                    eta = f'新芽均 {p100}% · 弗利斯均 {p101}%'
                elif p100 is not None:
                    eta = f'新芽山谷均 {p100}%'
                elif sum_done >= sum_tot > 0:
                    eta = '核心探索项与宝箱已全清'
                else:
                    eta = f'已收 {sum_done}/{sum_tot} 项'
            ctx = config.multi_set() if hasattr(config, 'multi_set') else nullcontext()
            with ctx:
                for field_name, val in (
                    ('Progress', prog),
                    ('Eta', eta),
                    ('Value', sum_done),
                    ('Total', sum_tot),
                ):
                    if hasattr(overall_card, field_name):
                        setattr(overall_card, field_name, val)
                if hasattr(overall_card, 'Time'):
                    try:
                        overall_card.Time = getnow()
                    except Exception:
                        pass

    return {k: (v[0], v[1]) for k, v in totals.items()}
