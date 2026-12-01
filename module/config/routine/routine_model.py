import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_RoutineSettings_IdleAction = t.Literal['stay_there', 'goto_main', 'stop_game']


class RoutineSettings(a.GroupBase):
    Serial: str = ''
    MailRewards: bool = True
    SignIn: bool = True
    MonthlyCard: bool = True
    BattlePass: bool = True
    HomeMaintenance: bool = True
    HomeTrade: bool = True
    CrisisEnabled: bool = True
    CrisisDifficulty: e.Annotated[int, m.Meta(ge=2, le=2)] = 2
    CrisisMaxRuns: e.Annotated[int, m.Meta(ge=0, le=5)] = 1
    ActivityTarget: e.Annotated[int, m.Meta(ge=100, le=100)] = 100
    MaxOrders: e.Annotated[int, m.Meta(ge=0, le=15)] = 8
    NativeAutoBattle: bool = True
    IdleAction: LITERAL_RoutineSettings_IdleAction = 'stay_there'
    RetryMinutes: e.Annotated[int, m.Meta(ge=5, le=1440)] = 15
    MaxAttempts: e.Annotated[int, m.Meta(ge=1, le=3)] = 3
    RetryCooldownMinutes: e.Annotated[int, m.Meta(ge=15, le=1440)] = 60


class HomeFood(a.GroupBase):
    Enabled: bool = False
    TargetSatiety: e.Annotated[int, m.Meta(ge=0, le=100000)] = 500
    FoodReserve: e.Annotated[int, m.Meta(ge=0, le=100000)] = 0
    MaxUnits: e.Annotated[int, m.Meta(ge=0, le=100000)] = 100


LITERAL_HomeProduction_Recipe = t.Literal['small_biscuit']


class HomeProduction(a.GroupBase):
    Enabled: bool = False
    Recipe: LITERAL_HomeProduction_Recipe = 'small_biscuit'
    TargetCycles: e.Annotated[int, m.Meta(ge=0, le=100)] = 1
    TargetStock: e.Annotated[int, m.Meta(ge=0, le=100000)] = 20
    MaxMaterial: e.Annotated[int, m.Meta(ge=0, le=100000)] = 100
    MaterialReserve: e.Annotated[int, m.Meta(ge=0, le=100000)] = 0
    MaxOutput: e.Annotated[int, m.Meta(ge=0, le=100000)] = 1


class HomeFarm(a.GroupBase):
    Enabled: bool = False
    TargetSeeds: e.Annotated[int, m.Meta(ge=1, le=16)] = 1
    MaterialReserve: e.Annotated[int, m.Meta(ge=0, le=100000)] = 0
    MaxPerPeriod: e.Annotated[int, m.Meta(ge=0, le=1000)] = 1


LITERAL_NativeAutoDailySilverII_Schedule = t.Literal['daily', 'weekly']
LITERAL_NativeAutoDailySilverII_Difficulty = t.Literal['II']
LITERAL_NativeAutoDailySilverII_Multiplier = t.Literal[1]


class NativeAutoDailySilverII(a.GroupBase):
    Enabled: bool = False
    Schedule: LITERAL_NativeAutoDailySilverII_Schedule = 'daily'
    Priority: e.Annotated[int, m.Meta(ge=0, le=1000)] = 100
    Difficulty: LITERAL_NativeAutoDailySilverII_Difficulty = 'II'
    MaxRuns: e.Annotated[int, m.Meta(ge=0, le=100)] = 1
    ResourceCap: e.Annotated[int, m.Meta(ge=0, le=100000)] = 30
    Reserve: e.Annotated[int, m.Meta(ge=0, le=100000)] = 0
    Multiplier: LITERAL_NativeAutoDailySilverII_Multiplier = 1


class NativeAutoCrisisHerbsII(a.GroupBase):
    Enabled: bool = False
    Schedule: LITERAL_NativeAutoDailySilverII_Schedule = 'weekly'
    Priority: e.Annotated[int, m.Meta(ge=0, le=1000)] = 100
    Difficulty: LITERAL_NativeAutoDailySilverII_Difficulty = 'II'
    MaxRuns: e.Annotated[int, m.Meta(ge=0, le=100)] = 1
    ResourceCap: e.Annotated[int, m.Meta(ge=0, le=100000)] = 1
    Reserve: e.Annotated[int, m.Meta(ge=0, le=100000)] = 0
    Multiplier: LITERAL_NativeAutoDailySilverII_Multiplier = 1


LITERAL_NativeAutoCrisisWindIII_Difficulty = t.Literal['III']


class NativeAutoCrisisWindIII(a.GroupBase):
    Enabled: bool = False
    Schedule: LITERAL_NativeAutoDailySilverII_Schedule = 'weekly'
    Priority: e.Annotated[int, m.Meta(ge=0, le=1000)] = 100
    Difficulty: LITERAL_NativeAutoCrisisWindIII_Difficulty = 'III'
    MaxRuns: e.Annotated[int, m.Meta(ge=0, le=100)] = 1
    ResourceCap: e.Annotated[int, m.Meta(ge=0, le=100000)] = 1
    Reserve: e.Annotated[int, m.Meta(ge=0, le=100000)] = 0
    Multiplier: LITERAL_NativeAutoDailySilverII_Multiplier = 1


class NativeAutoWeeklyRemnantDarkflameII(a.GroupBase):
    Enabled: bool = False
    Schedule: LITERAL_NativeAutoDailySilverII_Schedule = 'weekly'
    Priority: e.Annotated[int, m.Meta(ge=0, le=1000)] = 100
    Difficulty: LITERAL_NativeAutoDailySilverII_Difficulty = 'II'
    MaxRuns: e.Annotated[int, m.Meta(ge=0, le=100)] = 1
    ResourceCap: e.Annotated[int, m.Meta(ge=0, le=100000)] = 40
    Reserve: e.Annotated[int, m.Meta(ge=0, le=100000)] = 0
    Multiplier: LITERAL_NativeAutoDailySilverII_Multiplier = 1


LITERAL_NativeAutoWeeklyRemnantDarkflameI_Difficulty = t.Literal['I']


class NativeAutoWeeklyRemnantDarkflameI(a.GroupBase):
    Enabled: bool = False
    Schedule: LITERAL_NativeAutoDailySilverII_Schedule = 'weekly'
    Priority: e.Annotated[int, m.Meta(ge=0, le=1000)] = 100
    Difficulty: LITERAL_NativeAutoWeeklyRemnantDarkflameI_Difficulty = 'I'
    MaxRuns: e.Annotated[int, m.Meta(ge=0, le=100)] = 1
    ResourceCap: e.Annotated[int, m.Meta(ge=0, le=100000)] = 40
    Reserve: e.Annotated[int, m.Meta(ge=0, le=100000)] = 0
    Multiplier: LITERAL_NativeAutoDailySilverII_Multiplier = 1
