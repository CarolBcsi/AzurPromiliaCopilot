from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest
from alasio.testing.screenshot import image
from alasio.testing.screenshot_device import ScreenshotDevice

from assets.kibo_skill.asset import CODEX_DETAIL_CHECK
from assets.team.asset import KIBO_PICK_CHECK
from module.config.config import Config
from module.config.config_file import ConfigFile
from tasks.combat.field import ring_fill
from tasks.kibo.lost_cards import LostCards
from tasks.kibo.special_record import SpecialPlaces
from tasks.kibo_skill.plan import (
    MISS_CASTS, MISS_LIMIT, SkillProgress, SkillRecord, band_rate, choose, goals, parse_counter, unchecked)
from tasks.kibo_skill.skill import (
    CELL_TRIES, KIBO_SKILL_RING, LIST_SHUT, PLACE_VISITS, QUIET_NODES, CellKibo, KiboSkill, cell_kibo, name_groups,
    parse_survey_exp, resolve_species, skill_task_checked, skill_text_tier, skill_text_two_lines, species_by_name)
from tasks.kibo_skill.survey import LEVEL_EXP, LEVEL_UNI, SKILL_SPECIES, SKILL_TIERS, TASK_EXP
from tasks.map.bigmap.bigmap import BigMap
from tasks.map.keywords import MapPlane, Teleport
from tasks.tool import team_picker
from tasks.tool.team import KIBO_NEXT, KIBO_PREV, OCR_KIBO_CELLS
from tests.jp_util import jp

BLACK = np.zeros((720, 1280, 3), dtype=np.uint8)
# NO.12 苗鸡 and NO.12A of the same name, NO.13 菜鸡 and NO.13A
CHICK, CHICK_A, HEN, HEN_A = 500023, 500297, 500024, 500298


def cell_told(image, row, col, text=None, own=()):
    """(species, maybe) of a cell, `text` for its name as read"""
    if text is None:
        cell = cell_kibo(image, row, col, species_by_name(), own=own)
    else:
        with patch.object(OCR_KIBO_CELLS[row][col], 'ocr_single_line', return_value=text):
            cell = cell_kibo(image, row, col, species_by_name(), own=own)
    return cell.species, cell.maybe


class TestSurvey:
    def test_tables(self):
        assert SKILL_TIERS == (3, 10, 15, 25, 50)
        assert TASK_EXP == 10
        # the 18 tasks of a species are exactly the exp of the 10 levels
        assert sum(LEVEL_EXP) == 180
        assert LEVEL_UNI[1] == 800 and LEVEL_UNI[-1] == 8000
        assert len(SKILL_SPECIES) == 216 and 500001 in SKILL_SPECIES

    def test_band_rate(self):
        assert band_rate(10) == (800 / 10 + 1200 / 10 + 1600 / 10) / 3
        assert band_rate(30) > band_rate(20) > band_rate(10)
        # the top level pays nothing more
        assert band_rate(0) == 0.


class TestCounter:
    def test_slash(self):
        assert parse_counter('0/3') == (0, 3)
        assert parse_counter('3/10') == (3, 10)
        assert parse_counter('24/25') == (24, 25)

    def test_slash_as_one(self):
        # 2/3 read as 213 (live 12-18), 0/3 as 013
        assert parse_counter('213') == (2, 3)
        assert parse_counter('013') == (0, 3)
        assert parse_counter('7110') == (7, 10)
        # the JP client, 0/3 as 073
        assert parse_counter('073') == (0, 3)

    def test_not_a_counter(self):
        # the text of a finished chain, 累计释放…技能50次 without a counter
        assert parse_counter('50次') is None
        assert parse_counter('能50次') is None
        assert parse_counter('') is None
        # not a tier of the chain
        assert parse_counter('3/7') is None
        assert parse_counter('9/3') is None

    def test_survey_exp(self):
        assert parse_survey_exp('下一等级(10/30)') == (10, 30)
        assert parse_survey_exp('下一等级（0/10）') == (0, 10)
        assert parse_survey_exp('下一等级') is None


class TestProgress:
    def test_cast(self):
        p = SkillProgress(species=500357, casts=2, tier=3)
        p.cast()
        assert (p.casts, p.tier, p.done) == (3, 10, False)
        p.cast(47)
        # its own count finishes nothing, the page does
        assert (p.casts, p.tier, p.done, p.checked) == (50, 50, False, False) and p.worth

    def test_a_page_that_counted_nothing(self):
        """Casts of another kibo, or none: two batches, then three casts a day, never "done" by themselves"""
        known = SkillProgress(species=500110, casts=25, tier=50, need=20, read=True, checked=True)
        for batch in range(1, MISS_LIMIT + 1):
            known.cast(5, '2026-12-30')
            page = SkillProgress(species=500110, casts=25, tier=50, need=20, read=True)
            page.follow(known)
            assert page.missed == batch and page.pending == 0 and page.checked
            assert goals([page]) == {500110: MISS_CASTS}
            known = page
        assert known.rests('2026-12-30') and not known.rests('2026-12-31')
        # the page counts again
        known.cast(3, '2026-12-31')
        page = SkillProgress(species=500110, casts=28, tier=50, need=20, read=True)
        page.follow(known)
        assert page.missed == 0 and not page.rests('2026-12-31') and goals([page]) == {500110: 22}

    def test_old_done_entries_are_unchecked(self, tmp_path):
        """Records up to 0.4.77: 50 casts of the own count were done, nobody looked at the page again"""
        file = ConfigFile('apc', 'kiboskill', folder=str(tmp_path))
        file.save({'species': {'500041': dict(casts=50, tier=50, done=True, exp=0, need=20, read=True),
                               '500057': dict(casts=50, tier=50, done=True, need=20, read=True, checked=True),
                               '500079': dict(casts=25, tier=50, done=False, need=20, read=True)}})
        record = SkillRecord(file)
        assert unchecked(record, [500041, 500057, 500079]) == [500041]
        assert [p.species for p in choose(record, [500041, 500057, 500079])] == [500079]

    def test_priority(self):
        cheap = SkillProgress(species=1, casts=0, tier=3, need=10, read=True)
        nearly = SkillProgress(species=2, casts=9, tier=10, need=10, read=True)
        far = SkillProgress(species=3, casts=25, tier=50, need=30, read=True)
        assert nearly.priority > cheap.priority > far.priority
        assert not SkillProgress(species=4, done=True).worth
        assert not SkillProgress(species=5, need=0).worth

    def test_choose(self, tmp_path):
        record = SkillRecord(ConfigFile('apc', 'kiboskill', folder=str(tmp_path)))
        record.set(SkillProgress(species=10, casts=0, tier=3, need=30, read=True))
        record.set(SkillProgress(species=11, casts=10, tier=15, need=10, read=True))
        record.set(SkillProgress(species=12, done=True, read=True))
        record.set(SkillProgress(species=13, casts=2, tier=3, need=10, read=True))
        # 14 was never read: assumed at 0/3 of the lowest band
        targets = choose(record, [10, 11, 12, 13, 14])
        assert [p.species for p in targets] == [13, 10, 14]
        assert not targets[2].read
        # on through 3/10 and 10/15, not 15/25
        assert goals(targets) == {13: 13, 10: 15, 14: 15}
        assert goals([SkillProgress(species=1, casts=12, tier=15)]) == {1: 3}
        assert goals([SkillProgress(species=1, casts=20, tier=25)]) == {1: 5}
        assert goals([SkillProgress(species=1, casts=30, tier=50)]) == {1: 20}
        # only kibo at hand
        assert [p.species for p in choose(record, [11, 12])] == [11]

    def test_record(self, tmp_path):
        file = ConfigFile('apc', 'kiboskill', folder=str(tmp_path))
        record = SkillRecord(file)
        record.set(SkillProgress(species=500357, casts=3, tier=10, exp=10, need=20, read=True))
        record.spend('2026-12-18', 100)
        record.spend('2026-12-18', 50)
        record.save()
        again = SkillRecord(file)
        assert again.get(500357).casts == 3 and again.get(500357).need == 20
        assert again.spent('2026-12-18') == 150 and again.spent('2026-12-19') == 0
        assert not again.get(500001).read


