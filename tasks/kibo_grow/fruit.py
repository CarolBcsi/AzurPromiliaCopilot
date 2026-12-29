"""
潜能果实 (波力果 for 攻击, 命灯笼 for 生命 ...): one fruit raises one potential of a kibo by one grade, for good.

Which: the kibo a member of the team carries, up to the grade KiboPlanner bills (KiboPlanner.DefaultPotentialLevel), and
only the potentials the game recommends for its species, attack first. A kibo that is carried is neither released nor
the partner of a 潜能训练.

What a fruit does is told before it is eaten. A chosen one shows on the panel the grade it leads to and what the stat
gains, so 确认喂食 is tapped once, on a page that shows in two looks: one fruit chosen, on the card of the plan, that
potential one grade up by what the data says, and nothing else changed. If not it is given back, and nothing is fed on
that run. After it the panel has to show the new grade and the bag one fruit less.

Nobody has seen yet what the game shows after 确认喂食. A 因子果实 shows 奇波喂食 first and seconds later a page
of its own over it, so 奇波喂食 is no end before FRUIT_PAGE_WAIT. A page that comes is not known: no tap on it, a
picture is kept, and if it stays the game is restarted. The next run then settles it by the panel and the bag.

One fruit a day, none while the end of the last one was not seen, and only where feeding_open() says so.
"""
import re
from collections import namedtuple
from dataclasses import dataclass
from typing import Dict, List

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.grow.kibo.asset import FEED_CONFIRM
from module.base.frames import save_frame
from module.base.lang import game_lang
from module.base.server_day import server_day
from module.config.config_file import ConfigFile
from module.exception import GameStuckError
from module.ocr.ocr import Digit, Ocr
from tasks.item.keywords import Item
from tasks.kibo.box_inspector import kibo_stat_grade
from tasks.kibo.keywords import KiboPotential, KiboSpecies
from tasks.kibo.value import ATTR_NAME, STAT_ATTR, grade_rank

from .feed import FRUIT_LIST, FRUIT_VIEWS, FruitCard, KiboFeed, cards_same, names_of
from .plan import GrowLog, GrowTarget
from .train import ATTACK, ATTR_STAT, GRADES

# Game languages whose 确认喂食 is tapped. None: it was never done
FRUIT_LANGS = ()
CRIT = 7
# Seconds after 确认喂食 in which a page may still come up over 奇波喂食. 新增因子 of a 因子果实 took up to 8 (JP 12-29)
FRUIT_PAGE_WAIT = 15

# The six stats of 奇波喂食: upper left corner of the grade, 1.3 times the letters of 奇波小屋 (0.85 and more on the
# right one, the next 0.18 lower, seven frames of CN and JP), and the number with what a fruit adds: 18,818+666
STAT_GRADE_POS = {
    'hp': (1006, 219), 'atk': (1107, 299), 'def': (1085, 418), 'mdef': (964, 463), 'crit': (850, 384),
    'spd': (883, 279)}
STAT_VALUES = {stat: Ocr(area, name=f'OCR_FEED_{stat.upper()}') for stat, area in {
    'hp': (1026, 222, 1133, 246), 'atk': (1126, 302, 1238, 325), 'def': (1104, 420, 1210, 443),
    'mdef': (987, 466, 1110, 488), 'crit': (866, 388, 982, 411), 'spd': (902, 282, 1000, 306)}.items()}
_VALUE = re.compile(r'([\d,]+(?:\.\d+)?%?)(?:\+([\d,]+(?:\.\d+)?%?))?')

StatRead = namedtuple('StatRead', ('grade', 'value', 'gain'))


@dataclass(frozen=True)
class FruitPick:
    """One fruit for one potential"""
    potential: KiboPotential
    # The grade it is and the one it gets
    start: str
    goal: str

    @property
    def stat(self) -> str:
        return ATTR_STAT[self.potential.attribute]

    @property
    def item(self) -> Item:
        return Item.find(self.potential.fruit_item)

    def __str__(self):
        return f'{self.item.cn}（{ATTR_NAME[self.potential.attribute]} {self.start} -> {self.goal}）'


