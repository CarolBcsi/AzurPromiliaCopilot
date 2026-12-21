import pytest
from alasio.testing.screenshot import image

from assets.home.produce.asset import PRODUCE_BUSY, PRODUCE_CHECK, PRODUCE_LOCKED
from tasks.base.page import page_home_produce
from tasks.home.home import Home
from tests.jp_util import jp, jp_only

pytestmark = pytest.mark.usefixtures(jp.__name__)


class TestProduceJP:
    @image('home/jp_produce_saddle_busy.webp')
    def test_saddle_busy(self, main: Home):
        # 作業台 冒険, ボアラーガの鞍 just queued (JP 12-21): its card shows 製作中 for 生産を開始, the panel is still
        # page_home_produce
        assert jp_only(main, PRODUCE_BUSY)
        assert not main.appear(PRODUCE_CHECK)
        assert not main.appear(PRODUCE_LOCKED)
        assert main.ui_get_current_page() == page_home_produce
