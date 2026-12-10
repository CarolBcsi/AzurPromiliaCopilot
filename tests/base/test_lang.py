from module.base.button import _BUTTONS, asset_lang, get_button
from module.base.lang import game_lang, set_game_lang
from module.device.app_control import AppControl
from types import SimpleNamespace


def test_language_switch_drops_buttons():
    from assets.map.bigmap.asset import BIGMAP_GOTO_WORLD
    try:
        set_game_lang('cn')
        get_button(BIGMAP_GOTO_WORLD)
        assert _BUTTONS
        set_game_lang('jp')
        assert game_lang() == 'jp'
        assert asset_lang() == ('', 'jp')
        assert not _BUTTONS
    finally:
        set_game_lang('cn')


def test_package_decides_language():
    try:
        app = AppControl.__new__(AppControl)
        app.config = SimpleNamespace(Game_PackageName='com.Yostar.AzurpromiliaJP', Game_CustomPackage='')
        assert app.package == 'com.Yostar.AzurpromiliaJP'
        assert app.server.id == 'jp_official'
        assert game_lang() == 'jp'
    finally:
        set_game_lang('cn')
