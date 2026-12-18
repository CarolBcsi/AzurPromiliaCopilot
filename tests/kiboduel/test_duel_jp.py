import pytest
from alasio.testing.screenshot import image

from assets.base.page.asset import MENU_BACK
from assets.kiboduel.asset import (
    DUEL_CENTER_CHECK, DUEL_DEFEAT, DUEL_FIRST, DUEL_GOTO_MAP, DUEL_MAP_CHECK, DUEL_RETRY)
from tasks.base.page import page_duel_center, page_duel_map
from tasks.kiboduel.kiboduel import KiboDuel
from tests.jp_util import jp, jp_only

pytestmark = pytest.mark.usefixtures(jp.__name__)


class TestDuelJP:
    @image('kiboduel/jp_duel_center.webp')
    def test_center(self, main: KiboDuel):
        # キボファイトセンター with おすすめ (JP 12-18)
        assert jp_only(main, DUEL_CENTER_CHECK, DUEL_GOTO_MAP)
        assert main.ui_page_appear(page_duel_center)

    @image('kiboduel/jp_duel_map.webp')
    def test_map(self, main: KiboDuel):
        # キボファイト with the panel of ララカ open: the return arrow is hidden while a duelist is selected
        assert jp_only(main, DUEL_MAP_CHECK)
        assert main.ui_page_appear(page_duel_map)
        assert not main.appear(MENU_BACK)

    @image('kiboduel/jp_duel_first.webp')
    def test_first(self, main: KiboDuel):
        # 先発キボを選択
        assert jp_only(main, DUEL_FIRST)

    @image('kiboduel/jp_duel_defeat.webp')
    def test_defeat(self, main: KiboDuel):
        # DUEL DEFEAT, 挑戦を終了 / 再挑戦
        assert main.appear(DUEL_DEFEAT)
        assert jp_only(main, DUEL_RETRY)
