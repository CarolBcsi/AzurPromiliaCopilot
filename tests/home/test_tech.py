from collections import deque

import cv2
import numpy as np
import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from module.config.config import Config
from tasks.home.home import Home
from tasks.home.keywords import HomeTechnology
from tasks.home.advanced_planner import all_technologies
from tasks.home.tech import TECH_AREA, TECH_TAB_DOTS, TECH_TABS, red_dots, tech_rank
from tests.sim import SimDevice


class TestTech:
    def test_rank(self):
        rank = tech_rank(49, 59)
        # every node of the trees is ranked, the unlocks of the main lines before the buffs they lead to
        assert len(rank) >= 90
        assert rank['作坊丰产I'] < rank['手工工艺改良I']

    @image('home/tech_tree.webp')
    def test_big_node(self, main: Home):
        assert main.tech_points() == 30
        # the badge of 作坊丰产I; the red apple of 野果鉴别 is no badge
        assert red_dots(main.device.image, TECH_AREA) == [(1130, 312)]
        assert main.tech_tab_dot(1) and main.tech_tab_dot(2) and main.tech_tab_dot(3)
        assert main.tech_column() == 5
        (tech, button), = main.tech_dots(1).items()
        assert tech.cn == '作坊丰产I'
        x1, y1, x2, y2 = button.area
        # inside the big node
        assert 1035 < x1 < x2 < 1165 and 295 < y1 < y2 < 445

    @image('home/tech_tree_small.webp')
    def test_small_nodes(self, main: Home):
        assert main.tech_column() == 15
        buttons = {tech.cn: button for tech, button in main.tech_dots(1).items()}
        assert set(buttons) == {'采矿减耗I', '手工工艺改良I'}
        for name, (top, bottom) in {'采矿减耗I': (222, 258), '手工工艺改良I': (398, 434)}.items():
            button = buttons[name]
            x1, y1, x2, y2 = button.area
            # inside the pills of 采矿减耗I and 手工工艺改良I
            assert 765 < x1 < x2 < 935 and top < y1 < y2 < bottom

    @image('home/tech_panel.webp')
    def test_panel_right(self, main: Home):
        assert main.tech_panel_open()
        assert main.tech_open(None).cn == '作坊丰产I'

    @image('home/tech_panel_left.webp')
    def test_panel_left(self, main: Home):
        # a node on the right half opens its panel on the left
        assert main.tech_panel_open()
        assert main.tech_open(None).cn == '采矿减耗I'


@image('home/tech_page_flowers.webp')
def test_tech_landing_found_over_any_home_background(main: Home):
    """12-21 user report: the 家园心得 title over blue flowers scored 0.73; the 工业 card label still finds the page."""
    from assets.home.tech.asset import TECH_CHECK
    assert main.appear(TECH_CHECK)


@image('home/tech_tree.webp')
def test_tech_landing_check_not_on_the_tree(main: Home):
    from assets.home.tech.asset import TECH_CHECK
    assert not main.appear(TECH_CHECK)


# What stands behind the name of the tab that is shown, frames of JP 2026-12-31, and of the others
STROKES = {1: (232, 196, 176), 2: (212, 222, 164), 3: (192, 217, 228)}
PAPER = (237, 230, 221)


@pytest.mark.parametrize('shown', [1, 2, 3])
@image('home/tech_tree.webp')
def test_the_tab_shown_has_its_own_colour(main: Home, shown):
    """12-23 to 31: 冒险 is blue, the script asked for red. Its tree "did not show", 骑术训练II and 元素精通II waited"""
    screen = main.device.image.copy()
    for light in (1., .8):
        for tab, button in TECH_TABS.items():
            x1, y1, x2, y2 = button.area
            screen[y1:y2, x1:x2] = np.multiply(STROKES[tab] if tab == shown else PAPER, light)
        main.device.set_image(screen)
        assert [tab for tab in TECH_TABS if main.tech_tab_selected(tab)] == [shown]


