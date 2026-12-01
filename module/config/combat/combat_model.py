import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_Dungeon_Stage = t.Literal['SilverShimmer', 'CrystalExtraction', 'ThousandHammers']
LITERAL_Dungeon_Difficulty = t.Literal['highest', 'I', 'II', 'III', 'IV', 'V', 'VI']


class Dungeon(a.GroupBase):
    Stage: LITERAL_Dungeon_Stage = 'SilverShimmer'
    Difficulty: LITERAL_Dungeon_Difficulty = 'highest'
    StaminaReserve: e.Annotated[int, m.Meta(ge=0, le=300)] = 0
    MaxRuns: e.Annotated[int, m.Meta(ge=0, le=99)] = 0


LITERAL_DungeonRunsToday_ServerUpdate = t.Literal['04:00']


class DungeonRunsToday(a.DashboardAmount):
    ServerUpdate: LITERAL_DungeonRunsToday_ServerUpdate = '04:00'


LITERAL_SchedulerWeekly_ServerUpdate = t.Literal['weekday1-04:00']


class SchedulerWeekly(a.Future1weekMixin, a.Scheduler):
    ServerUpdate: LITERAL_SchedulerWeekly_ServerUpdate = 'weekday1-04:00'


LITERAL_Weekly_Boss = t.Literal['DarkFlameBeast']


class Weekly(a.GroupBase):
    Boss: LITERAL_Weekly_Boss = 'DarkFlameBeast'
    Difficulty: LITERAL_Dungeon_Difficulty = 'I'


LITERAL_Crisis_Stage = t.Literal[
    'BlockedRoute', 'SaveTheHerbs',
    'WindDance', 'FavorOnTheWay', 'BoarKing', 'GoodChance', 'WrongStep', 'DizzyDance',
]


class Crisis(a.GroupBase):
    Stage: LITERAL_Crisis_Stage = 'SaveTheHerbs'
    Runs: e.Annotated[int, m.Meta(ge=0, le=10)] = 1
