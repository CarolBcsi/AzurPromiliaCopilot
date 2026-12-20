import pytest
from alasio.testing.screenshot import image

from assets.freebies.asset import CODEX_CHECK, CODEX_LEVEL_UP, CODEX_REWARD
from module.base.lang import set_game_lang
from tasks.base.page import page_codex
from tasks.freebies.freebies import Freebies
from tests.jp_util import jp_only


@pytest.fixture(autouse=True)
def jp():
    set_game_lang('jp')
    yield
    set_game_lang('cn')


@image('freebies/jp_codex_claimable.webp')
def test_claimable(main: Freebies):
    # 調査報酬 at the bottom right after KiboSkill casts (live 12-20)
    assert jp_only(main, CODEX_CHECK, CODEX_REWARD)


@image('freebies/jp_codex_level_up.webp')
def test_level_up(main: Freebies):
    # LEVEL UP!! in the JP font, closed by タップして続ける: KiboSkill waited 60 s on it before
    assert jp_only(main, CODEX_LEVEL_UP)
    assert not main.ui_page_appear(page_codex)
    # the claim loop closes it by its own template (ui_additional's タップして続ける closes it as well)
    assert main.handle_codex_level_up()
    assert str(main.device.clicks[-1]) == 'CODEX_LEVEL_UP'
