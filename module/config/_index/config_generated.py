import typing as t

from alasio.config.base import AlasioConfigBase

from .mod_entry import MOD_ENTRY

if t.TYPE_CHECKING:
    from ..map import map_model as map
    from ..routine import routine_model as routine


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class ConfigGenerated(AlasioConfigBase):
    """
    A generated config struct to fool IDE's type-predict and auto-complete
    """
    entry = MOD_ENTRY

    """
    ========== nav: routine ==========
    """
    # ----- DailyRoutine -----
    # Scheduler: "alasio.SchedulerEnableU04"
    RoutineSettings: "routine.RoutineSettings"
    HomeFood: "routine.HomeFood"
    HomeProduction: "routine.HomeProduction"
    HomeFarm: "routine.HomeFarm"
    NativeAutoDailySilverII: "routine.NativeAutoDailySilverII"
    NativeAutoCrisisHerbsII: "routine.NativeAutoCrisisHerbsII"
    NativeAutoCrisisWindIII: "routine.NativeAutoCrisisWindIII"
    NativeAutoWeeklyRemnantDarkflameII: "routine.NativeAutoWeeklyRemnantDarkflameII"
    NativeAutoWeeklyRemnantDarkflameI: "routine.NativeAutoWeeklyRemnantDarkflameI"

    # ----- WeeklyRoutine -----
    # Scheduler: "alasio.SchedulerEnableU04"
    # RoutineSettings: "routine.RoutineSettings"
    # HomeFood: "routine.HomeFood"
    # HomeProduction: "routine.HomeProduction"
    # HomeFarm: "routine.HomeFarm"
    # NativeAutoDailySilverII: "routine.NativeAutoDailySilverII"
    # NativeAutoCrisisHerbsII: "routine.NativeAutoCrisisHerbsII"
    # NativeAutoCrisisWindIII: "routine.NativeAutoCrisisWindIII"
    # NativeAutoWeeklyRemnantDarkflameII: "routine.NativeAutoWeeklyRemnantDarkflameII"
    # NativeAutoWeeklyRemnantDarkflameI: "routine.NativeAutoWeeklyRemnantDarkflameI"

    """
    ========== nav: map ==========
    """
    # ----- MapRoundTrip -----
    # Scheduler: "alasio.Scheduler"
    MapSettings: "map.MapSettings"
