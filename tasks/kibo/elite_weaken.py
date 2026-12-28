"""
A special kibo that is an elite of the open world. At full HP star-link shows 0 % 血量过高 (live 12-26), a card can
catch it below the mark on its HP bar only, 30 % for all of them. With KiboCatch.ShinyBossAction 'catch' it is hit down
to there first, then cards fly in the fight.

It is the one place that attacks a 异色 or 星彩 kibo met on the way, and elite_strike() is all of it: counted normal
attacks of the member on the field. No skill, no ultimate, no kibo, no counter, no auto battle: they go on hitting when
nobody looks.
Nobody knows how hard her team hits, so it is measured:
    three single strikes, her HP at rest after each. They begin the four of an attack anew, and the last one of the four
        hits hardest: 4.1 to 4.7 % of an elite where a single one took 0.6 to 1.1 % (兰香子 at Lv.90)
    four at a time as long as that ends well above the mark and its break is not near, one at a time from there on.
        What is tapped while a strike lasts is lost, so there are 0.6 s and a look between two of them
    none if a multiple of the hardest one so far could leave less than FLOOR
An act that takes more than was reckoned with is the last one.

Before each strike everything has to be as it should on that very picture: locked on, its special name over the bar
(read twice before the first one, the letters are looked at each time), its HP, the own kibo away, the same member on
the field, no plate of another kibo and no second enemy, and she near its place. After each tap on lock-on, that turns
the camera, the plates are looked for anew. One look alone ends nothing, what is not read is read again, and after HELD
seconds without a strike she leaves. Left alone it gets its HP back.

Its rage comes once, from the later of half its HP and about 60 s on, and lasts 25 to 45 s: 「FURY」 shows under the
bar, a strike takes next to nothing, lock-on is refused. She runs round its place until it is over. That did cost her 13
to 29 % of her own HP (12-26 and 12-27, 星彩蓝羽西格尼).

The icon of the card mark lies on the HP bar and hides where it ends. Whether it stands above the mark then only
star-link can tell: it gets one more strike each time that says 血量过高, EXTRAS at most.
"""
import math
import time
from dataclasses import dataclass, field

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GUIDE_CARD_CHECK
from tasks.combat.boss_catch import (
    boss_bar, boss_catch_hp_ratio, boss_name_is_special, boss_name_ocr, boss_name_says_special, is_boss_catchable,
    is_boss_name)
from tasks.combat.boss_name import BossLetters
from tasks.combat.controller import boss_break_ratio
from tasks.combat.enemy import enemy_bars
from tasks.combat.field import FIGHT_LOCKON, SPECIAL_KIBO_AGE, SPECIAL_KIBO_METRES
from tasks.combat.fury import is_fury
from tasks.kibo.shiny import plate_name
from tasks.kibo.special import OFF_COLOR, STAR_COLOR, special_kind
from tasks.kibo.special_record import ELITE_NEAR, SpecialPlaces, is_other
from tasks.kibo.special_way import SpecialWay
from tasks.map.control.waypoint import Waypoint