class TestNames:
    def test_species_by_name(self):
        table = species_by_name()
        assert table['雷灵苞'] == 500164
        # two cards of one name, their pictures tell them
        assert '苗鸡' not in table
        assert name_groups()[CHICK] == name_groups()[CHICK_A] == (CHICK, CHICK_A)

    def test_resolve(self):
        table = species_by_name()
        assert resolve_species('伶牙狼', table) == 500092
        assert resolve_species('伶牙娘', table) == 500092
        assert resolve_species('家园中', table) is None
        assert resolve_species('', table) is None

    @pytest.mark.parametrize('text, name', [
        ('异色森彩灵蝶', '森彩灵蝶'), ('异色尾火羊', '尾火羊'), ('星彩绒绒云', '绒绒云'), ('异色铁鬃霸主', '铁鬃霸主'),
        ('森彩灵蝶', '森彩灵蝶')])
    def test_both_looks(self, text, name):
        """A player's list, 12-30: the only 森彩灵蝶 and 尾火羊 were 异色 ones and counted for nothing"""
        table = species_by_name()
        assert resolve_species(text, table) == table[name]

    @pytest.mark.parametrize('text', ['竖耳', '绒花', '炎甲', '烈猛', '小狼'])
    def test_half_a_name_is_none(self, text):
        """竖耳蝠, 雪绒花, 炎晶甲, 烈猛鲨, 小雪狼 cut off (same list) were 绒耳, 绒耳, 炎豹, 烈豹, 迅狼"""
        assert resolve_species(text, species_by_name()) is None


class TestCells:
    """The species of the cells of the list, by picture"""

    @image('kibo_skill/kibo_list_house10.webp')
    def test_names_misread(self, main: KiboSkill):
        frame = main.device.image
        cn = [OCR_KIBO_CELLS[2][9].ocr_single_line(frame), OCR_KIBO_CELLS[1][7].ocr_single_line(frame)]
        table = species_by_name()
        assert cn[0] != '覆甲犰' and resolve_species(cn[0], table) is None
        assert cell_told(frame, 2, 9) == (table['覆甲犰'], ()) and cell_told(frame, 1, 7) == (table['雾粘蛙'], ())
        # every one of the house
        assert all(cell_told(frame, r, c)[0] for r in range(3) for c in range(10))

    @image('kibo_skill/kibo_list_house10.webp')
    def test_a_pair_by_its_leaves(self, main: KiboSkill):
        frame = main.device.image
        assert cell_told(frame, 0, 5) == (HEN, ()) and cell_told(frame, 2, 4) == (CHICK, ())
        # its other look has colours nobody knows: said, not guessed
        assert cell_told(frame, 2, 4, '星彩苗鸡') == (0, (CHICK, CHICK_A))
        assert cell_told(frame, 2, 4, '异色苗鸡') == (0, (CHICK, CHICK_A))

    @image('team/kibo_picker_home.webp')
    def test_the_other_form(self, main: KiboSkill):
        # the brown leaves of NO.13A
        assert cell_told(main.device.image, 0, 0) == (HEN_A, ())
        assert cell_told(main.device.image, 1, 4) == (HEN, ())

    @image('team/kibo_picker_home.webp')
    def test_the_leaves_of_another_colour(self, main: KiboSkill):
        frame = main.device.image.copy()
        window = team_picker.cell_window(frame, 0, 0)
        window[..., [0, 2]] = window[..., [2, 0]]
        assert team_picker.told_apart(window, HEN_A, [HEN]) == 0

    @image('team/kibo_picker_home.webp')
    def test_at_work(self, main: KiboSkill):
        # 家园中 on its label: which one it is, it is not free
        frame = main.device.image
        assert team_picker.label_busy(OCR_KIBO_CELLS[1][2].ocr_single_line(frame)) == 'home'
        assert cell_told(frame, 1, 2) == (species_by_name()['浮云'], ())

    @image('team/kibo_picker_lit.webp')
    def test_one_picture_of_two(self, main: KiboSkill):
        # 暗夜守望者 has a picture of its own, 火花雀 and 小火球 share one: the name decides
        names = species_by_name()
        assert cell_told(main.device.image, 0, 7)[0] == names['暗夜守望者']

    @image('team/kibo_picker_names.webp')
    def test_a_kibo_of_the_squad(self, main: KiboSkill):
        """12-30: 兔耳鳐 and 星鳐 of the last batch, dimmed under a glow, were read as 免耳解 and 星"""
        frame, own = main.device.image, [('影蝠', 80), ('嗔怨坊', 56), ('暗夜守望者', 80)]
        bat = species_by_name()['影蝠']
        for text in ('', '免耳解'):
            assert cell_told(frame, 0, 4, text)[0] == 0
            assert cell_told(frame, 0, 4, text, own) == (bat, ())
        # its slot was not read: nobody
        assert cell_told(frame, 0, 4, '', own[1:]) == (0, ())
        # and only where the glow is: 家园中 stays what its picture says
        assert cell_told(frame, 0, 2, '', own) == (species_by_name()['尾火羊'], ())

    @image('team/kibo_picker_home.webp')
    def test_which_one_is_at_work(self, main: KiboSkill):
        """19 of the 22 not told on 12-30: 家园中 hides their feet"""
        names, frame = species_by_name(), main.device.image
        for (row, col), name in {(0, 1): '木灵朵', (0, 2): '木灵朵', (1, 0): '加杜', (2, 4): '加杜'}.items():
            assert cell_told(frame, row, col) == (names[name], ())
        # one picture of two
        assert cell_told(frame, 0, 6) == (0, tuple(sorted((names['加多利'], names['木钉']))))

    @image('kibo_skill/kibo_list_house10.webp')
    def test_twins(self, main: KiboSkill):
        names, frame = species_by_name(), main.device.image
        assert cell_told(frame, 2, 5) == (names['火花雀'], ())
        assert cell_told(frame, 2, 5, '小火球') == (names['小火球'], ())
        assert cell_told(frame, 2, 5, '') == (0, tuple(sorted((names['火花雀'], names['小火球']))))

    @image('team/kibo_picker_home.webp')
    def test_no_name_is_read_that_nobody_needs(self, main: KiboSkill, monkeypatch):
        """12-30: 600 names were read, 0.2 to 0.4 s each on a busy host, those of the busy kibo too"""
        frame, read = main.device.image, []
        scores = team_picker.house_scores(frame, [(r, c) for r in range(3) for c in range(10)])
        monkeypatch.setattr('module.ocr.ocr.Ocr.ocr_single_line', lambda ocr, image: read.append(ocr.name) or '')
        busy = [(r, c) for r, c in scores if cell_kibo(frame, r, c, species_by_name(), scores[(r, c)]).busy]
        assert len(busy) == 21 and (0, 8) in busy and (1, 3) not in busy
        assert not {f'OCR_KIBO_CELL_{r}_{c}' for r, c in busy} & set(read) and len(read) <= 5

    def test_nothing_there(self):
        assert cell_told(BLACK, 0, 0, '') == (0, ())
        assert cell_told(BLACK, 0, 0, '苗鸡') == (0, (CHICK, CHICK_A))


