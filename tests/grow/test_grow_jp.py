import pytest
from alasio.base.image.imfile import image_load
from alasio.ext import env
from alasio.testing.screenshot import image

from assets.grow.kibo.asset import KIBO_FEED, TEAM_CHECK
from module.base.button import get_button
from module.base.lang import set_game_lang
from tasks.grow.grow import Grow
from tests.jp_util import jp, jp_only


@pytest.mark.parametrize('lang, file, small', [
    ('cn', 'kibo_grow/box_mutation', True), ('cn', 'kibo/box_last_row', True), ('cn', 'grow/kibo_box', False),
    ('jp', 'kibo/jp_box', True), ('jp', 'kibo/jp_box_special_unlocked', False)])
def test_feed_beside_the_mutation(lang, file, small):
    # 因子突变 with charges takes the left two thirds of 喂食, only the small button right of it is tapped
    set_game_lang(lang)
    try:
        feed = get_button(KIBO_FEED)
        assert feed.match(image_load(f'{env.PROJECT_ROOT}/collection/{file}.webp'))
        x1, y1, x2, y2 = feed.button
        assert 1100 <= x1 < x2 <= 1232 if small else x1 < 900
        assert 640 <= y1 < y2 <= 690
    finally:
        set_game_lang('cn')


@pytest.mark.usefixtures(jp.__name__)
class TestTeamJP:
    @image('affinity/jp_combat_toast.webp')
    def test_badges(self, main: Grow):
        # The digits of JP are of another font, the 3 of CN came to 0.83
        assert main.roster_team_rows() == [0, 1, 2]

    @image('affinity/jp_run_0005.webp')
    def test_badges_on_a_bright_portrait(self, main: Grow):
        assert main.roster_team_rows() == [0, 1, 2]

    @image('team/jp_squad_page.webp')
    def test_team(self, main: Grow):
        assert jp_only(main, TEAM_CHECK)