def feeding_open(config) -> bool:
    """
    If 确认喂食 is tapped at all: in the languages of FRUIT_LANGS, or for the one config that has a file
    config/<config name>.fruit_open.json, made by hand, with {"config": "<config name>"}. APC never writes it.
    """
    file = ConfigFile(config, 'fruit_open')
    return game_lang() in FRUIT_LANGS or file.exists() and file.load().get('config') == file.config_name


def fruits_wanted(species: KiboSpecies, grades: Dict[str, str], level: int) -> List[FruitPick]:
    """
    The fruits that bring a kibo nearer to the plan, attack first: it multiplies all damage of a kibo.

    Args:
        species:
        grades: Of its potentials, '' for one that was not read. SSS never is, a potential above SS gets nothing
        level: Of the potentials the plan wants, 5 for B
    """
    out = []
    for potential in sorted(KiboPotential.instances.values(), key=lambda p: (p.attribute != ATTACK, p.order)):
        if potential.attribute not in species.attr_recommend:
            continue
        start = grades.get(ATTR_STAT[potential.attribute], '')
        rank = grade_rank(start)
        # The grade after SS would not be read: neither would the preview be
        if not 0 < rank < min(level, len(GRADES) - 1):
            continue
        if potential.levels[rank - 1].next_exp != potential.fruit_exp:
            # Not one grade a fruit
            continue
        out.append(FruitPick(potential=potential, start=start, goal=GRADES[rank + 1]))
    return out


def number(text: str) -> float:
    return float(text.replace(',', '').rstrip('%'))


def preview_doubt(before: Dict[str, StatRead], after: Dict[str, StatRead], pick: FruitPick) -> str:
    """
    Args:
        before: The panel with nothing chosen
        after: With the one fruit chosen

    Returns:
        str: What of it is not as the data says, '' if all of it is
    """
    if set(before) != set(STAT_ATTR) or set(after) != set(before):
        return '六项潜能没有读全'
    for stat, was in before.items():
        if was.gain:
            return f'还没选果实，{stat} 就有预览 {was.gain}'
        if after[stat].value != was.value or stat != pick.stat and after[stat] != was:
            return f'{stat} {was} -> {after[stat]}'
    was, now = before[pick.stat], after[pick.stat]
    if (was.grade, now.grade) != (pick.start, pick.goal):
        return f'评级 {was.grade} -> {now.grade}，应为 {pick.start} -> {pick.goal}'
    if not now.gain:
        return '没有预览'
    step = pick.potential.levels[grade_rank(pick.start) - 1]
    gain, percent = number(now.gain), pick.potential.attribute == CRIT
    if now.gain.endswith('%') != percent:
        return f'预览 {now.gain} 不是这一项的'
    if percent:
        # 400 to 800 is +4.0 %
        right = abs(gain - (step.next_value - step.min) / 100) < 0.05
    else:
        # The potential counts for the growth by levels alone: all of the stat would gain as much as it did
        right = 0 < gain <= number(was.value) * (step.next_value - step.min) / step.min + 1
    return '' if right else f'预览 +{now.gain} 和数据对不上'


def fed_doubt(before: Dict[str, StatRead], gain: str, after: Dict[str, StatRead], pick: FruitPick) -> str:
    """
    Returns:
        str: What of the panel is not as the preview said, '' if the fruit was eaten
    """
    now = after.get(pick.stat)
    if now is None or now.grade != pick.goal or now.gain:
        return f'{pick.stat} {now}'
    # Both numbers of the preview are rounded
    if abs(number(now.value) - number(before[pick.stat].value) - number(gain)) > (0.11 if '%' in gain else 1):
        return f'{before[pick.stat].value} +{gain} -> {now.value}'
    return ''


