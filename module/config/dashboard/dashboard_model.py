import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class Stamina(a.DashboardTotal):
    Value: e.Annotated[int, m.Meta(ge=0, le=300)] = 0


LITERAL_DailyActivity_ServerUpdate = t.Literal['04:00']


class DailyActivity(a.DashboardTotal):
    Value: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    ServerUpdate: LITERAL_DailyActivity_ServerUpdate = '04:00'


LITERAL_WeeklyActivity_ServerUpdate = t.Literal['weekday1-04:00']


class WeeklyActivity(a.DashboardTotal):
    Value: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    ServerUpdate: LITERAL_WeeklyActivity_ServerUpdate = 'weekday1-04:00'


class WeeklyRemnant(a.DashboardRemain):
    Value: e.Annotated[int, m.Meta(ge=0, le=3)] = 3
    ServerUpdate: LITERAL_WeeklyActivity_ServerUpdate = 'weekday1-04:00'


class BattlePassLevel(a.DashboardAmount):
    pass


class HomeCoin(a.DashboardAmount):
    pass


class HomeSatiety(a.DashboardDynamicTotal):
    pass


class HomeWheat(a.DashboardAmount):
    pass
