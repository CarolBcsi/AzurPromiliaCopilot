"""
Unit tests for Open-World per-subregion progress summaries, live current-scanning region
telemetry, closed-loop official `探索度` calibration (including `< 100%` chest discrepancy
inference), and user-selectable region reset (`ExploreReset` + `ResetRegions`).
"""
import uuid
from pathlib import Path

from module.config.config import Config
from module.config.config_file import ConfigFile
from tasks.explore.panel import (
    RegionExploreStats,
    plane_needs_live_calibration,
    reconcile_from_panel_store,
    reconcile_route_record,
)
from tasks.explore.region_plan import (
    ExplorePanelStore,
    compute_all_region_summaries,
    sync_explore_dashboard,
    update_live_scanning_region,
)
from tasks.explore.reset import (
    ExploreReset,
    collect_region_targets_for_scope,
    consume_pending_region_reset,
    reset_regions_in_record,
)
from tasks.map.route.record import RouteRecord

ROOT = Path(__file__).resolve().parents[2]


def _make_store(tmp_path: Path) -> ExplorePanelStore:
    cf = ConfigFile('ut', 'explore_panel', folder=str(tmp_path))
    return ExplorePanelStore(cf)


def _make_record(tmp_path: Path) -> RouteRecord:
    cf = ConfigFile('ut', 'route', folder=str(tmp_path))
    return RouteRecord(cf)


def test_reconcile_reopens_false_positive_done_and_sub100_chests(tmp_path):
    record = _make_record(tmp_path)
    store = _make_store(tmp_path)

    # Mark ALL targets in 雾叶密林 (100002) and 倚风林地 (100001) as done locally
    for rid in (100001, 100002):
        for t in collect_region_targets_for_scope(100000, rid, scope='all'):
            record.done(t)

    # Case 1: 雾叶密林 official panel says wumi is 2/3 (< 3/3) while RouteRecord marked all 3 done
    # Case 2: 倚风林地 official panel says every explicit counter is 100%, yet percent is 96% (< 100%)
    #         meaning field chests / lore books in 倚风林地 were falsely marked done!
    stats = [
        RegionExploreStats(
            plane=100000,
            region_id=100002,
            region_cn='雾叶密林',
            percent=88,
            puzzle=(18, 18),
            challenge=(25, 25),
            wumi=(2, 3),
            astraxiom=(9, 9),
            facilities=(3, 3),
            bosses=(3, 3),
            scenic=(2, 2),
        ),
        RegionExploreStats(
            plane=100000,
            region_id=100001,
            region_cn='倚风林地',
            percent=96,
            puzzle=(29, 29),
            challenge=(31, 31),
            wumi=(3, 3),
            astraxiom=(18, 18),
            kibo_catch=(30, 30),
            teleports=(4, 4),
            facilities=(4, 4),
            bosses=(3, 3),
            scenic=(3, 3),
        ),
    ]
    store.save_plane_stats(100000, stats)

    # Before reconciliation, compute_all_region_summaries flags both mismatches clearly
    pre_summaries = {s.region_id: s for s in compute_all_region_summaries(record, store)}
    assert 'wumi' in pre_summaries[100002].mismatched_categories
    assert '待校正' in pre_summaries[100002].eta_text
    assert 'chest' in pre_summaries[100001].mismatched_categories

    # Offline store reconciliation reopens wumi in 100002 AND chests/books in 100001!
    reopened = reconcile_from_panel_store(record, store, planes=(100000,))
    assert reopened.get('wumi', 0) >= 3
    assert reopened.get('chest', 0) > 0

    post_summaries = {s.region_id: s for s in compute_all_region_summaries(record, store)}
    assert 'wumi' not in post_summaries[100002].mismatched_categories
    assert 'chest' not in post_summaries[100001].mismatched_categories


def test_plane_needs_live_calibration_when_zero_open_targets_but_panel_sub100(tmp_path):
    record = _make_record(tmp_path)
    store = _make_store(tmp_path)
    store.save_plane_stats(
        100000,
        [
            RegionExploreStats(
                plane=100000,
                region_id=100002,
                region_cn='雾叶密林',
                percent=92,
                puzzle=(18, 18),
                challenge=(25, 25),
                wumi=(3, 3),
                astraxiom=(9, 9),
                facilities=(3, 3),
            )
        ],
    )
    # Fresh snapshot (< 2h) normally skips upfront live audit when open targets exist
    assert plane_needs_live_calibration(record, store, 100000, open_target_count=5) is False
    # But if RouteRecord claims 0 open targets while official percent is still 92% (<100%), force live audit!
    assert plane_needs_live_calibration(record, store, 100000, open_target_count=0) is True


