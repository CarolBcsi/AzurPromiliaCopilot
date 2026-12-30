"""
Interactive & scheduled Open-World Exploration Calibration & User-Selectable Region Reset (`ExploreReset`).

Supports:
1. Live official in-game `探索度` panel auditing across `新芽山谷` (5 sub-regions) and `弗利斯城邦` (4 sub-regions),
   automatically reopening any false-positive `done` entries where local `RouteRecord` says finished yet the
   in-game `探索度` panel reports `< 100%` (including sub-region `< 100%` chest/readable inference).
2. User-selectable per-subregion reset (`倚风林地`, `雾叶密林`, `缘岩山地`, `狼嚎平原`, `迹影崖谷`, `丰饶谷地`,
   `融冬湖`, `迷迹森林`, `终战之痕`, `夏露露村`) across 6 scopes:
   - `mismatch_only`: reopen only categories/regions mismatched against official `探索度`
   - `all`: reset all collectibles, puzzles, chests, and challenges in the selected region(s)
   - `pure`: reset pure collectibles (`astraxiom`, `wumi`, `readable`, `scenic`, `facility`, `boss`, `puzzle`)
   - `chest`: reset all field chests (one-time `chest`, guarded/sealed challenge chests, boss golden chests)
   - `minigame`: reset all 27-type `探索挑战` minigames
   - `failed`: clear only `failed`, `skipped`, and `unreachable` cooldown marks while keeping confirmed `done` entries
3. One-shot `ResetRegions` auto-consumption at the start of `WorldExplore.run()` and `Chest.run()`.
"""
from __future__ import annotations

import time
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from module.base.base import ModuleBase
from module.config.config import Config
from module.exception import SCHEDULER_ERRORS
from tasks.explore.minigames.data import GUARDED_CHEST_CHALLENGE_TYPES, minigame_targets
from tasks.explore.panel import (
    audit_plane_explore_panel,
    claim_explore_rewards,
    reconcile_from_panel_store,
    reconcile_route_record,
)
from tasks.explore.region_plan import (
    ALL_REGION_TOKENS,
    CATEGORY_CN,
    PUZZLE_KINDS,
    ExplorePanelStore,
    SubregionSummary,
    compute_all_region_summaries,
    parse_region_tokens,
    sync_explore_dashboard,
)
from tasks.map.keywords import MapPlane
from tasks.map.route.extra import (
    boss_chest_targets,
    boss_targets,
    facility_targets,
    reborn_chest_targets,
    scenic_targets,
    story_object_ids,
)
from tasks.map.route.record import RouteRecord
from tasks.map.route.target import select_targets

SCOPE_LABELS_CN: Dict[str, str] = {
    'mismatch_only': '智能补漏（仅回开与游戏内探索度不一致的缺口项）',
    'all': '全量重扫（全部收集物、解谜、宝箱与探索挑战）',
    'pure': '基础探索项（星律 / 乌咪 / 书籍 / 拍照 / 设施 / 强敌 / 解谜）',
    'chest': '野外宝箱（一次性宝箱 / 镇守与封印宝箱 / 首领金箱）',
    'daily_chest': '每日刷新宝箱',
    'minigame': '探索挑战与小游戏',
    'failed': '仅清除失败冷却与不可达标记',
}


def collect_region_targets_for_scope(plane: int, region_id: int, scope: str = 'all') -> list:
    """
    Collect all `RouteTarget`s belonging to `(plane, region_id)` matching `scope`.
    For `MapPlane_200000` (`夏露露村`), `region_id == 0` matches the entire village plane.
    """
    pid = MapPlane.find(plane).id
    story_ids = story_object_ids(pid)
    sc = str(scope or 'all').lower()

    def _in_region(target) -> bool:
        if pid == 200000:
            return region_id in (0, 200000)
        return int(getattr(target, 'region', 0) or 0) == int(region_id)

    if sc == 'daily_chest':
        return [t for t in reborn_chest_targets(pid) if _in_region(t)]

    targets: list = []

    if sc in ('all', 'pure', 'failed'):
        obj_cats = ['astraxiom', 'wumi', 'readable', 'kibo_egg', *PUZZLE_KINDS]
        targets.extend(
            t for t in select_targets(pid, categories=obj_cats)
            if t.object_id not in story_ids and _in_region(t)
        )
        targets.extend(t for t in scenic_targets(pid) if _in_region(t))
        if pid in (100000, 101000):
            targets.extend(t for t in facility_targets(pid) if _in_region(t))
            targets.extend(t for t in boss_targets(pid) if _in_region(t))

    if sc in ('all', 'chest', 'failed'):
        targets.extend(
            t for t in select_targets(pid, categories=['chest'])
            if t.object_id not in story_ids and _in_region(t)
        )
        if pid in (100000, 101000):
            targets.extend(t for t in boss_chest_targets(pid) if _in_region(t))
            targets.extend(
                t for t in minigame_targets(pid, types=GUARDED_CHEST_CHALLENGE_TYPES)
                if _in_region(t)
            )

    if sc in ('all', 'minigame', 'failed') and pid in (100000, 101000):
        targets.extend(t for t in minigame_targets(pid) if _in_region(t))

    seen: set = set()
    unique: list = []
    for t in targets:
        if t.key not in seen:
            seen.add(t.key)
            unique.append(t)
    return unique


