from tasks.kibo.card import CARD_BY_NAME, CARDS


class TestCards:
    def test_cards_are_items(self):
        assert [card.item.cn for card in CARDS] == [
            '普通的星结卡', '奇特的星结卡', '精美的星结卡', '珍贵的星结卡', '出众的星结卡',
            '闪耀的星结卡', '卓然的星结卡', '鎏光的星结卡', '无瑕的星结卡']
        assert all(card.item.type == 410 and card.item.icon_file for card in CARDS)

    def test_weakest_first(self):
        moduli = [card.modulus for card in CARDS]
        assert moduli == sorted(moduli)

    def test_by_name(self):
        assert CARD_BY_NAME['Item_1000002'].item.cn == '奇特的星结卡'