class TestDetail:
    @image('kibo_skill/detail_0of3.webp')
    def test_zero(self, main: KiboSkill):
        assert main.appear(CODEX_DETAIL_CHECK)
        p = main.skill_detail_read(500262)
        assert (p.casts, p.tier, p.done, p.exp, p.need) == (0, 3, False, 0, 10)

    @image('kibo_skill/detail_2of3.webp')
    def test_two(self, main: KiboSkill):
        p = main.skill_detail_read(500164)
        assert (p.casts, p.tier, p.done) == (2, 3, False)

    @image('kibo_skill/detail_3of10_two_lines.webp')
    def test_two_lines(self, main: KiboSkill):
        assert skill_text_two_lines(main.device.image)
        p = main.skill_detail_read(500357)
        assert (p.casts, p.tier, p.done, p.exp, p.need) == (3, 10, False, 10, 20)

    @image('kibo_skill/detail_done_two_lines.webp')
    def test_done(self, main: KiboSkill):
        assert skill_task_checked(main.device.image)
        p = main.skill_detail_read(500816)
        assert p.done and (p.exp, p.need) == (10, 30)

    def test_text_tier(self):
        assert skill_text_tier(['累计释放波河狸主动战斗技能3次', '0/3']) == 3
        assert skill_text_tier(['累计释放暗夜守望者主动战斗技', '能50次']) == 50
        assert skill_text_tier(['モーモのアクティブスキルを', '50回発動する', '36/50']) == 50
        # the level card below it, 46/50 is no count of casts
        assert skill_text_tier(['波河狸的等级达到50级', '46/50']) == 0
        assert skill_text_tier(['', '']) == 0 and skill_text_tier(['累计释放波河狸主动战斗技能7次']) == 0

    @image('kibo_skill/detail_done_two_lines.webp')
    def test_a_check_is_not_enough(self, main: KiboSkill, monkeypatch):
        """The green check of a lower tier, or of another card: the text has to say 50"""
        monkeypatch.setattr('tasks.kibo_skill.skill.skill_text_tier', lambda lines: 25)
        p = main.skill_detail_read(500816)
        assert (p.casts, p.tier, p.done) == (25, 50, False)
        monkeypatch.setattr('tasks.kibo_skill.skill.skill_text_tier', lambda lines: 0)
        assert main.skill_detail_read(500816) is None

    @image('kibo_skill/detail_0of3.webp')
    def test_counter_of_another_card(self, main: KiboSkill, monkeypatch):
        monkeypatch.setattr('tasks.kibo_skill.skill.parse_counter', lambda text: (46, 50))
        assert main.skill_detail_read(500262) is None

    @image('kibo_skill/codex_cards.webp')
    def test_cards_not_detail(self, main: KiboSkill):
        assert not main.appear(CODEX_DETAIL_CHECK)


class TestStage:
    @image('kibo_skill/stage_kibo_ready.webp')
    def test_ready(self, main: KiboSkill):
        center, radius = KIBO_SKILL_RING
        assert ring_fill(main.device.image, center, radius) > 0.9
        # The protagonist (slot 3) on the field, 1 and 2 at the side
        assert main.team_side_slots() == [1, 2]

    @image('kibo_skill/stage_kibo_charging.webp')
    def test_charging(self, main: KiboSkill):
        center, radius = KIBO_SKILL_RING
        assert ring_fill(main.device.image, center, radius) < 0.5


class TestPreset:
    @image('kibo_skill/squad_list_bottom.webp')
    def test_rows_bottom(self, main: KiboSkill):
        rows = main.skill_preset_rows()
        assert sorted(rows) == [8, 9, 10] and rows[10] > rows[9] > rows[8]

    @image('kibo_skill/squad_list_top.webp')
    def test_rows_top(self, main: KiboSkill):
        # the level labels of the cards (Lv.70) are no rows
        assert sorted(main.skill_preset_rows()) == [1, 2, 3, 4]