region_targets_for_reset = collect_region_targets_for_scope


def format_region_progress_table(summaries: Sequence[SubregionSummary]) -> List[str]:
    """Format player-readable 10-subregion progress and discrepancy lines for logs."""
    lines: List[str] = []
    for s in summaries:
        title = s.region_cn if s.plane_id == 200000 else f'{s.plane_cn}·{s.region_cn}'
        pct = f'{s.official_pct}%' if s.official_pct is not None else '未读面板'
        mm = (
            f' | 待校正: {"/".join(CATEGORY_CN.get(c, c) for c in s.mismatched_categories)}'
            if s.mismatched_categories
            else ''
        )
        lines.append(
            f'  - {title} (探索度 {pct} | 已收 {s.tracked_done}/{s.tracked_total} | '
            f'本区待扫 {s.open_remaining} 项{mm}): {s.detail_text}'
        )
    return lines


def reset_regions_in_record(
    record: RouteRecord,
    regions: Optional[Iterable] = None,
    scope: str = 'all',
    *,
    region_tokens: Optional[Iterable] = None,
    panel_store: Optional[ExplorePanelStore] = None,
    preserve_official_100: bool = False,
) -> Dict[str, int]:
    """
    Reset or reconcile `RouteRecord` entries across user-selected sub-regions (or all 10 regions if empty).

    Returns:
        dict[str, int]: Mapping of region label (or category for `mismatch_only`) -> number of reopened entries.
    """
    sc = str(scope or 'all').lower()
    raw = region_tokens if region_tokens is not None else regions
    parsed = parse_region_tokens(raw)
    if not parsed:
        parsed = parse_region_tokens(ALL_REGION_TOKENS)

    if sc == 'mismatch_only':
        if panel_store is None:
            logger.warning('[探索校对] 本地尚无探索度面板缓存，请使用「在线读取探索度面板」执行首次校对。')
            return {}
        rids = {rid for pid, rid, _cn in parsed if pid in (100000, 101000) and rid > 0}
        return reconcile_from_panel_store(record, panel_store, region_ids=rids or None)

    cleared_by_region: Dict[str, int] = {}
    selected_rids: set[int] = set()
    for pid, rid, rcn in parsed:
        if pid in (100000, 101000) and rid > 0:
            selected_rids.add(rid)
        label = rcn if pid == 200000 else f'{MapPlane.find(pid).cn}·{rcn}'
        pool = collect_region_targets_for_scope(pid, rid, scope=sc)
        if record.skip is not None:
            for t in pool:
                record.skip.record_success(t.key)
        cleared = 0
        for t in pool:
            ent = record.entries.get(t.key)
            if ent is None:
                continue
            if sc == 'failed':
                if ent.get('status') in ('failed', 'skipped', 'unreachable'):
                    record.entries.pop(t.key, None)
                    cleared += 1
            else:
                record.entries.pop(t.key, None)
                cleared += 1
        cleared_by_region[label] = cleared
        logger.info(
            f'[地区重置] {label}: 已重置 {cleared}/{len(pool)} 个点位记录 '
            f'({SCOPE_LABELS_CN.get(sc, sc)})'
        )

    if preserve_official_100 and panel_store is not None and selected_rids:
        reconcile_from_panel_store(record, panel_store, region_ids=selected_rids, sync_done_only=True)

    return cleared_by_region


