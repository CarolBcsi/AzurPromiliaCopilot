"""
Setting GearEquip `plan`: the members put on the pieces of their gear plans (tasks/planner/gear.py) that lie in the bag,
if the squad is no weaker for it at the end of the run (tasks/planner/gear_value.py). What the damage dealer takes off
goes to a member whose set it belongs to. Else everything stays as it is, the report of the day says what it takes, and
the materials the next change needs are not spent on other gear.

装备替换 lists the pieces of a slot three in a row, by the game's order: the rarity first, in each the pieces somebody
wears, the portrait of who does on the cell, then the loose ones. A cell shows a picture, its 品阶 and its level, no
name. Every piece has a picture of its own, so the cells are told apart with those of the game data (assets/grow/icons),
and the name on the right is compared once a cell is tapped, before anything is put on. It costs nothing and can be put
back, and nothing is ever smelted. A piece with a portrait is only taken with the setting GearOutside `take`, and only
if nobody of the team wears it.
"""
import json
import os
import time
from dataclasses import asdict, dataclass
from functools import lru_cache

import cv2
import numpy as np
from alasio.base.image.color import rgb2gray
from alasio.base.timer import Timer
from alasio.ext import env
from alasio.ext.cache import cached_property
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.grow.soul.asset import SOUL_REPLACE_CHECK
from assets.planner.asset import REPLACE_EQUIP, REPLACE_SWAP
from module.base.button import ClickButton
from module.base.frames import save_frame
from module.base.server_day import server_day
from module.base.words import has_word
from module.ocr.ocr import Digit, Ocr
from module.pause import apc_version
from module.ui.draggable_list import DragList
from tasks.grow.feed import REFUSED_RUNS, grow_file, swap_text
from tasks.grow.keywords import Gear, GearQuality, GearSet
from tasks.item.icon import ItemIcon
from tasks.planner.gear import WEAPON, gear_plan
from tasks.planner.gear_value import (
    choice_gains, gear_choices, gear_kept, gear_missing, gear_moved, gear_saves, gear_sets, next_choice, wearer_changed,
    wearers_of)
from tasks.planner.model import UNI, GearState, item_text, plan_load
from tasks.planner.scan import PlannerScan

# A stock older than that says little about the bag
STOCK_DAYS = 3
GEAR_ICONS = 'assets/grow/icons'
# Screen pixels per source pixel of a picture in the list, a pixel of its size changes a lot. Then where its center is
# in the cell: 6 px more or less, the game does not center all of them
SCALE_REPLACE = (0.326, 0.333, 0.34)
PICTURE = (1, -12)
PICTURE_SHIFT = 7
# What covers the corners of the picture, from the center of the cell: the element, the 品阶 (アンコモン is the widest)
# and the portrait of who wears it. Not compared: 精良 lies over the flower that is most of 暗华缭乱, it was like 凌空
# 0.62 and like itself 0.55 (12-25), 0.90 without the corner
CELL_BADGES = ((-48, -55, -16, -22), (-20, -55, 48, -33), (16, 22, 48, 54))
# Of the 129 cells of 11 frames (CN and JP) the right picture was 0.72 alike or more, the next one 0.64 at most. It also
# has to be the best of its rarity, see cell_is_gear()
GEAR_SIMILARITY = 0.6
# The list between its header and the button bar
REPLACE_LIST = ClickButton((100, 120, 445, 638), name='REPLACE_LIST')
# About three of its four rows further at a time
GEAR_LIST = DragList('GEAR_LIST', area=REPLACE_LIST, drag_vector=(0.6, 0.7), far_vector=(0.7, 0.85))
REPLACE_COLUMNS = (158, 271, 384)
# The bar "+0" at the bottom of a cell: 20 px of one dark grey (15 on the selected cell, its frame shines on the lower
# end), from 32 px below the center of the cell on. Its left end has neither the number nor a portrait
BAR_LEFT = (-44, -24)
BAR_GREY = (45, 95)
BAR_SPREAD = 18
BAR_HEIGHT = (13, 24)
BAR_DOWN = 32
# The middle of the picture, plain background until the game has drawn it. The spread of its pixels
CELL_PICTURE = (-20, -32, 20, 8)
PICTURE_SPREAD = 12
# The left edge of a cell beside the picture has the color of the rarity, 98 cells within 4 of these. The shine of the
# selected cell covers it, the spread of its pixels is 11 to 12 then, else 7 at most
CELL_EDGE = (-46, -4, -42, 6)
EDGE_SPREAD = 9
EDGE_COLORS = np.array([(228, 230, 230), (220, 236, 229), (221, 233, 238), (230, 226, 238), (237, 230, 220)])
EDGE_NEAR = 6
# The highest Gear.rarity
RARITY = 4
# From the center of a cell, (x1, y1, x2, y2). The portrait stands on the right end of the bar: a tenth of
# the pixels there are 223 or brighter. Without it 82, 104 on the selected cell, where the shine of its frame reaches in
CELL_LEVEL = (-32, 33, 27, 53)
CELL_QUALITY = (-4, -54, 46, -31)
CELL_WEARER = (29, 36, 41, 48)
WEARER_BRIGHT = 160
# Taps on the cell of one piece, and presses on 替换 for it
CELL_TAPS = 3
# 此装备已被其他角色穿戴，是否替换？ after 替换, and how long another text of the dialog may be one that still slides in
OCR_WEAR_QUESTION = Ocr((280, 315, 1000, 376), name='OCR_WEAR_QUESTION')
WEAR_QUESTION = '已被其他角色穿戴'
QUESTION_SETTLE = 1.5
WEAR_PRESSES = 2