class TestKiboList:
    @image('kibo_skill/kibo_list_slot1_empty.webp')
    def test_slot_empty(self, main: KiboSkill):
        # a second tap on the kibo of a slot took it off (live 12-19)
        assert main.appear(KIBO_PICK_CHECK)
        assert [main.skill_kibo_slot_empty(slot) for slot in (1, 2, 3)] == [True, True, False]

    @image('kibo_skill/kibo_list_house10.webp')
    def test_house_with_two_digits(self, main: KiboSkill):
        # the template of 奇波小屋 has no number, 奇波小屋10号 is the kibo list too
        assert main.appear(KIBO_PICK_CHECK)
        assert main.team_kibo_page() == 10
        assert [main.skill_kibo_slot_empty(slot) for slot in (1, 2, 3)] == [True, True, False]

    @image('kibo_skill/kibo_list_house10.webp')
    def test_scan_walks_the_houses(self, main: KiboSkill, monkeypatch):
        # 12-21 14:42: the scan called team_kibo_flip() without the house on show, TypeError after the first house
        # (hidden by the restore of the squad, which stood in 编队's question until GameStuckError)
        state = {'house': 1}
        flips = []

        def flip(arrow, current):
            flips.append(current)
            # three houses, the arrow of the last goes round to the first
            state['house'] = current + 1 if current < 3 else 1
            return state['house']

        toggled = []
        monkeypatch.setattr(main, 'team_toggle_names', lambda on: toggled.append(on) or True)
        monkeypatch.setattr(main, 'team_kibo_open', lambda slot: True)
        monkeypatch.setattr(main, 'team_kibo_goto', lambda page: True)
        monkeypatch.setattr(main, 'team_kibo_page', lambda: state['house'])
        monkeypatch.setattr(main, 'team_kibo_flip', flip)
        monkeypatch.setattr(main.device, 'screenshot', lambda: main.device.image)
        found = main.skill_kibo_scan()
        assert flips == [1, 2, 3] and toggled == [True]
        assert found and all(spots[0][0] == 1 for spots in found.values())
        # every cell of a species, in every house: 伶牙狼 twice in this one
        assert found[500092] == [(h, r, c) for h in (1, 2, 3) for r, c in ((1, 8), (2, 0))]
        assert CHICK in found and HEN in found

    @image('kibo_skill/kibo_list_house10.webp')
    def test_the_last_house_has_no_arrow(self, main: KiboSkill, monkeypatch):
        assert main.team_kibo_arrow(KIBO_NEXT) and main.team_kibo_arrow(KIBO_PREV)
        x1, y1, x2, y2 = KIBO_NEXT.area
        main.device.image = main.device.image.copy()
        main.device.image[y1:y2, x1:x2] = 166
        assert not main.team_kibo_arrow(KIBO_NEXT)
        for name in ('team_toggle_names', 'team_kibo_open', 'team_kibo_goto'):
            monkeypatch.setattr(main, name, lambda *args: True)
        monkeypatch.setattr(main, 'team_kibo_page', lambda: 80)
        monkeypatch.setattr(main.device, 'screenshot', lambda: main.device.image)
        monkeypatch.setattr(main, 'team_kibo_flip', lambda arrow, current: pytest.fail('tapped without an arrow'))
        assert main.skill_kibo_scan()

    @pytest.fixture
    def scan(self, monkeypatch):
        def go(shown, house=1, blank=False):
            main = KiboSkill(Config('template', task='KiboSkill'), device=ScreenshotDevice(BLACK))
            monkeypatch.setattr('tasks.tool.team.save_frame', lambda *args: 'log/team/kibo_list.png')
            for name in ('team_toggle_names', 'team_kibo_goto'):
                monkeypatch.setattr(main, name, lambda *args: True)
            monkeypatch.setattr(main, 'team_kibo_open', lambda slot: shown or main.team_kibo_shut())
            monkeypatch.setattr(main, 'team_kibo_page', lambda: house)
            monkeypatch.setattr(main.device, 'screenshot', lambda: main.device.image)
            monkeypatch.setattr('tasks.kibo_skill.skill.team_picker.cell_occupied', lambda image, r, c: not blank)
            monkeypatch.setattr('tasks.kibo_skill.skill.cell_kibo', lambda *args: CellKibo(text='C'))
            return main.skill_kibo_scan(), main.team_list_shut
        return go

    def test_a_list_not_read_is_not_an_empty_one(self, scan):
        # 12-26 10:24: a list that did not open was reported as "No kibo at hand has a skill task left"
        assert scan(shown=False) == (None, True)
        assert scan(shown=True, house=0) == (None, True)
        assert scan(shown=True) == (None, True), 'kibo there, none of their names read'
        assert scan(shown=True, blank=True) == ({}, False)

    @pytest.fixture
    def shown(self, monkeypatch):
        """The frame as the only house of the list"""
        def go(main):
            for name in ('team_toggle_names', 'team_kibo_open', 'team_kibo_goto'):
                monkeypatch.setattr(main, name, lambda *args: True)
            monkeypatch.setattr(main, 'team_kibo_page', lambda: 7)
            monkeypatch.setattr(main.device, 'screenshot', lambda: main.device.image)
            monkeypatch.setattr(main, 'team_kibo_arrow', lambda arrow: False)
            said = []
            monkeypatch.setattr('tasks.kibo_skill.skill.logger.info', said.append)
            return main.skill_kibo_scan(), said
        return go

    @image('team/kibo_picker_lit.webp')
    def test_a_slot_that_was_not_read(self, main: KiboSkill, shown, monkeypatch):
        """An empty slot has no dimmed kibo in the list, one that was not read has"""
        seen = []

        def cell(image, row, col, table, scores, own):
            seen.append(own)
            return CellKibo(species=500110)

        monkeypatch.setattr('tasks.kibo_skill.skill.cell_kibo', cell)
        own = [('', 0), ('嗔怨坊', 56), ('暗夜守望者', 80)]
        monkeypatch.setattr(main, 'team_slots_kibo', lambda: own)
        monkeypatch.setattr(main, 'skill_kibo_slot_empty', lambda slot: slot == 1)
        shown(main)
        assert seen and all(kibo == own for kibo in seen)
        seen.clear()
        monkeypatch.setattr(main, 'skill_kibo_slot_empty', lambda slot: False)
        shown(main)
        assert seen and not any(seen)

    @image('kibo_skill/kibo_list_slot1_empty.webp')
    def test_one_at_work_and_one_free(self, main: KiboSkill, shown):
        """The first 音霸蛙 of the list is free, two behind it work; 闪闪萤 works first and has a free one"""
        found, _ = shown(main)
        names = species_by_name()
        assert found[names['音霸蛙']] == [(7, 1, 6)]
        assert found[names['闪闪萤']] == [(7, 2, 2)]
        assert names['闪闪萤'] in main.skill_busy
        # 霜灵偶 only works
        assert names['霜灵偶'] not in found and names['霜灵偶'] in main.skill_busy

    @image('kibo_skill/kibo_list_house10.webp')
    def test_a_name_that_is_nobody_is_said(self, main: KiboSkill, shown, monkeypatch):
        told = cell_kibo

        def without(frame, row, col, table, scores, own):
            if (row, col) == (1, 2):
                return CellKibo(text=OCR_KIBO_CELLS[row][col].ocr_single_line(frame))
            return told(frame, row, col, table, scores, own)

        monkeypatch.setattr('tasks.kibo_skill.skill.cell_kibo', without)
        text = OCR_KIBO_CELLS[1][2].ocr_single_line(main.device.image)
        _, said = shown(main)
        lines = [line for line in said if 'of the list not told' in line]
        assert len(lines) == 1 and f"'{text}' 7-2-3" in lines[0]
        assert main.skill_untold == 1


