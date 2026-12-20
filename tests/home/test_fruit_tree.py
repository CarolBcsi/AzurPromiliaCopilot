from tasks.home.fruit_tree import (
    FruitRecord, card_goods, fruit_goods, fruit_items, goods_on_panel, plan_fruit_buys, plant_order, tree_fields,
    tree_room, tree_seed)

SOURCE, STAR, FACTOR = 311914, 310975, 310970


def goods(ident):
    return next(f for f in fruit_goods() if f.goods.id == ident)


class TestData:
    def test_goods(self):
        # six seeds of 栗栗花小铺, 永久限购 1, the cheap ones first, then 源脉 > 因子 > 星语
        assert [(f.goods.id, f.price) for f in fruit_goods()] == [
            (2010202, 5000), (2010201, 5000), (2010304, 50000), (2010301, 50000), (2010303, 50000), (2010401, 100000)]
        assert all(f.goods.limit == 1 for f in fruit_goods())

    def test_seed(self):
        # common_item.subId: 310975 星语 58, 311914 源脉 88, 310970 因子 83
        assert tree_seed(STAR).id == 58 and tree_seed(SOURCE).id == 88 and tree_seed(FACTOR).id == 83
        # a field seed is no tree
        assert tree_seed(310001) is None

    def test_fields(self):
        assert tree_fields(tree_seed(STAR)) == 1 and tree_fields(tree_seed(SOURCE)) == 1
        # 因子: a 2x2 block of 良田
        assert tree_fields(tree_seed(FACTOR)) == 4
        assert set(fruit_items()) == {SOURCE, STAR, FACTOR}

    def test_card(self):
        assert card_goods('源脉果树种子', False) == '源脉果树种子'
        # JP titles, a long one cut with …
        assert card_goods('因子の果樹の種', False) == '因子果树种子'
        assert card_goods('星満の果樹', True) == '星语果树种子'
        assert card_goods('金麦种子', False) is None
        # the same seed at two prices
        assert goods_on_panel('星语果树种子', 50000).goods.id == 2010303
        assert goods_on_panel('星语果树种子', 5000).goods.id == 2010201
        assert goods_on_panel('星语果树种子', 4000) is None


class TestPlan:
    def test_owner(self):
        # lv62, ~1m coins, the 5000 ones sold: all four, 因子 before 星语 at the same price
        on_sale = [goods(g) for g in (2010304, 2010301, 2010303, 2010401)]
        plan = plan_fruit_buys(on_sale, 1000000, 22000, 12, level=62)
        assert [f.goods.id for f in plan] == [2010304, 2010301, 2010303, 2010401]

    def test_reserve(self):
        # 120000 coins, 22000 kept: 5000 + 5000 + 50000, the next 50000 would go below
        plan = plan_fruit_buys(fruit_goods(), 120000, 22000, 12, level=62)
        assert [f.goods.id for f in plan] == [2010202, 2010201, 2010304]

    def test_level(self):
        plan = plan_fruit_buys(fruit_goods(), 10 ** 7, 0, 99, level=25)
        assert [f.goods.id for f in plan] == [2010202, 2010201, 2010301]
        assert plan_fruit_buys(fruit_goods(), 10 ** 7, 0, 99, level=19) == []

    def test_room(self):
        # three 良田: 因子 needs four, the others take one each
        plan = plan_fruit_buys(fruit_goods(), 10 ** 7, 0, 3, level=62)
        assert [f.goods.id for f in plan] == [2010202, 2010201, 2010304]
        assert plan_fruit_buys(fruit_goods(), 10 ** 7, 0, 0, level=62) == []

    def test_tree_room(self):
        # 42/42 良田, crops may be cleared: all but the ones of the trees
        assert tree_room(42, 42, [SOURCE, FACTOR], clear_crop=True) == 37
        # not cleared: only new or empty 良田
        assert tree_room(42, 42, [SOURCE], clear_crop=False) == 0
        assert tree_room(42, 40, [], clear_crop=False, empty=1) == 3

    def test_plant_order(self):
        order = plant_order({STAR: 1, FACTOR: 1, SOURCE: 2})
        assert [f.item.id for f in order] == [FACTOR, SOURCE, SOURCE, STAR]
        assert plant_order({310001: 3}) == []


class TestRecord:
    def test_held(self, tmp_path):
        record = FruitRecord('alas', folder=str(tmp_path))
        assert record.held() == {} and not record.complete(level=62)
        record.sold = [2010202, 2010304, 2010201]
        record.trees = [(SOURCE, -11.3, 22.1)]
        assert record.held() == {SOURCE: 1, STAR: 1}
        record.save()
        loaded = FruitRecord('alas', folder=str(tmp_path))
        assert loaded.trees == [(SOURCE, -11.3, 22.1)] and loaded.held() == {SOURCE: 1, STAR: 1}

    def test_complete(self, tmp_path):
        record = FruitRecord('alas', folder=str(tmp_path))
        record.sold = [2010202, 2010201, 2010304, 2010301, 2010303]
        record.trees = [(SOURCE, 0, 0), (SOURCE, 1, 0), (STAR, 2, 0), (STAR, 3, 0), (FACTOR, 4, 0)]
        # 因子 100000 opens at lv45
        assert record.complete(level=44) and not record.complete(level=45)
