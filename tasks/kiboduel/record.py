"""
What the kibo duel challenges went like: config/<config name>.duel.json.

A stage lost twice with the same deck is parked: it is not tried again until the deck is stronger (the levels of the
duel deck read at a later duel add up to more) or a week has passed (kibo level up meanwhile). Won stages are not
kept, the duel map marks them itself.

    record = DuelRecord.for_config(self.config)
    if not record.parked(stage, now):
        ...
    record.lost(stage, power, now)
"""
import time

from module.config.config_file import ConfigFile

# Losses with the same deck before a stage is parked
LOSSES_PARK = 2
# A parked stage is tried again after this many seconds anyway
PARK_SECONDS = 7 * 86400
# Deck power recorded for a duelist not found
ABSENT_POWER = 10 ** 6


class DuelRecord:
    def __init__(self, file):
        """
        Args:
            file (ConfigFile):
        """
        self.file = file
        data = file.load()
        # Stage id -> [losses, deck power at the last loss, unix time of the last loss]
        self.losses = {int(k): list(v) for k, v in data.get('losses', {}).items()}
        # Sum of the levels of the last duel deck read
        self.power = int(data.get('power', 0))
        # The 4 duel lessons of 入门训练 are cleared and their chest claimed: they are not looked at again
        self.lessons = bool(data.get('lessons', False))
        # Duel lesson card name -> times started, counted before each start: a lesson that crashes the game
        # (属性克制 lost the cloud stream at the same drag three times, 12-17) is not started again and again
        self.lesson_tries = {str(k): int(v) for k, v in data.get('lesson_tries', {}).items()}

    @classmethod
    def for_config(cls, config):
        return cls(ConfigFile(config, 'duel'))

    def save(self):
        self.file.save({'losses': {str(k): v for k, v in self.losses.items()}, 'power': self.power,
                        'lessons': self.lessons, 'lesson_tries': self.lesson_tries})

    def parked(self, stage, now=None):
        """
        Args:
            stage (DuelStage | int):
            now (float): Unix time

        Returns:
            bool: If the stage waits for a stronger deck
        """
        entry = self.losses.get(getattr(stage, 'id', stage))
        if entry is None or entry[0] < LOSSES_PARK:
            return False
        now = time.time() if now is None else now
        return self.power <= entry[1] and now - entry[2] < PARK_SECONDS

    def deck(self, power):
        """
        Args:
            power (int): Sum of the levels of the duel deck just read
        """
        if power > 0:
            self.power = power
            self.save()

    def lost(self, stage, power, now=None):
        stage = getattr(stage, 'id', stage)
        now = time.time() if now is None else now
        losses, old, _ = self.losses.get(stage, [0, 0, 0])
        # A stronger deck starts counting again
        losses = losses + 1 if power <= old else 1
        self.losses[stage] = [losses, power, int(now)]
        self.save()

    def absent(self, stage, now=None):
        """
        The duelist was not found where the data and the big map put him: parked for a week
        """
        stage = getattr(stage, 'id', stage)
        now = time.time() if now is None else now
        # A deck stronger than this never comes: the week decides
        self.losses[stage] = [LOSSES_PARK, ABSENT_POWER, int(now)]
        self.save()

    def lesson_start(self, name):
        self.lesson_tries[name] = self.lesson_tries.get(name, 0) + 1
        self.save()

    def lessons_done(self):
        self.lessons = True
        self.save()

    def won(self, stage):
        if self.losses.pop(getattr(stage, 'id', stage), None) is not None:
            self.save()
