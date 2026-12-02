from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from tasks.daily.activity import ActivityUI


class Grow(ActivityUI):
    @alasio_task('Grow')
    def run(self):
        logger.hr('Grow', level=1)
        self.config.task_call('DailyQuest')
        self.config.task_call('BattlePass')
        self.config.task_delay(server_update=True)