# A reading of the bar is off by up to that much, the strikes end so far below the mark
PAST = 0.005
# The icon of the mark hides the end of the bar from 2.4 % above it to 2.8 % below, all of that reads 2.8 % below:
# 环影猴 stood at 27.2 % for 45 s on 12-25 with 0 % at star-link, and at the same 27.2 % later with 51 %
HIDDEN, HIDDEN_TOP = (0.038, 0.020), 0.024
# So much of its HP is never put at risk
FLOOR = 0.08
# Strikes of one attack, how many single ones are measured before, and how far above the mark single ones begin
STRIKES, SINGLES, GENTLE = 4, 3, 0.15
# What nobody has measured yet is only tried at a bar as good as full
FIRST_HP = 0.9
# Times the hardest act so far that the next one is reckoned with, four strikes by the hardest single one until four
# were measured. A broken enemy takes 2.5 times as much
SAFE_ONE, SAFE_FOUR, SAFE_FIRST_FOUR, BROKEN = 4., 2., 12., 2.5
# Seconds a break counts from the last look that showed its bar empty, and the longest wait for its end
BREAK_SECONDS, BREAK_WAIT = 12., 45.
# Four strikes only with more than that on its break bar: a break in the middle makes the rest of them so much harder
STEADY = 0.25
# Seconds from one tap of an attack to the look before the next: a strike lasts longer than 0.22 s, that lost three of
# four taps (12-26 16:10)
TAP_PAUSE = 0.55
# Seconds until its HP is taken as at rest: the parts of a strike land within 0.5 to 1.3 s, and after so long a pause
# the next strike is the first of the four again. And the longest wait for that
SETTLE, SETTLE_LIMIT = 1.4, 4.
# Seconds the camera turns after a tap on lock-on, and between two of them
LOCK_TURN, LOCK_AGAIN = 1., 1.5
# Seconds of the whole fight, if the player set no time limit either
ELITE_SECONDS = 600.
# Its rage: seconds of it after which she leaves, seconds without the word that end it, how many of them
RAGE_MOST, RAGE_GONE, RAGES = 45., 0.6, 2
# Metres off its place on the way round, degrees she turns in or out for each metre of that, and at most
RAGE_METRES, RAGE_TURN, RAGE_TURNED = 14., 15., 80.
# (seconds, metres) that say something is in the way, and seconds of the other way round before she turns again
RAGE_STUCK, RAGE_SIDE = (1.5, 2.), 4.
# Her own HP at which she leaves then, and metres from its place from which she walks back after it
RAGE_OWN_HP, RAGE_BACK = 0.35, 8.
# Pictures of a fight that are kept, one of so many acts
SHOTS, SHOT_ACTS = 24, 4
# What holds a strike
RAGE, UNLOCKED = 'its rage', 'no lock-on'
# Seconds without a strike because something is not as it should be, with a plate in sight, and until she steps aside
HELD, HELD_PLATE, HELD_STEP = 40., 60., 2.5
# Looks in a row for what ends the fight
SURE = 3
# Seconds between two looks that take long, and how long one counts: name, plates, place
NAME_EVERY, PLATES_EVERY, MAP_EVERY = 10., 4., 7.
NAME_GOOD, PLATES_GOOD, MAP_GOOD, STATE_GOOD = 20., 10., 30., 8.
# The 「Lv.64」 left of its own HP bar reads as the level of a plate, in 108 of 177 looks at the plates in two fights
# with 环影猴 (12-26): middle of the icon that would belong to it, and px around that. The game draws it over all that
# stands there
OWN_LEVEL, OWN_LEVEL_OFF = (429, 48), (14, 8)
# Metres from its place at which she leaves, the group fights within 20 m
FIELD_METRES = 18.
# Acts in a row that took nothing before she gives up, and after how many she steps nearer
MISSES, MISSES_NEARER = 14, 2
# Weakenings of one try: it got its HP back above the mark while the cards flew. And strikes at a hidden end of its bar
ROUNDS, EXTRAS = 2, 5
# Star-links in a row that used no card up, and those that read 0 % below the mark
IDLE, ZEROS = 8, 2


class EliteHits:
    """
    What the strikes took, as shares of its HP, and how many the next act may have
    """

    def __init__(self, mark):
        """
        Args:
            mark (float): Share of its HP below which a card can catch it
        """
        self.mark = mark
        self.end = mark - PAST
        self.gentle = mark + GENTLE
        self.most = {1: 0., STRIKES: 0.}
        self.singles = 0
        # What the act allowed last may take
        self.reckoned = 0.

    def __str__(self):
        return f'{self.most[1]:.1%} by one, {self.most[STRIKES]:.1%} by an act of more'

    def is_hidden(self, hp):
        """
        Returns:
            bool: If the icon of the mark hides where the bar ends
        """
        return self.mark - HIDDEN[0] < hp < self.mark - HIDDEN[1]

    def took(self, before, after):
        """
        Returns:
            float: What an act took at least, by the HP read before and after it
        """
        if self.is_hidden(after):
            after = max(after, min(before, self.mark + HIDDEN_TOP))
        return before - after

    def allowed(self, hp, broken=False, above=False, steady=True):
        """
        Args:
            hp (float): Its HP now
            broken (bool): If it is broken or may be
            above (bool): If star-link said that its HP is above the mark, whatever is read
            steady (bool): If its break is not near

        Returns:
            int: Strikes of the next act. 0 at the mark, or if one may take too much
        """
        if hp <= self.end and not above:
            return 0
        if not self.singles:
            self.reckoned = hp - FLOOR
            return int(hp >= FIRST_HP)
        one, four = self.most[1], self.most[STRIKES]
        self.reckoned = max(four * SAFE_FOUR, one * STRIKES * 2) if four else one * SAFE_FIRST_FOUR
        if hp > self.gentle and self.singles >= SINGLES and steady and not broken and hp - self.reckoned >= FLOOR:
            return STRIKES
        self.reckoned = one * SAFE_ONE * (BROKEN if broken else 1.)
        return int(hp - self.reckoned >= FLOOR)

    def add(self, strikes, took, broken=False):
        """
        Args:
            took (float): What an act took, 0 or less if it hit nothing
            broken (bool): As allowed() was asked

        Returns:
            bool: If that was no more than reckoned with
        """
        # If it was not broken after all, SAFE_ONE is still more than that
        self.most[strikes] = max(self.most[strikes], took / (BROKEN if broken else 1.))
        self.singles += strikes == 1 and took > PAST / 2
        return took <= self.reckoned


