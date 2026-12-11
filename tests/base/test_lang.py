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


def test_search_area_at_screen_edge_is_clamped():
    import numpy as np
    from module.base.button import TemplateState
    from alasio.assets.template import Asset, Template
    template = Template(area=(33, 18, 167, 59), color=(0, 0, 0))
    asset = Asset(path='assets/base/page', name='MENU_CHECK', template=lambda: (template,))
    state = TemplateState(asset, template)
    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    area = state._search_area(image)
    assert area[1] == 0 and area[3] <= 720 and area[3] > area[1]


def test_shop_ready_flag_follows_the_server():
    from dataclasses import replace

    from module.config.server import SERVERS
    # The JP shop is on: its exchanges spend in-game currency and a pack is only claimed on its exact free text
    assert all(spec.shop_ready for spec in SERVERS.values())
    # A server whose payment words are not known keeps the shop tasks off
    assert replace(SERVERS['jp_official'], shop_ready=False).shop_ready is False
    app = AppControl.__new__(AppControl)
    app.config = SimpleNamespace(Game_PackageName='com.Yostar.AzurpromiliaJP', Game_CustomPackage='')
    try:
        assert app.shop_ready is True
    finally:
        set_game_lang('cn')
