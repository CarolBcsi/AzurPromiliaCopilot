from tasks.item.keywords import Item
from tasks.kibo.card import CARDS, FAMILIES, family_cards


class TestCards:
    def test_cards_are_items(self):
        assert [card.cn for card in CARDS] == [
            '普通的星结卡', '奇特的星结卡', '精美的星结卡', '珍贵的星结卡', '出众的星结卡',
            '闪耀的星结卡', '卓然的星结卡', '鎏光的星结卡', '无瑕的星结卡']
        items = [Item.instances[card.item] for card in CARDS]
        assert [item.cn for item in items] == [card.cn for card in CARDS]
        assert all(item.type == 410 and item.icon_file for item in items)

    def test_weakest_first(self):
        powers = [card.power for card in CARDS]
        assert powers == sorted(powers)
        # 幻彩的星结卡 always catches and is never thrown
        assert not any(card.fixed for card in CARDS)

    def test_families(self):
        assert FAMILIES == ('white', 'green', 'blue', 'purple', 'gold')
        assert [card.cn for card in family_cards('green')] == ['奇特的星结卡', '精美的星结卡']
        assert [card.colour for card in CARDS] == [
            'white', 'green', 'green', 'blue', 'blue', 'purple', 'purple', 'gold', 'gold']
        assert all(min(c.boss_start_num) == 1 for c in CARDS if c.colour in ('purple', 'gold'))
        assert all(min(c.boss_start_num) > 1 for c in CARDS if c.colour in ('white', 'green', 'blue'))
