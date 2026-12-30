import time
from pathlib import Path

import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.freebies.asset import CODEX_CHECK, CODEX_LEVEL_UP, CODEX_REWARD
from module.base.lang import set_game_lang
from tasks.base.page import page_codex
from tasks.base.popup import CLICK_BLANK_CONTINUE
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


@image('freebies/jp_codex_level_up.webp')
def test_level_up_other_font(main: Freebies, monkeypatch):
    # On some devices (#65) the title is drawn in the regular weight of the font of the game instead of the semi-bold
    # one: as large, the Latin letters narrower, and not the template any more. タップして続ける closes it
    level_up = main.device.image.copy()
    level_up[92:116, 580:702] = level_up[92:116, 458:580]
    closed = image_load(str(Path(__file__).parents[2] / 'collection/freebies/jp_codex_claimable.webp')).copy()
    closed[600:680, 1195:1275] = 255
    main.device.image = level_up
    assert not main.appear(CODEX_LEVEL_UP)
    monkeypatch.setattr(main, 'ui_ensure', lambda page: None)

    def loop():
        for _ in range(200):
            if str(CLICK_BLANK_CONTINUE) in [str(button) for button in main.device.clicks]:
                main.device.image = closed
            yield main.device.image
            time.sleep(.02)

    monkeypatch.setattr(main, 'loop', loop)
    main.codex_claim()
    assert main.device.image is closed
    assert [str(button) for button in main.device.clicks] == [str(CLICK_BLANK_CONTINUE)]
