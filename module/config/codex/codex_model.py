import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_SchedulerCodex_ServerUpdate = t.Literal['weekday1-04:00']


class SchedulerCodex(a.SchedulerEnable):
    ServerUpdate: LITERAL_SchedulerCodex_ServerUpdate = 'weekday1-04:00'


class SchedulerEggShop(a.Scheduler):
    ServerUpdate: LITERAL_SchedulerCodex_ServerUpdate = 'weekday1-04:00'


LITERAL_KiboEggShop_Buy = t.Literal['missing', 'labour']


class KiboEggShop(a.GroupBase):
    Buy: LITERAL_KiboEggShop_Buy = 'labour'
    ShellReserve: e.Annotated[int, m.Meta(ge=0, le=99999)] = 50
