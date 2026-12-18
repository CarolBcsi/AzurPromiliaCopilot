import pytest
from alasio.testing.screenshot import image

from tasks.dungeon.main_quest_clear import MainQuestClear
from tests.jp_util import jp

pytestmark = pytest.mark.usefixtures(jp.__name__)


class TestMainQuestJP:
    @image('dungeon/jp_main_quest_ch3_end.webp')
    def test_last_card_of_a_chapter(self, main: MainQuestClear):
        # 大狼伝説 at its end: 3-5, 3-6, 3-7; the detection misses 3-7 under the chapter's ornament (JP 12-19)
        cards = main.main_quest_cards()
        assert set(cards) == {'3-5', '3-6', '3-7'}
        assert cards['3-7'].stars == 3 and not cards['3-7'].locked
