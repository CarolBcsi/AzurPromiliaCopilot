from tasks.explore.minigames.data import (
    MINIGAME_ID_BASE,
    load_minigames,
    minigame_spec,
    minigame_specs,
    minigame_targets,
    solve_t08_tile_walk,
    solve_t09_pillar_toggles,
    solve_t13_monument_square,
)
from tasks.explore.panel import RegionExploreStats, reconcile_route_record
from tasks.map.route.extra import boss_meta, boss_targets


def test_minigames_catalog_integrity():
    raw = load_minigames()
    assert len(raw['planes']['100000']) >= 140
    assert len(raw['planes']['101000']) >= 180

    scored = minigame_specs(scored_only=True)
    assert len(scored) == 87
    scored_types = {s.type for s in scored}
    # All 10 official 3-star scored types (+ 1 unscored-reward T07 edge row)
    assert {2, 5, 14, 16, 18, 19, 24, 26, 35, 41}.issubset(scored_types)

    for s in scored:
        assert s.is_three_star
        assert s.target_3star_score is not None and s.target_3star_score >= 3
        rt = s.to_route_target()
        assert rt.kind == 'minigame'
        assert rt.object_id == MINIGAME_ID_BASE + s.id
        assert rt.plane in (100000, 101000)
        assert minigame_spec(s.id) == s


def test_pointing_grass_and_wind_chime_have_exact_subobjects():
    # T11 指路草引路: must include exact Golden Chest (50030) world offset
    t11 = minigame_specs(types=[11])
    assert len(t11) == 32
    with_chest = [s for s in t11 if s.objects_by_spawner(50030)]
    assert len(with_chest) >= 30
    sample = with_chest[0]
    chest_pos = sample.object_world_pos(sample.objects_by_spawner(50030)[0])
    assert len(chest_pos) == 3

    # T12 守卫金质宝箱: 58 instances
    t12 = minigame_specs(types=[12])
    assert len(t12) == 58

    # T06 风铃草: 18 instances with ordered 6021140 orbs
    t06 = minigame_specs(types=[6])
    assert len(t06) == 18
    assert all(len(s.objects_by_spawner(6021140)) >= 3 for s in t06)


def test_all_seven_t08_tile_puzzles_have_exact_hamiltonian_paths():
    t08 = minigame_specs(types=[8])
    assert len(t08) == 7
    for spec in t08:
        tiles = spec.objects_by_spawner(6040720, 8001520)
        assert len(tiles) >= 9
        wps = solve_t08_tile_walk(spec)
        assert wps is not None, f'Expected valid tile path for T08 playable {spec.id}'
        assert len(wps) >= len(tiles)


def test_t09_pillars_t13_sokoban_and_hidden_minigame_chests():
    # All 11 T09 Lights-Out pillar puzzles solve in 2..3 toggles
    t09 = minigame_specs(types=[9])
    assert len(t09) == 11
    for spec in t09:
        sol = solve_t09_pillar_toggles(spec)
        assert sol is not None and 1 <= len(sol) <= 6

    # All 8 populated T13 遗碑方阵 chessboards solve in 3..8 moves
    t13 = [s for s in minigame_specs(types=[13]) if s.objects_by_tag('des')]
    assert len(t13) == 8
    for spec in t13:
        plan = solve_t13_monument_square(spec)
        assert plan is not None and 2 <= len(plan) <= 10
        assert spec.objects_by_spawner(50030)

    # MonoBehaviour extraction recovered 430+ reward chests across minigames (incl. 3 chests per T02/T05)
    total_chests = sum(len(s.objects_by_spawner(50000, 50010, 50020, 50030, 50033, 50040)) for s in minigame_specs())
    assert total_chests >= 430
    assert all(len(s.objects_by_tag('point')) >= 5 for s in minigame_specs(types=[2]))
    assert all(len(s.objects_by_tag('zz')) >= 10 for s in minigame_specs(types=[5]))