class GearIcon(ItemIcon):
    """The picture of a piece of gear, `item` is its Gear"""
    @staticmethod
    @lru_cache(maxsize=1)
    def index():
        """
        Returns:
            dict[str, dict]: Gear id -> {file, source_size}
        """
        with open(os.path.join(str(env.PROJECT_ROOT), GEAR_ICONS, 'index.json'), encoding='utf-8') as f:
            return json.load(f)['icons']

    @property
    def icon_file(self):
        return f"{GEAR_ICONS}/{self.index()[str(self.item.id)]['file']}"

    @property
    def source_size(self):
        return tuple(self.index()[str(self.item.id)]['source_size'])

    def template(self, scale):
        """As ItemIcon.template(), the mask without what the badges of a cell cover"""
        known = scale in self._templates
        rgb, mask = super().template(scale)
        if not known:
            height, width = rgb.shape[:2]
            left, top = PICTURE[0] - width // 2, PICTURE[1] - height // 2
            for x1, y1, x2, y2 in CELL_BADGES:
                mask[max(y1 - top, 0):max(y2 - top, 0), max(x1 - left, 0):max(x2 - left, 0)] = 0
        return rgb, mask


@lru_cache(maxsize=8)
def gear_icons(slot):
    """
    Returns:
        dict[int, GearIcon]: Gear id -> picture of every piece that goes in a slot
    """
    return {gear.id: GearIcon(gear) for gear in Gear.instances.values()
            if gear.slot == slot and str(gear.id) in GearIcon.index()}


@dataclass
class GearOffer:
    """A piece in the list of 装备替换"""
    # Its quality is 0 if not read
    piece: GearState
    cell: tuple
    # If its cell has a portrait
    worn: bool = False

    @property
    def button(self):
        return ClickButton(cell_area(self.cell, (-25, -25, 25, 25)), name='REPLACE_CELL')


def gear_text(piece):
    """'汹潮 +12 精良' for the log, 'nothing' for None"""
    keyword = Gear.find_or_none(piece.gear) if piece is not None and piece.gear else None
    if keyword is None:
        return 'nothing'
    grade = GearQuality.find_or_none(piece.quality) if piece.quality else None
    return f'{keyword.cn} +{piece.level}' + (f' {grade.cn}' if grade is not None else '')


def gear_same(piece, other):
    """
    Returns:
        bool: If the two are the same piece, as far as the list tells: a 品阶 that was not read is no difference
    """
    return (piece.gear, piece.level) == (other.gear, other.level) \
        and (piece.quality == other.quality or not piece.quality or not other.quality)


def gear_outside(worn, team):
    """
    Args:
        worn (list[GearState]): Pieces of the list with a portrait
        team (list[GearState]): What the team wears

    Returns:
        list[GearState]: Those that somebody outside the team wears. What cannot be told from a piece of the team is not
            among them: one of the same kind, 品阶 and level, and all of a kind if one the team wears is not found. Not
            noticed: a level of the team misread as just the one of a piece outside of it
    """
    out = []
    for ident in dict.fromkeys(piece.gear for piece in worn):
        own = [piece for piece in team if piece.gear == ident]
        same = [piece for piece in worn if piece.gear == ident]
        if all(any(gear_same(piece, mine) for piece in same) for mine in own):
            out += [piece for piece in same if not any(gear_same(piece, mine) for mine in own)]
    return out


def replace_cells(image):
    """
    Args:
        image (np.ndarray): Screenshot of 装备替换

    Returns:
        list[tuple[int, int]]: Center of the picture of each cell that is in sight as a whole, by row
    """
    _, y1, _, y2 = REPLACE_LIST.area
    cells = []
    for x in REPLACE_COLUMNS:
        strip = rgb2gray(image[y1:y2, x + BAR_LEFT[0]:x + BAR_LEFT[1]]).astype(np.int16)
        dark = (strip.min(axis=1) >= BAR_GREY[0]) & (strip.max(axis=1) <= BAR_GREY[1]) \
            & (strip.max(axis=1) - strip.min(axis=1) <= BAR_SPREAD)
        edges = np.flatnonzero(np.diff(np.concatenate(([0], dark.astype(np.int8), [0]))))
        for top, bottom in zip(edges[::2], edges[1::2]):
            y = y1 + int(top) - BAR_DOWN
            if BAR_HEIGHT[0] <= bottom - top <= BAR_HEIGHT[1] and y - 54 >= y1:
                cells.append((x, y))
    # The rows of the three columns are a pixel apart at most
    return sorted(cells, key=lambda cell: (round(cell[1] / 20), cell[0]))