@dataclass
class EliteFight:
    """What was read in a fight with a special elite, and when"""
    hits: EliteHits
    # Slot of the member that strikes
    slot: int = None
    # Its HP on the picture of the last look, None if something is not as it should be
    hp: float = None
    # If star-link said 血量过高 at a hidden end of the bar and no strike came after that, and how often
    above: bool = False
    extras: int = 0
    # Readings of its name, below 0 for those of another one, and the letters of the name read
    named: int = 0
    letters: BossLetters = None
    plates: list = field(default_factory=list)
    # Names of special kibo on plates
    others: list = field(default_factory=list)
    # Looks in a row
    low: int = 0
    far: int = 0
    # time.time() of the last look at each, and when it was as it should be
    read_at: float = 0.
    named_at: float = 0.
    plates_at: float = 0.
    map_at: float = 0.
    placed_at: float = 0.
    away_at: float = 0.
    member_at: float = 0.
    broken_at: float = 0.
    # The whole fight, how often its rage came, acts, pictures kept
    limit: Timer = field(default_factory=lambda: Timer(ELITE_SECONDS).start())
    begun: float = field(default_factory=lambda: time.time())
    rages: int = 0
    acts: int = 0
    shots: int = 0
    # If strikes are to come, not cards: they need lock-on
    striking: bool = True
    # If its break bar is read and its break not near
    steady: bool = False
    # Its break bar as it was read last, and what held a strike last
    toughness: float = None
    why: str = ''


