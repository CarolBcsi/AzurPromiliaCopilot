"""
What the bag boxes become (开礼盒): the decision from the game data and the plans, no device here.

A player opens the random and fixed boxes as they come, and keeps a select box (自选礼盒) until they know what they
want from it: the choice is final. So here:
- 随机礼包 / 固定礼包 (and the 未开封的记忆): opened, all of them.
- 自选礼包 (星赐启辉礼盒, 首领星赐秘礼, 清光灵粹礼盒, 曦光回响礼盒, 恒光之蛋·自选, 源金果 ...): one box per unit that a
  plan is short of, the content picked is that item. The wants come in this order:
  1. the growth plan of the current team (Planner, config/<config>.planner.json, its needs in its order),
  2. the next team (the squads TeamSet planned whose members the Planner does not raise), read by the task,
  3. the kibo plan (KiboPlanner, config/<config>.kibo_planner.json): the items its goals lack (回响 of the build),
     the DNA fruits of its goals (源金果),
  4. from 恒光之蛋·自选 a species never owned that is hard to get another way, see egg_wants().
  A want is met from what the bag holds first, then by making it from runes nobody needs (星赐合成, RuneRecipe),
  then from a box; nothing is opened for an item the bag holds or can make from spare runes. A box no plan wants
  anything of stays closed: 旅伴邀约 (a character), the gear 自选箱, the 特别记忆礼盒 of BattlePass, and the rune
  boxes beyond the plans keep their value for later characters.
- "Not read" is not "needs nothing" and not "has none", a box cannot be closed again. All select boxes wait while the
  Planner lacks the gear of a character or the end of the bag, the rune boxes while it lacks a 星赐. No box is opened
  for what ranks after a member of the next team that was not read, however long that takes. Runes can be farmed again:
  for ABSENT_DAYS server days none is made, then it goes on without what that member needs. What the Planner did not
  look for in the bag is looked for before a box is opened for it.
- The Planner counts a rune as there once it is, not when a box or smaller runes could give it: what is opened or made
  here is counted into its plan, all else stays short and is farmed.
- No box of the client grows with the account (the contents are fixed rows of giftBagReward and the drop table, no
  level scaling), so nothing is kept back for that.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from module.base.lang import game_lang
from module.base.words import variants
from tasks.bag.keywords import GiftBox
from tasks.combat.keywords import CharacterKit
from tasks.grow.keywords import RuneBox, RuneRecipe
from tasks.item.keywords import Item
from tasks.planner.model import TEAM_ROW, item_text

# Content tables of select boxes whose choice the plans never ask for: left for the player
CHOICE_TABLES = ('common_item', 'pet_egg')
# What keeps select boxes closed, for the dashboard: in the language of the game, as the names and words in it. Short, a
# card of the Overview has room for 4 to 10 characters: that it was not read is in the name of the card
HELD_BAG, HELD_PLAN = 'bag', 'plan'
HELD_TEXT = {
    'cn': {'member': '队员 {}', HELD_BAG: '背包', HELD_PLAN: '今天的规划'},
    # ヘッドアクセサリー in the game
    'jp': {'member': 'メンバー {}', HELD_BAG: 'バッグ', HELD_PLAN: '今日の計画', '头饰': '頭飾り'},
}


@dataclass
class Want:
    """An amount of an item a plan is short of"""
    item: tuple
    amount: int
    # Who wants it, for the log: '兰香子 star', 'kibo 拱拱'
    owner: str
    # False: served from the bag and by making runes only, no box is opened for it
    boxes: bool = True


@dataclass
class Choice:
    """Boxes to open"""
    box: GiftBox
    count: int
    # (table, id) to pick in a select box, None for the others
    item: Optional[tuple] = None
    # Amount of the item the boxes give
    amount: int = 0
    # Wants it serves
    owners: List[str] = field(default_factory=list)

    @property
    def text(self):
        if self.item is None:
            return f'{self.box.cn} x{self.count}'
        return f'{self.box.cn} x{self.count} -> {item_text(self.item)} x{self.amount} for {", ".join(self.owners)}'


def box_value(box):
    """Quality of a box, the lowest one is opened first when several give the same item"""
    item = Item.find_or_none(box.id)
    return item.quality if item is not None else 0


def offers(boxes):
    """
    Args:
        boxes (dict[GiftBox, int]): Select boxes in the bag

    Returns:
        dict[tuple, list[tuple[GiftBox, int]]]: Item -> (box, amount one box gives), the cheapest box first
    """
    out = {}
    for box in sorted(boxes, key=lambda b: (box_value(b), b.id)):
        if box.kind != 'select' or boxes[box] <= 0:
            continue
        for table, ident, amount in box.contents:
            if table in CHOICE_TABLES:
                out.setdefault((table, ident), []).append((box, amount or 1))
    return out


class Ledger:
    """What the bag holds while the wants are served: items, boxes, and what was decided"""

    def __init__(self, stock, boxes):
        """
        Args:
            stock (dict[tuple, int]): Item -> amount owned, the boxes left out
            boxes (dict[GiftBox, int]): Select boxes -> count
        """
        self.left = {k: v for k, v in stock.items() if v > 0}
        # 星赐合成 is reached from the item panel of the rune in the bag: only a rune the bag shows can be made
        self.visible = set(self.left)
        self.boxes = {b: n for b, n in boxes.items() if n > 0}
        self.offers = offers(self.boxes)
        # (box, item) -> [count, amount, owners]
        self.opens: Dict[tuple, list] = {}
        # Item -> runes made, in the order they are made (materials first)
        self.crafts: Dict[tuple, int] = {}
        # (box, item) -> boxes that may be opened for it, None for no limit but those owned
        self.most: Optional[Dict[tuple, int]] = None

    def copy(self):
        new = Ledger.__new__(Ledger)
        new.left = dict(self.left)
        new.visible = self.visible
        new.boxes = dict(self.boxes)
        new.offers = self.offers
        new.opens = {k: list(v[:2]) + [list(v[2])] for k, v in self.opens.items()}
        new.crafts = dict(self.crafts)
        new.most = self.most
        return new

    def update(self, other):
        self.left, self.boxes, self.opens, self.crafts = other.left, other.boxes, other.opens, other.crafts

    def direct(self, item, amount):
        used = min(self.left.get(item, 0), amount)
        if used:
            self.left[item] -= used
        return used

    def from_boxes(self, item, amount, owner):
        got = 0
        for box, each in self.offers.get(item, ()):
            have = most = self.boxes.get(box, 0)
            if self.most is not None:
                most = min(have, self.most.get((box, item), 0) - self.opens.get((box, item), [0])[0])
            if most <= 0:
                continue
            count = min(most, -(-(amount - got) // each))
            self.boxes[box] = have - count
            gained = count * each
            row = self.opens.setdefault((box, item), [0, 0, []])
            row[0] += count
            row[1] += gained
            if owner not in row[2]:
                row[2].append(owner)
            if got + gained > amount:
                self.left[item] = self.left.get(item, 0) + got + gained - amount
                return amount
            got += gained
            if got >= amount:
                break
        return got

    def take(self, item, amount, owner, boxes, craft=True, stack=()):
        """
        Take up to `amount` of `item`: the bag, then the boxes if `boxes`, then make it (星赐合成) from materials
        taken the same way.

        Returns:
            int: Amount taken
        """
        got = self.direct(item, amount)
        if got < amount and boxes:
            got += self.from_boxes(item, amount - got, owner)
        if got >= amount or item[0] != 'common_item':
            return got
        recipe = RuneRecipe.find_or_none(item[1])
        if not craft or recipe is None or not recipe.materials or item[1] in stack or (
                item not in self.visible and item not in self.crafts):
            return got
        while got < amount:
            trial = self.copy()
            if not all(trial.take((t, i), n, owner, boxes, craft, stack + (item[1],)) >= n
                       for t, i, n in recipe.materials if n):
                break
            trial.crafts[item] = trial.crafts.get(item, 0) + 1
            self.update(trial)
            got += 1
        return got

    def choices(self):
        return [Choice(box=box, count=count, item=item, amount=amount, owners=owners)
                for (box, item), (count, amount, owners) in self.opens.items()]


def serve(wants, stock, boxes, craft=True):
    """
    Serve the wants in their order: everyone from the bag first, then what is still short by making it from spare
    runes, then from select boxes (and making it from runes the boxes give when no box gives it).
    A want that no box may be opened for opens none for the others either: where it keeps the smaller runes that one
    before it would be made of, that one stays short.

    Args:
        wants (list[Want]): In the order they are served
        stock (dict[tuple, int]): Item -> amount owned (the select boxes left out)
        boxes (dict[GiftBox, int]): Select boxes -> count
        craft (bool): Make runes from runes (星赐合成), False to take them from boxes only

    Returns:
        tuple[list[Choice], dict[tuple, int], dict[tuple, int]]: Boxes to open, runes to make (item -> count),
            what each want is still short of (item -> amount)
    """
    ledger = Ledger(stock, boxes)
    short = []
    for want in wants:
        left = want.amount - ledger.direct(want.item, want.amount)
        short.append(left)
    for index, want in enumerate(wants):
        if short[index] > 0:
            short[index] -= ledger.take(want.item, short[index], want.owner, boxes=False, craft=craft)
    if not all(want.boxes for want in wants):
        alone, _, _ = serve([want for want in wants if want.boxes], stock, boxes, craft=craft)
        ledger.most = {(choice.box, choice.item): choice.count for choice in alone}
    for index, want in enumerate(wants):
        if short[index] > 0 and want.boxes:
            short[index] -= ledger.take(want.item, short[index], want.owner, boxes=True, craft=craft)
    rest = {}
    for want, left in zip(wants, short):
        if left > 0:
            rest[want.item] = rest.get(want.item, 0) + left
    return ledger.choices(), ledger.crafts, rest


def plan_wants(plan, owner_suffix=''):
    """
    Args:
        plan (Plan): The growth plan

    Returns:
        list[Want]: Its needs in their order
    """
    return [Want(item=need.item, amount=need.amount, owner=f'{need.owner} {need.part}{owner_suffix}')
            for need in plan.needs if need.amount > 0]


def kibo_wants(kplan):
    """
    What the kibo plan lacks that a select box can give.

    Args:
        kplan (KiboPlan):

    Returns:
        list[Want]: The goals in their order: their items still short, the DNA fruit of their factors
    """
    from tasks.kibo.keywords import KiboDna
    short = {row.item: row.short for row in kplan.rows if row.short > 0}
    wants = []
    for goal in kplan.goals:
        if goal.remaining <= 0:
            continue
        for item in goal.needs:
            amount = min(short.get(item, 0), goal.needs[item])
            if amount > 0:
                short[item] -= amount
                wants.append(Want(item=item, amount=amount, owner=f'kibo {goal.species_name}'))
        for dna_id in goal.dna_ids:
            dna = KiboDna.instances.get(dna_id)
            if dna is not None and dna.fruit_item:
                wants.append(Want(item=('common_item', dna.fruit_item), amount=goal.remaining,
                                  owner=f'kibo {goal.species_name} {dna.cn}'))
    return wants


# Why no box of 恒光之蛋·自选 is opened for a species, for the log
EGG_OWNED, EGG_OPENED = 'owned', 'a box was opened for it before'
EGG_WILD = 'found in the world'
EGG_GOAL = 'hatches from other eggs too and is no combat or labour goal of a KiboPlanner slot'
EGG_UNREAD = 'its card in the codex was not read'


def egg_wants(codex, opened, kplan=None):
    """
    The eggs worth a box of 恒光之蛋·自选, two a season and never exchanged: a species never owned that the world does
    not give, the highest rarity first. One that other eggs hatch too, those of a shop included (冰鳞之蛋: 玉鳞玄龙
    within six hatches), only if the player set it as a goal for fighting or labour in a KiboPlanner slot, after the
    others: not for the codex alone, and not for a goal the automatic plan thought of.

    Args:
        codex (CodexRecord):
        opened (iterable[int]): Eggs a box was opened for: it may still lie in the bag or hatch
        kplan (KiboPlan | None): The kibo plan of today

    Returns:
        tuple[list[Want], dict[str, list[str]]]: The eggs in their order; why not -> names of the other species
    """
    from tasks.kibo.keywords import KiboSpecies
    from tasks.kibo_planner.catalog import egg_species_set, family_chain, select_egg_source, selectable_egg_ids
    goals = {species.id for goal in (kplan.goals if kplan is not None else ())
             if goal.pillar == 0 and goal.kind in ('combat_build', 'labour_build') and goal.remaining > 0
             for species in family_chain(goal.species_id)}
    rows, left = [], {}
    for egg in selectable_egg_ids():
        species = KiboSpecies.instances[egg_species_set(egg)[0]]
        source = select_egg_source(species.id)
        if codex.has(species.id):
            why = EGG_OWNED
        elif egg in opened:
            why = EGG_OPENED
        elif source == 'wild':
            why = EGG_WILD
        elif source == 'egg' and species.id not in goals:
            why = EGG_GOAL
        elif codex.read is not None and species.id not in codex.read:
            why = EGG_UNREAD
        else:
            rows.append((source == 'egg', -species.rarity, egg, species.cn))
            continue
        left.setdefault(why, []).append(species.cn)
    return [Want(item=('pet_egg', egg), amount=1, owner=f'kibo {name}') for _, _, egg, name in sorted(rows)], left


def picks_without_crafts(choices, plain):
    """
    Args:
        choices (list[Choice]): Of serve() with runes made
        plain (list[Choice]): Of serve() with none made

    Returns:
        list[Choice]: The boxes opened either way. Not those opened only for what a rune is made of, nor those opened in
            place of making one
    """
    same = {(choice.box, choice.item): choice for choice in plain}
    return [min(choice, same[choice.box, choice.item], key=lambda c: c.count) for choice in choices
            if (choice.box, choice.item) in same]


def star_boxes_left(boxes):
    """
    Args:
        boxes (dict[GiftBox, int]): Select boxes -> count

    Returns:
        dict[GiftBox, int]: Those without the 星赐启辉礼盒 and 首领星赐秘礼
    """
    return {box: n for box, n in boxes.items() if RuneBox.find_or_none(box.id) is None}


def egg_boxes_left(boxes):
    """
    Args:
        boxes (dict[GiftBox, int]): Select boxes -> count

    Returns:
        dict[GiftBox, int]: Those without the ones that offer an egg, 恒光之蛋·自选
    """
    return {box: n for box, n in boxes.items() if not any(table == 'pet_egg' for table, *_ in box.contents)}


def held_text(held):
    """
    Args:
        held (list[tuple[str, str]]): Who was not read (CharacterKit cn, HELD_BAG, HELD_PLAN, TEAM_ROW and its number)
            and the CN words of what it was, as in Plan.unread

    Returns:
        str: The first of them in one line, '末音 武器 +2', '-' for none
    """
    if not held:
        return '-'
    lang = game_lang()
    texts = HELD_TEXT[lang]
    who, what = held[0]
    if who in (HELD_BAG, HELD_PLAN):
        line = texts[who]
    else:
        kit = CharacterKit.find_or_none(who)
        if who.startswith(TEAM_ROW):
            who = texts['member'].format(who[len(TEAM_ROW):])
        elif kit is not None:
            who = kit.text(lang)
        # variants() are the CN word and, if it is another one, that of JP
        words = [texts.get(word) or (variants(word)[:2][-1] if lang == 'jp' else word) for word in what.split()]
        line = ' '.join([who] + words)
    return f'{line} +{len(held) - 1}' if len(held) > 1 else line


def open_all(boxes):
    """
    Args:
        boxes (dict[GiftBox, int]): Boxes in the bag

    Returns:
        list[Choice]: The random and fixed ones, all of them
    """
    return [Choice(box=box, count=count) for box, count in boxes.items()
            if box.kind in ('random', 'fixed') and count > 0]


def plan_stock(stock) -> Dict[tuple, int]:
    """The stock of a plan without the boxes in it (the Planner counts the 星赐 boxes as stock)"""
    return {item: n for item, n in stock.items() if not (item[0] == 'common_item' and item[1] in GiftBox.instances)}


def plan_opened(plan, choice: Choice):
    """Count opened boxes in a plan: the boxes gone, the items there"""
    key = ('common_item', choice.box.id)
    if key in plan.stock:
        plan.stock[key] = max(plan.stock[key] - choice.count, 0)
    if choice.item is not None:
        plan.take(choice.item, choice.amount)


def plan_crafted(plan, item, count):
    """Count made runes in a plan: the materials gone, the runes there"""
    recipe = RuneRecipe.find_or_none(item[1])
    if recipe is None:
        return
    for table, ident, amount in recipe.materials:
        key = (table, ident)
        plan.stock[key] = max(plan.stock.get(key, 0) - amount * count, 0)
    plan.take(item, count)


def stock_boxes(stock) -> Dict[GiftBox, int]:
    """The boxes a plan's stock counts"""
    out = {}
    for (table, ident), n in stock.items():
        box = GiftBox.instances.get(ident) if table == 'common_item' else None
        if box is not None and n > 0:
            out[box] = n
    return out


def describe(choices: List[Choice], crafts: Dict[tuple, int]) -> Tuple[List[str], List[str]]:
    return [c.text for c in choices], [f'{item_text(i)} x{n}' for i, n in crafts.items()]