class TestLeave:
    @image('team/leave_preset_unset.webp')
    def test_leave_team_with_preset_unset(self, main: KiboSkill, monkeypatch):
        # 12-21 14:42 stuck frame: 编队 left from preset 10 asks 当前队伍预设尚未启用，您要直接退出吗？, nothing
        # answered it on the way to page_main. 确认 leaves, the active preset stays.
        clicks = []
        monkeypatch.setattr(main.device, 'click', lambda button: clicks.append(str(button)))
        assert main.ui_additional() is True
        assert clicks == ['POPUP_CONFIRM']

    @pytest.mark.usefixtures(jp.__name__)
    @image('team/jp_leave_preset_unset.webp')
    def test_leave_team_with_preset_unset_jp(self, main: KiboSkill, monkeypatch):
        # JP 12-21: 現在のチームプリセットはまだ出撃チームに設定されていません。… answered the same way
        clicks = []
        monkeypatch.setattr(main.device, 'click', lambda button: clicks.append(str(button)))
        assert main.ui_additional() is True
        assert clicks == ['POPUP_CONFIRM']


class TestRefused:
    @pytest.fixture
    def field(self, monkeypatch, tmp_path):
        """12-23 08:00:47: 编队 refused right after KiboCatch, 战斗中不可调整编队"""
        main = KiboSkill(Config('template', task='KiboSkill'), device=ScreenshotDevice(BLACK))
        main.steps, main.delays = [], []
        # If a fight goes on; None: it never ends
        main.fight = 0
        record = SkillRecord(ConfigFile('apc', 'kiboskill', folder=str(tmp_path)))
        monkeypatch.setattr(SkillRecord, 'for_config', classmethod(lambda cls, name: record))
        monkeypatch.setattr(main, 'team_land', lambda: main.steps.append('land') or True)

        def leave(seconds=40, clear_frames=3, *, check_challenge=False, fight=False):
            assert fight and not check_challenge
            main.steps.append('leave')
            return True

        def goto():
            main.steps.append('team')
            return main.fight == 0

        monkeypatch.setattr(main, 'field_leave_combat', leave)
        monkeypatch.setattr(main, 'team_goto', goto)
        monkeypatch.setattr(main, 'codex_claim', lambda: True)
        monkeypatch.setattr(main, 'skill_team_restore', lambda: True)
        monkeypatch.setattr(main.config, 'task_delay', lambda **kwargs: main.delays.append(kwargs))
        main.record = record
        return main

    def test_out_of_the_fight_first(self, field):
        assert field.skill_team_goto()
        assert field.steps == ['land', 'leave', 'team']
        assert not field.skill_team_refused

    def test_comes_back_three_times_a_day(self, field):
        field.fight = None
        for _ in range(4):
            field.run()
        assert field.delays == [{'minute': 30, 'server_update': True}] * 3 + [{'server_update': True}]
        # kept over a restart, new the next day
        assert SkillRecord(field.record.file).retries == 3
        assert field.record.retry('2099-01-01') and field.record.retries == 1

    def test_a_kibo_list_that_was_not_read(self, field, monkeypatch):
        """12-26: "No kibo at hand has a skill task left", the task was over until 04:00"""
        said, closed = [], []
        monkeypatch.setattr('tasks.kibo_skill.skill.logger.warning', said.append)
        monkeypatch.setattr(field, 'skill_team_open', lambda preset: True)
        monkeypatch.setattr(field, 'skill_team_members', lambda: True)
        monkeypatch.setattr(field, 'team_quick_close', lambda: closed.append(True))
        monkeypatch.setattr(field, 'team_confirm', lambda: pytest.fail('saved a preset nobody changed'))
        monkeypatch.setattr(field, 'skill_kibo_scan', lambda: setattr(field, 'team_list_shut', True))
        for _ in range(4):
            field.run()
        assert field.delays == [{'minute': 30, 'server_update': True}] * 3 + [{'server_update': True}]
        assert said == [LIST_SHUT] * 4 and len(closed) == 4
        # a run that reads it again is no retry
        monkeypatch.setattr(field, 'skill_kibo_scan', lambda: {})
        monkeypatch.setattr(field, 'team_confirm', lambda: False)
        field.run()
        assert field.delays[-1] == {'server_update': True} and LIST_SHUT not in said[4:]

    def test_a_run_that_was_not_refused_waits_for_the_next_day(self, field, monkeypatch):
        monkeypatch.setattr(field, 'skill_batches', lambda *args: None)
        field.run()
        assert field.delays == [{'server_update': True}]


class TestStageBack:
    @pytest.fixture
    def stage(self, monkeypatch):
        """12-24 05:45: the stage left into the world, the catalog did not open again"""
        main = KiboSkill(Config('template', task='KiboSkill'), device=ScreenshotDevice(BLACK))
        main.steps, main.ready, main.selected = [], [], True
        # The page may come late: one look per screenshot
        monkeypatch.setattr(main, 'loop', lambda **kwargs: iter(range(3)))
        monkeypatch.setattr(main, 'is_combat_ready', lambda: main.ready.pop(0) if main.ready else False)
        monkeypatch.setattr(main, 'ui_ensure', lambda page: main.steps.append(page.name))
        monkeypatch.setattr(main, 'dungeon_stage_set', lambda stage: main.steps.append('stage') or main.selected)
        monkeypatch.setattr(main, 'dungeon_difficulty_set', lambda stage, name: main.steps.append(name) or 1)
        return main

    def test_casts_go_on_after_the_world(self, stage, monkeypatch):
        """The visit after the world casts too, a stage that cannot be selected ends the casts"""
        # the catalog of the start, of the second visit only once it is opened
        stage.ready = [True]
        monkeypatch.setattr(stage.device, 'screenshot', lambda: BLACK)
        monkeypatch.setattr(stage, 'combat_prepare', lambda: stage.steps.append('enter') or True)
        monkeypatch.setattr(stage, 'skill_on_field', lambda slot: True)
        monkeypatch.setattr(stage, 'skill_cast', lambda: True)
        monkeypatch.setattr(stage, 'skill_stage_leave', lambda: stage.steps.append('leave'))
        done = stage.skill_cast_run({500110: 1}, {500110: 2}, deadline=float('inf'))
        assert done == {500110: 2}
        entered = ['page_dungeon_daily', 'stage', 'I']
        assert stage.steps == [*entered, 'enter', 'leave', *entered, 'enter', 'leave']

    def test_stage_not_found_again(self, stage, monkeypatch):
        stage.selected = False
        monkeypatch.setattr(stage, 'combat_prepare', lambda: pytest.fail('no stage to enter'))
        assert stage.skill_cast_run({500110: 1}, {500110: 2}, deadline=float('inf')) == {}


