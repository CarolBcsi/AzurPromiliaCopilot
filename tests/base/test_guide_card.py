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

    @image('home/scene_farm_guide.webp')
    def test_farm_guide(self, main: UI):
        # The guide of 耕作模式 has the same card: closed
        assert main.handle_guide_card()
        assert clicks(main) == ['GUIDE_CARD_CLOSE']

    @image('base/world_day.webp')
    def test_world(self, main: UI):
        assert not main.handle_guide_card()
        assert not main.device.clicks
