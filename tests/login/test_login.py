import pytest
from alasio.testing.screenshot import image

from assets.login.asset import LOGIN_START, LOGIN_UPDATE_CHECK, LOGIN_UPDATE_CONFIRM
from module.base.base import ModuleBase
from tasks.base.popup import POPUP_CONFIRM
from tasks.login.login import is_update_progress


class TestResourceUpdate:
    @image('login/resource_update.webp')
    def test_dialog(self, main: ModuleBase):
        # 需要更新454.82M的游戏资源 with 退出 / 确定, before the title page
        assert main.appear(LOGIN_UPDATE_CHECK)
        assert main.appear(LOGIN_UPDATE_CONFIRM)
        # The generic 提示 confirm is 确认 elsewhere, it does not take this dialog
        assert not main.appear(POPUP_CONFIRM)
        assert not main.appear(LOGIN_START)

    @image('base/world_day.webp')
    def test_not_on_world(self, main: ModuleBase):
        assert not main.appear(LOGIN_UPDATE_CHECK)
        assert not main.appear(LOGIN_UPDATE_CONFIRM)

    @pytest.mark.parametrize('text,expect', [
        ('(88.13%) 更新中 3.15M/s(21.39M/24.80M)', True),
        ('(8.62%) 资源合并中', True),
        # JP writes other words, the share is the same
        ('(58.87%) リソース', True),
        ('本地资源比对中', False),
        ('8519/8519', False),
        ('', False),
    ])
    def test_progress_text(self, text, expect):
        assert is_update_progress(text) is expect