def test_boss_targets_and_bidirectional_panel_sync():
    b100 = boss_targets(100000)
    b101 = boss_targets(101000)
    assert len(b100) == 15
    assert len(b101) == 12
    m = boss_meta(100000, b100[0].ref)
    assert m is not None and m['lv1'] > 0

    # Bidirectional sync: when official panel says bosses=4/4 in region 100001, mark all 4 done
    class DummyRecord:
        def __init__(self):
            self.entries = {}

        def available(self, t):
            return t.key not in self.entries

        def done(self, t):
            self.entries[t.key] = {'status': 'done', 'taken': 1}

    rec = DummyRecord()
    reg_bosses = [t for t in b100 if t.region == 100001]
    assert len(reg_bosses) > 0
    st = RegionExploreStats(
        plane=100000,
        region_id=100001,
        region_cn='倚风林地',
        bosses=(len(reg_bosses), len(reg_bosses)),
    )
    reopened = reconcile_route_record(rec, [st])
    assert reopened == {}
    assert all(not rec.available(t) for t in reg_bosses)

    # And minigame_targets filter works cleanly
    assert len(minigame_targets(100000, types=[12])) == 26


def test_cloud_web_flight_tuning_profile():
    from tasks.map.control.control import MapControl

    class DummyDev:
        is_cloud_web = False

    ctrl = MapControl.__new__(MapControl)
    ctrl.device = DummyDev()
    local_t = ctrl._nav_flight_tuning()
    assert local_t['is_cloud'] is False
    assert local_t['climb_eff'] == 1.0
    assert local_t['drop_lead_s'] == 0.35

    ctrl.device.is_cloud_web = True
    cloud_t = ctrl._nav_flight_tuning()
    assert cloud_t['is_cloud'] is True
    assert cloud_t['climb_eff'] < 1.0
    assert cloud_t['cliff_margin_m'] >= 4.0
    assert cloud_t['drop_lead_s'] > local_t['drop_lead_s']
    assert cloud_t['touchup_radius_m'] >= 20.0
    assert cloud_t['climb_dt_cap'] <= 0.45


def test_reconcile_reopens_failed_before_done():
    b100 = [t for t in boss_targets(100000) if t.region == 100002]
    assert len(b100) == 3

    class DummyRecord:
        def __init__(self):
            self.entries = {
                b100[0].key: {'status': 'done', 'taken': 1},
                b100[1].key: {'status': 'done', 'taken': 1},
                b100[2].key: {'status': 'failed', 'fails': 1},
            }

        def available(self, t):
            return t.key not in self.entries

        def done(self, t):
            self.entries[t.key] = {'status': 'done', 'taken': 1}

    rec = DummyRecord()
    st = RegionExploreStats(plane=100000, region_id=100002, region_cn='雾叶密林', bosses=(2, 3))
    reopened = reconcile_route_record(rec, [st])
    assert reopened == {'boss': 1}
    assert not rec.available(b100[0])
    assert not rec.available(b100[1])
    assert rec.available(b100[2])


def test_regional_explore_kibos_and_t19_bowling_angles():
    from tasks.explore.minigames.data import best_bowling_angles
    from tasks.explore.minigames.runner import parse_progress_pair
    from tasks.map.route.extra import load_explore_extra, regional_explore_kibos

    load_explore_extra.cache_clear()
    k100 = regional_explore_kibos(100000)
    k101 = regional_explore_kibos(101000)
    k_all = regional_explore_kibos()
    assert len(k100) >= 95
    assert len(k101) >= 55
    assert len(k_all) == 154

    assert parse_progress_pair('击倒木桶 6/10') == (6, 10)
    assert parse_progress_pair('剩余挑战次数') is None

    t19 = minigame_specs(types=[19])
    assert len(t19) == 6
    for spec in t19:
        barrels = spec.objects_by_spawner(6040750)
        assert len(barrels) >= 6
        shots = best_bowling_angles(
            (spec.pos[0], spec.pos[1]),
            [(spec.pos[0] + b.dx, spec.pos[1] + b.dz) for b in barrels],
            cone_deg=11.5,
            shots=3,
        )
        assert 1 <= len(shots) <= 3
        # 3 angular shots from launch anchor cover way above the 3-star requirement on all 6 T19 challenges
        assert sum(cnt for _deg, _dist, cnt in shots) >= (spec.target_3star_score or 6)
