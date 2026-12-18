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
