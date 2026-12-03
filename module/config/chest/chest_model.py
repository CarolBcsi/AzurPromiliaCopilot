import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_Chest_Planes = t.Literal['MapPlane_100000', 'MapPlane_101000']


class Chest(a.GroupBase):
    WeeklyTarget: e.Annotated[int, m.Meta(ge=1, le=10)] = 10
    AllOneTime: bool = False
    Planes: t.Tuple[LITERAL_Chest_Planes, ...] = ('MapPlane_100000', 'MapPlane_101000')
    TimeLimit: e.Annotated[int, m.Meta(ge=5, le=240)] = 30
