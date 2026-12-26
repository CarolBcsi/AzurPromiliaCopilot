"""
Why no star-link card flies: a catch rate of 0 %, and LostCards, the cards used up in a row without a catch over all
tasks of a game day. That is a wall against bugs and no limit of the player's: what one kibo may cost is up to
CardReserve, the throws of a catch and CatchCards of a special one. The longest such row in 335 throws of 12-20 to
12-26 was 8.
"""
from alasio.logger import logger

from module.base.server_day import server_day
from module.config.config_file import ConfigFile

# For KiboCatchUI.aim_zero_why
ZERO_TEXT = {
    '': '成功率 0%，没有扔卡 / Catch rate 0%, no card thrown',
    'hp': '成功率 0%（血量过高），没有扔卡 / Catch rate 0% (its HP is too high), no card thrown',
    'level': '成功率 0%（等级过高），没有扔卡 / Catch rate 0% (its level is too high), no card thrown',
}
LOST_IN_ROW = 20
LOST_TEXT = (f'连续 {LOST_IN_ROW} 张星结卡没有抓到奇波，今天不再扔卡，4:00 之后继续 / '
             f'{LOST_IN_ROW} star-link cards in a row without a catch, no more cards today, on again after 04:00')


class LostCards:
    """
    config/<config>.kibo_lost_cards.json: {'day', 'cards', 'special'}

    day: The game day of the numbers
    cards: Cards lost in a row at ordinary kibo and bosses
    special: The same at special kibo: a bad day of a farm does not cost the player one of those
    """
    def __init__(self, file, readonly=False):
        self.file = file
        self.readonly = readonly
        data = file.load() if not readonly and file.exists() else {}
        today = data.get('day') == server_day()
        self.cards = int(data.get('cards') or 0) if today else 0
        self.special = int(data.get('special') or 0) if today else 0

    @classmethod
    def for_config(cls, config):
        return cls(ConfigFile(config, 'kibo_lost_cards'), readonly=bool(getattr(config, 'is_template_config', False)))

    def is_over(self, special=False):
        """
        Returns:
            bool: If no card flies any more today. Asked before a kibo, not between two cards at one: the last one may
                take the row above the number
        """
        return (self.special if special else self.cards) >= LOST_IN_ROW

    def add(self, results, special=False):
        """
        Args:
            results (list[str]): Of the throws at one kibo in their order, as in KiboCatchUI.throws_log. A card that
                came back is none, one that was most likely a catch neither counts nor ends the row
        """
        name = 'special' if special else 'cards'
        before = count = getattr(self, name)
        for result in results:
            if result == 'caught':
                count = 0
            elif result in ('hit_failed', 'unknown'):
                count += 1
        if count == before:
            return
        setattr(self, name, count)
        if count >= LOST_IN_ROW > before:
            logger.warning(LOST_TEXT)
        if not self.readonly:
            self.file.save({'day': server_day(), 'cards': self.cards, 'special': self.special})
