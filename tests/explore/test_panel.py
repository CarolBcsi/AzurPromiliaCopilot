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

    def test_audit_and_claim_use_screenshot_loop_without_sleep(self, monkeypatch):
        from tasks.explore import panel as panel_mod

        assert not hasattr(panel_mod, 'time'), 'panel.py must not import time / call time.sleep'

        regions = ['丰饶谷地', '融冬湖', '迷迹森林', '终战之痕']
        state = {'opened': False, 'idx': 0, 'in_modal': False, 'cards': 2, 'popup': False}
        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        card_img = blank.copy()
        card_img[305:320, 1220:1235] = (230, 40, 40)

        class _FakeDev:
            @property
            def image(self):
                if state['in_modal'] and not state['popup'] and state['cards'] > 0:
                    return card_img
                return blank

            def click(self, btn):
                name = getattr(btn, 'name', '')
                if name == panel_mod.BIGMAP_EXPLORE_BUTTON.name:
                    state['opened'] = True
                elif name == panel_mod.EXPLORE_REGION_NEXT.name:
                    state['idx'] = (state['idx'] + 1) % len(regions)
                elif name == panel_mod.EXPLORE_REWARD_GIFT.name:
                    state['in_modal'] = True
                elif name.startswith('EXPLORE_REWARD_CARD_'):
                    state['cards'] = max(0, state['cards'] - 1)
                    state['popup'] = True
                elif name == panel_mod.EXPLORE_REWARD_BLANK_TAP.name:
                    state['popup'] = False

        class _FakeWC:
            device = _FakeDev()

            def bigmap_plane_set(self, plane):
                state['opened'] = False
                state['in_modal'] = False
                state['idx'] = 0
                return True

            def click_interval(self, btn, interval=0):
                self.device.click(btn)
                return True

            def interval_reset(self, btn):
                pass

            def loop(self, timeout=10):
                return iter(range(12))

            def close_overlay_to_main(self, **kw):
                state['opened'] = False
                state['in_modal'] = False
                return True

            def ui_goto_main(self):
                state['opened'] = False
                state['in_modal'] = False

        monkeypatch.setattr(
            panel_mod.OCR_EXPLORE_REGION_TITLE,
            'ocr_single_line',
            lambda img: regions[state['idx']] if (state['opened'] and not state['in_modal']) else '',
        )
        monkeypatch.setattr(panel_mod.OCR_EXPLORE_PERCENT, 'ocr_single_line', lambda img: '100%')
        monkeypatch.setattr(panel_mod.OCR_EXPLORE_PUZZLE, 'ocr_single_line', lambda img: '10/10')
        monkeypatch.setattr(panel_mod.OCR_EXPLORE_CHALLENGE, 'ocr_single_line', lambda img: '5/10')
        monkeypatch.setattr(panel_mod.OCR_EXPLORE_WUMI, 'ocr_single_line', lambda img: '6/6')
        monkeypatch.setattr(panel_mod.OCR_EXPLORE_ASTRAXIOM, 'ocr_single_line', lambda img: '9/9')
        monkeypatch.setattr(panel_mod.OCR_EXPLORE_ACCORDION, 'detect_and_ocr', lambda img: [])
        monkeypatch.setattr(
            panel_mod.OCR_CLICK_BLANK,
            'ocr_single_line',
            lambda img: '点击空白处继续' if state['popup'] else '',
        )
        monkeypatch.setattr(panel_mod.Timer, 'reached', lambda self: True)

        wc = _FakeWC()
        stats = panel_mod.audit_plane_explore_panel(wc, 101000)
        assert [s.region_cn for s in stats] == regions
        claimed = panel_mod.claim_explore_rewards(wc, 101000)
        assert claimed == 2