class TestBatchTime:
    @pytest.fixture
    def batches(self, monkeypatch, tmp_path):
        main = KiboSkill(Config('template', task='KiboSkill'), device=ScreenshotDevice(BLACK))
        main.casts = 0
        main.now = 1000.
        monkeypatch.setattr('tasks.kibo_skill.skill.time.time', lambda: main.now)
        # The page is read again after each batch, the count of the casts was right
        targets = [SkillProgress(species=500110, read=True, checked=True)]
        main.dropped = []
        monkeypatch.setattr('tasks.kibo_skill.skill.marks_drop', lambda config, species: main.dropped.append(species))
        monkeypatch.setattr('tasks.kibo_skill.skill.choose', lambda record, at_hand, **kwargs: targets)
        for name in ('skill_team_open', 'skill_team_members', 'team_confirm', 'team_squad_activate', 'skill_kibo_set',
                     'ui_goto_main'):
            monkeypatch.setattr(main, name, lambda *args: True)
        main.placed = []
        monkeypatch.setattr(main, 'skill_quiet_place', lambda: main.placed.append(main.casts))

        def scan():
            main.now += 90
            return {500110: [(1, 0, 0)]}

        def cast(slots, wanted, deadline):
            main.casts += 1
            main.now += 400
            return {500110: 3}

        monkeypatch.setattr(main, 'skill_kibo_scan', scan)
        monkeypatch.setattr(main, 'skill_cast_run', cast)
        main.record = SkillRecord(ConfigFile('apc', 'kiboskill', folder=str(tmp_path)))
        return main

    def test_no_batch_for_one_visit(self, batches):
        """250 s left after the first batch: the changes would take most of it"""
        batches.skill_batches(batches.record, 10, 1000. + 740, '2026-12-24')
        assert batches.casts == 1

    def test_next_batch(self, batches):
        batches.skill_batches(batches.record, 10, 1000. + 1100, '2026-12-24')
        assert batches.casts == 2 and batches.placed == [0, 1]

    def test_no_teleport_for_a_few_visits(self, batches, monkeypatch):
        monkeypatch.setattr('tasks.kibo_skill.skill.goals', lambda targets: {500110: PLACE_VISITS - 1})
        batches.skill_batches(batches.record, 10, 1000. + 740, '2026-12-24')
        assert batches.casts == 1 and not batches.placed

    @pytest.mark.parametrize('unread', [True, False])
    def test_nothing_left_is_said_only_of_every_house(self, batches, monkeypatch, unread):
        """House 12 not read: those behind it may have kibo with a task, so it is tried again"""
        said = []
        monkeypatch.setattr('tasks.kibo_skill.skill.logger.info', said.append)
        monkeypatch.setattr('tasks.kibo_skill.skill.choose', lambda record, at_hand, **kwargs: [])
        batches.skill_houses_unread = unread
        batches.skill_batches(batches.record, 10, 1000. + 1100, '2026-12-24')
        assert batches.team_list_shut == unread and batches.casts == 0
        assert any('No free kibo of the list' in line for line in said) != unread

    def test_no_kibo_put_on_the_preset(self, batches, monkeypatch):
        """Nothing on the slots: no stage is entered, the preset is not saved"""
        closed = []
        monkeypatch.setattr(batches, 'skill_kibo_set', lambda slot, species, spots: False)
        monkeypatch.setattr(batches, 'team_quick_close', lambda: closed.append(True))
        batches.skill_batches(batches.record, 10, 1000. + 1100, '2026-12-24')
        assert batches.casts == 0 and closed

    def test_first_batch_after_the_scan(self, batches):
        """The scan is done, its batch is not given up for the time the scan took"""
        batches.skill_batches(batches.record, 10, 1000. + 310, '2026-12-24')
        assert batches.casts == 1
        # Nobody knows any more who of the species on the preset is free
        assert batches.dropped == [500110]


class TestSlot:
    """Which kibo stands on the slot whose casts are counted"""

    @pytest.fixture
    def slot(self, monkeypatch):
        main = KiboSkill(Config('template', task='KiboSkill'), device=ScreenshotDevice(BLACK))
        main.tapped = []
        for name in ('team_kibo_open', 'team_kibo_goto'):
            monkeypatch.setattr(main, name, lambda *args: True)
        monkeypatch.setattr(main, 'team_settle', lambda seconds: None)
        monkeypatch.setattr(main, 'skill_kibo_slot_empty', lambda slot: False)
        monkeypatch.setattr(main.device, 'click', lambda button: main.tapped.append(button))
        monkeypatch.setattr(main.device, 'screenshot', lambda: main.device.image)
        return main

    def test_next_cell_when_one_is_refused(self, slot, monkeypatch):
        """One that works in the homestead is not taken, a free one of the species stands in another house"""
        took = [False, True]
        monkeypatch.setattr(slot, 'skill_slot_took', lambda *args: took.pop(0))
        spots = [(3, 0, 1), (8, 2, 4), (9, 0, 0)]
        assert slot.skill_kibo_set(1, 500110, spots)
        # the next batch starts with the one that was taken
        assert spots == [(8, 2, 4), (9, 0, 0)]

    def test_not_every_cell_of_the_box(self, slot, monkeypatch):
        tried = []
        monkeypatch.setattr(slot, 'skill_slot_took', lambda *args: tried.append(1) and False)
        assert not slot.skill_kibo_set(1, 500110, [(1, 0, c) for c in range(9)])
        assert len(tried) == CELL_TRIES

    @image('kibo_skill/kibo_list_house10.webp')
    def test_the_kibo_of_the_batch_before(self, main: KiboSkill):
        """Slot 3 has a kibo and the tap changed nothing: until 0.4.77 any kibo on it was good enough"""
        frame = main.device.image
        ident = team_picker.slot_kibo(frame, 3)[0]
        there = team_picker.fighters()[ident]
        before = team_picker.slot_window(frame, 3).copy()
        other = next(n for n in ('伶牙狼', '尾火羊') if n != there)
        assert main.skill_slot_took(3, there, before)
        assert not main.skill_slot_took(3, other, before)
        # and a slot that shows somebody else for sure is not taken either
        assert not main.skill_slot_took(3, other, np.zeros_like(before))


    def test_the_very_kibo_is_on_it(self, slot, monkeypatch):
        """No list is opened. A tap on it would take it off"""
        monkeypatch.setattr('tasks.kibo_skill.skill.team_picker.slot_shows', lambda image, slot, name: name == '伶牙狼')
        monkeypatch.setattr(slot, 'team_kibo_open', lambda slot: pytest.fail('list opened'))
        wolf = species_by_name()['伶牙狼']
        slot.skill_slots = {2: (wolf, (9, 0, 6))}
        assert slot.skill_kibo_set(2, wolf, [(9, 0, 6), (10, 0, 0)]) and not slot.tapped

    def test_not_if_the_slot_shows_another(self, slot, monkeypatch):
        monkeypatch.setattr('tasks.kibo_skill.skill.team_picker.slot_shows', lambda *args: False)
        monkeypatch.setattr(slot, 'skill_slot_took', lambda *args: True)
        slot.skill_slots = {2: (500110, (9, 0, 6)), 3: (500092, (4, 1, 1))}
        assert slot.skill_kibo_set(2, 500110, [(9, 0, 6)]) and slot.tapped
        # the kibo of slot 3 goes over to slot 1, a slot has one kibo and a kibo one slot
        assert slot.skill_kibo_set(1, 500092, [(4, 1, 1)])
        assert slot.skill_slots == {2: (500110, (9, 0, 6)), 1: (500092, (4, 1, 1))}


