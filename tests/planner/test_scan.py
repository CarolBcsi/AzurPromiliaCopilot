from alasio.testing.screenshot import image

from tasks.planner.model import AVATAR
from tasks.planner.planner import Planner
from tasks.planner.scan import OCR_CHAR_NAME


class TestCharacterName:
    @image('grow/character_member.webp')
    def test_member(self, main: Planner):
        assert main.character_name() == '末音'
        assert OCR_CHAR_NAME.ocr_single_line(main.device.image).id == 109001

    @image('grow/character_avatar.webp')
    def test_avatar(self, main: Planner):
        # The player's name there is masked in the frame; no character of the game data is the avatar
        assert main.character_name() == AVATAR

    def test_no_kit_for_unknown_text(self):
        assert OCR_CHAR_NAME.format_result('一个玩家的名字') is None
        assert OCR_CHAR_NAME.format_result('') is None
        assert OCR_CHAR_NAME.format_result('涂山小玉').cn == '涂山小玉'


class TestStarAndGear:
    @image('grow/star_tab.webp')
    def test_star(self, main: Planner):
        rank, runes = main.star_read()
        # The avatar at 临阶度 III: four runes can be given, 铁鬃统御·烁 not
        assert rank == 3
        assert runes == [('可赐予', '狼神之影·烁'), ('可赐予', '花之冠冕·烁'), ('可赐予', '披荆斩棘·烁'),
                         ('未赐予', '铁鬃统御·烁'), ('可赐予', '花之冠冕·烁')]

    @image('grow/gear_replace.webp')
    def test_gear_title(self, main: Planner):
        assert main.gear_title_read() == ('卓行先锋之戒', 0)

    def test_parse(self):
        from tasks.planner.scan import parse_gear_title, parse_roman
        assert parse_gear_title('卓行先锋之戒+12') == ('卓行先锋之戒', 12)
        assert parse_gear_title('无名') == ('无名', 0)
        assert [parse_roman(t) for t in ('III', 'IV', 'Ⅳ', 'XII', 'lll', '')] == [3, 4, 4, 12, 3, 0]
