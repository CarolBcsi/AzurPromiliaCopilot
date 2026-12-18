import pytest
from alasio.testing.screenshot import image

from assets.login.asset import (
    LOGIN_DOWNLOAD_FAILED, LOGIN_DOWNLOAD_RETRY, LOGIN_START, LOGIN_UPDATE_CHECK, LOGIN_UPDATE_CONFIRM)
from module.base.base import ModuleBase
from tests.jp_util import jp, jp_only

pytestmark = pytest.mark.usefixtures(jp.__name__)


class TestResourceUpdateJP:
    @image('login/jp_resource_update.webp')
    def test_dialog(self, main: ModuleBase):
        # 249.28Mのゲームリソースを更新する必要があります。 with 終了 / 確定 (JP 12-18)
        assert jp_only(main, LOGIN_UPDATE_CHECK)
        # The button is the same shape in both clients (its CN template takes 確定 too)
        assert main.appear(LOGIN_UPDATE_CONFIRM)
        assert not main.appear(LOGIN_DOWNLOAD_FAILED)
        assert not main.appear(LOGIN_START)

    @image('login/jp_download_failed.webp')
    def test_download_failed(self, main: ModuleBase):
        # 一部ファイルのダウンロードに失敗しました。 with 終了 / 再試行 (JP 12-18)
        assert jp_only(main, LOGIN_DOWNLOAD_FAILED, LOGIN_DOWNLOAD_RETRY)
        assert not main.appear(LOGIN_UPDATE_CHECK)
