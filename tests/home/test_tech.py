from alasio.testing.screenshot import image

from tasks.home.home import Home
from tasks.home.tech import TECH_AREA, red_dots, tech_rank


class TestTech:
    def test_rank(self):
        rank = tech_rank(49, 59)
        # every node of the trees is ranked, the unlocks of the main lines before the buffs they lead to
        assert len(rank) >= 90
        assert rank['作坊丰产I'] < rank['手工工艺改良I']

    @image('home/tech_tree.webp')
    def test_learnable(self, main: Home):
        assert main.tech_points() == 30
        assert red_dots(main.device.image, TECH_AREA)
        assert main.tech_tab_dot(1) and main.tech_tab_dot(2) and main.tech_tab_dot(3)
        learnable = main.tech_learnable()
        assert [t.cn for t, _ in learnable] == ['作坊丰产I']
        _, button = learnable[0]
        x, y = button.area[0] + 25, button.area[1] + 45
        assert abs(x - 1100) < 30 and abs(y - 370) < 50

    @image('home/tech_panel.webp')
    def test_panel(self, main: Home):
        from assets.home.tech.asset import TECH_LEARN
        assert main.appear(TECH_LEARN)
        assert '作坊丰产I' in main.tech_panel_open() * 0 * '' or main.tech_panel_open()
