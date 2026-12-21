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

    @image('home/forge_panel_tier4_1221.webp')
    def test_panel_tier4(self, main: Home):
        # live 2026-12-21: the panel opens on 苍雷之卫 IV, 节材之赐 takes 10% off (黄玉 22 for 24, 精鞣皮革 4 for 5);
        # the counters are not the ones of the lowest tier the chore forges, the tier pill I is clicked first
        from tasks.home.forge import forge_needs, need_values
        recipe = main.forge_recipe()
        assert recipe.cn == '苍雷之卫' and recipe.difficulty == 1
        # 黄玉 1094/22, the red 0/4 of 云棉布 (by the plain read), 精鞣皮革 1159/4, 1万/360
        materials = main.forge_materials(recipe)
        assert materials == [(1094, 22), (0, 4), (1159, 4), (10000, 360)]
        # not the counters of 苍雷之卫 I (黄玉 3, 粗糙皮革 5, 青铜锭 10, 50): the tier is selected first
        assert not all(need in need_values(want) for (_, need), want in zip(materials, forge_needs(recipe)))

    @image('home/forge_panel_tier1_1221.webp')
    def test_panel_tier1(self, main: Home):
        # after the pill I: 黄玉 1097/2, 粗糙皮革 783/4 (the owned part may lose a digit, under-reading is safe),
        # 青铜锭 3/9 in red read "319", 1万/45 (节材之赐: 3 -> 2, 5 -> 4, 10 -> 9, 50 -> 45)
        from tasks.home.forge import forge_needs, need_values
        recipe = main.forge_recipe()
        materials = main.forge_materials(recipe)
        assert [need for _, need in materials] == [2, 4, 9, 45]
        assert materials[0] == (1097, 2) and materials[2] == (3, 9) and materials[3] == (10000, 45)
        assert all(need in need_values(want) for (_, need), want in zip(materials, forge_needs(recipe)))
        # 3 青铜锭 for 9: nothing to forge, the rest goes to the production plan
        assert min(owned // need for owned, need in materials) == 0

    def test_need_values(self):
        from tasks.home.forge import need_values
        assert need_values(24) == {24, 21, 22}
        assert need_values(5) == {5, 4}
        assert need_values(400) == {400, 360}
        assert need_values(3) == {3, 2}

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
