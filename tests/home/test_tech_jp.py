import pytest
from alasio.testing.screenshot import image

from assets.home.tech.asset import (
    TECH_CHECK, TECH_GOTO_TREE_1, TECH_GOTO_TREE_2, TECH_GOTO_TREE_3, TECH_LEARN, TECH_PANEL, TECH_TREE_CHECK)
from tasks.base.page import page_home_tech, page_home_tech_tree
from tasks.home.home import Home
from tests.jp_util import jp, jp_only

pytestmark = pytest.mark.usefixtures(jp.__name__)


class TestTechJP:
    @image('home/jp_tech_landing.webp')
    def test_landing(self, main: Home):
        # 農園の心得 with the cards 工業 / 農牧 / 冒険 (JP 12-18)
        for asset in (TECH_CHECK, TECH_GOTO_TREE_1, TECH_GOTO_TREE_2, TECH_GOTO_TREE_3):
            assert main.appear(asset)
        assert main.ui_page_appear(page_home_tech)
        assert not main.ui_page_appear(page_home_tech_tree)

    @image('home/jp_tech_tree.webp')
    def test_tree(self, main: Home):
        # 工業 tree with ノードを検索; the menu's 心得 may open the tree it showed last
        assert jp_only(main, TECH_TREE_CHECK)
        assert main.ui_page_appear(page_home_tech_tree)
        assert main.tech_points() == 3
        assert main.tech_tab_dot(1) and main.tech_tab_dot(2) and main.tech_tab_dot(3)
        assert main.tech_column() == 45
        assert [tech.cn for tech in main.tech_dots(1)] == ['节材之赐']

    @image('home/jp_tech_panel.webp')
    def test_panel(self, main: Home):
        # 〜能力〜 素材節約の恵み with 習得する
        assert jp_only(main, TECH_LEARN)
        assert main.appear(TECH_PANEL)
        assert main.tech_panel_open()
        assert main.tech_open(None).cn == '节材之赐'
