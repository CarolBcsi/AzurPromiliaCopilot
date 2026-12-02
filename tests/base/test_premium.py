from alasio.testing.screenshot import image

from tasks.base.ui import UI


class TestPremiumShop:
    @image('home/premium_furniture_shop.webp')
    def test_furniture_shop_is_closed(self, main: UI):
        # 星愿家私 sells furniture for premium currency: closed at once wherever it shows
        assert main.ui_additional()
        assert [str(c) for c in main.device.clicks] == ['PREMIUM_SHOP_CLOSE']

    @image('home/seed_queue_empty.webp')
    def test_other_pages(self, main: UI):
        assert not main.handle_premium_shop()
