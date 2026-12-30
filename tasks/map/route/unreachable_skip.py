"""
Tool card `到達地点記録の解除` (UnreachableReset): releases every recorded unreachable place by hand so the
routes visit those places again. The automatic retry after `RetryHours` is the normal path; this is only
a helper. Works offline, without touching the game.
"""
from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from module.base.base import ModuleBase
from module.config.config import Config
from module.unreachable import UnreachableStore


class UnreachableReset(ModuleBase):
    def __init__(self, config, device=None, task='UnreachableReset'):
        if isinstance(config, str):
            config = Config(config, task=task)
        elif task and not getattr(config, 'task', ''):
            config.task = task
        self.config = config
        self.device = device

    @alasio_task('UnreachableReset')
    def run(self):
        store = UnreachableStore.for_config(self.config)
        count = store.release()
        store.save()
        logger.hr('到達不能地点の記録解除', level=1)
        logger.info(f'{count} 件の到達不能地点の記録を解除しました')
        if count:
            logger.info('スキップされていた場所は、次のルートからまた対象になります')
        else:
            logger.info('解除する記録はありませんでした')
