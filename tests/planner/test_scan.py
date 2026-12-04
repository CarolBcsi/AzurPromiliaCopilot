from alasio.testing.screenshot import image

from module.ocr.ocr import Digit
from tasks.grow.keywords import ExpItem, TalentRune
from tasks.item.icon import ItemIcon, SCALE_BAG
from tasks.item.keywords import Item
from tasks.planner.model import AVATAR, StarState
from tasks.planner.planner import Planner
from tasks.planner.scan import (
    OCR_CHAR_NAME, find_roster_ys, parse_gear_title, parse_roman, parse_star_state)
from tasks.planner.stock import (
    BAG_GRID, BAG_SUB_TAB, OCR_BAG_DETAIL_TITLE, OCR_BAG_UNI, count_area, parse_uni, resolve_rune_box)


class TestCharacterName:
    @image('grow/character_member.webp')
    def test_member(self, main: Planner):
        assert main.character_name() == '末音'
        assert OCR_CHAR_NAME.ocr_single_line(main.device.image).id == 109001
        assert OCR_CHAR_NAME.has_text is True

    @image('grow/character_avatar.webp')
    def test_avatar(self, main: Planner):
        # The player's name there is masked in the frame; no character of the game data is the avatar
        assert main.character_name() == AVATAR
        assert OCR_CHAR_NAME.has_text is False

    @image('planner/character_no_kibo.webp')
    def test_no_kibo_member(self, main: Planner):
        assert main.character_name() == '卡塔露'
        assert main.character_kibo_level() == 0
        assert find_roster_ys(main.device.image) == [178, 258, 338, 418, 498, 578]

    def test_no_kit_for_unknown_text(self):
        assert OCR_CHAR_NAME.format_result('一个玩家的名字') is None
        assert OCR_CHAR_NAME.has_text is True
        assert OCR_CHAR_NAME.format_result('') is None
        assert OCR_CHAR_NAME.has_text is False
        assert OCR_CHAR_NAME.format_result('涂山小玉').cn == '涂山小玉'


class TestStarAndGear:
    @image('grow/star_tab.webp')
    def test_star(self, main: Planner):
        rank, runes = main.star_read()
        # The avatar at 临阶度 III: four runes can be given, 铁鬃统御·烁 not
        assert rank == 3
        assert runes == [('可赐予', '狼神之影·烁'), ('可赐予', '花之冠冕·烁'), ('可赐予', '披荆斩棘·烁'),
                         ('未赐予', '铁鬃统御·烁'), ('可赐予', '花之冠冕·烁')]

    @image('planner/star_tab_partial.webp')
    def test_star_partial(self, main: Planner):
        rank, runes = main.star_read()
        assert rank == 4
        # Screen slot 4 (雾月之心·辉 可赐予) maps to table index 3
        assert parse_star_state(rank, runes) == StarState(rank=4, slotted=(True, True, True, False, True))

    @image('planner/star_tab_full.webp')
    def test_star_full(self, main: Planner):
        rank, runes = main.star_read()
        assert rank == 5
        assert all(TalentRune.find_ocr(name) is not None for _, name in runes)
        assert parse_star_state(rank, runes) == StarState(rank=5, slotted=(True, True, True, True, True))

    @image('grow/gear_replace.webp')
    def test_gear_title(self, main: Planner):
        assert main.replace_tab_read() == '手饰'
        assert main.gear_title_read() == ('卓行先锋之戒', 0)
        assert main.gear_quality_read().cn == '进阶'
        assert main.replace_is_equipped() is True

    @image('planner/gear_replace_armor.webp')
    def test_gear_title_armor(self, main: Planner):
        assert main.replace_tab_read() == '上装'
        assert main.gear_title_read() == ('游历者之铠', 0)
        assert main.gear_quality_read().cn == '新手'
        assert main.replace_is_equipped() is True

    @image('planner/gear_replace_short.webp')
    def test_gear_title_short(self, main: Planner):
        assert main.replace_tab_read() == '头饰'
        assert main.gear_title_read() == ('望月之芳', 1)
        assert main.gear_quality_read().cn == '史诗'
        assert main.replace_is_equipped() is True

    @image('planner/soul_replace_empty.webp')
    def test_empty_soul_slot(self, main: Planner):
        # Empty slot previews an unequipped bag 灵子 with bottom button 装备 (must not be counted)
        assert main.replace_tab_read() == '灵子'
        assert main.replace_is_equipped() is False

    def test_parse(self):
        assert parse_gear_title('卓行先锋之戒+12') == ('卓行先锋之戒', 12)
        assert parse_gear_title('无名') == ('无名', 0)
        assert [parse_roman(t) for t in ('III', 'IV', 'Ⅳ', 'XII', 'lll', '|', '')] == [3, 4, 4, 12, 3, 1, 0]


