from alasio.testing.screenshot import image

from tasks.base.ui import UI


def clicks(main):
    return [str(c) for c in main.device.clicks]


class TestGuideCard:
    @image('base/guide_card_first.webp')
    def test_first_page(self, main: UI):
        # 滚地飞犰, met on a walk through 迷迹森林 (live 12-04): paged on with the right arrow
        assert main.ui_additional()
        assert clicks(main) == ['GUIDE_CARD_NEXT']

    @image('base/guide_card_second.webp')
    def test_second_page(self, main: UI):
        assert main.handle_guide_card()
        assert clicks(main) == ['GUIDE_CARD_NEXT']

    @image('base/guide_card_last.webp')
    def test_last_page(self, main: UI):
        # 关闭 on the last page
        assert main.ui_additional()
        assert clicks(main) == ['GUIDE_CARD_CLOSE']

    @image('base/guide_card_last.webp')
    def test_nothing_while_it_fades(self, main: UI):
        # Its arrow was tapped 0.1 s after 关闭, on what comes up under it (live 12-28, in a fight)
        assert main.handle_guide_card()
        assert not main.handle_guide_card()
        assert clicks(main) == ['GUIDE_CARD_CLOSE']

    @image('home/scene_farm_guide.webp')
    def test_farm_guide(self, main: UI):
        # The guide of 耕作模式 has the same card: closed
        assert main.handle_guide_card()
        assert clicks(main) == ['GUIDE_CARD_CLOSE']

    @image('base/world_day.webp')
    def test_world(self, main: UI):
        assert not main.handle_guide_card()
        assert not main.device.clicks

    @image('base/guide_card_bright_training.webp')
    def test_card_over_bright_field(self, main: UI):
        # 角色训练·姬瑟贝露·其三 opened in the middle of a training fight (another player's error report 12-21): the
        # hint at the bottom over a bright meadow scored 0.83 on the first template, the fight waited until stuck
        assert main.handle_guide_card()
        assert clicks(main) == ['GUIDE_CARD_NEXT']
