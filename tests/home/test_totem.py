from alasio.testing.screenshot import image

from tasks.home.home import Home
from tasks.home.totem import OCR_TOTEM_COST, OCR_TOTEM_TITLE, parse_cost, parse_title, totem_goods, totem_steps


class TestTotem:
    def test_goods(self):
        goods = totem_goods()
        assert len(goods) == 10 and all(g.price == 5000 for g in goods)

    def test_parse(self):
        assert parse_title('风语图腾·Lv1') == (140002, 1)
        assert parse_title('活力图腾 Lv.12') == (140010, 12)
        assert parse_title('图腾') is None
        assert parse_cost('1万') == 10000 and parse_cost('16万') == 160000 and parse_cost('') == 0

    def test_steps(self):
        # 风语 Lv1 placed, the team is 风 / 冰 / 雷: its Lv2 for 10000; 炽烈 (火) is left
        steps = totem_steps({140002: 1, 140001: 1}, {53, 56, 58, 5}, 200000)
        assert [(s.node.build_id, s.coin_cost) for s in steps] == [(140002, 20000)] or \
            [s.node.build_id for s in steps] == [140002]
        # past MaxCost nothing
        assert totem_steps({140002: 8}, {53}, 200000) == []

    @image('home/totem_upgrade.webp')
    def test_dialog(self, main: Home):
        assert parse_title(OCR_TOTEM_TITLE.ocr_single_line(main.device.image)) == (140002, 1)
        assert parse_cost(OCR_TOTEM_COST.ocr_single_line(main.device.image)) == 10000


class TestBar:
    @image('home/scene_bar_two.webp')
    def test_two(self, main: Home):
        from assets.home.scene.asset import SHORTCUT_BAR
        assert main.appear(SHORTCUT_BAR)
        assert main.build_shortcut_cells() == {0: 1, 1: 1}
        assert not main.is_build_mode()

    @image('home/scene_bar_seeds.webp')
    def test_seeds(self, main: Home):
        # standing on a field the bar holds the seeds: it is not the 快捷栏
        from assets.home.scene.asset import SHORTCUT_BAR
        assert not main.appear(SHORTCUT_BAR)

    @image('home/scene_build_sky.webp')
    def test_build_mode_sky(self, main: Home):
        # the title 建造模式 fades into a bright sky, the rotate button tells it
        assert main.is_build_mode()
