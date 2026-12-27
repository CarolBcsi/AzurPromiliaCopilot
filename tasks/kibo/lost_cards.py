"""
Why no star-link card flies: a catch rate of 0 %, and LostCards, the cards used up in a row without a catch over all
tasks of a game day. That is a wall against bugs and no limit of the player's: what one kibo may cost is up to
CardReserve, the throws of a catch and CatchCards of a special one. The longest such row in 335 throws of 12-20 to
12-26 was 8. And BossCards, the cards of a day for the world bosses KiboCollect goes to.
"""
from alasio.logger import logger

from module.base.server_day import server_day
from module.config.config_file import ConfigFile

# For KiboCatchUI.aim_zero_why
ZERO_TEXT = {
    '': ('成功率 0%，没有扔卡', 'Catch rate 0%, no card thrown', '捕獲率 0% のため、カードを投げていません'),
    'hp': ('成功率 0%（血量过高），没有扔卡', 'Catch rate 0% (its HP is too high), no card thrown',
           '捕獲率 0%（HP が高すぎます）のため、カードを投げていません'),
    'level': ('成功率 0%（等级过高），没有扔卡', 'Catch rate 0% (its level is too high), no card thrown',
              '捕獲率 0%（レベルが高すぎます）のため、カードを投げていません'),
}
# The cards of a row end the day when both hold: their number, and the catches that their rates promised. With the
# number alone bad luck ended 82 % of the days at a first rate of 5 % and 40 % at 8 % (150 cards a day, simulated). With
# 4 catches it was 12 %, with 6 of them 1 %: 72 and 48 cards then
LOST_IN_ROW = 20  # SpecialKibo.LostCards, the default
LOST_CATCHES = 6.
# So many end it whatever the rates say: they may be read far too low
LOST_MOST = 100
# For a card at a rate that could not be read: a reading that is broken runs into the wall too
UNREAD_CHANCE = 0.2


def lost_limit(config) -> int:
    """
    Returns:
        int: SpecialKibo.LostCards, 0 for no end
    """
    return getattr(getattr(config, 'SpecialKibo', None), 'LostCards', LOST_IN_ROW)


def is_catch_over(config):
    """
    Returns:
        bool: If no ordinary kibo and no boss gets a card any more today, a boss is only beaten then
    """
    lost = LostCards.for_config(config)
    if lost.is_over():
        cards, _ = lost.rows['cards']
        logger.warning(f'连续 {cards} 张星结卡没有抓到奇波，今天不再扔卡，04:00 之后继续'
                       f'（设置：特殊奇波 → 连续多少张没抓到就停） / {cards} star-link cards in a row without a catch, '
                       f'no more cards today, on again after 04:00 (setting: Special Kibo > Stop after so many cards '
                       f'without a catch)')
        return True
    return False


class LostCards:
    """
    config/<config>.kibo_lost_cards.json: {'day', 'cards', 'special'}

    day: The game day of the rows
    cards: Of the cards lost in a row at ordinary kibo and bosses: [how many, the sum of their rates (1.0 for 100 %)]
    special: The same at special kibo: a bad day of a farm does not cost the player one of those
    """
    def __init__(self, file, readonly=False, limit=LOST_IN_ROW):
        self.file = file
        self.readonly = readonly
        self.limit = limit
        data = file.load() if not readonly and file.exists() else {}
        today = data.get('day') == server_day()
        self.rows = {name: tuple(data.get(name) or (0, 0.)) if today else (0, 0.) for name in ('cards', 'special')}
        # Before the kibo that add() is told of
        self._before = dict(self.rows)

    @classmethod
    def for_config(cls, config):
        return cls(ConfigFile(config, 'kibo_lost_cards'), readonly=bool(getattr(config, 'is_template_config', False)),
                   limit=lost_limit(config))

    def is_over(self, special=False):
        """
        Returns:
            bool: If no card flies any more today. Asked before a kibo, not between two cards at one: the last one may
                take the row above the number
        """
        cards, chance = self.rows['special' if special else 'cards']
        if not self.limit:
            return False
        return cards >= LOST_MOST or cards >= self.limit and chance >= LOST_CATCHES

    def add(self, throws, special=False):
        """
        Args:
            throws (list[dict]): All throws at this kibo so far in their order, KiboCatchUI.throws_log: told again
                after each card, its 'result' is 'unknown' in the air. A card that came back is none, one that was
                most likely a catch neither counts nor ends the row
        """
        name = 'special' if special else 'cards'
        cards, chance = self._before[name]
        for throw in throws:
            if throw['result'] == 'caught':
                cards, chance = 0, 0.
            elif throw['result'] in ('hit_failed', 'unknown'):
                cards += 1
                chance = round(chance + (throw.get('rate') or 100 * UNREAD_CHANCE) / 100, 3)
        if (cards, chance) == self.rows[name]:
            return
        self.rows[name] = cards, chance
        if not self.readonly:
            self.file.save({'day': server_day(), **self.rows})


class BossCards:
    """
    config/<config>.kibo_boss_cards.json: {'day', 'cards'}, the cards used up at world bosses for KiboCollect on a game
    day, all bosses together. Cards at a special kibo are none of them: CatchCards is their limit.
    """
    def __init__(self, file, readonly=False, limit=0):
        """
        Args:
            limit (int): KiboCollect.BossCards, 0 for none
        """
        self.file = file
        self.readonly = readonly
        self.limit = limit
        data = file.load() if not readonly and file.exists() else {}
        self.day = data.get('day')
        self.cards = self._before = int(data.get('cards') or 0)
        self._today()

    @classmethod
    def for_config(cls, config):
        return cls(ConfigFile(config, 'kibo_boss_cards'), readonly=bool(getattr(config, 'is_template_config', False)),
                   limit=config.cross_get('KiboCollect', 'KiboCollect', 'BossCards', default=10))

    def _today(self):
        if self.day != server_day():
            self.day, self.cards = server_day(), 0

    def left(self):
        """
        Returns:
            int | None: Cards that may still be used up today, None without a limit
        """
        self._today()
        return max(self.limit - self.cards, 0) if self.limit else None

    def begin(self):
        """
        A new KiboCatchUI.throws_log begins
        """
        self._today()
        self._before = self.cards

    def slipped(self):
        """
        A card that flew without a throw in the log
        """
        self._today()
        self._before += 1
        self._set(self.cards + 1)

    def add(self, throws):
        """
        Args:
            throws (list[dict]): As for LostCards.add(). Whatever is not known to have come back is used up, also a card
                nothing told the end of
        """
        self._set(self._before + sum(throw['result'] != 'miss_refunded' for throw in throws))

    def _set(self, cards):
        if cards == self.cards:
            return
        self.cards = cards
        if not self.readonly:
            self.file.save({'day': self.day, 'cards': cards})