def cell_area(cell, area):
    return cell[0] + area[0], cell[1] + area[1], cell[0] + area[2], cell[1] + area[3]


def cell_worn(image, cell):
    """
    Returns:
        bool: If the cell has the portrait of somebody who wears the piece
    """
    x1, y1, x2, y2 = cell_area(cell, CELL_WEARER)
    return float(np.percentile(rgb2gray(image[y1:y2, x1:x2]), 90)) > WEARER_BRIGHT


def cell_rarity(image, cell):
    """
    Returns:
        int | None: Gear.rarity of the piece, None on the selected cell
    """
    x1, y1, x2, y2 = cell_area(cell, CELL_EDGE)
    pixels = image[y1:y2, x1:x2].reshape(-1, 3)
    if pixels.std(axis=0).max() > EDGE_SPREAD:
        return None
    away = np.linalg.norm(EDGE_COLORS - pixels.mean(axis=0), axis=1)
    return int(away.argmin()) if away.min() <= EDGE_NEAR else None


def cell_alike(image, cell, icon):
    """
    Returns:
        float: How much the picture of the cell is like the one of a piece, 0 to 1
    """
    best = 0.
    for scale in SCALE_REPLACE:
        rgb, mask = icon.template(scale)
        height, width = rgb.shape[:2]
        x, y = cell[0] + PICTURE[0] - width // 2 - PICTURE_SHIFT, cell[1] + PICTURE[1] - height // 2 - PICTURE_SHIFT
        seen = image[y:y + height + 2 * PICTURE_SHIFT, x:x + width + 2 * PICTURE_SHIFT]
        alike = cv2.matchTemplate(seen, rgb, cv2.TM_CCOEFF_NORMED, mask=mask)
        best = max(best, float(alike[np.isfinite(alike)].max(initial=0)))
    return best


def cell_drawn(image, cell):
    """
    Returns:
        bool: If the picture is there: the game loads them after the cells
    """
    x1, y1, x2, y2 = cell_area(cell, CELL_PICTURE)
    return image[y1:y2, x1:x2].std() > PICTURE_SPREAD


def cell_is_gear(image, cell, gear):
    """
    Returns:
        bool: If the picture of the cell is the one of the piece, and not more like that of another one of the slot
    """
    icons = gear_icons(gear.slot)
    alike = cell_alike(image, cell, icons[gear.id]) if gear.id in icons else 0
    if alike < GEAR_SIMILARITY:
        return False
    # Another rarity has another background. The one of the selected cell is not known, it may be any piece
    told = cell_rarity(image, cell) is not None
    return all(cell_alike(image, cell, icon) <= alike for ident, icon in icons.items()
               if ident != gear.id and (icon.item.rarity == gear.rarity or not told))


def gear_wanted(members):
    """
    Args:
        members (list[tuple[tuple[GearState], GearPlan]]): What each of the squad wears, and its plan

    Returns:
        dict[int, tuple[list[Gear], list[Gear]]]: Slot -> the pieces plans name that are not worn, and the others of
            the sets they name
    """
    out = {}
    for gear, plan in members:
        worn = {piece.slot: piece.gear for piece in gear}
        for slot, named in plan.pieces.items():
            if worn.get(slot) == named.id:
                continue
            names, others = out.setdefault(slot, ([], []))
            if named not in names:
                names.append(named)
            if slot != WEAPON and plan.set:
                others += [piece for piece in Gear.instances.values()
                           if piece.set == plan.set and piece.slot == slot and piece not in others]
    return {slot: (names, [piece for piece in others if piece not in names]) for slot, (names, others) in out.items()}


def replace_page(image, gears, worn=()):
    """
    What a page of the list says about some pieces.

    Args:
        image (np.ndarray): Screenshot of 装备替换, the tab of their slot
        gears (list[Gear]): Looked for in the cells without a portrait
        worn (list[Gear]): Looked for in those with one

    Returns:
        tuple[list[GearOffer], bool, int]: Their cells, if every picture that could be one of them is drawn, and the
            highest rarity there may be further down: the list goes down in rarity, only the piece of the character
            itself comes before all others
    """
    cells = replace_cells(image)
    rarities = [cell_rarity(image, cell) for cell in cells]
    seen = []
    for cell, rarity in zip(cells, rarities):
        portrait = cell_worn(image, cell)
        named = worn if portrait else gears
        if any(rarity is None or gear.rarity == rarity for gear in named):
            seen.append((cell, portrait, named))
    offers = []
    for cell, portrait, named in seen:
        gear = next((gear for gear in named if cell_is_gear(image, cell, gear)), None)
        if gear is None:
            continue
        level = Digit(cell_area(cell, CELL_LEVEL), name='GearCellLevel').ocr_single_line(image)
        quality = GearQuality.find_ocr(
            Ocr(cell_area(cell, CELL_QUALITY), name='GearCellQuality').ocr_single_line(image))
        offers.append(GearOffer(cell=cell, worn=portrait, piece=GearState(
            slot=gear.slot, gear=gear.id, level=level, quality=quality.id if quality is not None else 0)))
    below = max((RARITY if rarity is None else rarity for rarity in rarities[-len(REPLACE_COLUMNS):]), default=RARITY)
    return offers, bool(cells) and all(cell_drawn(image, cell) for cell, _, _ in seen), below