def full_tries_for_challenges(config, scope):
    """
    A player who resets challenges wants them played: the kinds that lost too often lately are not held back today
    (MinigameStats), whoever asked for a reading of the panel or for the daily chests did not ask for that.
    """
    name = getattr(config, 'config_name', None)
    if not isinstance(name, str) or scope not in ('all', 'chest', 'minigame', 'failed'):
        return
    from tasks.explore.minigames.stats import MinigameStats

    stats = MinigameStats.for_config(name)
    if stats.types:
        stats.full_tries(time.time())
        stats.save()


def consume_pending_region_reset(
    config,
    record: RouteRecord,
    task_name: str = 'WorldExplore',
    scope: str = 'all',
    panel_store: Optional[ExplorePanelStore] = None,
) -> List[Tuple[int, int, str]]:
    """
    Check `<task_name>.ResetRegions`; if the user queued any sub-regions for reset, reset them in
    `record`, clear `ResetRegions` back to `()`, save `record`, refresh regional UI cards, and
    return the parsed `[(plane_id, region_id, region_cn), ...]` list.
    """
    if config is None:
        return []
    group_obj = getattr(config, task_name, None)
    raw_tokens = getattr(group_obj, 'ResetRegions', ()) if group_obj is not None else ()
    if not raw_tokens and hasattr(config, 'cross_get'):
        try:
            raw_tokens = config.cross_get(task_name, task_name, 'ResetRegions', default=())
        except Exception:
            raw_tokens = ()
    parsed = parse_region_tokens(raw_tokens)
    if not parsed:
        return []

    names = [rcn if pid == 200000 else f'{MapPlane.find(pid).cn}·{rcn}' for pid, _rid, rcn in parsed]
    logger.hr(f'执行预设地区重置 ({task_name})', level=2)
    logger.info(f'[地区重置] 检测到待重置子区域: {", ".join(names)}')

    reset_regions_in_record(
        record,
        raw_tokens,
        scope=scope,
        panel_store=panel_store,
        preserve_official_100=False,
    )
    record.save()
    full_tries_for_challenges(config, scope)

    cleared_cfg = False
    if hasattr(config, 'cross_set'):
        try:
            config.cross_set(task_name, task_name, 'ResetRegions', ())
            cleared_cfg = True
        except Exception:
            cleared_cfg = False
    if group_obj is not None and hasattr(group_obj, 'ResetRegions'):
        try:
            group_obj.ResetRegions = ()
            cleared_cfg = True
        except Exception:
            pass
    _ = cleared_cfg

    logger.info('[地区重置] 已自动清空「下次运行前重置指定地区」勾选列表，即将开始重新扫描。')
    sync_explore_dashboard(config, record, panel_store=panel_store)
    return parsed