class KiboFruit(KiboFeed):
    """Part of KiboGrow: its record, its bag, and who is about to be replaced"""
    # One is tried a run, whatever comes of it
    fruit_tried = False
    # What the list has of each, once it was looked through
    fruit_counts = None

    """
    Reading 奇波喂食 and its fruits
    """

    def stats_parse(self) -> Dict[str, StatRead] | None:
        """The six stats on the current screenshot, None if the number of one is not read"""
        image, out = self.device.image, {}
        for stat, ocr in STAT_VALUES.items():
            found = _VALUE.fullmatch(ocr.ocr_single_line(image).replace(' ', ''))
            if found is None:
                return None
            grade = kibo_stat_grade(image, stat, STAT_GRADE_POS, scale=1.3)
            out[stat] = StatRead(grade, found.group(1), found.group(2) or '')
        return out

    def card_count(self, card: FruitCard) -> int:
        """The x2 of a card, 0 if it is not read"""
        area = (card.x + 10, card.y + 77, card.x + 100, card.y + 98)
        text = Ocr(area, name='OCR_FRUIT_COUNT').ocr_single_line(self.device.image)
        count = re.fullmatch(r'[xX×](\d{1,4})', text.replace(' ', ''))
        return int(count.group(1)) if count else 0

    def potential_cards(self) -> Dict[int, FruitCard] | None:
        """
        Returns:
            dict[int, FruitCard] | None: The 潜能果实 in view by their id, `text` the owned count. None if two looks do
                not agree or one is not clear
        """
        names = names_of(Item.find(p.fruit_item) for p in KiboPotential.instances.values())

        def read():
            cards = [card._replace(text=self.card_count(card)) for card in self.fruits_parse(names)]
            return cards if all(card.text for card in cards) and len({c.name for c in cards}) == len(cards) else None
        cards = self.twice(read, timeout=20, same=cards_same)
        return None if cards is None else {names[card.name][0].id: card for card in cards}

    def fruits_look(self) -> tuple[Dict[int, int] | None, Dict[int, FruitCard]]:
        """
        The whole list from its start to its end.

        Returns:
            dict[int, int] | None: Fruit -> owned. None if one is chosen already, one is not clear or two views do not
                agree
            dict[int, FruitCard]: Those in view now

        Pages:
            in: 奇波喂食, tab 果实
            out: its fruits, the end of the list
        """
        self.fruits_open()
        counts = {}
        for _ in range(FRUIT_VIEWS):
            cards = self.potential_cards()
            if cards is None or not self.fruits_shown() or self.fruits_chosen():
                logger.warning('Fruits: a card is not clear, one is chosen, or the list is not there')
                return None, {}
            for fruit, card in cards.items():
                if counts.setdefault(fruit, card.text) != card.text:
                    logger.warning(f'Fruits: {fruit} {counts[fruit]} and {card.text}')
                    return None, {}
            if not FRUIT_LIST.drag(self):
                logger.attr('Fruits', {Item.find(fruit).cn: count for fruit, count in counts.items()})
                return counts, cards
        return None, {}

    def fruit_card(self, fruit: int, cards: Dict[int, FruitCard]) -> FruitCard | None:
        """
        Its card, the list dragged back until it is in view.

        Args:
            cards: Those in view

        Pages:
            in: fruits, the end of the list
        """
        for _ in range(FRUIT_VIEWS):
            if fruit in cards:
                return cards[fruit]
            if not FRUIT_LIST.drag(self, forward=False):
                break
            cards = self.potential_cards() or {}
        return None

    """
    Feeding
    """

    def fruit_choose(self, pick: FruitPick, before: Dict[str, StatRead], card: FruitCard | None) -> str:
        """
        Tap the card once and compare what the page shows with the data, until two looks are right.

        Returns:
            str: What the fruit adds, '' if the page is not as it has to be: nothing is to be fed

        Pages:
            in: fruits, nothing chosen, the card in view
            out: fruits, one chosen if all is right
        """
        if card is None:
            logger.warning(f'Fruit {pick}: its card is not found again')
            return ''
        self.device.click(self.fruit_button(card))

        # Why it is not right, by the last look
        doubt = ['']

        def preview():
            if not self.fruits_shown() or not self.fruit_is_chosen(card):
                doubt[0] = f'选中的卡片在 {self.fruits_chosen()}，应在 {(card.x, card.y)}'
                return None
            given = Digit((card.x + 205, card.y + 1, card.x + 254, card.y + 20), name='OCR_FRUIT_GIVEN')
            chosen, owned = given.ocr_single_line(self.device.image), self.card_count(card)
            if chosen != 1 or owned != card.text:
                doubt[0] = f'选了 {chosen} 个，有 {owned} 个，应为 1 和 {card.text}'
                return None
            after = self.stats_parse() or {}
            doubt[0] = preview_doubt(before, after, pick)
            return after[pick.stat].gain if not doubt[0] else None

        gain = self.twice(preview)
        if not gain:
            logger.warning(f'Fruit {pick}: {doubt[0]}. {save_frame(self.device.image, "bug", "fruit_preview")}')
            return ''
        logger.info(f'Fruit {pick}: {before[pick.stat].value} +{gain}')
        return gain

    def fruit_eaten(self, pick: FruitPick, before: Dict[str, StatRead], gain: str) -> tuple[bool, str]:
        """
        Wait until no page can come up any more, and see if the panel shows what the preview said. No tap.

        Returns:
            bool: If the panel shows it. If not, the fruit may still have been eaten
            str: Picture of a page that is not known, came up and went by itself, '' if there was none

        Raises:
            GameStuckError: Such a page stays

        Pages:
            in: right after 确认喂食
            out: 奇波喂食 or its fruits
        """
        def eaten():
            known = self.fruits_gone() or self.fruits_shown() and not self.fruits_chosen()
            return True if known and not fed_doubt(before, gain, self.stats_parse() or {}, pick) else None

        seen, page = False, ''
        wait = Timer(FRUIT_PAGE_WAIT, count=5).start()
        # The list closing is no page
        strange = Timer(2, count=3).start()
        for _ in self.loop(timeout=FRUIT_PAGE_WAIT + 20):
            if self.fruits_gone() or self.fruits_shown():
                strange.reset()
                seen = seen or eaten() is not None
                if wait.reached():
                    break
            elif not page and strange.reached():
                page = save_frame(self.device.image, 'bug', 'fruit_page')
                logger.warning(f'Fruit {pick}: a page that is not known, not tapped. {page}')
        else:
            page = page or save_frame(self.device.image, 'bug', 'fruit_page')
            fed = f'面板上已经是 {pick.goal}，应该喂上了' if seen else '不知道有没有喂上'
            raise GameStuckError(f'潜能果实 {pick}：确认喂食之后来了一个不认识的画面，没有点它，重开游戏。{fed}，'
                                 f'下次运行按面板和背包核对。{page}')
        return self.twice(eaten) is True, page

    def fruit_settle(self, kibo: str, before: Dict[str, StatRead], row: dict, log: GrowLog):
        """
        A fruit whose end was not seen on an earlier run. Nothing more is fed to any kibo until the panel of this one
        shows the grade it was for and the bag has what is left: more is what came in since.

        Pages:
            in: 奇波喂食, tab 果实
            out: 奇波喂食, tab 果实
        """
        read = before.get(row['stat'])
        if row['kibo'] == kibo and read is not None and read.grade == row['grades'][1]:
            counts, _ = self.fruits_look()
            self.fruits_close()
            if counts is not None and all(counts.get(int(item), 0) >= left for item, left in row['left'].items()):
                self.record.save({**self.record.load(), 'fruit': {**row, 'done': True}})
                log.add(f'潜能果实 {row["day"]} 喂的那个已核对：{row["stat"]} 是 {read.grade}')
                return
            self.fruit_tried = True
        log.add(f'潜能果实 不喂：{row["day"]} 给 {row["kibo"]} 喂的那个没有看清结果。自己看过没问题的话，'
                f'删掉 kibo_grow.json 里的 fruit 就会继续')

    def potential_fruit(self, target: GrowTarget, species: KiboSpecies, log: GrowLog):
        """
        One 潜能果实 for the kibo, if the plan wants one, the bag has it and none was fed today.

        Pages:
            in: 奇波喂食, tab 果实
            out: 奇波喂食, tab 果实
        """
        last = self.record.load().get('fruit') or {}
        if self.fruit_tried or last.get('done') and last['day'] == server_day():
            return
        # An evolution between two runs does not make it another one
        kibo = f'{target.goal.owner}:{target.final.cn}'
        settled = not last or last['done']
        replaced = self.vein_replaced(target.goal.owner, species) if settled else ''
        if replaced:
            log.add(f'潜能果实 不喂: {replaced} 等级够了会换上来')
            return
        before = self.twice(self.stats_parse) or {}
        if not settled:
            self.fruit_settle(kibo, before, last, log)
            return
        grades = {stat: read.grade for stat, read in before.items()}
        logger.attr('Potential', grades)
        picks = fruits_wanted(species, grades, target.goal.target_potential)
        # The list as seen for the kibo before, else the bag as Planner read it, {} if that is not known
        bag = self.vein_bag()
        paid = [pick for pick in picks
                if (self.fruit_counts.get(pick.potential.fruit_item, 0) if self.fruit_counts is not None
                    else not bag or bag.get(('common_item', pick.potential.fruit_item), 0) > 0)]
        if picks and not paid:
            log.add('潜能果实 缺 ' + '、'.join(pick.item.cn for pick in picks))
        if not paid:
            return
        counts, cards = self.fruits_look()
        self.fruit_counts = counts
        pick = next((pick for pick in paid if (counts or {}).get(pick.potential.fruit_item)), None)
        if pick is None:
            self.fruits_close()
            self.fruit_tried = counts is None
            log.add('潜能果实 列表没读清，这次不喂' if counts is None
                    else '潜能果实 列表里没有 ' + '、'.join(pick.item.cn for pick in paid))
            return
        self.fruit_tried = True
        fruit = pick.potential.fruit_item
        gain = self.fruit_choose(pick, before, self.fruit_card(fruit, cards))
        if not gain:
            self.fruits_close()
            log.add(f'潜能果实 {pick}：预览和数据对不上，没有喂')
            return
        # Before the tap: whatever comes after it, there is no second one until this one is settled
        left = {**counts, fruit: counts[fruit] - 1}
        row = {'day': server_day(), 'kibo': kibo, 'fruit': fruit, 'stat': pick.stat, 'grades': [pick.start, pick.goal],
               'gain': gain, 'left': {str(item): count for item, count in left.items()}, 'done': False}
        self.record.save({**self.record.load(), 'vein': self.veins, 'fruit': row})
        self.device.click(FEED_CONFIRM)
        fed, page = self.fruit_eaten(pick, before, gain)
        if page:
            log.add(f'潜能果实 {pick}：喂食之后出现过一个不认识的画面，没有点它，它自己没了。截图 {page}')
        # The bag again, the list from its start. One that is not on it is used up
        self.fruits_close()
        now, _ = self.fruits_look()
        self.fruits_close()
        if not fed:
            shown = self.twice(self.stats_parse) or {}
            fed = not fed_doubt(before, gain, shown, pick)
            if not fed and shown == before and now == counts:
                # Neither the panel nor the bag changed: 确认喂食 was not taken
                self.record.save({**self.record.load(), 'fruit': {**row, 'done': True}})
                log.add(f'潜能果实 {pick} 未喂上：评级和背包都没变，今天不再喂')
                return
            if not fed:
                logger.warning(f'Fruit {pick}: {before} -> {shown}, {counts} -> {now}. '
                               f'{save_frame(self.device.image, "bug", "fruit_fed")}')
                log.add(f'潜能果实 {pick} 不知道有没有喂上：面板 {before[pick.stat].grade} -> '
                        f'{shown[pick.stat].grade if pick.stat in shown else "没读到"}，背包 {counts} -> {now}，不再喂')
                return
        self.vein_bag([('common_item', fruit, 1)])
        log.add(f'潜能果实 {pick} +{gain}（消耗 1 个）')
        if now is None or now != {item: count for item, count in left.items() if count}:
            log.add(f'潜能果实 喂完背包数量不对: {counts} -> {now}')
            return
        self.record.save({**self.record.load(), 'fruit': {**row, 'done': True}})