class TestSlotPlan:
    """12-30: 22 turns of houses for the three kibo of a batch, 1.5 s each"""

    @staticmethod
    def plan(slots, at_hand):
        main = KiboSkill(Config('template', task='KiboSkill'), device=ScreenshotDevice(BLACK))
        main.skill_slots = slots
        order = main.skill_kibo_plan([SkillProgress(species=s) for s in at_hand], at_hand)
        return [p.species for p in order]

    def test_each_where_its_list_opens_nearby(self):
        # the lists open at houses 1, 9 and 11: 1 + 1 + 1 turns, 27 in the order of the targets
        at_hand = {1: [(12, 0, 0)], 2: [(2, 0, 0)], 3: [(8, 0, 0)]}
        assert self.plan({2: (7, (9, 1, 6)), 3: (8, (11, 2, 2))}, at_hand) == [2, 3, 1]

    def test_the_nearest_free_one_first(self):
        at_hand = {1: [(2, 0, 0), (10, 0, 0), (13, 0, 0)]}
        assert self.plan({1: (7, (12, 0, 0))}, at_hand) == [1]
        assert at_hand[1] == [(13, 0, 0), (10, 0, 0), (2, 0, 0)]

    def test_a_kibo_keeps_its_slot(self):
        # both orders need no turn, its other free one stands in the list before it
        at_hand = {1: [(5, 0, 0)], 2: [(5, 0, 1), (5, 0, 2)]}
        assert self.plan({1: (2, (5, 0, 2)), 2: (7, (5, 1, 0))}, at_hand) == [2, 1]
        assert at_hand[2][0] == (5, 0, 2)

    def test_an_empty_squad(self):
        assert sorted(self.plan({}, {1: [(3, 0, 0)], 2: [(1, 0, 0)], 3: [(2, 0, 0)]})) == [1, 2, 3]


class TestQuietPlace:
    """The world around the character is loaded on every way out of the stage: 33 s in 夏露露村, 19 s at 壬阳关"""

    @pytest.fixture
    def place(self, monkeypatch):
        def go(found, locked=(), activated=()):
            main = KiboSkill(Config('template', task='KiboSkill'), device=ScreenshotDevice(BLACK))
            main.went = []
            monkeypatch.setattr(main, 'world_teleports_load', lambda: None)
            main.teleport_locked = {Teleport.find(node) for node in locked}
            main.teleports_activated = {Teleport.find(node) for node in activated}
            monkeypatch.setattr(main, 'world_position', lambda: found)
            monkeypatch.setattr(main, 'map_init', lambda *args: None)
            monkeypatch.setattr(main, 'teleport', lambda node: main.went.append(node.id) or node.id != 1010009)
            main.skill_quiet_place()
            main.skill_quiet_place()
            return main.went
        return go

    def test_once_a_run(self, place):
        far = MapPlane.find(100000), (5000., 5000.)
        assert place(far, activated=[1000005]) == [1000005]
        # the first is refused, the other one is tried
        assert place(far) == [1010009, 1000005]
        assert place(far, locked=[1010009]) == [1000005]
        assert place(far, locked=QUIET_NODES) == []

    def test_stays_where_it_is_fast(self, place):
        node = Teleport.find(1010009)
        x, z = node.landing[:2]
        assert place((node.arrival_plane, (x + 100, z))) == []
        assert place((node.arrival_plane, (x + 200, z)), activated=[1000005]) == [1000005]

    def test_nobody_knows_where(self, place):
        assert place(None) == []

    def test_no_special_hunt_with_the_squad_of_the_casts(self, monkeypatch):
        """A special kibo waits: the first teleport of a task goes back to it, this one does not"""
        main = KiboSkill(Config('template', task='KiboSkill'), device=ScreenshotDevice(BLACK))
        node, went, hunts, leaves = Teleport.find(1010009), [], [], []
        places = SimpleNamespace(due=lambda done=(), **kwargs: None if done else {'x': 1., 'z': 2.})
        monkeypatch.setattr(SpecialPlaces, 'for_config', classmethod(lambda cls, config: places))
        monkeypatch.setattr(SpecialPlaces, 'key', staticmethod(lambda row: 'key'))
        monkeypatch.setattr('tasks.kibo.box_full.kibo_box_room', lambda ui: True)
        monkeypatch.setattr(LostCards, 'for_config', classmethod(
            lambda cls, config: SimpleNamespace(is_over=lambda **kwargs: False)))
        monkeypatch.setattr(main, '_special_react', lambda react: hunts.append(react))
        monkeypatch.setattr(BigMap, 'teleport', lambda self, teleport: went.append(teleport) or True)
        monkeypatch.setattr(main, 'world_teleports_load', lambda: None)

        def position():
            leaves.append(main.WORLD_LEAVE_INDOORS)
            return MapPlane.find(100000), (5000., 5000.)

        monkeypatch.setattr(main, 'world_position', position)
        main.skill_quiet_place()
        assert went == [node] and not hunts and leaves == [False]
        # the tracker knows where she landed, and both are as before for the rest of the run
        assert main.minimap.plane == node.arrival_plane.id
        assert main.WORLD_LEAVE_INDOORS and main.SPECIAL_WATCH
        main.teleport(node)
        assert len(hunts) == 1


