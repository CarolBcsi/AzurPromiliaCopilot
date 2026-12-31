"""
图腾柱, the totems of the homestead.

The ten totems are sold once each at 闪亮奇珍 (珍品道具, 5000 闪亮的硬币 a piece at -80 %). Bought, a totem gives
its stat to the whole team at once, placed or not (guide 901): 炽烈 / 风语 / 磐岩 / 翠生 / 霜冻 / 浮波 / 惊霆 / 流光 /
幽邃 raise the damage of one element by 0.2 %, 活力 the HP. Placed in the homestead (HomeBuild takes it from the
快捷栏), its interaction 升级 raises it with coins, 15 levels to 3 % (home_totem): 10000 and 20000 for the first two
levels, 160000-200000 for the next six, 1400000-1540000 for the last ones, 9.79M a totem.

The plan, like a player:
- buy every totem as soon as the coins stay above the reserve of 闪亮奇珍 (ShopShiny.CoinReserve and what is left of its
  weekly budget): 50000 for a permanent stat of the team;
- upgrades are opt-in (HomeTotem.Upgrade): only the totems of the elements of the team Planner raises and 活力, the step
  with the most stat per coin first (advanced_planner.plan_totem_upgrades), a level at most HomeTotem.MaxCost, and
  only with coins above HomeTotem.CoinReserve plus the reserve of the shop. The coins of the orders are ~35000 a day
  net, the levels past 8 are years of them, the cap keeps them out.
- with that on, a placed totem is found once by its 升级 row near the spot HomeBuild put it
  (config/<config>.totems.json), upgraded from there later. The homestead offers the rows of one building
  at a time, the one she walks up to: beside a totem with her back to it the rows are those of the 订单板 behind it
  (JP 12-31, 20 spots around one). So the walks look for the icon of the row on every frame, and where she stands she
  walks a step to each side.
"""
import math
import re
import time

import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.home.totem.asset import TOTEM_CANCEL, TOTEM_ROW, TOTEM_UPGRADE
from module.base.number import AMOUNT, scale
from module.config.config_file import ConfigFile
from module.ocr.keyword import names_of, normalize
from module.ocr.ocr import Ocr
from module.turns import turn_stopped
from tasks.home.advanced_planner import plan_totem_upgrades
from tasks.home.base import CoinOcr
from tasks.home.place import PLACE_PITCH, PlaceMemory, place_areas, place_spots
from tasks.home.purse import coins_seen, coins_shown, coins_spent
from tasks.home.scene import SCENE_PLANE, HomeBuild
from tasks.map.control.waypoint import MotionModel
from tasks.map.interact import WorldInteract
from tasks.map.keywords import WorldInteraction_5008
from tasks.shop.keywords import Shop_200026
from tasks.shop.planner import goods_class
from tasks.shop.shiny import SHINY_BALANCE, SHINY_DIALOG, SHINY_GRID, ShinyShop


class CostOcr(Ocr):
    """
    The pale yellow cost on the 升级 button. On JP the white レベルアップ begins right behind it and was read with it
    (「10KL」, 12-30): cut off where the white begins, a longer cost keeps its room.
    """

    def pre_process(self, image):
        # the least channel: up to 193 in the cost, 255 in the text
        white = np.flatnonzero(image.min(axis=2).max(axis=0) > 230)
        if len(white) and white[0] > 12:
            image = image[:, :white[0] - 2]
        return image


# HomeBuilding group of the totems, the one HomeBuild places
TOTEM_GROUP = 14000
# battle stat of a totem: 51 + element of element_type (52 火 ... 60 暗), 5 the HP of 活力
HP_STAT = 5
# The upgrade dialog: 「风语图腾·Lv1」, the cost on the 升级 button 「1万」, the coins at the top right
OCR_TOTEM_TITLE = Ocr((180, 155, 420, 185), name='OCR_TOTEM_TITLE')
OCR_TOTEM_COST = CostOcr((945, 530, 1005, 556), name='OCR_TOTEM_COST')
OCR_TOTEM_COINS = CoinOcr((1150, 26, 1250, 52), name='OCR_TOTEM_COINS')
# Rings of spots around where HomeBuild put a totem, the ghost lands a few metres off the character (live: 6.4 m)
SEARCH_RINGS = (0, 3, 6)
SEARCH_STEPS = 8
# Spots of the building areas a run walks at most looking for the totems placed (224 on two areas, ~14 s a spot)
SURVEY_SPOTS = 60
# Cells of the dense survey, ~2.8 m between the spots (616 on two areas)
SURVEY_DENSE_PITCH = 5
# Around a spot: a step to each corner and back, the ways between the spots cover the sides
LOOK_TURNS = ((45, 1.2), (225, 2.4), (45, 1.2), (135, 1.2), (315, 2.4))
# A totem known: from this far on every side straight at its spot, until she stands before it
REACH_RADIUS = 1.7
REACH_BEARINGS = (90, 270, 0, 180, 45, 225, 135, 315)
REACH_PUSH = 2.4
# Rows seen this close to a totem known are its rows
SAME_TOTEM = 2
# The cost of the first level of a totem
TOTEM_FIRST_LEVEL = 10000
# Seconds after a press of 升级 with nothing changed on the dialog until it counts as lost, and until the dialog is left
PRESS_LOST = 5
PRESS_WAIT = 15
# Seconds the scene shows until the dialog counts as closed
PRESS_CLOSED = 1
# Seconds until a dialog that says the old level is opened again
PRESS_AGAIN = 1.5


