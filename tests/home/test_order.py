from alasio.testing.screenshot import image

from tasks.home.home import Home
from tasks.home.ocr import NeedCounter


def cards(main):
    """(column, order, have, need) of the whole cards in view"""
    return [((x - 502) // 200, order.cn, have, need) for x, y, order, have, need in main.order_cards()]


class TestOrderCards:
    @image('home/order_top.webp')
    def test_top(self, main: Home):
        # the second row is cut under its title, its counters are not read
        assert cards(main) == [
            (0, '浮音风铃委托', 0, 5), (1, '尘石砖供应', 0, 70), (2, '蜜汁征集', 200, 200), (3, '桃荔子征集', 0, 200)]
        order = main.order_cards()[0][2]
        assert order.needs[0][1] == 1200017  # 浮音风铃

    @image('home/order_bottom.webp')
    def test_bottom(self, main: Home):
        # the first row is cut above its titles; "0/7" read as "017" without the tight crop
        assert cards(main) == [
            (0, '苗鸡木雕委托', 0, 7), (1, '尘石砖供应', 0, 70),
            (2, '新鲜的蛋征集', 107, 200), (3, '斑红菇征集', 200, 200)]

    @image('home/order_none.webp')
    def test_none(self, main: Home):
        # the title read as 良神石俑批量委托
        assert cards(main) == [(0, '尘石砖供应', 0, 70), (1, '狼神石俑批量委托', 0, 20), (2, '月麻布订单', 1, 17)]

    @image('home/order_ready_counter.webp')
    def test_ready_counter(self, main: Home):
        # "7/7" of a card ready to submit read as "717", the need comes from the order
        assert cards(main) == [
            (0, '浮音风铃委托', 0, 5), (1, '桃荔子征集', 0, 200),
            (2, '苗鸡木雕委托', 7, 7), (3, '狼神石俑批量委托', 0, 20)]


class TestNeedCounter:
    def test_lost_slash(self):
        def read(text, needs):
            have, _, need = NeedCounter((0, 0, 10, 10), needs=needs, name='TEST').format_result(text)
            return have, need

        assert read('717', [7]) == (7, 7)
        assert read('0170', [70]) == (0, 70)
        # the needs of a recipe tell which digits are the needed part
        assert read('643713', [3, 1]) == (6437, 3)
        assert read('6771', [2, 1, 1]) == (67, 1)
        assert read('6437/3', [3, 1]) == (6437, 3)
        assert read('6771', []) == (0, 0)