def test_post_snapshot_done_is_not_wiped_by_older_cached_panel_and_triggers_live_calibration(tmp_path):
    from tasks.explore.panel import _region_targets_for_category

    record = _make_record(tmp_path)
    store = _make_store(tmp_path)
    wumis_100001 = _region_targets_for_category(100000, 100001, 'wumi')
    assert len(wumis_100001) == 5
    # 4 of 5 wumis done BEFORE panel snapshot (`time = 1000`), panel scanned at `t = 1010.0` reporting 4/5
    for wt in wumis_100001[:-1]:
        record.done(wt)
        record.entries[wt.key]['time'] = 1000
    store.save_plane_stats(
        100000,
        [
            RegionExploreStats(
                plane=100000,
                region_id=100001,
                region_cn='倚风林地',
                percent=70,
                wumi=(4, 5),
            )
        ],
    )
    snap_ts = store.plane_updated_at(100000)
    assert snap_ts is not None
    # 5th wumi collected AFTER panel snapshot (`time = snap_ts + 30`)
    record.done(wumis_100001[-1])
    record.entries[wumis_100001[-1].key]['time'] = int(snap_ts) + 30

    # 1. Offline cached reconciliation MUST NOT wipe the 5 wumis using the pre-collection 4/5 snapshot!
    reopened = reconcile_from_panel_store(record, store, planes=(100000,))
    assert reopened == {}
    assert all(not record.available(wt) for wt in wumis_100001)

    # 2. `plane_needs_live_calibration` MUST return True (even when another region still has open_target_count > 0)
    #    so WorldExplore refreshes the live 探索度 panel immediately!
    assert plane_needs_live_calibration(record, store, 100000, open_target_count=6) is True


def test_user_selectable_region_reset_and_live_scanning_indicator(tmp_path):
    cfg_name = f'ut_exp_{uuid.uuid4().hex[:10]}'
    db_path = ROOT / 'config' / f'{cfg_name}.db'
    panel_path = ROOT / 'config' / f'{cfg_name}.explore_panel.json'
    route_path = ROOT / 'config' / f'{cfg_name}.route.json'
    try:
        cfg = Config(cfg_name, task='WorldExplore')
        record = RouteRecord.for_config(cfg_name)
        store = ExplorePanelStore.for_config(cfg)

        # Mark targets done across two sub-regions (100002 雾叶密林 & 100004 狼嚎平原)
        t_100002 = collect_region_targets_for_scope(100000, 100002, scope='all')
        t_100004 = collect_region_targets_for_scope(100000, 100004, scope='all')
        for t in t_100002 + t_100004:
            record.done(t)
        record.save()

        # 1. Queue `MapRegion_100002` in WorldExplore.ResetRegions -> resets ONLY 100002 & auto-clears ResetRegions!
        cfg.WorldExplore.ResetRegions = ('MapRegion_100002',)
        reset_done = consume_pending_region_reset(cfg, record, task_name='WorldExplore', scope='all')
        assert reset_done == [(100000, 100002, '雾叶密林')]
        assert cfg.cross_get('WorldExplore', 'WorldExplore', 'ResetRegions') == ()
        assert all(record.available(t) for t in t_100002)
        assert all(not record.available(t) for t in t_100004)

        # 2. Live scanning region indicator updates ExploreCurrentScan, ExploreRegion100002, & ExploreOverall.Eta
        matched = update_live_scanning_region(
            cfg, record, panel_store=store, plane=100000, region_id=100002, category='wumi'
        )
        assert matched is not None and matched.region_cn == '雾叶密林'
        assert '正在扫描: 新芽山谷·雾叶密林' in cfg.ExploreCurrentScan.Eta
        assert '乌咪' in cfg.ExploreCurrentScan.Eta
        assert '正在扫描' in cfg.ExploreRegion100002.Eta
        assert '正在扫描: 新芽山谷·雾叶密林' in cfg.ExploreOverall.Eta

        # Transition to idle updates ExploreCurrentScan cleanly
        update_live_scanning_region(cfg, record, panel_store=store, idle=True)
        assert cfg.ExploreCurrentScan.Eta.startswith('空闲')
        assert '正在扫描' not in cfg.ExploreRegion100002.Eta

        # 3. Standalone ExploreReset tool in offline mode resets chests in 狼嚎平原 (100004) without touching pure items
        cfg_tool = Config(cfg_name, task='ExploreReset')
        cfg_tool.ExploreReset.Action = 'reset_offline'
        cfg_tool.ExploreReset.Regions = ('MapRegion_100004',)
        cfg_tool.ExploreReset.Scope = 'chest'
        tool = ExploreReset(cfg_tool)
        cleared = tool.run()
        assert cleared.get('新芽山谷·狼嚎平原', 0) > 0

        reloaded = RouteRecord.for_config(cfg_name)
        chests_100004 = collect_region_targets_for_scope(100000, 100004, scope='chest')
        pure_100004 = [
            t for t in collect_region_targets_for_scope(100000, 100004, scope='pure')
            if t.key not in {c.key for c in chests_100004}
        ]
        assert all(reloaded.available(t) for t in chests_100004)
        assert all(not reloaded.available(t) for t in pure_100004)

        # Dashboard + 10 regional cards sync cleanly
        totals = sync_explore_dashboard(cfg, reloaded, panel_store=store)
        assert totals['chest'][1] > 0
        assert len(compute_all_region_summaries(reloaded, store)) == 10
        _ = reset_regions_in_record
        _ = reconcile_route_record
    finally:
        for p in (
            db_path,
            Path(f'{db_path}-wal'),
            Path(f'{db_path}-shm'),
            panel_path,
            route_path,
        ):
            if p.exists():
                p.unlink()
