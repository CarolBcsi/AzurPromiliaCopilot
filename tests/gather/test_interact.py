"""
The 采集 rows of the interaction list and the toast of what was gathered, on captures of the world HUD
(everything but the menu button, the rows and the toast is masked).
"""
from alasio.testing.screenshot import image

from module.base.button import ClickButton
from tasks.gather.interact import GatherInteract, GatherRow, name_match, node_names, node_row, toast_amount
from tasks.gather.keywords import GatherItem
from tasks.map.route.planner import RouteStop
from tasks.map.route.target import select_targets


def stop_of(object_id, **kwargs):
    targets = select_targets(100000, **kwargs)
    target = next(t for t in targets if t.object_id == object_id)
    return RouteStop(position=target.position, kind=target.kind, object_id=target.object_id, target=target)


def rows_of(main):
    return [(row.kind, row.name) for row in main.gather_rows()]


def test_node_names():
    assert node_names(stop_of(400680, items=[GatherItem.find('岚灵花')])) == ['岚灵花']
    assert node_names(stop_of(401032, categories=['stone'])) == ['尘石']
    # A tree yields two items
    assert sorted(node_names(stop_of(400534, categories=['tree']))) == ['纤维', '软木']
    assert node_names(RouteStop(position=(0., 0.), kind='via')) == []
    # Wild eggs: 神秘的蛋？？ on the row
    assert node_names(stop_of(600540, categories=['kibo_egg'])) == ['神秘的蛋', '奇波蛋']


def test_names_and_amounts():
    # The row shows the plant, the item has a quality prefix
    assert name_match('狼椒', ['普通狼椒']) and name_match('岚灵花', ['岚灵花'])
    assert not name_match('椒', ['普通狼椒']) and not name_match('灌木', ['岚灵花'])
    assert (toast_amount('尘石x10'), toast_amount('岚灵花x1'), toast_amount('岚灵花'), toast_amount('软木 X 3')) \
        == (10, 1, 1, 3)


def test_pickaxe_row():
    def row(kind, name, y):
        return GatherRow(button=ClickButton((786, y, 882, y + 26)), kind=kind, name=name)

    rows = [row('pick', '狼椒', 303), row('hit', '高大的树', 352)]
    # A tree's row is the only pickaxe row when its name is none of its items, a flower has no such fallback
    assert node_row(rows, ['软木', '纤维'], kind='tree') is rows[1]
    assert node_row(rows, ['岚灵花'], kind='flower') is None
    assert node_row(rows + [row('hit', '尘石', 401)], ['软木', '纤维'], kind='tree') is None


class TestRows:
    @image('gather/rows_three.webp')
    def test_three(self, main: GatherInteract):
        assert main.is_in_main()
        rows = main.gather_rows()
        assert [(row.kind, row.name) for row in rows] == [('pick', '狼椒'), ('pick', '岚灵花'), ('pick', '狼椒')]
        # The node's row is the middle one, 49 px a row; the tap goes to its name
        row = node_row(rows, ['岚灵花'])
        assert row is rows[1] and tuple(row.button.area) == (786, 352, 882, 378)
        assert [tuple(r.button.area)[1] for r in rows] == [303, 352, 401]
        assert not main.gather_toast(['岚灵花'])

    @image('gather/toast_flower.webp')
    def test_toast_flower(self, main: GatherInteract):
        # The 岚灵花 row is gone with the tap, the other two moved to the middle, the toast shows
        assert rows_of(main) == [('pick', '狼椒'), ('pick', '狼椒')]
        assert main.gather_toast(['岚灵花']) and not main.gather_toast(['尘石'])

    @image('gather/row_stone.webp')
    def test_stone(self, main: GatherInteract):
        assert rows_of(main) == [('hit', '尘石')]

    @image('gather/toast_stone.webp')
    def test_toast_stone(self, main: GatherInteract):
        # After the swings: 尘石x10
        assert rows_of(main) == [] and main.gather_toast(['尘石'])

    @image('gather/row_bush.webp')
    def test_bush(self, main: GatherInteract):
        # 灌木 has the hand icon too, it is not a node
        rows = main.gather_rows()
        assert [(row.kind, row.name) for row in rows] == [('pick', '灌木')]
        assert node_row(rows, ['岚灵花']) is None

    @image('gather/row_night.webp')
    def test_night(self, main: GatherInteract):
        assert rows_of(main) == [('pick', '岚灵花')]

    @image('gather/no_rows.webp')
    def test_none(self, main: GatherInteract):
        assert main.is_in_main() and rows_of(main) == [] and not main.gather_toast(['软木', '纤维'])
