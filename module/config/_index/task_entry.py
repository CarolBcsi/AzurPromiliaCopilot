from alasio.base.scheduler.scheduler import AlasioScheduler


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class TaskEntryGenerated(AlasioScheduler):
    def DailyActivity(self):
        from module.activity import ActivityTask
        return ActivityTask(config=self.config, device=self.device).daily()

    def DailyRoutine(self):
        from module.routine import Routine
        return Routine(config=self.config, device=self.device).run()

    def MapRoundTrip(self):
        from module.map_task import MapTask
        return MapTask(config=self.config, device=self.device).run()

    def WeeklyActivity(self):
        from module.activity import ActivityTask
        return ActivityTask(config=self.config, device=self.device).weekly()

    def WeeklyRoutine(self):
        from module.routine import Routine
        return Routine(config=self.config, device=self.device).run()
