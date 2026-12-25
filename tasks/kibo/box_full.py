"""
If the 奇波小屋 is full: then no star-link catches anything. The game tells it by a toast right after the release, the
card stays in her hand. Live 12-25: 30 throws for nothing in one run, and a 闪光 that could not be caught in the next.
"""
import time

from alasio.logger import logger

from module.config.config_file import ConfigFile

# Minutes a sign of a full house counts, by how many came in a row: then the next look or throw may tell anew. A look at
# all houses takes about half a minute, a throw no card
BOX_FULL_MINUTES = (30, 60, 120)
# Every how many signs a throw is let through although the houses look full: a number read wrong stays wrong at the next
# look, and nothing else would tell. A throw into a full house costs no card
BOX_FULL_TRY = 3
# Minutes until a task that wants to catch asks again
BOX_FULL_DELAY = 120
# The player may have been in the game before APC was started
STARTED = time.time()


class KiboBoxFull:
    """
    config/<config>.kibo_box_full.json: {'full', 'told', 'signs', 'waiting', 'called'}

    full: If it is full, as far as is known
    told: Unix time of the last sign
    signs: How many there were without a catch in between, a wrong look at the houses included
    waiting: The special kibo that could not be caught for it, for the message to the player, '' if none
    called: If 奇波盘点 had its call for it, see Scheduler._kibo_box_full()
    """

    def __init__(self, file, readonly=False):
        self.file = file
        self.readonly = readonly
        data = file.load() if not readonly and file.exists() else {}
        self.full = bool(data.get('full'))
        self.told = float(data.get('told') or 0)
        self.signs = int(data.get('signs') or 0)
        self.waiting = str(data.get('waiting') or '')
        self.called = bool(data.get('called'))

    @classmethod
    def for_config(cls, config):
        return cls(ConfigFile(config, 'kibo_box_full'), readonly=bool(getattr(config, 'is_template_config', False)))

    def is_recent(self, now=None):
        """
        Returns:
            bool: If the last sign still counts. A clock that was set back ends it too
        """
        now = time.time() if now is None else now
        minutes = BOX_FULL_MINUTES[min(max(self.signs, 1), len(BOX_FULL_MINUTES)) - 1]
        return self.told >= STARTED and 0 <= now - self.told < minutes * 60

    def add(self, now=None):
        """A sign that it is full"""
        self.full, self.told = True, time.time() if now is None else now
        self.signs += 1
        self.save()

    def room(self, caught=False):
        """
        Args:
            caught (bool): If a catch told it. A look at the houses can be wrong, the signs before it stay counted
        """
        if not self.full and not (caught and self.signs):
            return
        logger.info('奇波小屋有空位了，继续抓奇波 / There is room for kibo again')
        self.full, self.waiting, self.called = False, '', False
        if caught:
            self.signs = 0
        self.save()

    def wait(self, label):
        """
        Args:
            label (str): A special kibo that is left where it is, e.g. 闪光奇波 库库尔
        """
        if self.full and label != self.waiting:
            self.waiting = label
            self.save()

    def save(self):
        if not self.readonly:
            self.file.save({name: getattr(self, name) for name in ('full', 'told', 'signs', 'waiting', 'called')})


def kibo_box_is_full(config, old=False) -> bool:
    """
    No look at the game, for the middle of a run.

    Args:
        old (bool): If a sign counts too that is not recent, or that a throw is to prove, see kibo_box_room(). For a
            珍迹: it is hit before the first card, so there must be room for sure

    Returns:
        bool: If the house is known to be full
    """
    record = KiboBoxFull.for_config(config)
    return record.full and (old or record.is_recent())


def kibo_box_room(ui) -> bool:
    """
    Before a run that wants to catch. Costs nothing unless the house is known to be full.

    Args:
        ui (UI):

    Returns:
        bool: False if the house is full. True also if the houses could not be looked at, and at every BOX_FULL_TRY-th
            sign: then the first throw tells, and that costs no card

    Pages:
        in: Any
        out: Any, page_main after a look
    """
    record = KiboBoxFull.for_config(ui.config)
    if not record.full:
        return True
    if record.is_recent():
        logger.warning('奇波小屋满了，不去抓奇波，等你腾出位置 / '
                       'The kibo house is full, nothing is caught until there is room')
        return False
    from tasks.base.page import page_kibo
    from tasks.kibo.box_inspector import KiboBoxInspector
    ui.ui_ensure(page_kibo)
    free = KiboBoxInspector(ui.config, device=ui.device).box_free_look()
    ui.ui_goto_main()
    if free is None:
        logger.warning('KiboBox: the houses could not be looked through, the next throw tells if there is room')
        return True
    if free:
        record.room()
        return True
    record.add()
    if record.signs % BOX_FULL_TRY:
        return False
    record.told = 0.
    record.save()
    logger.info('KiboBox: the houses look full again, a throw is to prove it')
    return True