class TestBagStock:
    def test_parse_uni(self):
        assert parse_uni('1m') == 1_000_000
        assert parse_uni('1.5M') == 1_500_000
        assert parse_uni('500k') == 500_000
        assert parse_uni('437242') == 437242
        assert parse_uni('') == 0

    @image('item/bag.webp')
    def test_plain_uni_pill(self, main: Planner):
        assert OCR_BAG_UNI.ocr_single_line(main.device.image) == 437242
        assert BAG_SUB_TAB.get(main) == 'special'

    @image('planner/bag_sub_1.webp')
    def test_sub_tab_1(self, main: Planner):
        assert BAG_SUB_TAB.get(main) == 'special'
        assert OCR_BAG_UNI.ocr_single_line(main.device.image) == 1_000_000
        box = resolve_rune_box(OCR_BAG_DETAIL_TITLE.ocr_single_line(main.device.image))
        assert box is not None and box.cn == '高级星赐启辉礼盒'
        cells = ItemIcon(Item.find(1520001)).find_all(main.device.image, tuple(BAG_GRID.area), SCALE_BAG)
        assert [Digit(count_area(b), name='BagCount').ocr_single_line(main.device.image) for b in cells] == [19, 50, 1]

    @image('planner/bag_sub_1_box2.webp')
    def test_sub_tab_1_box2(self, main: Planner):
        box = resolve_rune_box(OCR_BAG_DETAIL_TITLE.ocr_single_line(main.device.image))
        assert box is not None and box.cn == '中级星赐启辉礼盒'

    @image('planner/bag_sub_2_scroll.webp')
    def test_sub_tab_2_scroll_unclipped(self, main: Planner):
        assert BAG_SUB_TAB.get(main) == 'material'
        items = [exp.item_keyword for exp in ExpItem.instances.values()]
        counts = {item.cn: count for item, count in main.bag_counts(items).items()}
        assert counts == {
            '淡味星语果': 190,
            '微甜星语果': 218,
            '清甜星语果': 10,
            '纯澈的星脉结晶': 26,
            '清莹的星脉结晶': 35,
            '普通的星脉结晶': 4,
        }

    @image('planner/bag_sub_2.webp')
    def test_sub_tab_2_skips_clipped_row(self, main: Planner):
        assert BAG_SUB_TAB.get(main) == 'material'
        items = [exp.item_keyword for exp in ExpItem.instances.values()]
        counts = {item.cn: count for item, count in main.bag_counts(items).items()}
        assert counts == {
            '纯澈的星脉结晶': 26,
            '清莹的星脉结晶': 35,
            '普通的星脉结晶': 4,
            '清甜星语果': 10,
        }

    @image('planner/bag_sub_2_down.webp')
    def test_sub_tab_2_runes(self, main: Planner):
        assert BAG_SUB_TAB.get(main) == 'material'
        runes = [Item.find(r.item) for r in TalentRune.instances.values()]
        counts = {item.cn: count for item, count in main.bag_counts(runes).items()}
        assert counts['嘹亮的胜利·烁'] == 9
        assert counts['狼神之影·烁'] == 6
        assert counts['狼神之影·荧'] == 32
        assert counts['初始的星光·荧'] == 34

    @image('planner/bag_sub_3.webp')
    def test_sub_tab_3(self, main: Planner):
        assert BAG_SUB_TAB.get(main) == 'gather'

    @image('planner/bag_sub_4.webp')
    def test_sub_tab_4(self, main: Planner):
        assert BAG_SUB_TAB.get(main) == 'potion'
