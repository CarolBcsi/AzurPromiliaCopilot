import typing as t

from alasio.config.base import AlasioConfigBase

from .mod_entry import MOD_ENTRY

if t.TYPE_CHECKING:
    from ..alas import alas_model as alas
    from ..combat import combat_model as combat
    from ..dashboard import dashboard_model as dashboard
    from ..reward import reward_model as reward


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class ConfigGenerated(AlasioConfigBase):
    """
    A generated config struct to fool IDE's type-predict and auto-complete
    """
    entry = MOD_ENTRY

    """
    ========== nav: alas ==========
    """
    # ----- Alas -----
    Game: "alas.Game"

    # ----- DataUpdate -----
    # Scheduler: "alasio.SchedulerEnableU04"

    """
    ========== nav: combat ==========
    """
    # ----- Dungeon -----
    # Scheduler: "alasio.SchedulerU04"
    Dungeon: "combat.Dungeon"
    DungeonRunsToday: "combat.DungeonRunsToday"
    StaminaPotion: "combat.StaminaPotion"
    PotionUsedToday: "combat.PotionUsedToday"

    # ----- Weekly -----
    # Scheduler: "combat.SchedulerWeekly"
    Weekly: "combat.Weekly"

    # ----- Crisis -----
    # Scheduler: "alasio.SchedulerU04"
    Crisis: "combat.Crisis"
    CrisisRunsToday: "combat.CrisisRunsToday"

    """
    ========== nav: reward ==========
    """
    # ----- DailyQuest -----
    # Scheduler: "alasio.SchedulerEnableU04"

    # ----- BattlePass -----
    # Scheduler: "alasio.SchedulerEnableU04"

    # ----- Freebies -----
    # Scheduler: "alasio.SchedulerEnableU04"
    Freebies: "reward.Freebies"

    """
    ========== nav: dashboard ==========
    """
    # ----- Dashboard -----
    Stamina: "dashboard.Stamina"
    DailyActivity: "dashboard.DailyActivity"
    WeeklyActivity: "dashboard.WeeklyActivity"
    WeeklyRemnant: "dashboard.WeeklyRemnant"
    BattlePassLevel: "dashboard.BattlePassLevel"
    CrisisKey: "dashboard.CrisisKey"
    CrisisKeySurprise: "dashboard.CrisisKeySurprise"
    Crystal: "dashboard.Crystal"
    Uni: "dashboard.Uni"
    Potion: "dashboard.Potion"
    PotionExpiring: "dashboard.PotionExpiring"