class EliteWeaken(SpecialWay):
    # EliteFight of this try
    _elite = None
    # Name of the boss a task went to and wants weakened, whatever is set for those met on the way
    _elite_ordered = ''

    def special_boss(self, sight, name):
        """
        A boss a task goes to is a special one, and the task has ShinyBossAction 'catch'.

        Args:
            sight (SpecialSight): Its place
            name (str): Read over its HP bar

        Returns:
            str: As special_run()

        Pages:
            in: page_main
            out: page_main, on foot
        """
        self._elite_ordered = name
        try:
            result = self.special_run(sight)
        finally:
            self._elite_ordered = ''
        if result not in ('caught', 'gone'):
            # Its marker shows again after this: that is no second try, the player's limits are for one
            self.special_leave(sight)
        return result

    def is_elite_ordered(self, kind):
        """
        Args:
            kind (str): Kind of the special kibo she stands before

        Returns:
            bool: If it is the boss of the task
        """
        return bool(kind) and kind == special_kind(self._elite_ordered) and self.is_special_elite()

    def is_elite_weaken_chosen(self, kind):
        """
        Args:
            kind (str): Kind of the special kibo, '' if it could not be told

        Returns:
            bool: If the player wants an elite of this kind hit first, and its name can tell all through the fight that
                it is this one: that of a 闪光 one is the ordinary name. The choice is the one for bosses, whatever
                task meets it
        """
        action = self.config.cross_get('KiboCatch', 'KiboCatch', 'ShinyBossAction', default='abort')
        return (action == 'catch' or self.is_elite_ordered(kind)) and kind in (OFF_COLOR, STAR_COLOR)

    def is_elite_weakened(self, kind):
        """
        Args:
            kind (str): Kind of the special kibo at which star-link showed 0 %

        Returns:
            bool: If it is hit first: it is an elite, 血量过高 stood there, and it has one HP bar. With several the mark
                is on the last one
        """
        elite = self._special_elite
        return self.is_elite_weaken_chosen(kind) and self.is_special_elite() and self._special_zero_why == 'hp' \
            and is_boss_catchable(elite) and len(elite.hp_bars) < 2 and self.is_elite_alone(kind)

    def is_elite_alone(self, kind):
        """
        In the fight the game hides the markers, and a plate is only seen when the camera looks there.

        Returns:
            bool: If no other special kibo is known within SPECIAL_KIBO_METRES: none on the screen before, in the
                record, or on the big map
        """
        from module.config.config_file import ConfigFile
        from tasks.stroll.census import Census
        elite = self._special_elite
        place = elite.position

        def beside(x, z, same):
            away = math.dist((x, z), place)
            return away <= SPECIAL_KIBO_METRES and not (same and away <= ELITE_NEAR)

        others = [f'{row["kind"] or "special"} of the record' for row in SpecialPlaces.for_config(self.config).places
                  if row['plane'] == elite.plane_id and SpecialPlaces.key(row) != self._special_row
                  and beside(row['x'], row['z'], not is_other(row, elite.pet, kind))]
        others += [f'{row[0]} of the big map' for row in Census(ConfigFile(self.config, 'census')).rows(
                       elite.plane_id, since=time.time() - SPECIAL_KIBO_AGE)
                   if row[0] in ('special_kibo', 'rare_kibo') and beside(row[1], row[2], row[0] == 'special_kibo')]
        if self._special_most > 1:
            others.append(f'{self._special_most} markers at one time')
        if self.rare_near() is not None:
            others.append('珍迹 kibo seen')
        if others:
            logger.warning(f'Special elite: not hit, another special kibo may be near: {others}')
        return not others

    def elite_weaken(self):
        """
        Hit it down to its card mark and throw cards then.

        Returns:
            str: As special_catch(), also 'hard' if a strike may kill it, 'no_bar' if its HP bar went away in the fight,
                'unsure' if something else was not as it should be

        Pages:
            in: page_main, on foot, outside its alarm
            out: page_main
        """
        mark = boss_catch_hp_ratio(self._special_elite)
        logger.hr(f'Special elite: down to {mark:.0%} of its HP', level=2)
        self.special_step('elite weaken')
        self._elite = EliteFight(EliteHits(mark), slot=self.team_active_slot())
        result = 'unsure'
        try:
            if self._elite.slot is None or not self.special_follower_sure() or not self.elite_begin():
                return result
            rounds = 0
            while rounds < ROUNDS:
                result = self.elite_strikes()
                if result != 'mark':
                    return result
                result = self.elite_cards()
                if result != 'above':
                    return result
                if not self._elite.above:
                    logger.info(f'Special elite: above its mark again, at {self._elite.hp:.1%}')
                    # At the edge of the icon one look reads 27.2 % and the next one 32.5
                    if self._elite.hp > mark + HIDDEN_TOP + PAST * 2:
                        rounds, self._elite.extras = rounds + 1, 0
                elif self._elite.extras < EXTRAS:
                    self._elite.extras += 1
                    logger.info(f'Special elite: too much HP by star-link, extra strike {self._elite.extras}')
                else:
                    result = 'zero'
                    return result
            result = 'unsure'
            return result
        finally:
            fight = self._elite
            logger.attr('EliteWeaken', f'{result}, {time.time() - fight.begun:.0f} s, {fight.acts} acts, '
                                       f'{fight.hits.singles} single strikes, at most {fight.hits}, '
                                       f'rages {fight.rages}, {self.elite_state()}, held last by {fight.why!r}')
            self.elite_shot(result, last=True)
            if self.is_special_hidden() and result != 'caught':
                self.special_withdraw()

    def elite_begin(self):
        """
        Up to it until it attacks: its HP bar shows then.

        Returns:
            bool: If it does
        """
        for metres in (8., 5.):
            self.elite_goto(metres, timeout=20)
            self.ensure_on_foot()
            self.special_turn()
            for _ in self.loop(timeout=10, skip_first=False):
                if boss_bar(self.device.image) is not None:
                    self.elite_shot('begin')
                    return True
        logger.warning('Special elite: no fight began')
        return False

    def elite_goto(self, metres, timeout):
        # The ways to a special kibo end outside the alarm of an elite
        way, self._special_way = self._special_way, False
        try:
            self.goto(Waypoint(self._special_elite.position, threshold=metres, timeout=timeout))
        finally:
            self._special_way = way
            # The camera looks elsewhere now
            self._elite.plates_at = 0.

    def elite_state(self):
        """
        Returns:
            str: Both HP on the picture of now, for the log
        """
        bar = boss_bar(self.device.image)
        hp = 'unread' if bar is None or bar.last is None else f'{bar.last:.1%}'
        own = f'{self.hp_ratio():.0%}' if self.is_hp_bar() else 'unread'
        tough = 'unread' if self._elite.toughness is None else f'{self._elite.toughness:.0%}'
        return f'its HP {hp}, break bar {tough}, own HP {own}, member {self._elite.slot}'

    def elite_shot(self, what, last=False):
        """
        A masked picture for whoever wants to know later what happened. The last one always.
        """
        fight = self._elite
        if fight.shots < SHOTS or last:
            fight.shots += 1
            self.special_frame(f'elite_{what}')

    """
    Looks
    """

    def is_elite_name(self, text):
        """
        Args:
            text (str): Read over the HP bar

        Returns:
            bool | None: If it is this one: a special word and its name. None if that can not be told
        """
        elite = self._special_elite
        if boss_name_says_special(text):
            return any(name and name in text for name in (elite.cn, elite.jp)) or None
        # Its plain name is another one, and any other name too. Letters in front of a name may be a misread word
        return False if is_boss_name(text) and not boss_name_is_special(text, boss=elite) else None

    def elite_look_name(self):
        fight, image = self._elite, self.device.image
        fight.read_at = time.time()
        text = boss_name_ocr(image)
        good = self.is_elite_name(text)
        logger.attr('EliteName', f'{text!r}, {good}')
        if good:
            fight.named, fight.named_at, fight.letters = max(fight.named, 0) + 1, fight.read_at, BossLetters(image)
        elif good is False:
            fight.named = min(fight.named, 0) - 1

    def is_elite_level(self, plate):
        """
        Returns:
            bool: If this is no plate but the level beside its own HP bar: a 「Lv.」 alone, in that place, the bar shows
        """
        return plate.level and boss_bar(self.device.image) is not None and all(
            abs(at - own) <= off for at, own, off in zip(plate.icon, OWN_LEVEL, OWN_LEVEL_OFF))

    def elite_look_plates(self):
        fight, before = self._elite, self._elite.plates
        fight.plates = [plate for plate in self.field_plates_shown() if not self.is_elite_level(plate)]
        fight.plates_at = time.time()
        if not fight.plates or before:
            return
        for plate in fight.plates[:SURE]:
            name = plate_name(self.device.image, plate)
            logger.info(f'Special elite: {plate}, name {name!r}, no strike while it shows')
            if boss_name_says_special(name):
                fight.others.append(name)

    def elite_look_place(self):
        fight = self._elite
        fight.map_at = time.time()
        self.minimap.update(self.device.image, rotation=False)
        if self.minimap.position is not None:
            fight.placed_at = fight.map_at
            fight.far = fight.far + 1 if self.special_metres() > FIELD_METRES else 0

    def elite_look_long(self, due=False):
        """
        What takes 0.5 to 3 s: its name, the plates, the place, all on the picture of now.

        Args:
            due (bool): While a strike lands there is time for it: all that is due soon

        Returns:
            bool: If there was one, the picture is old then
        """
        fight, now, early = self._elite, time.time(), 0.5 if due else 1.
        looked = False
        if boss_bar(self.device.image) is not None:
            same = fight.named >= 2 and fight.letters.same(self.device.image)
            if now - fight.read_at >= (early * NAME_EVERY if same else 0.5):
                self.elite_look_name()
                looked = True
        if not self.is_in_main():
            return looked
        if now - fight.plates_at >= (1. if fight.plates or due else PLATES_EVERY):
            self.elite_look_plates()
            looked = True
        if now - fight.map_at >= (1. if fight.far or self.minimap.position is None else early * MAP_EVERY):
            self.elite_look_place()
            looked = True
        return looked

    def elite_look(self, slow=True):
        """
        Args:
            slow (bool): With the looks that take long, those that are due

        Returns:
            str: What is not as it should be for a strike or a card on a new picture, '' if nothing. `hp` is that of
                this picture then
        """
        self.device.screenshot()
        if slow and not is_fury(self.device.image) and self.elite_look_long():
            self.device.screenshot()
        fight, now, image = self._elite, time.time(), self.device.image
        fight.hp = None
        if not self.is_in_main() or self.is_starlink_open():
            return 'no HUD'
        fight.low = fight.low + 1 if self.elite_tired() else 0
        if fight.low:
            return 'her HP is low'
        if is_fury(image):
            return RAGE
        if self.is_picture_late():
            # Its HP is that of seconds ago, and so is who stands beside it
            return 'the picture is late'
        bar = boss_bar(image)
        if bar is None:
            return 'no HP bar'
        if fight.striking and not self.is_field_locked_on(image):
            return UNLOCKED
        if fight.named < 2 or now - fight.named_at > NAME_GOOD or not fight.letters.same(image):
            return 'its name is not read'
        if fight.far or now - fight.placed_at > MAP_GOOD:
            return 'far from its place, or the place is not read'
        follower = self.follower_state()
        if follower == 'away':
            fight.away_at = now
        if follower == 'out' or now - fight.away_at > STATE_GOOD:
            return 'the own kibo is not away'
        slot = self.team_active_slot()
        if slot == fight.slot:
            fight.member_at = now
        if slot not in (None, fight.slot) or now - fight.member_at > STATE_GOOD:
            return 'another member is on the field'
        if self.is_auto_fighting():
            return 'auto battle'
        if fight.plates or now - fight.plates_at > PLATES_GOOD:
            return 'another kibo is in sight'
        # The bar at the top is its own
        if any(other.y > 60 or not 425 <= other.x <= 850 for other in enemy_bars(image, near=True)):
            return 'another enemy is in the fight'
        if bar.lives != 1 or bar.shield or bar.last is None:
            return f'its HP is not read, {bar}'
        fight.hp = bar.last
        return ''

    def elite_tired(self):
        from tasks.kibo.special_catch import ESCAPE_HP
        return self.is_hp_bar() and self.hp_ratio() < ESCAPE_HP

    def elite_over(self):
        """
        Returns:
            str: What ends the fight, seen SURE times in a row: a result of special_catch() or 'unsure', else ''
        """
        fight = self._elite
        if fight.low >= SURE:
            return 'weak'
        if fight.named <= -SURE or fight.far >= SURE or fight.others:
            logger.warning(f'Special elite: left, readings of its name {fight.named}, far {fight.far}, '
                           f'special kibo beside it {fight.others}')
            return 'unsure'
        if fight.limit.reached() or self._special_limit is not None and self._special_limit.reached():
            logger.warning('Special elite: left, no time is left')
            return 'left'
        # A stop of the scheduler or the daily reset, if the player set no limit
        return self.special_unlimited_end(0)

    def elite_wait(self):
        """
        Until everything is as it should be. She puts right what can be, and steps aside from a plate.

        Returns:
            str: '' if it is, else what ends the fight
        """
        held, step, why = Timer(HELD).start(), Timer(HELD_STEP).start(), None
        plates, locks = Timer(HELD_PLATE).start(), Timer(LOCK_AGAIN)
        while True:
            now = self.elite_look()
            if over := self.elite_over():
                return over
            if not now:
                return ''
            if now != why:
                logger.info(f'Special elite: no {"strike" if self._elite.striking else "card"}, {now}')
                self._elite.why = why = now
            if why == 'no HUD' and self.handle_fight_guide():
                held.reset()
                plates.reset()
                continue
            if why == RAGE:
                if over := self.elite_rage():
                    return over
                held.reset()
                plates.reset()
                continue
            if held.reached() and not self._elite.plates or plates.reached():
                return 'no_bar' if why == 'no HP bar' and self._elite.hits.singles else 'unsure'
            if why == UNLOCKED and locks.reached_and_reset():
                self.elite_lock()
            elif why == 'the own kibo is not away':
                self.special_follower_away()
            elif why == 'no HUD' and self.is_starlink_open():
                self.handle_starlink_exit()
            elif self._elite.far and self.is_in_main():
                logger.info(f'Special elite: back to its place from {self.minimap.position}')
                self.elite_goto(6., timeout=8)
            if step.reached_and_reset() and self.is_in_main():
                self.elite_step()

    def elite_step(self):
        """
        Locked on she walks round it: the camera turns away from what stands behind it. Without a plate it is a step
        back only, a touch that keeps auto battle off.
        """
        self.elite_lock()
        if self._elite.plates:
            self.joystick_hold(dx=80, dy=-15, duration=0.6)
        else:
            self.joystick_hold(dx=0, dy=40, duration=0.1)
        self.device.stuck_record_clear()

    def elite_lock(self):
        """
        Lock-on if it is off. That turns the camera: no strike before the plates were looked for in the new view.
        """
        if self.is_field_locked_on():
            return
        self.field_tap(FIGHT_LOCKON)
        for _ in self.loop(timeout=LOCK_TURN):
            pass
        self._elite.plates_at = 0.

    """
    Its rage
    """

    def elite_rage_way(self, side):
        """
        Args:
            side (int): 1 or -1, which way round

        Returns:
            float | None: Bearing round its place, RAGE_METRES off: out near it, in far from it. None if she is not
                found on the map
        """
        here, place = self.minimap.position, self._special_elite.position
        if here is None:
            return None
        out = math.degrees(math.atan2(here[0] - place[0], here[1] - place[1]))
        turn = (math.dist(here, place) - RAGE_METRES) * RAGE_TURN
        return (out + side * (90 + max(-RAGE_TURNED, min(RAGE_TURNED, turn)))) % 360

    def elite_rage(self):
        """
        Round its place until 「FURY」 is gone, without a stop: what it throws comes down where she was a second before.

        Returns:
            str: What ends the fight, '' if it goes on
        """
        fight, since = self._elite, time.time()
        fight.rages += 1
        logger.info(f'Special elite: 「FURY」 {fight.rages}, {since - fight.begun:.0f} s into the fight, '
                    f'{self.elite_state()}')
        self.elite_shot('rage')
        # What star-link said before it is old, and its name is read anew after it
        fight.above, fight.named, fight.plates_at = False, 0, 0.
        gone, turned, side, low, over = Timer(RAGE_GONE), Timer(RAGE_SIDE), 1, 0, 'left'
        steps, way = [], (self.joystick.camera + 90) % 360
        try:
            for _ in self.loop(timeout=RAGE_MOST, skip_first=False):
                if fight.rages > RAGES:
                    break
                if self.appear(GUIDE_CARD_CHECK):
                    # It explains what comes now, and hides the word: the rage is not over
                    self.joystick.release()
                    self.handle_fight_guide()
                    gone.clear()
                    steps = []
                    continue
                image, now = self.device.image, time.time()
                if is_fury(image):
                    gone.clear()
                elif not gone.started():
                    gone.start()
                elif gone.reached():
                    over = ''
                    break
                if self.is_hp_bar():
                    low = low + 1 if self.hp_ratio() < RAGE_OWN_HP else 0
                if low >= SURE:
                    over = 'weak'
                    break
                if end := self.elite_over():
                    over = end
                    break
                if not self.is_in_main():
                    continue
                camera = getattr(self.minimap.update(image, rotation=False), 'camera', None)
                if camera is not None:
                    self.joystick.camera = camera
                here = self.minimap.position
                if here is not None:
                    steps = [row for row in steps if now - row[0] <= RAGE_SIDE] + [(now, here)]
                    old = [at for at_time, at in steps if now - at_time >= RAGE_STUCK[0]]
                    if old and math.dist(old[-1], here) < RAGE_STUCK[1] and (
                            not turned.started() or turned.reached()):
                        # A rock, or a ring of lightning that holds her: back where she came from
                        side, steps = -side, []
                        turned.reset()
                        self.joystick.dash()
                way = way if here is None else self.elite_rage_way(side)
                self.joystick.steer(way, run=True)
        finally:
            self.joystick.release()
            self.device.stuck_record_clear()
        logger.info(f'Special elite: 「FURY」 {f"ends it, {over}" if over else "is over"} after '
                    f'{time.time() - since:.0f} s, {self.elite_state()}')
        self.elite_shot('rage_end')
        if not over and self.special_metres() > RAGE_BACK:
            self.elite_goto(6., timeout=8)
        return over

    """
    Strikes
    """

    def elite_rest(self, strikes=0):
        """
        Args:
            strikes (int): Those that are landing. The long looks are made meanwhile

        Returns:
            float | None: Its HP once two looks agree, None if it does not come to rest
        """
        landed, before = Timer(SETTLE if strikes else 0.).start(), None
        if strikes:
            self.device.screenshot()
            if not is_fury(self.device.image):
                self.elite_look_long(due=True)
        for _ in self.loop(timeout=SETTLE_LIMIT):
            bar = boss_bar(self.device.image)
            # Late pictures agree on the HP from before the strike
            hp = None if bar is None or self.is_picture_late() else bar.last
            if strikes and is_fury(self.device.image):
                # Not a moment longer where it is aimed at. Its HP is read again after it
                return hp
            if hp is not None and before is not None and abs(hp - before) <= PAST and landed.reached():
                return hp
            before = hp
        return None

    def is_elite_broken(self, hp):
        """
        Returns:
            bool: If its break bar is empty, was so a moment ago, or is not read. `steady` if a break is not near
        """
        ratio, now = boss_break_ratio(self.device.image, boss_hp=hp), time.time()
        self._elite.toughness, self._elite.steady = ratio, ratio is not None and ratio > STEADY
        if ratio is not None and ratio <= 0.1:
            self._elite.broken_at = now
        return ratio is None or now - self._elite.broken_at <= BREAK_SECONDS

    def elite_strike(self, strikes):
        """
        The only attack on a special elite. Between two strikes of an act is a look: it ends as soon as something is not
        as it should be. Nothing else is pressed until its HP is at rest.

        Args:
            strikes (int): Of EliteHits.allowed()

        Returns:
            tuple[int, float | None]: Strikes made, and its HP after them
        """
        fight, before, made = self._elite, self._elite.hp, 0
        fight.above = False
        while True:
            self.field_attack(taps=1)
            made += 1
            if made >= strikes:
                break
            for _ in self.loop(timeout=TAP_PAUSE):
                pass
            if why := self.elite_look(slow=False):
                fight.why = why
                logger.info(f'Special elite: {made} of {strikes} strikes, {why}')
                break
            if self.is_elite_broken(fight.hp) or not fight.steady or fight.hp <= fight.hits.gentle \
                    or fight.hits.took(before, fight.hp) > fight.hits.reckoned:
                break
        fight.acts += 1
        return made, self.elite_rest(made)

    def elite_strikes(self):
        """
        Returns:
            str: 'mark' once its HP is below the card mark, else what ended the fight
        """
        fight, misses, breaks = self._elite, 0, Timer(BREAK_WAIT)
        hits, fight.striking = fight.hits, True
        # (strikes, HP before, broken) of an act whose HP after it was not read
        act = None
        while True:
            if over := self.elite_wait():
                return over
            hp = fight.hp
            if act is not None:
                if hits.took(act[1], hp) > hits.reckoned:
                    # One look may be wrong, two that agree are not
                    hp = self.elite_rest()
                if hp is None or not hits.add(act[0], hits.took(act[1], hp), act[2]):
                    return self.elite_hard(act, hp)
                act = None
            if hp <= hits.end and not fight.above:
                if (self.elite_rest() or 1.) <= hits.end:
                    logger.info(f'Special elite: at {hp:.1%} of its HP, strikes took at most {hits}, '
                                f'{self.elite_state()}')
                    self.elite_shot('mark')
                    return 'mark'
                continue
            broken = self.is_elite_broken(hp)
            strikes = hits.allowed(hp, broken=broken, above=fight.above, steady=fight.steady)
            waited = breaks.started() and breaks.reached()
            if not strikes and broken and not waited and hits.allowed(hp, above=fight.above):
                # Over in some seconds
                if not breaks.started():
                    breaks.start()
                self.elite_step()
                continue
            if not strikes:
                logger.warning(f'Special elite: at {hp:.1%} one more strike may take too much, at most {hits}')
                return 'hard'
            breaks.clear()
            made, after = self.elite_strike(strikes)
            strikes = 1 if made == 1 else STRIKES
            if after is None:
                logger.info(f'Special elite: {hp:.1%} to unread, {made} strikes, {self.elite_state()}')
                act = strikes, hp, broken
                continue
            logger.info(f'Special elite: {hp:.1%} to {after:.1%}, {made} strikes{", broken" * broken}, '
                        f'{self.elite_state()}')
            if fight.acts % SHOT_ACTS == 1:
                self.elite_shot('act')
            took = hits.took(hp, after)
            if not hits.add(strikes, took, broken):
                return self.elite_hard((strikes, hp), after)
            misses = 0 if took > PAST / 2 else misses + 1
            if misses >= MISSES:
                logger.warning('Special elite: no strike reaches it')
                return 'unsure'
            if misses >= MISSES_NEARER:
                self.joystick_hold(dx=0, dy=-80, duration=0.6)

    def elite_hard(self, act, hp):
        """
        An act took more than was reckoned with.

        Returns:
            str: 'mark' if that was enough all the same, else 'hard'
        """
        logger.warning(f'Special elite: {act[0]} strikes took it from {act[1]:.1%} to '
                       f'{"unread" if hp is None else f"{hp:.1%}"}, reckoned with {self._elite.hits.reckoned:.1%}')
        return 'mark' if hp is not None and hp <= self._elite.hits.end else 'hard'

    """
    Cards
    """

    def elite_cards(self):
        """
        Star-link in the fight, one card a time. Before each one everything has to be as before a strike: the lock goes
        to what stands under the crosshair.

        Returns:
            str: 'caught', 'above' if its HP is above the mark again, else what ended the fight
        """
        from tasks.kibo.special_catch import CARD_ORDER
        group, hits, self._elite.striking = self.config.SpecialKibo, self._elite.hits, False
        cards = idle = zeros = 0
        while True:
            if over := self.elite_wait():
                return over
            if self._elite.hp > hits.end + PAST and (self.elite_rest() or 0.) > hits.end + PAST:
                return 'above'
            self.elite_face()
            # Not by special_aim(): that waits for its marker or its plate over the crosshair, in this fight neither
            # shows. No card at 0 % or at a rate that is not read
            result = self.catch(card=CARD_ORDER[group.Card], reserve=group.CardReserve, throws=1, boss=True,
                                stop_on_escape=True, step_up=False, keep_room=False)
            used = sum(row.get('result') != 'miss_refunded' for row in self.throws_log)
            cards, idle = cards + used, 0 if used else idle + 1
            zeros = zeros + 1 if result == 'zero_rate' else 0
            logger.attr('EliteCard', f'{result}, {self.throws_log}, {cards} cards, {self.elite_state()}')
            self.elite_shot('card')
            if zeros and self.aim_zero_why == 'hp' and hits.is_hidden(self._elite.hp):
                self._elite.above = True
                return 'above'
            if result == 'caught' and (self.is_special_caught() or self.caught_kibo is None):
                return 'caught'
            if result in ('no_card', 'box_full'):
                return result
            if zeros >= ZEROS:
                return 'zero'
            if 0 < group.CatchCards <= cards:
                return 'limit'
            if idle >= IDLE:
                return 'left'

    def elite_face(self):
        """The camera on it, locked on"""
        self.elite_lock()
        for _ in self.loop(timeout=1.5):
            if self.is_field_locked_on():
                break
