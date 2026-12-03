from alasio.testing.screenshot import image

from assets.home.produce.asset import FORGE_CHECK
from tasks.base.page import page_home_forge
from tasks.home.home import Home
from tasks.home.keywords import HomeForging


class TestForge:
    @image('home/forge_panel.webp')
    def test_panel(self, main: Home):
        assert main.appear(FORGE_CHECK)
        assert main.ui_get_current_page() == page_home_forge
        recipe = main.forge_recipe()
        # 烈炎之佑 I, the only set cleared: 黄玉 x3, 月麻布 x5, 青铜锭 x10, 火元素微粒 x50
        assert recipe == HomeForging.find(5)
        # "97/3" comes back as "9713" on the loose read, the need tells the slash
        assert main.forge_materials(recipe) == [(97, 3), (1, 5), (0, 10), (1668, 50)]
        assert main.forge_idle_rows() == 4

    def test_short(self):
        # the week's 5 pieces with the stock of the capture: 月麻布 24 and 青铜锭 50 short, 黄玉 and 火元素 enough
        from collections import Counter
        from module.config.config import Config
        home = Home.__new__(Home)
        home.config = Config('template', task='Home')
        home.home_needs = Counter()
        recipe = HomeForging.find(5)
        materials = [(97, 3), (1, 5), (0, 10), (1668, 50)]
        refs = [tuple(m[:2]) for m in recipe.materials]
        short = {ref: need * 5 - owned for ref, (owned, need) in zip(refs, materials) if need * 5 > owned}
        assert {r[1]: n for r, n in short.items()} == {313013: 24, 353016: 50}