class TestPages:
    """What the codex says goes before the own count"""

    @pytest.fixture
    def main(self, monkeypatch, tmp_path):
        main = KiboSkill(Config('template', task='KiboSkill'), device=ScreenshotDevice(BLACK))
        main.record = SkillRecord(ConfigFile('apc', 'kiboskill', folder=str(tmp_path)))
        main.skill_unread, main.skill_refused, main.skill_busy, main.skill_same = set(), set(), set(), set()
        main.pages, main.looks = {}, []

        def read(species):
            main.looks.append(species)
            casts = main.pages.get(species)
            if casts is None:
                return None
            tier = next((t for t in SKILL_TIERS if t > casts), 50)
            return SkillProgress(species=species, casts=casts, tier=tier, done=casts == 50, need=20, read=True)

        monkeypatch.setattr(main, 'skill_codex_read', read)
        return main

    def targets(self, main, at_hand):
        return main.skill_targets(main.record, at_hand, '2026-12-30', float('inf'))

    def test_read_again_before_the_next_batch(self, main):
        known = SkillProgress(species=500041, casts=0, tier=3, need=20, read=True, checked=True)
        known.cast(15, '2026-12-30')
        main.record.set(known)
        main.pages = {500041: 12}
        got = self.targets(main, {500041: [(1, 0, 0)]})
        assert main.looks == [500041] and [(p.casts, p.tier) for p in got] == [(12, 15)]

    def test_done_by_an_old_count_is_read_again(self, main):
        """A player, 12-30: 15 species done that day, no page read after a cast"""
        for species in (500041, 500057):
            main.record.set(SkillProgress(species=species, casts=50, tier=50, done=True, need=20, read=True))
        main.pages = {500041: 50, 500057: 41}
        at_hand = {500041: [(1, 0, 0)], 500057: [(1, 0, 1)]}
        assert [(p.species, p.casts) for p in self.targets(main, at_hand)] == [(500057, 41)]
        assert main.record.get(500041).done and main.record.get(500041).checked
        # not a second time
        main.looks.clear()
        assert self.targets(main, at_hand) and main.looks == []

    def test_a_page_not_read_is_no_loop(self, main):
        at_hand = {500041: [(1, 0, 0)]}
        assert self.targets(main, at_hand) == [] and main.looks == [500041]
        assert at_hand == {} and main.skill_summary(main.record)['unread'] == [500041]

    @pytest.mark.parametrize('counted', [CHICK, CHICK_A])
    def test_a_pair_is_booked_by_its_pages(self, main, counted):
        """The picture says NO.12, the casts count for the page that rose"""
        for species in (CHICK, CHICK_A):
            main.record.set(SkillProgress(species=species, casts=3, tier=10, need=20, read=True, checked=True))
        main.record.get(CHICK).cast(12, '2026-12-30')
        main.pages = {CHICK: 3, CHICK_A: 3, counted: 15}
        at_hand = {CHICK: [(5, 0, 4)]}
        main.skill_pairs_book(main.record, at_hand, [CHICK])
        assert sorted(main.looks) == [CHICK, CHICK_A]
        assert {s: main.record.get(s).casts for s in (CHICK, CHICK_A)} == main.pages
        assert at_hand == {counted: [(5, 0, 4)]}

    def test_a_done_one_of_a_pair_is_not_read_again(self, main):
        """The live run of 12-30 read the done page of NO.13 three times, 5 to 13 s each"""
        main.record.set(SkillProgress(species=HEN, casts=50, tier=50, done=True, need=20, read=True, checked=True))
        main.pages = {HEN_A: 0}
        assert [p.species for p in self.targets(main, {HEN_A: [(1, 0, 0)]})] == [HEN_A]
        main.record.get(HEN_A).cast(3, '2026-12-30')
        main.pages = {HEN_A: 3}
        main.skill_pairs_book(main.record, {HEN_A: [(1, 0, 0)]}, [HEN_A])
        assert main.looks == [HEN_A, HEN_A] and main.record.get(HEN_A).casts == 3

    def test_a_pair_whose_page_is_not_read_books_nothing(self, main):
        for species in (CHICK, CHICK_A):
            main.record.set(SkillProgress(species=species, casts=3, tier=10, need=20, read=True, checked=True))
        main.record.get(CHICK).cast(12, '2026-12-30')
        main.pages = {CHICK_A: 3}
        at_hand = {CHICK: [(5, 0, 4)]}
        main.skill_pairs_book(main.record, at_hand, [CHICK])
        assert main.record.get(CHICK).casts == 3 and at_hand == {}

    def test_what_is_open_and_why(self, main, monkeypatch):
        ids = sorted(SKILL_SPECIES)
        monkeypatch.setattr('tasks.kibo_skill.skill.CodexRecord.is_missing', lambda self, species: species == ids[5])
        main.record.set(SkillProgress(species=ids[0], done=True, casts=50, tier=50, read=True))
        main.record.set(SkillProgress(species=ids[1], need=0, read=True))
        main.record.set(SkillProgress(species=ids[2], missed=MISS_LIMIT, need=20, read=True))
        main.skill_at_hand = {ids[2], ids[3]}
        main.skill_busy = {ids[4], ids[3]}
        main.skill_same = {ids[6]}
        main.skill_refused = {ids[7]}
        groups = main.skill_summary(main.record)
        assert {key: s for key, s in groups.items() if s and key != 'absent'} == {
            'done': [ids[0]], 'top': [ids[1]], 'uncounted': [ids[2]], 'time': [ids[3]], 'busy': [ids[4]],
            'missing': [ids[5]], 'same': [ids[6]], 'refused': [ids[7]]}
        assert len(groups['absent']) == len(SKILL_SPECIES) - 8
        said = []
        monkeypatch.setattr('tasks.kibo_skill.skill.logger.info', said.append)
        main.skill_summary_log(main.record)
        # every kibo of the list was told: the others are not in it
        assert '奇波列表里没有，抓到后才能放 208' in said[-1] and '没认出' not in said[-1]
        assert '列表里只有一只可能是它（同名或同图，异色 / 星彩的分不出），没有放 1' in said[-1]
        main.skill_untold = 3
        assert len(main.skill_summary(main.record)['unsure']) == 208 and not main.skill_summary(main.record)['absent']
        main.skill_summary_log(main.record)
        assert '或是没认出的 3 只里的 208' in said[-1] and 'the 3 not recognised 208' in said[-1]
        assert '1 种全部完成，215 种还没完成' in said[-1] and '只有在家园工作或骑乘中的 1' in said[-1]
        assert '1 kibo finished, 215 still open' in said[-1] and '1 種が完了、215 種が未完了' in said[-1]
