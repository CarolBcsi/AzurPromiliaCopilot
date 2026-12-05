"""
Offline scheduler task `KiboPlanner` (`奇波捕捉养成规划`).
Reads existing cached JSON files and writes `config/<name>.kibo_planner.json` + Dashboard cards
in under 1 second with zero device clicks.
"""
from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import getnow
from alasio.config.base import AlasioConfigBase
from alasio.logger import logger

from module.base.base import ModuleBase
from module.config.config import Config

from .auto import _load_cards, synthesize_plan
from .model import kibo_plan_save
from .report import dashboard_values, format_summary_lines


class KiboPlanner(ModuleBase):
    def __init__(self, config, device=None, task='KiboPlanner'):
        if device is None:
            if isinstance(config, AlasioConfigBase):
                self.config = config
                if task:
                    self.config.task = task
            elif isinstance(config, str):
                self.config = Config(config, task=task)
            else:
                self.config = config
            self.device = None
            self.interval_timer = {}
        else:
            super().__init__(config=config, device=device, task=task)

    def kibo_planner_dashboard(self, values):
        now = getnow()
        with self.config.batch_set():
            for group, fields in values.items():
                record = getattr(self.config, group)
                for key, value in fields.items():
                    setattr(record, key, value)
                record.Time = now

    @alasio_task('KiboPlanner')
    def run(self):
        plan = synthesize_plan(self.config)
        kibo_plan_save(self.config, plan)
        self.kibo_planner_dashboard(dashboard_values(plan, card_counts=_load_cards(self.config)))
        logger.hr('Kibo planner', level=2)
        for line in format_summary_lines(plan):
            logger.info(line)
        self.config.task_delay(server_update=True)
