import pytest
from alasio.testing.screenshot import image

from assets.explore.asset import MG_STRONGHOLD_TREASURE, MG_SUBMAP_CHALLENGE_CHECK
from module.base.lang import set_game_lang
from tasks.base.ui import UI
from tasks.explore.minigames import stronghold
from tests.jp_util import jp_only


@pytest.fixture(autouse=True)
def jp():
    set_game_lang('jp')
    yield
    set_game_lang('cn')


@image('explore/stronghold/jp_hud_two_objectives.webp')
def test_jp_hud_reads_both_objectives(main: UI):
    # PL11021 live 12-20: 群落内のキボを掃討 0 / 1, キボの宝物を探す 0 / 1, neither ticked
    assert jp_only(main, MG_STRONGHOLD_TREASURE)
    assert main.appear(MG_SUBMAP_CHALLENGE_CHECK)
    assert stronghold.progress(main, 1) == (0, 0)


def test_hud_layout_follows_the_language():
    assert stronghold.OCR_STRONGHOLD_GROUPS.area[0] == 205 and stronghold.OCR_STRONGHOLD_TREASURE.area[0] == 189
    set_game_lang('cn')
    assert stronghold.OCR_STRONGHOLD_GROUPS.area == (164, 249, 207, 277)
    assert stronghold.OCR_STRONGHOLD_TREASURE.area == (138, 279, 180, 305)
