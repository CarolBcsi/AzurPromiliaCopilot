import pytest
from alasio.testing.screenshot import image

from tasks.map.keywords import WorldInteraction_10031
from tasks.oculus.oculus import Oculus
from tests.jp_util import jp

pytestmark = pytest.mark.usefixtures(jp.__name__)


class TestOculusJP:
    @image('oculus/jp_node_row.webp')
    def test_node_row(self, main: Oculus):
        # the landing of 缘岩山地·星脉节点 lists 星の律動を繕う (織補星律, JP 12-18)
        row = main.interact_row(WorldInteraction_10031)
        assert row is not None
        x1, y1, x2, y2 = row.area
        assert 780 < x1 < x2 < 920 and 340 < y1 < y2 < 390

    @image('oculus/jp_panel_submit.webp')
    def test_panel_submit(self, main: Oculus):
        # 星の律動を繕う of 芽吹の谷: X1 held, すべて提出
        from assets.oculus.asset import OCULUS_ALL_DONE, OCULUS_CHECK, OCULUS_CLOSE, OCULUS_SUBMIT
        from tests.jp_util import jp_only
        assert jp_only(main, OCULUS_CHECK, OCULUS_SUBMIT)
        assert main.appear(OCULUS_CLOSE)
        assert not main.appear(OCULUS_ALL_DONE)

    @image('oculus/jp_panel_all_done.webp')
    def test_panel_all_done(self, main: Oculus):
        # 都市国家フリス: このエリアの星の律動をすべて収集しました。
        from assets.oculus.asset import OCULUS_ALL_DONE, OCULUS_CHECK, OCULUS_SUBMIT
        from tests.jp_util import jp_only
        assert jp_only(main, OCULUS_CHECK, OCULUS_ALL_DONE)
        assert not main.appear(OCULUS_SUBMIT)
