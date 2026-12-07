import typing as t

from alasio.config.base import AlasioConfigBase

from .mod_entry import MOD_ENTRY

if t.TYPE_CHECKING:
    from ..alas import alas_model as alas
    from ..chest import chest_model as chest
    from ..combat import combat_model as combat
    from ..dashboard import dashboard_model as dashboard
    from ..explore import explore_model as explore
    from ..gather import gather_model as gather
    from ..grow import grow_model as grow
    from ..home import home_model as home
    from ..kibo import kibo_model as kibo
    from ..kiboduel import kiboduel_model as kiboduel
    from ..redeem import redeem_model as redeem
    from ..reward import reward_model as reward
    from ..shop import shop_model as shop
    from ..story import story_model as story
    from ..tool import tool_model as tool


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
    CloudGame: "alas.CloudGame"

    # ----- DataUpdate -----
    # Scheduler: "alasio.SchedulerEnableU04"

    """
    ========== nav: combat ==========
    """
    # ----- Dungeon -----
    # Scheduler: "alasio.SchedulerU04"
    Dungeon: "combat.Dungeon"
    DungeonRunsToday: "combat.DungeonRunsToday"
    DungeonLossesToday: "combat.DungeonLossesToday"
    DungeonWeekWeapon: "combat.DungeonWeekWeapon"
    DungeonWeekMaterial: "combat.DungeonWeekMaterial"
    MainQuestWeek: "combat.MainQuestWeek"
    DungeonWeeklyLosses: "combat.DungeonWeeklyLosses"
    StaminaPotion: "combat.StaminaPotion"
    PotionUsedToday: "combat.PotionUsedToday"

    # ----- Weekly -----
    # Scheduler: "combat.SchedulerWeekly"
    Weekly: "combat.Weekly"

    # ----- Crisis -----
    # Scheduler: "alasio.SchedulerU04"
    Crisis: "combat.Crisis"
    CrisisRunsToday: "combat.CrisisRunsToday"

    # ----- Abyss -----
    # Scheduler: "alasio.SchedulerU04"
    Abyss: "combat.Abyss"
    AbyssStars: "combat.AbyssStars"
    AbyssRetriesToday: "combat.AbyssRetriesToday"
    AbyssLossesToday: "combat.AbyssLossesToday"

    # ----- WorldFight -----
    # Scheduler: "alasio.SchedulerU04"
    WorldFight: "combat.WorldFight"
    WorldFightToday: "combat.WorldFightToday"

    """
    ========== nav: grow ==========
    """
    # ----- Grow -----
    # Scheduler: "alasio.SchedulerU04"
    Grow: "grow.Grow"

    # ----- Planner -----
    # Scheduler: "alasio.SchedulerEnableU04"
    Planner: "grow.Planner"
    PlannerCharacter1: "grow.PlannerCharacter1"
    PlannerCharacter2: "grow.PlannerCharacter2"
    PlannerCharacter3: "grow.PlannerCharacter3"
    PlannerCharacter4: "grow.PlannerCharacter4"
    PlanOverall: "grow.PlanOverall"
    PlanExp: "grow.PlanExp"
    PlanUni: "grow.PlanUni"
    PlanFruit: "grow.PlanFruit"
    PlanCharacter1: "grow.PlanCharacter1"
    PlanCharacter2: "grow.PlanCharacter2"
    PlanCharacter3: "grow.PlanCharacter3"
    PlanCharacter4: "grow.PlanCharacter4"

    # ----- KiboPlanner -----
    # Scheduler: "alasio.SchedulerEnableU04"
    KiboPlanner: "grow.KiboPlanner"
    KiboPlannerSlot1: "grow.KiboPlannerSlot1"
    KiboPlannerSlot2: "grow.KiboPlannerSlot2"
    KiboPlannerSlot3: "grow.KiboPlannerSlot3"
    KiboPlannerSlot4: "grow.KiboPlannerSlot4"
    KiboPlannerSlot5: "grow.KiboPlannerSlot5"

    """
    ========== nav: home ==========
    """
    # ----- Home -----
    # Scheduler: "alasio.SchedulerEnableU04"
    Home: "home.Home"
    HomeCollect: "home.HomeCollect"
    HomeFarm: "home.HomeFarm"
    HomeBuild: "home.HomeBuild"
    HomeFeed: "home.HomeFeed"
    HomeLabour: "home.HomeLabour"
    HomeForge: "home.HomeForge"
    HomeOrder: "home.HomeOrder"

    # ----- HomeCook -----
    # Scheduler: "alasio.SchedulerEnableU04"
    HomeCook: "home.HomeCook"

    # ----- HomeHatch -----
    # Scheduler: "alasio.SchedulerEnableU04"
    HomeHatch: "home.HomeHatch"

    # ----- HomeProduce -----
    # Scheduler: "alasio.SchedulerU04"
    HomeProduce: "home.HomeProduce"

    """
    ========== nav: gather ==========
    """
    # ----- Gather -----
    # Scheduler: "alasio.SchedulerU04"
    Gather: "gather.Gather"

    """
    ========== nav: reward ==========
    """
    # ----- DailyQuest -----
    # Scheduler: "alasio.SchedulerEnableU04"

    # ----- BattlePass -----
    # Scheduler: "alasio.SchedulerEnableU04"
    BattlePass: "reward.BattlePass"

    # ----- Freebies -----
    # Scheduler: "alasio.SchedulerEnableU04"
    Freebies: "reward.Freebies"

    """
    ========== nav: kibo ==========
    """
    # ----- KiboCatch -----
    # Scheduler: "alasio.SchedulerU04"
    KiboCatch: "kibo.KiboCatch"

    # ----- KiboBox -----
    # Scheduler: "alasio.SchedulerU04"
    KiboBox: "kibo.KiboBox"

    """
    ========== nav: codex ==========
    """
    # ----- KiboCodex -----
    # Scheduler: "codex.SchedulerCodex"

    """
    ========== nav: redeem ==========
    """
    # ----- Redeem -----
    # Scheduler: "alasio.SchedulerU04"
    Redeem: "redeem.Redeem"

    """
    ========== nav: chest ==========
    """
    # ----- Chest -----
    # Scheduler: "alasio.SchedulerU04"
    Chest: "chest.Chest"

    """
    ========== nav: explore ==========
    """
    # ----- Explore -----
    # Scheduler: "alasio.SchedulerU04"
    Explore: "explore.Explore"

    # ----- WorldExplore -----
    # Scheduler: "alasio.SchedulerU04"
    WorldExplore: "explore.WorldExplore"

    """
    ========== nav: kiboduel ==========
    """
    # ----- KiboDuel -----
    # Scheduler: "alasio.SchedulerEnableU04"
    KiboDuel: "kiboduel.KiboDuel"

    """
    ========== nav: shop ==========
    """
    # ----- Shop -----
    # Scheduler: "alasio.SchedulerEnableU04"
    ShopCrisis: "shop.ShopCrisis"
    ShopDusk: "shop.ShopDusk"
    ShopStarTrack: "shop.ShopStarTrack"
    ShopShiny: "shop.ShopShiny"
    ShopTickets: "shop.ShopTickets"
    ShopShinySpent: "shop.ShopShinySpent"

    # ----- SpecialExchange -----
    # Scheduler: "shop.SchedulerSpecialExchange"
    SpecialExchange: "shop.SpecialExchange"

    """
    ========== nav: tool ==========
    """

    # ----- PresetApply -----
    PresetApply: "tool.PresetApply"

    # ----- Stroll -----
    # Scheduler: "alasio.Scheduler"
    Stroll: "tool.Stroll"

    """
    ========== nav: story ==========
    """
    # ----- StoryQuest -----
    # Scheduler: "alasio.SchedulerU04"
    StoryQuest: "story.StoryQuest"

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
    HomeCoin: "dashboard.HomeCoin"
    HomeSatiety: "dashboard.HomeSatiety"
    HomeWheat: "dashboard.HomeWheat"
    HomeEgg: "dashboard.HomeEgg"
    HomeHatching: "dashboard.HomeHatching"
    HomeLevel: "dashboard.HomeLevel"
    HomePlots: "dashboard.HomePlots"
    HomeWorkers: "dashboard.HomeWorkers"
    HomeSeedSpend: "dashboard.HomeSeedSpend"
    HomeForgedWeek: "dashboard.HomeForgedWeek"
    KiboCaughtToday: "dashboard.KiboCaughtToday"
    KiboCaughtWeek: "dashboard.KiboCaughtWeek"
    KiboDuelToday: "dashboard.KiboDuelToday"
    KiboDuelWeek: "dashboard.KiboDuelWeek"
    KiboCodex: "dashboard.KiboCodex"
    KiboShell: "dashboard.KiboShell"
    KiboEggWeek: "dashboard.KiboEggWeek"
    GrowTeamLevel: "dashboard.GrowTeamLevel"
    GrowCrystalExp: "dashboard.GrowCrystalExp"
    StrollValley: "dashboard.StrollValley"
    StrollCity: "dashboard.StrollCity"
    StrollVillage: "dashboard.StrollVillage"
    StrollSpecialKibo: "dashboard.StrollSpecialKibo"
    ExploreOverall: "dashboard.ExploreOverall"
    ExploreChest: "dashboard.ExploreChest"
    ExploreFacility: "dashboard.ExploreFacility"
    ExploreBoss: "dashboard.ExploreBoss"
    ExploreAstraxiom: "dashboard.ExploreAstraxiom"
    ExploreWumi: "dashboard.ExploreWumi"
    ExploreScenic: "dashboard.ExploreScenic"
    ExplorePuzzle: "dashboard.ExplorePuzzle"
    ExploreChallenge: "dashboard.ExploreChallenge"
    KiboPlanOverall: "dashboard.KiboPlanOverall"
    KiboPlanGoal1: "dashboard.KiboPlanGoal1"
    KiboPlanGoal2: "dashboard.KiboPlanGoal2"
    KiboPlanGoal3: "dashboard.KiboPlanGoal3"
    KiboPlanCards: "dashboard.KiboPlanCards"
    KiboPlanAction: "dashboard.KiboPlanAction"
