"""
家园心得, the technologies of the homestead: 99 nodes in three trees (工业, 农牧, 冒险), from 心得 of the main menu.

A node costs one 心得点; the points come with the 星识等级 (home_technology_level: one a level from 6, two from 56) and
have no other use, so a point left unspent is output lost. The game marks a node that can be learnt now with a red dot
(its level reached, the nodes before it learnt); a learnt node is drawn coloured with a check.

The plan, like a player: every learnable node is learnt while points last, the best first when they do not reach:
`plan_tech_tree` of tasks/home/advanced_planner.py ranks the nodes (recipes and buildings they open, then the yield of
the farm, the ranch and the production, then speed and satiety), learning one makes the nodes after it learnable,
the next pass takes them.

The tree page: the tabs 工业 / 农牧 / 冒险 on the left (a red dot while a node of the tree is learnable), the 心得点 on
the card below, the tree dragged sideways, columns by 星识等级 (5, 10, ... 60). A tap on a node opens its panel: name,
effect, conditions, the cost and 学习.
"""
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.home.tech.asset import TECH_GOTO_TREE_1, TECH_GOTO_TREE_2, TECH_GOTO_TREE_3, TECH_LEARN
from module.base.button import ClickButton
from module.ocr.ocr import Digit, Ocr
from module.ui.draggable_list import DragList
from tasks.base.page import page_home_tech, page_home_tech_tree
from tasks.home.advanced_planner import plan_tech_tree
from tasks.home.base import HomeUI, known_player_level
from tasks.home.keywords import HomeTechnology

# The tree: everything right of the tabs and the card
TECH_AREA = (232, 60, 1230, 680)
OCR_TECH_NAMES = Ocr(TECH_AREA, name='OCR_TECH_NAMES')
TECH_DRAG = DragList('TECH_TREE', TECH_AREA, direction='right', drag_vector=(0.55, 0.65))
# 心得点 on the card at the bottom left
OCR_TECH_POINTS = Digit((160, 579, 210, 600), name='OCR_TECH_POINTS')
# The panel of a node: its name
OCR_TECH_PANEL = Ocr((655, 305, 860, 332), name='OCR_TECH_PANEL')
# Tabs of the tree page, the red dot at the top right of each
TECH_TABS = {1: ClickButton((140, 85, 215, 130), name='TECH_TAB_1'),
             2: ClickButton((140, 160, 215, 205), name='TECH_TAB_2'),
             3: ClickButton((140, 232, 215, 277), name='TECH_TAB_3')}
TECH_TAB_DOTS = {1: (186, 90, 200, 104), 2: (186, 163, 200, 177), 3: (186, 236, 200, 250)}
# Cards of the 家园心得 page by tree
TECH_CARDS = {1: TECH_GOTO_TREE_1, 2: TECH_GOTO_TREE_2, 3: TECH_GOTO_TREE_3}
# A red dot of a node: the badge at the top right of its picture, the name about this far below it
DOT_TO_NAME = (-30, 80)


def red_dots(image, area):
    """
    Returns:
        list[tuple[int, int]]: Centres of the red badges in an area of the screenshot
    """
    import cv2
    x1, y1, x2, y2 = area
    crop = image[y1:y2, x1:x2].astype(np.int16)
    r, g, b = crop[:, :, 0], crop[:, :, 1], crop[:, :, 2]
    mask = ((r > 190) & (g < 110) & (b < 110)).astype(np.uint8)
    count, _, stats, centroids = cv2.connectedComponentsWithStats(mask)
    out = []
    for i in range(1, count):
        if 20 <= stats[i, cv2.CC_STAT_AREA] <= 300:
            cx, cy = centroids[i]
            out.append((int(cx) + x1, int(cy) + y1))
    return out


def tech_rank(player_level, home_level):
    """
    Returns:
        dict[str, int]: Name of a node -> its place in the plan, the best first
    """
    plan = plan_tech_tree((), None, home_level, player_level=player_level, include_locked=True)
    return {item.node.name: index for index, item in enumerate(plan)}