class SimTrees(SimDevice):
    """
    The three trees, `nodes` are the names of the learnable ones. A tree rests on every other column only: a finger that
    goes 620 to 650 px turns it by two columns or by four, `lost` of the drags do nothing.
    """
    COLUMNS = [None, None, *range(5, 65, 5)]

    def __init__(self, clock, nodes, points, column=6, lost=0, turns=1):
        self.base = image_load('collection/home/tech_tree.webp')
        self.places = {node.name: node for node in all_technologies()}
        self.nodes, self.points, self.column, self.tab = list(nodes), points, column, 1
        self.lost, self.turns = lost, turns
        self.learnt = []
        super().__init__(clock)

    def dots(self):
        """Name -> centre of the red dot of the nodes of the tree that is shown"""
        out = {}
        for name in self.nodes:
            node = self.places[name]
            x = 353 + round(249.3 * (node.player_level // 5 + 1 - self.column))
            if node.category == self.tab and 353 <= x <= 1101:
                out[name] = (x + 29, 312) if node.big else (x + 76, {2: 226, 3: 315, 4: 403, 5: 492}[node.row])
        return out

    def render(self):
        image = self.base.copy()
        x1, y1, x2, y2 = TECH_AREA
        image[y1:y2, x1:x2] = PAPER
        for view, level in enumerate(self.COLUMNS[self.column:self.column + 4]):
            x = 353 + round(249.3 * view)
            # 2 or 4 of the lines tell that the tree moved
            cv2.line(image, (x - 100, 150 + 10 * (level or 0)), (x + 100, 150 + 10 * (level or 0)), (120, 90, 90), 3)
            if level:
                cv2.putText(image, str(level), (x - 9 * len(str(level)), 101), cv2.FONT_HERSHEY_SIMPLEX, .8,
                            (150, 100, 100), 2)
            else:
                # the picture at the start of the tree, with something red in it
                cv2.circle(image, (x + 12, 367), 5, (217, 110, 111), -1)
        for x, y in self.dots().values():
            cv2.circle(image, (x, y), 5, (217, 110, 111), -1)
        for tab, button in TECH_TABS.items():
            bx1, by1, bx2, by2 = button.area
            image[by1:by2, bx1:bx2] = STROKES[tab] if tab == self.tab else PAPER
            dx1, dy1, dx2, dy2 = TECH_TAB_DOTS[tab]
            if any(self.places[name].category == tab for name in self.nodes):
                cv2.circle(image, ((dx1 + dx2) // 2, (dy1 + dy2) // 2), 5, (217, 110, 111), -1)
        return image

    def on_click(self, button):
        for tab, other in TECH_TABS.items():
            if button == other:
                # the tree opens where the game likes to, not at its start
                self.tab, self.column = tab, 10

    def on_drag(self, p1, p2):
        if self.lost and len(self.drags) % self.lost == 0:
            return
        way = p1[0] - p2[0]
        pages = 0 if abs(way) < 220 else 1 if abs(way) < 620 else 2
        if 620 <= abs(way) <= 650:
            pages = self.turns
        self.column = int(np.clip(self.column + 2 * pages * np.sign(way), 0, 10))

    def node_at(self, button):
        x, y = button.area[0] + 65, button.area[1] - 9
        return next((HomeTechnology.find(name) for name, (nx, ny) in self.dots().items()
                     if abs(nx - x) < 8 and abs(ny - y) < 8), None)


class TestWalk:
    # the six of 星识等级 60, 12-26 to 31
    LAST = ['采矿工具改良II', '手工工艺改良II', '炊具改良II', '农具改良II', '骑术训练II', '元素精通II']
    NODES = ['矿渣回收II', '卡片回收II', '拓荒良具I', '意外收获I']

    @pytest.fixture
    def trees(self, clock, monkeypatch):
        def make(nodes, points, **kwargs):
            device = SimTrees(clock, nodes, points, **kwargs)
            main = Home(Config('template', task='Home'), device=device)
            device.screenshot()
            opened = []

            def learn(tech):
                device.points -= 1
                device.learnt.append(tech.cn)
                device.nodes.remove(tech.cn)
                return True

            monkeypatch.setattr(main, 'ui_ensure', lambda page: None)
            monkeypatch.setattr(main, 'tech_points', lambda: device.points)
            monkeypatch.setattr(main, 'tech_open', lambda button: opened.append(button) or device.node_at(button))
            monkeypatch.setattr(main, 'tech_panel_close', lambda: None)
            monkeypatch.setattr(main, 'tech_learn_node', learn)
            return main, device, opened
        return make

    def test_no_points(self, trees):
        # nothing to spend: the page is read and left, it was walked from end to end every day
        main, device, _ = trees(self.NODES, 0)
        assert main.tech() == 0 and not main.tech_missed
        assert device.drags == [] and device.clicks == []

    def test_learn(self, trees):
        # 12-23: 109 drags and 9.4 min for two nodes
        main, device, opened = trees(self.NODES, 2)
        assert main.tech() == 2 and not main.tech_missed
        assert len(device.learnt) == 2 and device.points == 0
        # the game data tell which node a dot belongs to: none is opened but to learn it
        assert len(opened) == 2
        # 12-23 04:39: nodes opened twice left their clicks in the record, the next click of Home raised
        # GameTooManyClickError and it broke off before the farm, the feeding and the orders
        assert set(map(str, opened)) <= set(device.records_removed)
        assert len(device.drags) <= 12

    @pytest.mark.parametrize('lost', [0, 2, 3])
    def test_the_six_of_level_60(self, trees, lost):
        """12-26 to 31: 6 points, 4 nodes seen, 0, 0, 1, 0, 1 and 1 learnt a day"""
        main, device, opened = trees(self.LAST, 6, column=4, lost=lost)
        assert main.tech() == 6 and not main.tech_missed
        assert sorted(device.learnt) == sorted(self.LAST) and len(opened) == 6

    def test_all(self, trees):
        # more points than nodes: learnt on the way
        main, device, opened = trees(self.NODES, 20)
        assert main.tech() == 4 and device.nodes == [] and len(opened) == 4

    def test_a_tree_without_a_dot_stays_closed(self, trees):
        main, device, _ = trees(['矿渣回收II'], 1)
        assert main.tech() == 1
        assert not {'TECH_TAB_2', 'TECH_TAB_3'} & set(map(str, device.clicks))

    # with one drag of three lost, five single pages take the eight turns there are
    @pytest.mark.parametrize('lost', [0, 3])
    @pytest.mark.parametrize('turns', [1, 2])
    def test_place(self, trees, monkeypatch, lost, turns):
        # every place from every other one, with a finger's way that turns one page or two
        from tasks.home import tech as module
        monkeypatch.setattr(module, 'TECH_TURN', {1: 420, 2: 640})
        main, device, _ = trees(self.NODES, 2, lost=lost, turns=turns)
        for start in range(0, 12, 2):
            for level in (45, 25, 5, -5):
                device.column = start
                device.screenshot()
                assert main.tech_place(1, level) and device.column == level // 5 + 1

    def test_a_place_that_is_not_read(self, trees, monkeypatch):
        """Something over the numbers for two turns: the place is found again, nothing is given up for the day"""
        main, device, _ = trees(self.NODES, 2)
        read, blind = main.tech_column, [0]

        def column():
            blind[0] += 1
            return None if 1 < blind[0] <= 5 else read()

        monkeypatch.setattr(main, 'tech_column', column)
        assert main.tech_place(1, 5) and device.column == 2

    @pytest.mark.parametrize('blind', [False, True])
    def test_a_place_out_of_reach_is_given_up_before_the_click_guard(self, trees, monkeypatch, blind):
        """No GameTooManyClickError and its error zip, the rest of the homestead goes on"""
        from module.device.device import Device
        main, device, _ = trees(self.NODES, 2, lost=1)
        record = Device.__new__(Device)
        record.click_record = deque(maxlen=30)
        drag = device.drag

        def guarded(*args, name, **kwargs):
            record.click_record_add(name)
            record.click_record_check()
            drag(*args, name=name, **kwargs)

        monkeypatch.setattr(device, 'drag', guarded)
        monkeypatch.setattr(device, 'click_record_remove', record.click_record_remove)
        if blind:
            monkeypatch.setattr(main, 'tech_column', lambda: None)
        # a whole walk, three places one after the other
        for level in (45, 25, 5):
            device.column = 0
            device.screenshot()
            assert not main.tech_place(1, level) and not record.click_record
        assert len(device.drags) == 3 * 8

    def test_the_last_turn_counts(self, trees, monkeypatch):
        main, device, _ = trees(self.NODES, 2, column=2)
        monkeypatch.setattr(device, 'on_drag', lambda p1, p2: len(device.drags) == 8 and setattr(device, 'column', 10))
        assert main.tech_place(1, 45) and len(device.drags) == 8

    def test_home_looks_again_the_same_day(self, trees, monkeypatch):
        main, device, _ = trees(self.LAST, 6)
        monkeypatch.setattr(main, 'tech_place', lambda tab, level: False)
        assert main.tech() == 0 and main.tech_missed

    def test_another_node_is_not_learnt(self, trees, monkeypatch):
        main, device, _ = trees(['矿渣回收II'], 1)
        monkeypatch.setattr(main, 'tech_open', lambda button: HomeTechnology.find('伐木技法改进'))
        assert main.tech() == 0 and main.tech_missed and device.learnt == []


def test_every_node_has_a_place():
    nodes = [node for node in all_technologies() if not node.is_auto_unlock]
    assert len(nodes) == 60 == len({(n.category, n.player_level, n.row) for n in nodes})
    assert all(n.row in (2, 3, 4, 5) and n.player_level in range(5, 65, 5) and (n.row == 3 or not n.big) for n in nodes)
    assert all(HomeTechnology.find(n.name).cn == n.name for n in nodes)


def test_nodes_opened_leave_the_click_record(clock, monkeypatch):
    """
    12-23 04:39: two nodes opened on two walks left 6 clicks each in the record, the next click of Home raised
    GameTooManyClickError and it broke off before the farm, the feeding and the orders.
    """
    from module.base.button import ClickButton
    from module.device.device import Device
    from tasks.home import tech as module
    device = SimDevice(clock)
    record = Device.__new__(Device)
    record.click_record = deque(maxlen=30)
    device.on_click = lambda button: (record.click_record_add(button), record.click_record_check())
    device.click_record_remove = record.click_record_remove
    main = Home(Config('template', task='Home'), device=device)
    nodes = {HomeTechnology.find(name): ClickButton((x, 367, x + 10, 377), name=f'TECH_NODE_{x}')
             for name, x in (('矿渣回收II', 1111), ('卡片回收II', 612))}

    def tech_open(button):
        # a slow page takes three taps
        for _ in range(3):
            device.click(button)

    monkeypatch.setattr(main, 'tech_open', tech_open)
    monkeypatch.setattr(main, 'tech_panel_close', lambda: device.click(module.TECH_PANEL_CLOSE))
    for _ in range(6):
        for tech, button in nodes.items():
            assert not main.tech_learn(tech, button)
    device.click(ClickButton((1230, 40, 1240, 50), name='MENU_BACK'))
    assert list(record.click_record) == ['MENU_BACK']


class SimLearnt(SimDevice):
    """习得成功 comes over the tree `after` seconds after the node was learnt and stays until the back key"""

    def __init__(self, clock, after):
        self.tree = image_load('collection/home/tech_tree.webp')
        self.after = after
        self.closed = 0
        self.clock, self.since = clock, clock.perf_counter()
        super().__init__(clock)

    @property
    def up(self):
        return not self.closed and self.clock.perf_counter() - self.since >= self.after

    def render(self):
        return self.tree // 6 + 60 if self.up else self.tree

    def on_key_back(self):
        assert self.up, 'the back key leaves the tree when nothing is over it'
        self.closed += 1


@pytest.mark.parametrize('after,closed', [(0., 1), (.4, 1), (1.1, 1), (99., 0)])
def test_the_page_of_a_learnt_node_is_closed_before_the_next_one(clock, monkeypatch, after, closed):
    """12-28: 习得成功 stayed, the places of three more nodes were "not known", the points read as 0: 1 learnt of 4."""
    from tasks.base import popup

    device = SimLearnt(clock, after)
    main = Home(Config('template', task='Home'), device=device)
    device.screenshot()
    monkeypatch.setattr(popup.OCR_EGG_OBTAINED_TITLE, 'ocr_single_line',
                        lambda image: '习得成功' if image.mean() < 110 else '')
    main.tech_learnt_close()
    assert device.closed == closed
    assert not device.up or closed == 0


@pytest.mark.parametrize('title,back', [
    ('习得成功', 1), ('習得完', 1), ('習得完了', 1), ('获得!', 0), ('习得', 0), ('', 0)])
def test_the_page_of_a_learnt_node_is_known_everywhere(clock, monkeypatch, title, back):
    from tasks.base import popup

    device = SimLearnt(clock, 0.)
    main = Home(Config('template', task='Home'), device=device)
    device.screenshot()
    monkeypatch.setattr(popup.OCR_CLICK_BLANK, 'ocr_single_line', lambda image: '1')
    monkeypatch.setattr(popup.OCR_EGG_OBTAINED_TITLE, 'ocr_single_line', lambda image: title)
    monkeypatch.setattr(popup.OCR_EGG_OBTAINED_NAME, 'ocr_single_line', lambda image: '')
    main.click_blank_timer.clear()
    main.handle_click_blank()
    assert device.closed == back


def test_the_back_key_does_nothing_on_the_page_of_a_learnt_node(clock, monkeypatch):
    """JP 01-01: 習得完了 stood for 90 s under six back keys, until the game was restarted"""
    from tasks.base import popup

    class Jp(SimLearnt):
        backs = 0

        def on_key_back(self):
            self.backs += 1

        def on_click(self, button):
            self.closed += 1

    device = Jp(clock, .4)
    main = Home(Config('template', task='Home'), device=device)
    device.screenshot()
    monkeypatch.setattr(popup.OCR_EGG_OBTAINED_TITLE, 'ocr_single_line',
                        lambda image: '習得完' if image.mean() < 110 else '')
    main.tech_learnt_close()
    assert (device.backs, device.closed) == (1, 1)
