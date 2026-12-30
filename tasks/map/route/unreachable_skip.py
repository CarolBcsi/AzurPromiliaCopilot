"""
UnreachableReset, the tool 重新尝试走不到的地点: every place of module/unreachable.py is off its list and open for the
next route again. Without the tool each of them is tried again after `RetryHours`. The game is not needed.
"""
from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from module.config.config_file import ConfigFile
from module.config.texts import player_lang, words
from module.unreachable import UnreachableStore
from tasks.kibo.farm import FarmState
from tasks.map.route.record import RouteRecord


class UnreachableReset:
    def __init__(self, config, device=None):
        self.config = config
        self.device = device

    @alasio_task('UnreachableReset')
    def run(self):
        """
        Returns:
            int: Number of places released
        """
        logger.hr('Unreachable places reset', level=1)
        lang = player_lang(self.config)
        # Also while the switch is off, the list may be from before
        store = UnreachableStore(ConfigFile(self.config, 'unreachable'), lang)
        lines = [entry.get('description', key) for key, entry in store.entries.items()]
        keys = store.release()
        if keys:
            # Their own waits would keep them closed for up to two weeks
            record = RouteRecord.for_config(self.config)
            record.failures_forget(keys)
            record.save()
            farm = FarmState(ConfigFile(self.config, 'kibo_farm'))
            if farm.walks_forget(keys):
                farm.save()
            store.save()
        for line in lines:
            logger.info(line)
        if keys:
            told = words(lang, '走不到的地点：{} 个，下次路线会重新去',
                         'Unreachable places: {}, the next route goes there again',
                         '行けない場所：{} か所、次のルートでもう一度行きます')
            logger.info(told.format(len(keys)))
        else:
            logger.info(words(lang, '没有走不到的地点', 'No unreachable place on the list',
                              '行けない場所の記録はありません'))
        return len(keys)