def totem_goods():
    """
    Returns:
        list[ShopGoods]: The ten totems of 珍品道具
    """
    return [g for g in Shop_200026.goods if g.item[0] == 'home_building']


def totem_names():
    """
    Returns:
        dict[str, int]: Name of a totem in every language of the game, normalized -> its home_building id (140001 ...)
    """
    return {name: g.item[1] for g in totem_goods() for name in names_of(g.cn)}


def parse_title(text):
    """
    Returns:
        tuple[int, int] | None: (home_building id, level) of 「风语图腾·Lv1」, 「生命のトーテム·Lv1」
    """
    text = normalize(text)
    # 「流光图腾·Ly1」 (live 2026-12-21): the v comes back as y
    level = re.search(r'L[vy]\.?(\d+)', text, re.IGNORECASE)
    for name, build in totem_names().items():
        if name in text and level:
            return build, int(level.group(1))
    return None


def parse_cost(text):
    """
    Returns:
        int: 「1万」 -> 10000, 0 when unreadable
    """
    res = re.search(AMOUNT, text.replace(' ', ''))
    if not res:
        return 0
    return int(float(res.group(1)) * scale(res.group(2)))


def team_stats(config):
    """
    Returns:
        set[int]: Battle stats of the totems that help the team Planner raises: their elements and the HP
    """
    from tasks.combat.keywords import CharacterKit
    from tasks.planner.model import plan_load
    plan = plan_load(config)
    stats = {HP_STAT}
    for state in (plan.characters if plan is not None else []):
        kit = CharacterKit.find_or_none(state.name)
        if kit is not None and kit.element:
            stats.add(51 + kit.element)
    return stats


def totem_steps(levels, stats, max_cost):
    """
    Args:
        levels (dict[int, int]): home_building id of a placed totem -> its level
        stats (set[int]): Battle stats wanted
        max_cost (int): Most coins a level may cost

    Returns:
        list[TotemPlanItem]: The next level of each, the most stat per coin first
    """
    out = []
    for item in plan_totem_upgrades(levels, None, preferred_stat_ids=stats):
        if item.node.build_id not in levels or item.node.battle_stat_id not in stats:
            continue
        if 0 < item.coin_cost <= max_cost:
            out.append(item)
    return out


class TotemRecord:
    """
    config/<config>.totems.json: where the totems stand and their levels, what is still to buy.

        {"found": {"140002": [-20.6, -13.3, 1]}, "complete": false, "searched": [[-26.1, -9.9]], "surveyed": false,
         "facing": {"140002": 90}, "turned": true}
    complete: every totem bought; searched: spots walked looking for the totems; surveyed / dense: all the spots of the
    survey / the dense survey walked; facing: the bearing she looked at a totem with; turned: the spots were searched
    with a look to every side, what was searched before (to 0.4.78) missed most and is searched again
    """

    def __init__(self, config):
        self.file = ConfigFile(config, 'totems')
        self.readonly = bool(getattr(config, 'is_template_config', False))
        data = self.file.load() if (not self.readonly and self.file.exists()) else {}
        self.found = {int(k): (float(v[0]), float(v[1]), int(v[2])) for k, v in data.get('found', {}).items()}
        self.complete = bool(data.get('complete', False))
        self.searched = [tuple(s) for s in data.get('searched', [])]
        # every 1x1 spot of the building areas walked (totem_survey)
        self.surveyed = bool(data.get('surveyed', False))
        # the dense survey done too
        self.dense = bool(data.get('dense', False))
        self.facing = {int(k): float(v) for k, v in data.get('facing', {}).items()}
        if not data.get('turned'):
            self.searched, self.surveyed, self.dense = [], False, False

    def levels(self):
        return {build: level for build, (_, _, level) in self.found.items()}

    def save(self):
        if self.readonly:
            return
        self.file.save({'found': {str(k): list(v) for k, v in sorted(self.found.items())},
                        'complete': self.complete, 'searched': [list(s) for s in self.searched],
                        'surveyed': self.surveyed, 'dense': self.dense, 'turned': True,
                        'facing': {str(k): v for k, v in sorted(self.facing.items())}})