class ExploreReset(ModuleBase):
    """
    Interactive GUI Tool card (`探索校对与地区重置`) on the `大世界探索` page.

    - `reset_offline`: runs 100% offline without touching ADB / CloudWeb, resets or reconciles selected
      regions immediately, prints the 10-region progress table, and updates all UI cards.
    - `calibrate_only` / `calibrate_and_reset`: launches/attaches to the game, reads the official in-game
      `探索度` panel across sub-regions, claims unlocked regional rewards, reconciles/resets `RouteRecord`,
      and updates all 10 regional progress tiles + 9 Overview Dashboard cards.
    """

    def __init__(self, config, device=None, task='ExploreReset'):
        if isinstance(config, str):
            config = Config(config, task=task)
        elif task and not getattr(config, 'task', ''):
            config.task = task
        self.config = config
        self.device = device
        self.interval_timer = {}

    def _read_tool_options(self) -> Tuple[str, Tuple[str, ...], str]:
        grp = getattr(self.config, 'ExploreReset', None)
        if grp is not None:
            action = str(getattr(grp, 'Action', 'calibrate_and_reset') or 'calibrate_and_reset')
            regions = tuple(getattr(grp, 'Regions', ()) or ())
            scope = str(getattr(grp, 'Scope', 'mismatch_only') or 'mismatch_only')
            return action, regions, scope
        action = str(
            self.config.cross_get('ExploreReset', 'ExploreReset', 'Action', default='calibrate_and_reset')
            or 'calibrate_and_reset'
        )
        regions = tuple(self.config.cross_get('ExploreReset', 'ExploreReset', 'Regions', default=()) or ())
        scope = str(
            self.config.cross_get('ExploreReset', 'ExploreReset', 'Scope', default='mismatch_only')
            or 'mismatch_only'
        )
        return action, regions, scope

    def _planes_to_audit(self, region_tokens: Sequence[str]) -> List[int]:
        parsed = parse_region_tokens(region_tokens)
        if not parsed:
            return [100000, 101000]
        planes: List[int] = []
        for pid, _rid, _cn in parsed:
            if pid in (100000, 101000) and pid not in planes:
                planes.append(pid)
        return planes

    def _run_online_panel_audit(self, planes: Sequence[int]) -> List:
        from tasks.explore.collectibles import WorldCollectibles
        from tasks.login.login import Login

        if self.device is not None and not self.device.app_is_running():
            Login(config=self.config, device=self.device).app_start()
        wc = WorldCollectibles(config=self.config, device=self.device)
        wc.ui_goto_main()

        all_stats = []
        for pid in planes:
            plane_cn = MapPlane.find(pid).cn
            if not wc.bigmap_plane_set(pid):
                logger.warning(f'[探索校对] {plane_cn} 当前尚未解锁或无法切换，跳过该图面板读取。')
                continue
            logger.info(f'[探索校对] 正在读取 {plane_cn} 游戏内官方「探索度」面板...')
            stats = audit_plane_explore_panel(wc, pid)
            if stats:
                all_stats.extend(stats)
            try:
                claim_explore_rewards(wc, pid)
            except SCHEDULER_ERRORS:
                raise
            except Exception as e:
                logger.warning(f'[探索校对] {plane_cn} 区域秘藏领取跳过: {e}')
        wc.ui_goto_main()
        return all_stats

    @alasio_task('ExploreReset')
    def run(self):
        action, regions, scope = self._read_tool_options()
        effective_scope = 'mismatch_only' if action == 'calibrate_only' else scope
        parsed = parse_region_tokens(regions)
        region_desc = (
            '、'.join(rcn if pid == 200000 else f'{MapPlane.find(pid).cn}·{rcn}' for pid, _rid, rcn in parsed)
            if parsed
            else '全图全部 10 个子区域'
        )

        logger.hr('大世界探索校对与地区重置', level=1)
        logger.attr('执行方式', action)
        logger.attr('目标地区', region_desc)
        logger.attr('重置范围', SCOPE_LABELS_CN.get(effective_scope, effective_scope))

        record = RouteRecord.for_config(self.config)
        panel_store = ExplorePanelStore.for_config(self.config)

        live_stats = []
        if action in ('calibrate_and_reset', 'calibrate_only'):
            audit_planes = self._planes_to_audit(regions)
            if audit_planes:
                live_stats = self._run_online_panel_audit(audit_planes)
                panel_store = ExplorePanelStore.for_config(self.config)

        if action == 'calibrate_only':
            if live_stats:
                result = reconcile_route_record(record, live_stats)
            else:
                result = reconcile_from_panel_store(record, panel_store) if panel_store is not None else {}
        else:
            if live_stats and effective_scope == 'mismatch_only':
                rids = {rid for pid, rid, _cn in parsed if pid in (100000, 101000) and rid > 0}
                result = reconcile_route_record(record, live_stats, region_ids=rids or None)
            else:
                if live_stats:
                    reconcile_route_record(record, live_stats)
                result = reset_regions_in_record(
                    record,
                    regions,
                    scope=effective_scope,
                    panel_store=panel_store,
                    preserve_official_100=bool(live_stats and effective_scope != 'failed'),
                )
                full_tries_for_challenges(self.config, effective_scope)

        record.save()
        sync_explore_dashboard(self.config, record, panel_store=panel_store)

        summaries = compute_all_region_summaries(record, panel_store=panel_store)
        logger.hr('全图 10 子区域探索度与待扫明细', level=2)
        for line in format_region_progress_table(summaries):
            logger.info(line)

        total_reopened = sum(result.values()) if result else 0
        logger.hr('校对与重置结果汇总', level=2)
        logger.attr('回开/重置点位数', total_reopened)
        if result:
            logger.info(f'明细: {result}')
        else:
            logger.info('所有检查区域的本地扫描记录与游戏内探索度完全一致，无漏判项。')
        return result
