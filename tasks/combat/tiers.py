"""
Difficulties that were lost, so that a fight the team cannot win is not tried again every day (日常委托, 往厄残影,
危机讨伐). config/<config>.tiers.json: {"tiers": {key: {"tier", "losses", "result", "strength", "by", "day"}}}.

- lost (the enemy won): that difficulty and those above it wait until the team is stronger, or RETRY_DAYS.
- stalled (left without damage for a while, nobody won): they wait for the rest of the game day only, the cause may be
  the fight and not the team.
A win at the difficulty forgets the loss.
"""
from datetime import date, datetime, timedelta

from alasio.logger import logger

from module.config.config_file import ConfigFile

# What the strength must grow by before a lost difficulty is tried again: about one character raised by a level cap,
# or a piece of gear raised to its middle level
STRENGTH_STEP = 10
# A loss may have been bad luck and not everything that makes a team strong is read: once more after this
RETRY_DAYS = 14


def game_day(now=None):
    """
    Returns:
        str: The game day, 'YYYY-MM-DD', it starts at 04:00
    """
    return ((now or datetime.now()) - timedelta(hours=4)).date().isoformat()


def team_strength(config):
    """
    The team in one number that only grows as it is raised: the levels of the characters, their 灵子, kibo and gear,
    and the 星赐 ranks (ten a rank), of the growth plan; the levels of the squad without a plan.

    Returns:
        tuple[int, str]: (strength, what it was counted from), numbers of different sources are not compared.
            (0, '') if nothing was read yet
    """
    from tasks.combat.squad_record import squad_levels
    from tasks.planner.model import plan_load
    plan = plan_load(config)
    if plan is not None and plan.characters:
        total = 0
        for state in plan.characters:
            total += state.level + state.kibo
            if state.soul is not None:
                total += state.soul.level
            if state.star is not None:
                total += 10 * state.star.rank
            total += sum(piece.level for piece in state.gear)
        return total, 'plan ' + ' '.join(sorted(state.name for state in plan.characters))
    levels = squad_levels(config)
    if levels:
        return sum(levels), 'squad'
    return 0, ''


class TierMemory:
    def __init__(self, config, folder=None):
        self.config = config
        self.file = ConfigFile(config, 'tiers', folder=folder)
        # nothing of the template config is kept, unless a test gives a folder
        self.kept = folder is not None or not config.is_template_config
        data = self.file.load() if self.kept and self.file.exists() else {}
        self.tiers = dict(data.get('tiers') or {})

    def save(self):
        if self.kept:
            self.file.save({'tiers': self.tiers})

    def cap(self, key, losses=1, today=False):
        """
        Args:
            key (str): What is fought, e.g. 'weekly', 'crisis', 'dungeon:102'
            losses (int): Losses at a difficulty before it is given up
            today (bool): Only the losses of today count, for a difficulty the player chose

        Returns:
            int | None: The highest difficulty to try, 1 is I and 0 is none left; None without a loss that counts
        """
        row = self.tiers.get(key)
        if not row or row['losses'] < losses:
            return None
        if row['day'] == game_day():
            return row['tier'] - 1
        if today or row['result'] != 'lost':
            return None
        days = (date.fromisoformat(game_day()) - date.fromisoformat(row['day'])).days
        if days >= RETRY_DAYS:
            return None
        strength, by = team_strength(self.config)
        if by != row['by'] or strength >= row['strength'] + STRENGTH_STEP:
            return None
        return row['tier'] - 1

    def lost(self, key, tier, result='lost'):
        """
        Args:
            key (str):
            tier (int): Difficulty fought, 1 is I
            result (str): Combat.combat_result, 'lost' or 'stalled'
        """
        day = game_day()
        row = self.tiers.get(key)
        same = row is not None and row['day'] == day and row['tier'] == tier
        strength, by = team_strength(self.config)
        self.tiers[key] = {
            'tier': tier, 'losses': row['losses'] + 1 if same else 1,
            # a real loss of the day is not covered up by a stall after it
            'result': 'lost' if same and row['result'] == 'lost' else result,
            'strength': strength, 'by': by, 'day': day}
        logger.info(f'Tier memory: {key} {tier} {result}, team strength {strength} ({by or "not read"})')
        self.save()

    def won(self, key, tier):
        row = self.tiers.get(key)
        if row is not None and tier >= row['tier']:
            logger.info(f'Tier memory: {key} {tier} won, its loss of {row["day"]} is forgotten')
            del self.tiers[key]
            self.save()