class GrowWear(PlannerScan):
    # Roster row -> Gear.slot -> screenshot of its list on 装备替换, from the read of what the member wears
    gear_pages = {}

    def grow_gear_wear(self, rows, player_level):
        """
        The loose pieces of the plans. Setting GearEquip `plan` puts on what makes the squad no weaker. `empty` only
        looks at those in sight when the gear worn was read, for the report of the day: that takes no time in the game.
        Those somebody outside the team wears count as loose with the setting GearOutside `take`, else they are only
        noted.

        Args:
            rows (list[int]): Roster rows of the team
            player_level (int): 星识等级

        Returns:
            dict: What lies in the bag at the end and what it would do, for grow_record(). {} for nothing

        Pages:
            in: Any
            out: page_character
        """
        wear = self.config.Grow.GearEquip == 'plan'
        members = self.grow_gear_read(rows)
        squad = [name for name, _ in members.values()]
        plans = {row: gear_plan(name, squad, player_level) for row, (name, _) in members.items()}
        # A member whose name was not read is not among them
        if len(members) < len(rows) or any(
                gear is None or plans[row] is None for row, (_, gear) in members.items()):
            logger.info('Gear or plan of a member not known: what a change does to the squad cannot be told, none')
            return {}
        wanted = gear_wanted([(gear, plans[row]) for row, (_, gear) in members.items()])
        offers = self.gear_loose_read(rows, wanted, look=wear)
        loose = [offer.piece for offer in offers if not offer.worn]
        # Where one like it lies in the bag, nobody has to lose his
        outside = [piece for piece in gear_outside([offer.piece for offer in offers if offer.worn],
                                                   [piece for _, gear in members.values() for piece in gear])
                   if not any(gear_same(piece, own) for own in loose)]
        if not loose and not outside:
            return {}
        logger.attr('GearLoose', [gear_text(piece) for piece in loose])
        if outside:
            logger.attr('GearOutside', [gear_text(piece) for piece in outside])
        wearers = wearers_of([(row, name, gear, plans[row], self.gear_page_stats(row, crit=wear))
                              for row, (name, gear) in members.items()], squad)
        if not all(wearer.hp and wearer.attack for wearer in wearers):
            logger.warning('HP or attack of a member not read, no change of gear is weighed')
            return {}
        self.gear_crit_log(wearers)
        guide = self.config.Grow.GearOrder == 'guide'
        if wear and self.config.Grow.GearOutside == 'take':
            # Of two alike it could not be told which one is on the team later: these are left to the player
            loose += [piece for piece in outside if sum(gear_same(piece, other) for other in outside) == 1]
        given_up = [piece for piece in loose if wear and self.gear_given_up(piece)]
        if given_up:
            logger.info(f'Refused in {REFUSED_RUNS} runs, left to the next version: '
                        f'{[gear_text(piece) for piece in given_up]}')
            loose = [piece for piece in loose if piece not in given_up]
        stock = free = self.gear_stock()
        start = time.perf_counter()
        choices = gear_choices(wearers, loose, stock, guide=guide)
        self.gear_choices_log(wearers, choices, time.perf_counter() - start)
        keep = wear and guide and self.gear_stock_known
        if keep and choices and choices[0].outlook.better:
            after = next_choice(wearers, loose)
            keep = gear_saves(after, choices[0])
            if keep:
                # The rest of the materials may still do something now
                kept = gear_kept(wearers, after, stock)
                free = {item: amount for item, amount in stock.items() if item not in kept}
                choices = gear_choices(wearers, loose, free, guide=guide)
                logger.info(f'x{after.outlook.damage:.2f} is worth saving for, without its materials:')
                self.gear_choices_log(wearers, choices, 0)
        if wear and choices and choices[0].outlook.better:
            if self.gear_wear_choice(wearers, choices[0], outside):
                outside = [piece for piece in outside if piece not in [move.piece for move in choices[0].moves]]
                self.gear_swaps_note(wearers, choices[0])
                gears, loose = gear_moved([wearer.gear for wearer in wearers], loose, choices[0].moves)
                wearers = [wearer_changed(wearer, gear) for wearer, gear in zip(wearers, gears)]
                # The materials of this run go into what was put on, if none are saved
                choices = gear_choices(wearers, loose, free, guide=guide)
            else:
                # Not for the next best use: it goes on in a later run
                self.gear_keep(wearers, choices[0], stock)
        return self.gear_left(wearers, loose, stock, choices, outside, keep=keep, given_up=given_up)

    @cached_property
    def gear_refused(self):
        """
        Returns:
            list[dict]: Pieces that could not be put on, with the runs in a row that failed. What another version of APC
                failed at may work in this one
        """
        return [row for row in grow_file(self.config).load().get('refused') or [] if row.get('apc') == apc_version()]

    @cached_property
    def gear_swaps(self):
        """
        Returns:
            list[dict]: What this run put on over something else and why, for swap_text(): the level of the piece is
                that of now, grow_gear_guide() keeps it
        """
        return []

    def gear_swaps_note(self, wearers, choice):
        """
        Args:
            wearers (list[Wearer]): As they were before the choice
            choice (Choice): It is on
        """
        gears = [dict(wearer.gear) for wearer in wearers]
        for move in choice.moves:
            gears[move.who][move.piece.slot] = move.piece
        for move, gain in zip(choice.moves, choice_gains(wearers, choice)):
            wearer, gear = wearers[move.who], Gear.find(move.piece.gear)
            old = wearer.gear.get(gear.slot)
            pieces = gear_sets(gears[move.who].values())[gear.set]
            # Four of a set are in the damage already, a single piece says nothing about it
            grows = gear.set and gear.set == wearer.plan.set and 1 < pieces < 4
            swap = {
                'day': server_day(), 'row': wearer.row, 'slot': gear.slot, 'who': wearer.name,
                'old': f'{Gear.find(old.gear).cn} +{old.level}' if old is not None else '', 'new': gear.cn,
                'level': move.piece.level, 'what': gain.what,
                # 0: better at once
                'from': gain.level if gain.level > move.piece.level else 0,
                'set': GearSet.find(gear.set).cn if grows else '', 'pieces': pieces if grows else 0}
            self.gear_swaps.append(swap)
            logger.info(swap_text(swap))

    def gear_given_up(self, piece):
        return any((row['gear'], row['level']) == (piece.gear, piece.level) and row['runs'] >= REFUSED_RUNS
                   for row in self.gear_refused)

    def gear_tried(self, name, piece, on):
        """
        Args:
            name (str): Of the member
            piece (GearState):
            on (bool): If it was put on
        """
        rows, before = [], 0
        for row in self.gear_refused:
            if (row['gear'], row['level']) == (piece.gear, piece.level):
                before = row['runs']
            else:
                rows.append(row)
        if not on:
            # The day is for the report: it names the piece on the day it is given up
            rows.append({'who': name, 'name': Gear.find(piece.gear).cn, 'gear': piece.gear, 'level': piece.level,
                         'runs': before + 1, 'day': server_day(), 'apc': apc_version()})
        self.gear_refused = rows

    def gear_left(self, wearers, loose, stock, choices, outside, keep=False, given_up=()):
        """
        What is still in the bag, and the next change to save for.

        Args:
            wearers (list[Wearer]):
            loose (list[GearState]): With those of `outside` that may be taken
            stock (dict[tuple, int]):
            choices (list[Choice]): gear_choices() as things are now
            outside (list[GearState]): gear_outside(), some may be on the team by now
            keep (bool): Keep the materials of the next change from the gear behind it in the order of the guide
            given_up (list[GearState]): Not in `loose`, but in the bag all the same

        Returns:
            dict: As grow_gear_wear()
        """
        def lying(ids):
            names = {}
            for wearer in wearers:
                worn = {piece.gear for piece in wearer.gear.values()}
                pieces = [piece.cn for _, piece in sorted(wearer.plan.pieces.items())
                          if piece.id in ids and piece.id not in worn]
                if pieces:
                    names[wearer.name] = pieces
            return names

        ids = {piece.gear for piece in [*loose, *given_up] if piece not in outside}
        names, others = lying(ids), lying({piece.gear for piece in outside} - ids)
        if not names and not others:
            return {}
        out = {'pieces': names}

        def note(choice):
            who, survives = choice.outlook.weakest
            return {'damage': round(choice.outlook.damage, 2), 'who': who, 'hp': round(survives, 2),
                    'pieces': [Gear.find(move.piece.gear).cn for move in choice.moves]}

        def planned(choice):
            return sum(move.piece.gear == wearers[move.who].plan.pieces[move.piece.slot].id for move in choice.moves)

        if others:
            out['outside'] = {'pieces': others}
            if not any(piece in loose or piece in given_up for piece in outside):
                guide = self.config.Grow.GearOrder == 'guide'
                taken = next(iter(gear_choices(wearers, [*loose, *outside], stock, guide=guide)), None)
                if taken is not None and taken.outlook.better and any(move.piece in outside for move in taken.moves):
                    out['outside']['better'] = note(taken)
                if not names:
                    # Nothing of the plans to put on
                    choices = []
        if choices and choices[0].outlook.better:
            out['better'] = note(choices[0])
        elif choices:
            out['whole'] = note(max(choices, key=lambda choice: (planned(choice), choice.outlook.damage)))
        if choices and (keep or not choices[0].outlook.better):
            after = next_choice(wearers, loose)
            if after is not None:
                pieces = [f'{Gear.find(move.piece.gear).cn} +{level}' for move, level in zip(after.moves, after.levels)]
                missing = gear_missing(after, stock)
                waits = {}
                for move, level in zip(after.moves, after.levels):
                    if level > move.piece.level:
                        waits.setdefault(wearers[move.who].name, []).append((asdict(move.piece), level))
                # The Planner reads what is in a bill: an item of none before is not known, it may be in the bag
                out['next'] = {
                    **note(after), 'pieces': pieces, 'waits': waits,
                    'missing': {item_text(item): amount for item, amount in missing.items() if item in stock},
                    'unread': [item_text(item) for item in missing if item not in stock]}
                if keep:
                    self.gear_keep(wearers, after, stock)
                    # Drops of a commission call Grow again
                    self.grow_short.update('uni' if item == UNI else 'gear' for item in missing)
        logger.attr('GearLeft', out)
        return out

    def gear_keep(self, wearers, choice, stock):
        """
        A change that is not on in this run: the gear behind it in the order of GearOrder leaves its materials alone,
        see grow_team_gear(). With two of them the first turn counts for both. Nothing is kept without a stock: all of
        it would seem to be missing then, in every run.
        """
        if not self.gear_stock_known:
            return
        kept = gear_kept(wearers, choice, stock)
        pieces = [f'{Gear.find(move.piece.gear).cn} +{level}' for move, level in zip(choice.moves, choice.levels)]
        logger.info(f'Kept for {pieces}: {[item_text(item) for item in kept]}')
        # The order of the guide: the damage dealer, then by slot
        turns = [(move.who, move.piece.slot) for move in choice.moves]
        if self.gear_wait is not None:
            row, slot, before = self.gear_wait
            turns += [(who, slot) for who, wearer in enumerate(wearers) if wearer.row == row]
            kept |= before
        who, slot = min(turns)
        self.gear_wait = wearers[who].row, slot, kept

    @staticmethod
    def gear_crit_log(wearers):
        for wearer in wearers:
            low, high = wearer.crits
            text = f'crit rate {low[0]:.1%} (up to {high[0]:.1%} in a fight), crit damage {1 + low[1]:.1%}' \
                if wearer.crit_read else \
                f'not read, weighed with {low[0]:.0%} / {1 + low[1]:.0%} and with {high[0]:.0%} / {1 + high[1]:.0%}'
            logger.attr(f'CritBesideGear {wearer.name}', text)

    def gear_choices_log(self, wearers, choices, seconds):
        logger.attr('GearChoices', f'{len(choices)} in {seconds:.1f} s')
        for choice in choices[:3]:
            who, survives = choice.outlook.weakest
            moves = [f'{wearers[move.who].name} {gear_text(move.piece)} (+{level})'
                     for move, level in zip(choice.moves, choice.levels)]
            logger.attr('GearChoice', f'squad damage x{choice.outlook.damage:.2f}, HP {who} x{survives:.2f}: {moves}')

    def gear_stock(self):
        """
        Returns:
            dict[tuple, int]: Materials for gear, of the last Planner run less what Grow used up since. {} without one:
                no level is counted on then
        """
        plan = plan_load(self.config)
        spent = plan.spent if plan is not None else {}
        # The 尤尼 and the particles are without it already
        return {item: max(amount - (spent.get(item, 0) if item[0] == 'common_item' else 0), 0)
                for item, amount in self.star_stock(plan).items()}

    def gear_bag_count(self, item):
        """
        Args:
            item (tuple): (table, id)

        Returns:
            int | None: Owned by gear_stock(), None if not known: no look into the bag in the last days, or it was in no
                bill of the Planner then
        """
        return self.gear_stock().get(item) if self.gear_stock_known else None

    @cached_property
    def gear_stock_known(self):
        """
        Returns:
            bool: If a run of the Planner has read the bag in the last days
        """
        plan = plan_load(self.config)
        return plan is not None and time.time() - plan.time < STOCK_DAYS * 86400

    def gear_page_stats(self, row, crit=False):
        """
        Args:
            row (int): Roster row
            crit (bool): Its crit too, for which 属性加成 has to be opened

        Returns:
            Stats: Of the page 详情 with the gear the member wears now

        Pages:
            in: Any
            out: page_character
        """
        stats = self.member(row).stats
        if stats is None or not (stats.hp and stats.atk) or row in self.raised:
            stats = self.member_look(row).stats
        if crit and not stats.crit_damage:
            self.character_enter()
            self.character_select(row)
            read, page = self.character_crit(), self.character_stats_read()
            if (page.hp, page.atk) == (stats.hp, stats.atk):
                stats.crit, stats.crit_damage = read
            else:
                logger.warning(f'The page shows {page}, not {stats}: its crit is not counted')
        return stats

    def gear_loose_read(self, rows, wanted, look=True):
        """
        The pieces of the bag that belong to a plan, the ones it names also if somebody wears them. The list of a slot
        is the same for all members, the screenshot of any of them does. Pieces of a set that no plan names only count
        where they are in sight.

        Args:
            rows (list[int]): Roster rows of the team
            wanted (dict[int, tuple[list[Gear], list[Gear]]]): gear_wanted()
            look (bool): Open 装备替换 for what the screenshots do not tell

        Returns:
            list[GearOffer]: Their cells are of different views

        Pages:
            in: Any
            out: page_character
        """
        found, ask = [], []
        for slot, (names, others) in sorted(wanted.items()):
            page = next((self.gear_pages[row][slot] for row in rows if slot in self.gear_pages.get(row, {})), None)
            offers, drawn, below = \
                replace_page(page, names + others, worn=names) if page is not None else ([], False, RARITY)
            if look and (not drawn or below >= min(piece.rarity for piece in names)):
                ask.append(slot)
            else:
                found += offers
        if ask:
            self.character_show(rows[0])
            if self.soul_replace_open():
                for slot in ask:
                    found += self.gear_offers_find(slot, *wanted[slot])
            self.gear_leave()
        return found

    def gear_page_read(self, gears, worn=()):
        """
        Args:
            gears (list[Gear]):
            worn (list[Gear]): As in replace_page()

        Returns:
            tuple[list[GearOffer], int]: Once the pictures are there, see replace_page(): the offers, and the highest
                rarity there may be further down

        Pages:
            in: 装备替换, the list standing still
        """
        found, below = [], RARITY
        for _ in self.loop(timeout=3):
            found, drawn, below = replace_page(self.device.image, gears, worn=worn)
            if drawn:
                break
        return found, below

    def gear_offers_find(self, slot, names, others=()):
        """
        Look for pieces through the list as far as the rarity of `names` goes.

        Args:
            slot (int): Gear.slot
            names (list[Gear]): Also those somebody wears
            others (list[Gear]): Those nobody wears, taken along where they are in sight

        Returns:
            list[GearOffer]: Their cells are of different views

        Pages:
            in: 装备替换
            out: 装备替换, the tab of the slot
        """
        if not self.replace_tab_open(slot):
            return []
        self.wait_until_stable(REPLACE_LIST, timeout=Timer(3, count=6))
        lowest = min(gear.rarity for gear in names)
        pieces = {}
        for _ in self.loop(timeout=90, skip_first=False):
            offers, below = self.gear_page_read([*names, *others], worn=names)
            page = {}
            for offer in offers:
                piece = offer.piece
                page.setdefault((offer.worn, piece.gear, piece.level, piece.quality), []).append(offer)
            # A row may be on two views: as many of a kind as one view shows
            for key, same in page.items():
                pieces[key] = max(pieces.get(key, []), same, key=len)
            if below < lowest or not GEAR_LIST.drag(self):
                break
        return [offer for same in pieces.values() for offer in same]

    def gear_offer_find(self, piece, worn=False):
        """
        Args:
            piece (GearState): Of gear_offers_find(), or one a member took off
            worn (bool): If one with a portrait will do where none lies loose. Only the only one like it: whose it is
                cannot be told

        Returns:
            GearOffer | None: Its cell in sight, looked for from here and then from the top of the list on

        Pages:
            in: 装备替换, the tab of its slot
            out: 装备替换
        """
        gear = Gear.find(piece.gear)
        if worn:
            GEAR_LIST.drag_to_start(self)
            portraits = [offer.worn for offer in self.gear_offers_find(gear.slot, [gear])
                         if gear_same(offer.piece, piece)]
            worn = bool(portraits) and all(portraits)
            if worn and len(portraits) > 1:
                logger.warning(f'{len(portraits)} characters wear a {gear_text(piece)}, whose it is cannot be told')
                return None

        def find():
            offers, below = self.gear_page_read([gear], worn=[gear] if worn else ())
            offer = next((offer for offer in offers if offer.worn == worn and gear_same(offer.piece, piece)), None)
            # False: it cannot be further down either
            return offer or (None if below >= gear.rarity else False)

        self.wait_until_stable(REPLACE_LIST, timeout=Timer(3, count=6))
        offer = find()
        if not offer:
            GEAR_LIST.drag_to_start(self)
            offer = GEAR_LIST.insight(self, find=find)
        return offer or None

    def gear_wear_choice(self, wearers, choice, outside=()):
        """
        Put on all pieces of a choice, or none: a part of it may leave the squad weaker, so what was put on is taken
        back if one of them is refused. What is taken from somebody outside the team comes late, he may not get it back,
        and what goes in an empty slot last, nothing can take it out again.

        Args:
            wearers (list[Wearer]):
            choice (Choice):
            outside (list[GearState]): Pieces that may be taken from who wears them, see gear_outside()

        Returns:
            bool: If all are worn now

        Pages:
            in: Any
            out: page_character
        """
        shown = None
        opened = True
        done = []
        # With what comes off for them: the one who lost his piece may have got it in exchange
        outside = list(outside)
        team = {wearer.row: dict(wearer.gear) for wearer in wearers}

        def put_on(wearer, piece, old):
            nonlocal shown, opened
            if shown != wearer.row:
                if shown is not None:
                    self.gear_leave()
                shown = wearer.row
                self.character_show(wearer.row)
                opened = self.soul_replace_open()
                if not opened:
                    return False
            # Never one that may be on the team by now
            worn = piece in outside and not any(
                gear_same(piece, own) for gear in team.values() for own in gear.values())
            if not self.gear_put_on(piece, old, worn=worn):
                return False
            team[wearer.row][piece.slot] = piece
            logger.attr('GearWear', f'{wearer.name}: {gear_text(old)} -> {gear_text(piece)}: '
                                    f"{save_frame(self.device.image, 'grow', 'worn')}")
            worn = {own.slot: own for own in self.gear_worn.get(wearer.row, ())}
            self.gear_worn[wearer.row] = tuple(own for _, own in sorted({**worn, piece.slot: piece}.items()))
            self.raised.add(wearer.row)
            return True

        moves = [(wearers[move.who], move.piece, wearers[move.who].gear.get(move.piece.slot)) for move in choice.moves]
        late = []
        for _, piece, old in moves:
            # In the order of the choice: what a member hands on comes after the move that takes it off
            late.append(piece in outside)
            if late[-1] and old is not None:
                outside.append(old)
        moves = [move for _, move in sorted(zip(late, moves), key=lambda pair: (pair[1][2] is None, pair[0]))]
        for wearer, piece, old in moves:
            if not put_on(wearer, piece, old):
                break
            done.append((wearer, piece, old))
        whole = len(done) == len(moves)
        for wearer, piece, _ in done:
            self.gear_tried(wearer.name, piece, on=True)
        if not whole:
            if opened:
                # A page that did not come in time says nothing about the piece
                self.gear_tried(moves[len(done)][0].name, moves[len(done)][1], on=False)
            logger.warning(f'{gear_text(moves[len(done)][1])} not put on, back to the gear before')
            for wearer, piece, old in reversed(done):
                # There is nothing to put on again over a slot that was empty
                if old is not None and not put_on(wearer, old, piece):
                    logger.warning(f'{wearer.name} still wears {gear_text(piece)} instead of {gear_text(old)}')
            # A piece that did not show in time may be on all the same: read again what these members wear
            for wearer, _, _ in moves[:len(done) + 1]:
                self.gear_worn.pop(wearer.row, None)
        self.gear_leave()
        return whole

    def gear_put_on(self, piece, old, worn=False):
        """
        Put a piece on. 替换 or 装备 is pressed only with its name on the right and no portrait on its cell, and no
        question is agreed to: the one known, 此装备已被其他角色穿戴，是否替换, would take it from somebody.

        Args:
            piece (GearState):
            old (GearState | None): What the slot has now, None for nothing
            worn (bool): If it may be taken from who wears it: a portrait is fine, and that question is agreed to

        Returns:
            bool: Once the page shows 卸下 for the piece

        Pages:
            in: 装备替换
            out: 装备替换, the tab of its slot
        """
        gear = Gear.find(piece.gear)
        if not self.replace_tab_open(gear.slot):
            return False
        offer = self.gear_offer_find(piece, worn=worn)
        if offer is None:
            logger.warning(f'{gear_text(piece)} is not in the list')
            return False
        # A loose one that got a portrait since is not taken
        worn = offer.worn
        if old is None and self.replace_is_equipped():
            logger.warning(f'The slot of {gear.cn} was read as empty, but has a piece')
            return False
        # One button for the call: on JP both have the same text, and after a press 卸下 comes up in the same place
        button = REPLACE_EQUIP if old is None else REPLACE_SWAP
        taps = presses = 0
        refused = False
        tap = Timer(2, count=3)
        question = Timer(QUESTION_SETTLE, count=3)
        for _ in self.loop(timeout=25, skip_first=False):
            if self.appear(POPUP_CONFIRM):
                if worn and not refused:
                    if self.wear_question():
                        if self.handle_popup_confirm():
                            logger.info(f'{gear.cn} is taken from who wears it: '
                                        f"{save_frame(self.device.image, 'grow', 'wear_question')}")
                        continue
                    question.start()
                    if not question.reached():
                        continue
                if self.handle_popup_cancel():
                    logger.warning(f"The game asks about {gear.cn}, cancel: "
                                   f"{save_frame(self.device.image, 'grow', 'wear_question')}")
                    refused = True
                continue
            if not self.appear(SOUL_REPLACE_CHECK):
                continue
            if refused:
                return False
            if self.gear_title_read() == (gear.cn, piece.level):
                if self.replace_is_equipped():
                    if presses:
                        return True
                    # The name comes before the button: that is the 卸下 of the piece before
                    continue
                if presses < WEAR_PRESSES and (worn or not cell_worn(self.device.image, offer.cell)) \
                        and self.appear_then_click(button, interval=4):
                    presses += 1
                continue
            if not presses and tap.reached_and_reset():
                if taps >= CELL_TAPS:
                    break
                self.device.click(offer.button)
                taps += 1
        logger.warning(f"{gear_text(piece)} not put on: {save_frame(self.device.image, 'grow', 'wear')}")
        return False

    def wear_question(self):
        """
        Returns:
            bool: If the dialog asks 此装备已被其他角色穿戴，是否替换
        """
        text = ''.join(result.ocr_text for result in OCR_WEAR_QUESTION.detect_and_ocr(self.device.image))
        return has_word(text, WEAR_QUESTION)