class HomeTech(HomeUI):
    def tech_points(self):
        """
        Returns:
            int: 心得点 left

        Pages:
            in: page_home_tech_tree
        """
        return OCR_TECH_POINTS.ocr_single_line(self.device.image)

    def tech_tab_dot(self, tab):
        return bool(red_dots(self.device.image, TECH_TAB_DOTS[tab]))

    def tech_tab(self, tab):
        """
        Show a tree at its start.

        Pages:
            in: page_home_tech or page_home_tech_tree
            out: page_home_tech_tree, the tree of `tab`
        """
        if self.ui_page_appear(page_home_tech):
            for _ in self.loop(timeout=10):
                if self.ui_page_appear(page_home_tech_tree):
                    break
                self.appear_then_click(TECH_CARDS[tab], interval=3)
        else:
            self.click_interval(TECH_TABS[tab], interval=2)
        TECH_DRAG.drag_to_start(self)

    def tech_learnable(self):
        """
        Returns:
            list[tuple[HomeTechnology, ClickButton]]: The nodes in view with a red dot, the button of their picture
        """
        image = self.device.image
        dots = red_dots(image, TECH_AREA)
        if not dots:
            return []
        names = OCR_TECH_NAMES.matched_ocr(image, HomeTechnology)
        out = []
        for x, y in dots:
            want = (x + DOT_TO_NAME[0], y + DOT_TO_NAME[1])
            near = [r for r in names
                    if abs((r.box[0] + r.box[2]) / 2 - want[0]) < 70 and -40 < (r.box[1] - want[1]) < 60]
            if not near:
                continue
            result = min(near, key=lambda r: abs((r.box[0] + r.box[2]) / 2 - want[0]))
            cx = (result.box[0] + result.box[2]) // 2
            button = ClickButton((cx - 25, result.box[1] - 70, cx + 25, result.box[1] - 20),
                                 name=f'TECH_{result.matched_keyword.id}')
            out.append((result.matched_keyword, button))
        return out

    def tech_learn_node(self, tech, button):
        """
        Open the panel of a node and learn it.

        Returns:
            bool: If learnt

        Pages:
            in: page_home_tech_tree
            out: page_home_tech_tree, the panel closed
        """
        for _ in self.loop(timeout=6):
            if self.appear(TECH_LEARN):
                break
            self.click_interval(button, interval=2)
        else:
            logger.warning(f'The panel of {tech.cn} did not open')
            return False
        title = OCR_TECH_PANEL.ocr_single_line(self.device.image)
        if tech.cn not in title.replace(' ', ''):
            logger.warning(f'The panel shows {title}, not {tech.cn}')
            self.tech_panel_close()
            return False
        points = self.tech_points()
        logger.info(f'Learn {tech.cn} ({points} 心得点)')
        learnt = False
        timer = Timer(3, count=6).start()
        for _ in self.loop():
            if self.appear_then_click(TECH_LEARN, interval=2):
                timer.reset()
                continue
            if self.handle_reward():
                continue
            # the panel shows the node learnt, the button gone; the points went down
            if self.tech_points() < points:
                learnt = True
                break
            if timer.reached():
                break
        self.tech_panel_close()
        return learnt

    def tech_panel_close(self):
        """
        Pages:
            in: page_home_tech_tree, a panel open
            out: page_home_tech_tree, no panel
        """
        blank = ClickButton((1240, 640, 1270, 680), name='TECH_PANEL_CLOSE')
        for _ in self.loop(timeout=6):
            if not self.appear(TECH_LEARN) and not self.tech_panel_open():
                break
            self.click_interval(blank, interval=2)

    def tech_panel_open(self):
        return bool(OCR_TECH_PANEL.ocr_single_line(self.device.image).strip())

    def tech_walk(self, learn=()):
        """
        Walk the trees with a red dot from their start to their end.

        Args:
            learn (Iterable[str]): Names of the nodes to learn on the way

        Returns:
            tuple[list[HomeTechnology], int]: Nodes seen learnable, nodes learnt
        """
        learn = set(learn)
        seen = []
        learnt = 0
        for tab in (1, 2, 3):
            self.tech_tab(tab)
            if not self.tech_tab_dot(tab):
                continue
            for _ in range(10):
                for tech, button in self.tech_learnable():
                    if tech in seen:
                        continue
                    seen.append(tech)
                    if tech.cn in learn and self.tech_learn_node(tech, button):
                        learnt += 1
                if not TECH_DRAG.drag(self):
                    break
        return seen, learnt

    def tech(self):
        """
        Learn the nodes of 家园心得 while 心得点 last, see the module docstring.

        Returns:
            int: Nodes learnt

        Pages:
            in: Any
            out: page_home_tech_tree
        """
        logger.hr('Home tech', level=1)
        self.ui_ensure(page_home_tech_tree)
        rank = tech_rank(known_player_level(self.config), self.config.HomeLevel.Value)
        total = 0
        for _ in range(6):
            points = self.tech_points()
            logger.attr('TechPoints', points)
            if points <= 0:
                break
            seen, _ = self.tech_walk()
            if not seen:
                break
            chosen = sorted(seen, key=lambda t: rank.get(t.cn, 999))[:points]
            logger.attr('TechLearnable', [t.cn for t in seen])
            logger.attr('TechChosen', [t.cn for t in chosen])
            _, learnt = self.tech_walk(learn=[t.cn for t in chosen])
            total += learnt
            if not learnt:
                break
        logger.attr('TechLearnt', total)
        return total
