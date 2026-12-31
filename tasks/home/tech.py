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

Where the tree stands is read from the numbers over its columns, and which node a red dot belongs to from the places of
the nodes in the game data. The tree turns like pages: whatever the way of the finger, it comes to rest two or four
columns on (JP, 2026-12-31). Four columns are the whole view, so two pictures of the tree cannot tell how far it went.
"""
from collections import Counter

import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.home.tech.asset import TECH_GOTO_TREE_1, TECH_GOTO_TREE_2, TECH_GOTO_TREE_3, TECH_LEARN, TECH_PANEL
from module.base.button import ClickButton, get_button
from module.device.control import random_rectangle_vector
from module.ocr.ocr import Digit, Ocr
from module.ui.draggable_list import DragList
from tasks.base.page import page_home_tech_tree
from tasks.home.advanced_planner import all_technologies, plan_tech_tree
from tasks.home.base import HomeUI, known_player_level
from tasks.home.keywords import HomeTechnology

# The tree: everything right of the tabs and the card
TECH_AREA = (232, 60, 1230, 680)
TECH_TREE = DragList('TECH_TREE', TECH_AREA, direction='right')
# The middle of the first column in view and px from one to the next, the same wherever the tree rests
TECH_COLUMN_X, TECH_COLUMN_PITCH = 353, 249.3
# 星识等级 over the four columns in view. In front of 5 stand two columns of a picture without a number
OCR_TECH_COLUMNS = [Digit((x - 28, 79, x + 28, 104), name=f'OCR_TECH_COLUMN_{column + 1}')
                    for column in range(4) for x in [round(TECH_COLUMN_X + column * TECH_COLUMN_PITCH)]]
TECH_LEVELS = 5
# The tree rests with the number of every other column in front, from -5 (the picture)
TECH_PAGE = 2 * TECH_LEVELS
# Way of the finger to turn one and two pages. JP, 2026-12-31: 249 to 560 px turned one, 747 two, 620 to 648 either
TECH_TURN = {1: 420, 2: 800}
# The red dot of a node from the middle of its column: at the end of a small node, in each of the rows, and of a big one
TECH_DOT_X, TECH_DOT_Y = 76, {2: 226, 3: 315, 4: 403, 5: 492}
TECH_DOT_BIG = (29, 312)
# 心得点 on the card at the bottom left
OCR_TECH_POINTS = Digit((150, 578, 212, 601), name='OCR_TECH_POINTS')
# Tabs of the tree page, the red dot at the top right of each
TECH_TABS = {1: ClickButton((140, 85, 215, 130), name='TECH_TAB_1'),
             2: ClickButton((140, 160, 215, 205), name='TECH_TAB_2'),
             3: ClickButton((140, 232, 215, 277), name='TECH_TAB_3')}
TECH_TAB_DOTS = {1: (178, 84, 212, 112), 2: (178, 155, 212, 183), 3: (178, 229, 212, 257)}
# Turns to a place, three are enough from one end to the other. The click guard raises at the 12th drag of one name
TECH_TURNS = 8
# Visits of the homestead a day that look for a node or a tree they missed: for one that cannot be read or learnt the
# trees were walked on every visit, 8 to 14 a day
TECH_TRIES = 3
# Points above which every learnable node is learnt at once, without ranking them first (live 12-17: at most 11
# nodes were learnable at once over the three trees)
PLENTY = 12
TECH_PANEL_CLOSE = ClickButton((1240, 640, 1270, 680), name='TECH_PANEL_CLOSE')
TECH_TURN_NAME = 'TECH_TREE_DRAG'
TECH_TAB_NAMES = {1: '工业', 2: '农牧', 3: '冒险'}
# Cards of the 家园心得 page by tree
TECH_CARDS = {1: TECH_GOTO_TREE_1, 2: TECH_GOTO_TREE_2, 3: TECH_GOTO_TREE_3}


def red_dots(image, area):
    """
    Returns:
        list[tuple[int, int]]: Centres of the red badges in an area of the screenshot
    """
    import cv2
    x1, y1, x2, y2 = area
    crop = image[y1:y2, x1:x2].astype(np.int16)
    r, g, b = crop[:, :, 0], crop[:, :, 1], crop[:, :, 2]
    # the badge is (217, 110, 111) inside, lighter at its rim; the red apple of 野果鉴别 is darker (g < 80)
    mask = ((r > 170) & (r - g > 70) & (r - b > 70) & (g > 80) & (abs(g - b) < 25)).astype(np.uint8)
    count, _, stats, centroids = cv2.connectedComponentsWithStats(mask)
    out = []
    for i in range(1, count):
        # a round badge about 10 px wide, filled (the apple's reflection is as large but spread over 19 px)
        w, h = stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT]
        if 20 <= stats[i, cv2.CC_STAT_AREA] <= 300 and w <= 14 and h <= 14:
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
    # The last tech() left a node or a tree it wanted, Home looks again on its next run instead of the next day
    tech_missed = False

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

    def tech_tab_selected(self, tab):
        """
        Returns:
            bool: If the tree of the tab is shown: a stroke of colour behind its name, the other tabs are plain paper.
                It is red for 工业, green for 农牧 and blue for 冒险: asked for a red one, 冒险 never "did show" from
                12-23 to 12-31, and none of its nodes was learnt
        """
        colour = {}
        for other, button in TECH_TABS.items():
            x1, y1, x2, y2 = button.area
            # the left half, the red dot is on the right one
            mean = self.device.image[y1:y2, x1:(x1 + x2) // 2].reshape(-1, 3).mean(axis=0)
            colour[other] = mean.max() - mean.min()
        rest = max(value for other, value in colour.items() if other != tab)
        # frames of CN and JP: 36 to 58 against 13 to 16
        return self.ui_page_appear(page_home_tech_tree) and colour[tab] - rest > 10

    def tech_tab(self, tab):
        """
        Show a tree. It does not open at its start.

        Returns:
            bool: If it is shown

        Pages:
            in: page_home_tech or page_home_tech_tree
            out: page_home_tech_tree, the tree of `tab`
        """
        changed = False
        for _ in self.loop(skip_first=False, timeout=10):
            if self.tech_tab_selected(tab):
                break
            if self.appear_then_click(TECH_CARDS[tab], interval=3):
                changed = True
                continue
            if self.ui_page_appear(page_home_tech_tree) and self.click_interval(TECH_TABS[tab], interval=3):
                changed = True
                continue
        else:
            logger.warning(f'The tree of {TECH_TAB_NAMES[tab]} did not show')
            return False
        if changed:
            TECH_TREE.wait_until_still(self)
        return True

    def tech_column(self):
        """
        Returns:
            int | None: The 星识等级 of the first column in view, -5 at the start of the tree. None if fewer than two of
                the numbers agree: the tree is on its way, or something is over it

        Pages:
            in: page_home_tech_tree
        """
        first = Counter()
        for column, ocr in enumerate(OCR_TECH_COLUMNS):
            level = ocr.ocr_single_line(self.device.image)
            if level and level % TECH_LEVELS == 0:
                first[level - column * TECH_LEVELS] += 1
        level, votes = first.most_common(1)[0] if first else (None, 0)
        return level if votes >= 2 else None

    def tech_turn(self, pages, slow=False):
        """
        Turn the tree by a page or two and wait until it rests.

        Args:
            pages (int): 1 or 2 to go on, -1 or -2 to go back
            slow (bool): See Control.drag()
        """
        way = TECH_TURN[abs(pages)] * (1 if pages > 0 else -1)
        before = self.image_crop(TECH_AREA)
        # The finger goes the other way than the view
        p1, p2 = random_rectangle_vector((-way, 0), TECH_AREA)
        self.device.drag(p1, p2, point_random=(-10, -10, 10, 10), name=TECH_TURN_NAME, slow=slow)
        TECH_TREE.wait_until_still(self, before, late=Timer(0.8, count=3))

    def tech_place(self, tab, level):
        """
        Show a place of a tree. Each look at the numbers tells the place anew, a drag that was lost or went too far is
        made up for by the next one.

        Args:
            tab (int):
            level (int): 星识等级 of the first column to be in view, see tech_column()

        Returns:
            bool: If it is shown

        Pages:
            in: page_home_tech_tree
            out: page_home_tech_tree
        """
        if not self.tech_tab(tab):
            return False
        before = None
        for turn in range(TECH_TURNS + 1):
            at = self.tech_column()
            if at is None:
                # One more look, the numbers may have been read too early
                self.device.screenshot()
                at = self.tech_column()
            logger.attr('TechColumn', at)
            if at == level:
                self.device.click_record_remove(TECH_TURN_NAME)
                return True
            if turn == TECH_TURNS:
                break
            if at is None:
                # An end of the tree is a place that is always known
                pages = 2 if turn % 4 < 2 else -2
            else:
                pages = int(np.clip(round((level - at) / TECH_PAGE), -2, 2)) or (1 if level > at else -1)
            if at is not None and at != before:
                self.device.click_record_remove(TECH_TURN_NAME)
            self.tech_turn(pages, slow=turn > 0 and at == before)
            before = at
        # Given up, the next place and the rest of the homestead start with a clean record
        self.device.click_record_remove(TECH_TURN_NAME)
        logger.warning(f'{TECH_TAB_NAMES[tab]} was not turned to {level}')
        return False

    def tech_dots(self, tab):
        """
        The nodes in view with a red dot (learnable). Something red that is not at the place of the dot of a node is
        none: the apple of 野果鉴别 and the chili of 意外收获II were tapped on each walk, 5 s each time.

        Returns:
            dict[HomeTechnology, ClickButton]: Node -> a tap inside of it
        """
        dots = red_dots(self.device.image, TECH_AREA)
        first = self.tech_column() if dots else None
        out = {}
        if first is None:
            if dots:
                logger.warning(f'{len(dots)} red dots, the columns are not read')
            return out
        for node in all_technologies():
            column = (node.player_level - first) // TECH_LEVELS
            if node.category != tab or node.is_auto_unlock or not 0 <= column < len(OCR_TECH_COLUMNS):
                continue
            x, y = TECH_DOT_BIG if node.big else (TECH_DOT_X, TECH_DOT_Y[node.row])
            x += TECH_COLUMN_X + column * TECH_COLUMN_PITCH
            for dot_x, dot_y in dots:
                if abs(dot_x - x) <= 8 and abs(dot_y - y) <= 8:
                    out[HomeTechnology.find(node.name)] = ClickButton(
                        (dot_x - 65, dot_y + 9, dot_x - 55, dot_y + 19), name=f'TECH_NODE_{node.id}')
        return out

    def tech_open(self, button):
        """
        Open the panel of a node.

        Args:
            button (ClickButton): Of tech_dots()

        Returns:
            HomeTechnology | None: The node of the panel, None if no 学习 shows (learnt, or not a node)

        Pages:
            in: page_home_tech_tree
            out: page_home_tech_tree, the panel open if it shows 学习
        """
        for _ in self.loop(timeout=5):
            if self.appear(TECH_LEARN):
                break
            self.click_interval(button, interval=3)
        else:
            self.tech_panel_close()
            return None
        # the name stands at the top left of the panel, 150 px left of 学习 and 325 px above it
        x, y = get_button(TECH_LEARN).area[:2]
        ocr = Ocr((x - 165, y - 342, x + 50, y - 310), name='OCR_TECH_PANEL')
        results = ocr.matched_ocr(self.device.image, HomeTechnology)
        return results[0].matched_keyword if results else None

    def tech_learn_node(self, tech):
        """
        Learn the node whose panel is open.

        Returns:
            bool: If learnt

        Pages:
            in: page_home_tech_tree, the panel of `tech` open
            out: page_home_tech_tree, the panel closed
        """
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
                # An account with many 心得点 learns a dozen nodes in a row
                self.device.click_record_remove(TECH_LEARN)
                break
            if timer.reached():
                break
        self.tech_panel_close()
        if learnt:
            self.tech_learnt_close()
        return learnt

    def tech_learnt_close(self):
        """
        习得成功 comes over the tree within a second after a node was learnt. Nobody closed it until 12-31: the next
        tree "did not show", the points read as nothing, and a day ended with one node learnt of the four chosen.

        Pages:
            in: page_home_tech_tree, or 习得成功 over it
            out: page_home_tech_tree
        """
        calm = Timer(1.5, count=3).start()
        for _ in self.loop(timeout=12):
            if self.ui_page_appear(page_home_tech_tree):
                if calm.reached():
                    return
                continue
            calm.reset()
            self.handle_learnt_page()
        logger.warning('The tree did not come back after a node was learnt')

    def tech_panel_close(self):
        """
        Pages:
            in: page_home_tech_tree, a panel open
            out: page_home_tech_tree, no panel
        """
        for _ in self.loop(timeout=6):
            if not self.appear(TECH_LEARN) and not self.tech_panel_open():
                break
            self.click_interval(TECH_PANEL_CLOSE, interval=2)

    def tech_panel_open(self):
        # 能力 over the name of the panel, on either side of the node
        return self.appear(TECH_PANEL)

    def tech_node_done(self, button):
        """
        Nodes opened and closed one after the other are no clicks repeated on a stuck screen: two nodes seen, then
        learnt, and the next click of the task raised GameTooManyClickError (12-23 04:39, Home broke off before the
        farm).
        """
        self.device.click_record_remove(button)
        self.device.click_record_remove(TECH_PANEL_CLOSE)

    def tech_learn(self, tech, button):
        """
        Args:
            tech (HomeTechnology):
            button (ClickButton): Of tech_dots()

        Returns:
            bool: If learnt. The panel tells the name, another node is left alone

        Pages:
            in: page_home_tech_tree
            out: page_home_tech_tree
        """
        found = self.tech_open(button)
        learnt = False
        if found == tech:
            learnt = self.tech_learn_node(tech)
        else:
            logger.warning(f'The panel of {tech.cn} says {found.cn if found else "nothing to learn"}')
            self.tech_panel_close()
        self.tech_node_done(button)
        return learnt

    def tech_walk(self, learn=False):
        """
        Look at the whole of each tree with a red dot, three views each, from the end that is nearer.

        Args:
            learn (bool): Learn every node on the way

        Returns:
            tuple[dict[HomeTechnology, tuple[int, int]], int]:
                Nodes seen learnable -> (tab, the place it was seen at, see tech_place()), nodes learnt
        """
        seen = {}
        learnt = 0
        # the dots of all tabs show whatever tree is open; the open one first, it needs no change
        tabs = sorted((t for t in TECH_TABS if self.tech_tab_dot(t)), key=lambda t: not self.tech_tab_selected(t))
        last = max(node.player_level for node in all_technologies()) - 3 * TECH_LEVELS
        for tab in tabs:
            if not self.tech_tab(tab):
                self.tech_missed = True
                continue
            places = list(range(last, 0, -2 * TECH_PAGE))
            if (self.tech_column() or last) < last / 2:
                places.reverse()
            for place in places:
                if not self.tech_place(tab, place):
                    self.tech_missed = True
                    continue
                for tech, button in self.tech_dots(tab).items():
                    seen.setdefault(tech, (tab, place))
                    if learn and self.tech_learn(tech, button):
                        learnt += 1
        return seen, learnt

    def tech_learn_seen(self, chosen, seen):
        """
        Learn nodes tech_walk() saw, straight at their places.

        Args:
            chosen (list[HomeTechnology]):
            seen (dict): See tech_walk()

        Returns:
            int: Nodes learnt
        """
        learnt = 0
        # The tree the walk ended in first
        shown = next((t for t in TECH_TABS if self.tech_tab_selected(t)), 0)
        for tech in sorted(chosen, key=lambda t: (seen[t][0] != shown, seen[t])):
            if not self.tech_place(*seen[tech]):
                logger.info(f'The place of {tech.cn} is not known')
                continue
            button = self.tech_dots(seen[tech][0]).get(tech)
            if button is None:
                logger.info(f'{tech.cn} has no red dot any more')
                continue
            learnt += self.tech_learn(tech, button)
        return learnt

    def tech_again(self, today):
        """
        Counts the visits that missed something, in the config: a restart does not begin anew.

        Args:
            today (str): Game day

        Returns:
            bool: If the next visit of the day looks for what the last tech() missed
        """
        if not self.tech_missed:
            return False
        day, _, tries = self.config.HomeTech.Missed.partition(' ')
        tries = int(tries) + 1 if day == today and tries.isdigit() else 1
        self.config.HomeTech.Missed = f'{today} {tries}'
        if tries >= TECH_TRIES:
            logger.warning(f'心得 left something behind {tries} times today, the next try is tomorrow')
            return False
        logger.info(f'心得 left something behind, try {tries} of {TECH_TRIES} today, the next visit looks again')
        return True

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
        # read once the tree stands still, not while the page slides in
        TECH_TREE.wait_until_still(self)
        rank = tech_rank(known_player_level(self.config), self.config.HomeLevel.Value)
        total = 0
        for _ in range(6):
            self.tech_missed = False
            points = self.tech_points()
            logger.attr('TechPoints', points)
            if points <= 0:
                break
            # with more points than the trees have learnable nodes at once the order does not matter, learn on the way
            seen, learnt = self.tech_walk(learn=points > PLENTY)
            logger.attr('TechLearnable', [t.cn for t in seen])
            if points <= PLENTY:
                chosen = sorted(seen, key=lambda t: rank.get(t.cn, 999))[:points]
                logger.attr('TechChosen', [t.cn for t in chosen])
                learnt = self.tech_learn_seen(chosen, seen)
                self.tech_missed |= learnt < len(chosen)
            total += learnt
            if not learnt:
                break
        logger.attr('TechLearnt', total)
        return total
