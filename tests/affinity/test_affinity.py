from alasio.testing.screenshot import image

from assets.affinity.asset import (
    AFFINITY_CHECK, AFFINITY_REWARD, BOND_CHECK, GIFT_CONFIRM, GIFT_OPTION, GIFT_PANEL_CHECK)
from assets.base.page.asset import MENU_BACK, MENU_CLOSE
from tasks.affinity.affinity import OCR_AFFINITY_EXP, OCR_GIFTS_LEFT, Affinity, card_quantity
from tasks.affinity.plan import badge_exp


def exp_of(main):
    return badge_exp(*OCR_AFFINITY_EXP.ocr_single_line(main.device.image)[::2])


def cards_of(main):
    return [(c.gift.cn, c.count, c.liked) for c in main.gift_cards_read()]


def left_of(main):
    return OCR_GIFTS_LEFT.ocr_single_line(main.device.image)


class TestAffinityPage:
    @image('affinity/page_reward_dot.webp')
    def test_reward_dot(self, main: Affinity):
        # 兰香子 with the rewards of levels 2 and 4 waiting
        assert main.appear(AFFINITY_CHECK)
        assert main.appear(AFFINITY_REWARD)
        assert main.appear(GIFT_OPTION)
        assert main.appear(MENU_BACK)
        assert not main.appear(GIFT_PANEL_CHECK)
        assert exp_of(main) == 12862

    @image('affinity/page_plain.webp')
    def test_plain(self, main: Affinity):
        # 源千代, another background
        assert main.appear(AFFINITY_CHECK)
        assert not main.appear(AFFINITY_REWARD)
        assert main.appear(GIFT_OPTION)
        assert exp_of(main) == 1050

    @image('affinity/bond_panel.webp')
    def test_bond_panel(self, main: Affinity):
        assert main.appear(BOND_CHECK)
        assert main.appear(MENU_CLOSE)
        assert not main.appear(AFFINITY_CHECK)

    @image('affinity/gift_line.webp')
    def test_voice_line(self, main: Affinity):
        # After ✓: the panel is hidden while she speaks, the badge shows the new affinity
        assert main.appear(AFFINITY_CHECK)
        assert not main.appear(GIFT_PANEL_CHECK)
        assert not main.appear(GIFT_OPTION)
        assert exp_of(main) == 12982


class TestGiftPanel:
    @image('affinity/gift_one.webp')
    def test_one_card(self, main: Affinity):
        assert main.appear(GIFT_PANEL_CHECK)
        assert not main.appear(GIFT_CONFIRM)
        assert left_of(main) == (10, 0, 10)
        assert cards_of(main) == [('苗鸡玩偶', 15, True)]

    @image('affinity/gift_three.webp')
    def test_three_cards(self, main: Affinity):
        assert left_of(main) == (10, 0, 10)
        assert cards_of(main) == [('手捧花束', 1, True), ('苗鸡玩偶', 14, False), ('红宝虫手帕', 1, False)]

    @image('affinity/gift_liked.webp')
    def test_liked(self, main: Affinity):
        assert left_of(main) == (9, 1, 10)
        assert cards_of(main) == [('苗鸡玩偶', 14, True), ('红宝虫手帕', 1, False)]

    @image('affinity/gift_none_liked.webp')
    def test_none_liked(self, main: Affinity):
        assert left_of(main) == (9, 1, 10)
        assert cards_of(main) == [('苗鸡玩偶', 14, False), ('红宝虫手帕', 1, False)]

    @image('affinity/gift_zero.webp')
    def test_zero_left(self, main: Affinity):
        # the 0 of 0/10 is red
        assert left_of(main) == (0, 10, 10)
        assert cards_of(main) == [('苗鸡玩偶', 5, True), ('红宝虫手帕', 1, False)]


class TestQuantityBar:
    @image('affinity/gift_counter.webp')
    def test_centre(self, main: Affinity):
        assert main.appear(GIFT_CONFIRM)
        card = main.gift_cards_read()[0]
        letter, _, _ = card_quantity(card.x)
        assert letter.ocr_single_line(main.device.image) == 1

    @image('affinity/gift_counter_left.webp')
    def test_left_card(self, main: Affinity):
        assert main.appear(GIFT_CONFIRM)
        card = main.gift_cards_read()[0]
        assert card.gift.cn == '手捧花束'
        letter, plus, _ = card_quantity(card.x)
        assert letter.ocr_single_line(main.device.image) == 1
        # + of the bar above the card, measured at x 548-596
        assert plus.area[0] <= 572 <= plus.area[2]

    @image('affinity/gift_max.webp')
    def test_max(self, main: Affinity):
        assert main.appear(GIFT_CONFIRM)
        card = main.gift_cards_read()[0]
        letter, _, _ = card_quantity(card.x)
        assert letter.ocr_single_line(main.device.image) == 7