class TotemSeen(Exception):
    """The row of a totem came up on the way"""


class HomeTotem(ShinyShop, HomeBuild, WorldInteract):
    # Spots whose rows end no walk (totems known, a row that did not open), None: no walk looks for a row
    _totem_passed = None

    def map_screenshot(self):
        stamp = super().map_screenshot()
        if self._totem_passed is not None and self.appear(TOTEM_ROW):
            here = self.minimap.position
            if here is not None and all(math.dist(here, spot) > SAME_TOTEM for spot in self._totem_passed):
                raise TotemSeen
        return stamp

    def totem_goto(self, spot, threshold, passed=None):
        """
        Args:
            spot (tuple[float, float]):
            threshold (float):
            passed (list[tuple[float, float]] | None): Spots whose rows do not end the walk, None to look for no row

        Returns:
            str: 'arrive', 'seen' when she stands before a totem on the way, '' if not reached
        """
        self._totem_passed = passed
        try:
            return 'arrive' if self.world_goto(SCENE_PLANE, spot, threshold=threshold) else ''
        except TotemSeen:
            logger.info('The row of a totem on the way')
            if self.nav_riding:
                self.mount_set(False)
            return 'seen'
        finally:
            self._totem_passed = None

    def totem_step(self, toward, metres):
        """
        Walk some metres on foot, up to a totem in the way.

        Args:
            toward (float): Bearing
            metres (float):

        Returns:
            bool: If the row of a totem shows
        """
        seconds = (metres - MotionModel.COAST_WALK) / MotionModel.WALK_SPEED + MotionModel.INPUT_LAG
        with self.joystick:
            self.joystick.steer(toward, run=False)
            for _ in self.loop(timeout=max(seconds, self.FACE_WALK)):
                if self.appear(TOTEM_ROW):
                    break
                self.joystick.check()
                if not self.joystick.is_down:
                    self.joystick.steer(toward, run=False)
        # She coasts on after it, the rows come up a moment later
        for _ in self.loop(timeout=self.FACE_STAND):
            if self.appear(TOTEM_ROW):
                return True
        return False

    def totem_look(self):
        """
        Look to every side of where she stands.

        Returns:
            tuple[int, int] | None: As totem_open()
        """
        if self.appear(TOTEM_ROW):
            return self.totem_open()
        for toward, metres in LOOK_TURNS:
            if self.totem_step(toward, metres):
                return self.totem_open()
        return None

    def totem_reach(self, record, build):
        """
        Walk up to a totem known and open its dialog: where and how she stood before it the last time, else from every
        side straight at that spot.

        Args:
            record (TotemRecord):
            build (int): home_building id

        Returns:
            tuple[int, int] | None: As totem_open()

        Pages:
            in: the homestead scene
            out: the upgrade dialog, or the homestead scene
        """
        x, z, _ = record.found[build]
        # After a level bought she stands before it
        for walk in (False, True):
            if walk and not self.totem_goto((x, z), threshold=1.2):
                return None
            read = self.totem_open() if self.appear(TOTEM_ROW) else None
            if read is not None:
                if read[0] == build:
                    return read
                self.totem_close()
        facing = record.facing.get(build)
        bearings = REACH_BEARINGS
        if facing is not None:
            bearings = [facing, *(b for b in bearings if abs((b - facing + 180) % 360 - 180) > 20)]
        for toward in bearings:
            side = math.radians(toward)
            spot = x - REACH_RADIUS * math.sin(side), z - REACH_RADIUS * math.cos(side)
            if not self.totem_goto(spot, threshold=0.7) or not self.totem_step(toward, REACH_PUSH):
                continue
            read = self.totem_open()
            if read is not None:
                if read[0] == build:
                    record.facing[build] = toward
                    return read
                self.totem_close()
        return None

    def totem_buy(self):
        """
        Buy the totems not bought yet at 闪亮奇珍, see the module docstring; they go to the 快捷栏, HomeBuild places
        them.

        Returns:
            int: Totems bought

        Pages:
            in: Any
            out: page_home_rare_shop if the shop was looked at
        """
        record = TotemRecord(self.config)
        if record.complete:
            return 0
        logger.hr('Totem buy', level=1)
        self.shiny_goto()
        balance = self.shop_balance(lambda: SHINY_BALANCE.ocr_single_line(self.device.image))
        if balance < 0:
            logger.warning('闪亮奇珍: balance not read, buy nothing')
            return 0
        reserve = self.shop_reserve()
        goods = totem_goods()
        bought = self.shop_trade(SHINY_GRID, SHINY_DIALOG, goods, balance, sections=(Shop_200026.id,),
                                 filter_text='buildings', reserve=reserve, budget=None)
        count = sum(n for g, n in bought if goods_class(g) == 'buildings')
        logger.attr('TotemsBought', count)
        if (not bought and not self.shop_plan and not self.shop_untold
                and balance - reserve >= sum(g.price for g in goods) and self.shop_page_shown(SHINY_GRID)):
            # the coins reach every totem and none is on sale, on a page that was read: all of them are owned
            record.complete = True
            record.save()
        if count:
            memory = PlaceMemory(self.config)
            memory.waiting += count
            memory.crafted += [TOTEM_GROUP] * count
            memory.ready = min(memory.ready or time.time(), time.time())
            memory.save()
        return count

    def totem_dialog(self):
        """
        Returns:
            tuple[int, int] | None: (home_building id, level) of the upgrade dialog shown, None if no dialog or its
                title is not read (the dialog is closed then, a walk never starts over it)
        """
        shown = False
        for _ in self.loop(timeout=5):
            if self.appear(TOTEM_UPGRADE):
                shown = True
                read = parse_title(OCR_TOTEM_TITLE.ocr_single_line(self.device.image))
                if read is not None:
                    return read
        if shown:
            logger.warning('Totem dialog title not read')
            self.totem_close()
        return None

    def totem_close(self):
        for _ in self.loop(timeout=8):
            if self.is_in_scene():
                return
            if self.appear_then_click(TOTEM_CANCEL, interval=2):
                continue

    def totem_open(self):
        """
        Returns:
            tuple[int, int] | None: (home_building id, level) of the totem in range, its dialog open

        Pages:
            in: the homestead scene
            out: the upgrade dialog if a totem is in range
        """
        for _ in self.loop(timeout=3):
            row = self.interact_row(WorldInteraction_5008)
            if row is not None:
                break
        else:
            return None
        for _ in self.loop(timeout=8):
            if self.appear(TOTEM_UPGRADE):
                break
            row = self.interact_row(WorldInteraction_5008)
            if row is not None:
                self.click_interval(row, interval=2)
        return self.totem_dialog()

    def totem_visit(self, record, spot, threshold):
        """
        Walk to a spot looking for totems on the way and around it.

        Returns:
            tuple[bool, int]: If the spot was reached, and the totems found
        """
        found = 0
        passed = [(x, z) for x, z, _ in record.found.values()]
        # Every totem on the way stops the walk once
        for _ in range(4):
            result = self.totem_goto(spot, threshold=threshold, passed=passed)
            if not result:
                return False, found
            read = self.totem_open() if result == 'seen' else self.totem_look()
            if read is None and result != 'seen':
                return True, found
            if read is not None and read[0] not in record.found:
                self.totem_record(record, read)
                found += 1
            else:
                self.totem_close()
            here = self.world_position()
            if here is not None:
                passed.append(here[1])
            if result != 'seen':
                return True, found
        return False, found

    def totem_search(self, record, center):
        """
        Walk rings around a spot where HomeBuild put a 1x1 building until a totem is in range, remember it.

        Returns:
            int | None: Totems found, None if it was left for a stop
        """
        for radius in SEARCH_RINGS:
            steps = 1 if radius == 0 else SEARCH_STEPS
            for i in range(steps):
                if turn_stopped(self.config):
                    return None
                angle = 2 * math.pi * i / steps
                spot = (center[0] + radius * math.cos(angle), center[1] + radius * math.sin(angle))
                _, found = self.totem_visit(record, spot, threshold=1.2)
                if found:
                    return found
        return 0

    def totem_record(self, record, read):
        """
        Close the upgrade dialog of a totem in range, remember where it stands.
        The dialog first: the position is read on the main page (12-18: it was read over the dialog, never saved)

        Args:
            record (TotemRecord):
            read (tuple[int, int]): totem_open()
        """
        build, level = read
        self.totem_close()
        x, z = self.world_position()[1]
        logger.info(f'Totem {build} Lv{level} at ({x:.1f}, {z:.1f})')
        record.found[build] = (round(x, 1), round(z, 1), level)
        record.save()

    def totem_survey(self, record, dense=False):
        """
        Walk the 1x1 spots of the building areas (where HomeBuild puts a totem), with a look to every side, until
        every totem bought is found, a bounded number of spots a run, the spots seen are remembered.

        Args:
            record (TotemRecord):
            dense (bool): The spots 4-5 m apart (False, 224) or ~2.8 m apart, walked to 0.8 m (True, 616), for what the
                first one missed

        Returns:
            int: Totems found
        """
        pitch, threshold = (SURVEY_DENSE_PITCH, 0.8) if dense else (PLACE_PITCH, 1.5)
        spots = [spot for spot in place_spots(place_areas(self.home_expansion()), (1, 1), pitch=pitch)
                 if spot not in record.searched]
        logger.hr('Totem survey', level=2)
        logger.info(f'{len(record.found)} of {len(totem_goods())} totems known, {len(spots)} spots left')
        found = 0
        position = None
        for _ in range(SURVEY_SPOTS):
            if len(record.found) >= len(totem_goods()) or not spots or turn_stopped(self.config):
                break
            # the nearest spot next, not near a totem known
            if position is not None:
                spots.sort(key=lambda spot: math.dist(spot, position))
            spot = spots.pop(0)
            record.searched.append(spot)
            if any(math.dist(spot, (x, z)) < 2 for x, z, _ in record.found.values()):
                continue
            reached, new = self.totem_visit(record, spot, threshold)
            found += new
            if reached:
                position = spot
            record.save()
        if not spots:
            if dense:
                record.dense = True
            record.surveyed = True
            record.save()
        logger.attr('TotemsFound', f'{found} new, {len(record.found)} known')
        return found

    def totem_survey_due(self, record, reserve):
        """
        Returns:
            bool: If totems placed are not known yet and the coins already buy a level: the walk costs minutes, it
                waits for the first level the reserves allow
        """
        if len(record.found) >= len(totem_goods()) or record.dense:
            return False
        coins = coins_shown(self.config.HomeCoin.Value)
        if coins - reserve < TOTEM_FIRST_LEVEL:
            logger.info(f'{len(record.found)} totems known, coins {coins} buy no level above {reserve}: no survey')
            return False
        return True

    def totem_press(self, build, level, cost, coins):
        """
        Buy one level: every press of 升级 buys the next one, so it is pressed once and the new level waited for. A
        second time only when a picture PRESS_LOST later shows the same totem, level, cost and coins, never a third.
        The game closes the dialog when it took the press (JP 12-31, half a second later): opened again for the level.

        Args:
            build (int): home_building id, as read on the dialog like the others
            level (int):
            cost (int):
            coins (int):

        Returns:
            int | None: The level the dialog shows after it, None if it was not seen to rise: the next run reads it

        Pages:
            in: the upgrade dialog
            out: the upgrade dialog, or closed by the game
        """
        self.device.click(TOTEM_UPGRADE)
        lost = Timer(PRESS_LOST, count=5).start()
        closed = Timer(PRESS_CLOSED, count=2).start()
        again = False
        for _ in self.loop(skip_first=False, timeout=PRESS_WAIT):
            if self.handle_reward():
                continue
            if not self.appear(TOTEM_UPGRADE):
                if not self.is_in_scene():
                    closed.reset()
                elif closed.reached():
                    return self.totem_risen(build, level)
                continue
            closed.reset()
            read = parse_title(OCR_TOTEM_TITLE.ocr_single_line(self.device.image))
            if read is None:
                continue
            if read[0] != build:
                logger.warning(f'The dialog is of totem {read[0]}, not {build}')
                return None
            if read[1] > level:
                return read[1]
            if again or not lost.reached():
                continue
            now = (read[1], parse_cost(OCR_TOTEM_COST.ocr_single_line(self.device.image)),
                   OCR_TOTEM_COINS.ocr_single_line(self.device.image))
            if now != (level, cost, coins):
                logger.warning(f'Level, cost, coins are {now} after the press, before {(level, cost, coins)}')
                return None
            logger.info('Nothing changed, the press was lost')
            self.device.click(TOTEM_UPGRADE)
            again = True
        logger.warning(f'Totem {build} was not seen to rise from Lv{level}, the next run looks again')
        return None

    def totem_risen(self, build, level):
        """
        The dialog of a totem opened again after the press, to read only.

        Returns:
            int | None: As totem_press()
        """
        for _ in range(3):
            read = self.totem_open()
            if read is not None and read[0] == build and read[1] > level:
                return read[1]
            logger.info(f'Totem {build} Lv{level}: the dialog says {read} after the press')
            self.totem_close()
            # The server may be slow, the dialog is filled when it opens
            for _ in self.loop(timeout=PRESS_AGAIN):
                pass
        logger.warning(f'Totem {build} was not seen to rise from Lv{level}, the next run looks again')
        return None

    def totem_upgrade(self):
        """
        Find the totems placed, upgrade the ones of the team while the coins allow, see the module docstring.

        Returns:
            int: Levels bought

        Pages:
            in: the homestead scene
            out: the homestead scene
        """
        conf = self.config.HomeTotem
        if not conf.Upgrade:
            # Where they stand is only of use for that, and the walk around one building takes minutes
            return 0
        record = TotemRecord(self.config)
        memory = PlaceMemory(self.config)
        # the spots of 1x1 buildings HomeBuild put down and nobody looked around yet
        spots = [(x, z) for x, z, side in memory.placed if side == 1 and (x, z) not in record.searched]
        for spot in spots:
            if len(record.found) >= len(totem_goods()):
                break
            logger.hr('Totem search', level=2)
            if self.totem_search(record, spot) is None:
                return 0
            record.searched.append(spot)
            record.save()
        stats = team_stats(self.config)
        reserve = conf.CoinReserve + self.shop_reserve()
        if self.totem_survey_due(record, reserve):
            self.totem_survey(record, dense=record.surveyed)
        done = 0
        for _ in range(20):
            steps = totem_steps(record.levels(), stats, conf.MaxCost)
            if not steps or turn_stopped(self.config):
                break
            step = steps[0]
            build = step.node.build_id
            x, z, level = record.found[build]
            logger.hr(f'Totem upgrade {step.node.desc} Lv{level}', level=2)
            read = self.totem_reach(record, build)
            if read is None:
                logger.warning(f'Totem {build} is not found at ({x}, {z})')
                break
            level = read[1]
            cost = parse_cost(OCR_TOTEM_COST.ocr_single_line(self.device.image))
            coins = OCR_TOTEM_COINS.ocr_single_line(self.device.image)
            if cost <= 0 or cost != step.coin_cost or coins - cost < reserve:
                logger.info(f'Upgrade costs {cost} of {coins} coins, keep {reserve}: stop')
                # Else the number that led here leads here again on every visit
                coins_seen(self.config, self.shop_balance(
                    lambda: OCR_TOTEM_COINS.ocr_single_line(self.device.image)), page='totem')
                record.found[build] = (x, z, level)
                record.save()
                self.totem_close()
                break
            new = self.totem_press(build, level, cost, coins)
            if new is None:
                self.totem_close()
                break
            logger.info(f'Totem {build} Lv{level} -> Lv{new} for {cost}')
            coins_spent(self.config, cost)
            record.found[build] = (x, z, new)
            record.save()
            done += 1
            self.totem_close()
        logger.attr('TotemLevels', done)
        return done

    def totem_scene(self):
        """
        Look for the totems HomeBuild placed and raise them, in the scene, when there is something to do.

        Returns:
            int: Levels bought
        """
        if not self.config.HomeTotem.Upgrade:
            return 0
        record = TotemRecord(self.config)
        memory = PlaceMemory(self.config)
        search = any(side == 1 and (x, z) not in record.searched for x, z, side in memory.placed)
        # a walk to a totem only when the coins buy its next level, the survey when they buy any
        reserve = self.config.HomeTotem.CoinReserve + self.shop_reserve()
        steps = totem_steps(record.levels(), team_stats(self.config), self.config.HomeTotem.MaxCost)
        coins = coins_shown(self.config.HomeCoin.Value)
        upgrade = bool(steps and coins - steps[0].coin_cost >= reserve) or self.totem_survey_due(record, reserve)
        if not search and not upgrade:
            return 0
        self.scene_enter()
        done = self.totem_upgrade()
        self.scene_leave()
        return done
