import numpy as np

from module.config.config_file import ConfigFile
from tasks.explore.panel import (
    RegionExploreStats,
    find_claimable_explore_reward_card,
    match_region_by_name,
    parse_accordion_rows,
    parse_percent,
    parse_ratio,
    reconcile_route_record,
)
from tasks.map.route.record import RouteRecord
from tasks.map.route.target import select_targets


class TestExplorePanelParsers:
    def test_parse_ratio_and_percent(self):
        assert parse_ratio('奇波解谜 17/28') == (17, 28)
        assert parse_ratio('拍照点【1/2】') == (1, 2)
        assert parse_ratio('星律 11／17') == (11, 17)
        assert parse_ratio('316') == (3, 6)
        assert parse_ratio('919') == (9, 9)
        assert parse_ratio('invalid 20/10') is None
        assert parse_ratio('no numbers') is None
        assert parse_percent('53%') == 53
        assert parse_percent('探索度 100 %') == 100
        assert parse_percent('150%') is None

    def test_parse_accordion_rows(self):
        rows = [
            '星结奇波【23/33】',
            '星脉激活【3/3】',
            '建造增效设施【0/4】',
            '强敌挑战【3/3】',
            '拍照点【1/2】',
        ]
        parsed = parse_accordion_rows(rows)
        assert parsed == {
            'kibo_catch': (23, 33),
            'teleports': (3, 3),
            'facilities': (0, 4),
            'bosses': (3, 3),
            'scenic': (1, 2),
        }

    def test_match_region_by_name_exact_and_fuzzy(self):
        r1 = match_region_by_name(100000, '狼嚎平原')
        assert r1 is not None and r1.id == 100004
        r2 = match_region_by_name(100000, '狼哓平原')  # 1-char OCR typo
        assert r2 is not None and r2.id == 100004
        r3 = match_region_by_name(101000, '丰饶谷地')
        assert r3 is not None and r3.id == 101001
        assert match_region_by_name(101000, '完全无关') is None

    def test_reconcile_route_record_reopens_only_contradicted_regions(self, tmp_path):
        rec = RouteRecord(ConfigFile('apc', 'route', folder=str(tmp_path)))
        # Mark all 17 丰饶谷地 astraxioms and all 12 狼嚎平原 astraxioms as falsely done
        fris_astr = [t for t in select_targets(101000, categories=['astraxiom']) if t.region == 101001]
        wolf_astr = [t for t in select_targets(100000, categories=['astraxiom']) if t.region == 100004]
        for t in fris_astr + wolf_astr:
            rec.done(t)
        assert not any(rec.available(t) for t in fris_astr)

        # Game says 丰饶谷地 is 11/17 (6 missing!) while 狼嚎平原 is 12/12 (complete!)
        stats = [
            RegionExploreStats(
                plane=101000, region_id=101001, region_cn='丰饶谷地', percent=21,
                astraxiom=(11, 17), scenic=(0, 1), wumi=(12, 12), puzzle=(23, 23),
            ),
            RegionExploreStats(
                plane=100000, region_id=100004, region_cn='狼嚎平原', percent=100,
                astraxiom=(12, 12), scenic=(2, 2), wumi=(11, 11), puzzle=(28, 28),
            ),
        ]
        reopened = reconcile_route_record(rec, stats)
        assert reopened == {'astraxiom': len(fris_astr)}
        # 丰饶谷地 astraxioms reopened; 狼嚎平原 stayed done!
        assert all(rec.available(t) for t in fris_astr)
        assert not any(rec.available(t) for t in wolf_astr)

    def test_find_claimable_explore_reward_card(self):
        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        assert find_claimable_explore_reward_card(blank) is None
        with_dot = blank.copy()
        with_dot[305:320, 1220:1235] = (230, 40, 40)
        card = find_claimable_explore_reward_card(with_dot)
        assert card is not None and card.name == 'EXPLORE_REWARD_CARD_1'
