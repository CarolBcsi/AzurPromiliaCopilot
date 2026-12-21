from alasio.testing.screenshot import image

from assets.base.page.asset import MENU_CHECK
from assets.home.scene.asset import DORM_CHECK, MENU_GOTO_SCENE
from tasks.home.home import Home


class TestDorm:
    @image('home/dorm_hud.webp')
    def test_hud(self, main: Home):
        # 镜花洲·柔风别院 (12-21 client): the dorm icon in place of the menu, no page_main
        assert main.appear(DORM_CHECK)
        assert not main.is_in_main()

    @image('home/dorm_menu.webp')
    def test_menu(self, main: Home):
        # the back key opens the menu over the dorm, its 家园 enters the homestead
        assert main.appear(MENU_CHECK)
        assert main.appear(MENU_GOTO_SCENE)
        assert not main.appear(DORM_CHECK)

    @image('home/scene_bar_seeds.webp')
    def test_not_dorm(self, main: Home):
        assert not main.appear(DORM_CHECK)
        assert not main.handle_dorm()
