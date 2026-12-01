import typing as t

from alasio.config.base import AlasioConfigBase

from .mod_entry import MOD_ENTRY

if t.TYPE_CHECKING:
    from ..alas import alas_model as alas
    from ..dashboard import dashboard_model as dashboard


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

    """
    ========== nav: dashboard ==========
    """
    # ----- Dashboard -----
    Stamina: "dashboard.Stamina"
    DailyActivity: "dashboard.DailyActivity"
    WeeklyActivity: "dashboard.WeeklyActivity"
    WeeklyRemnant: "dashboard.WeeklyRemnant"
    BattlePassLevel: "dashboard.BattlePassLevel"
