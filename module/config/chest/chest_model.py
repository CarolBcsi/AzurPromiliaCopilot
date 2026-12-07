import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_Chest_Planes = t.Literal['MapPlane_100000', 'MapPlane_101000', 'MapPlane_200000']


class Chest(a.GroupBase):
    AllOneTime: bool = True
    WeeklyTarget: e.Annotated[int, m.Meta(ge=0, le=999)] = 10
    Planes: t.Tuple[LITERAL_Chest_Planes, ...] = ('MapPlane_100000', 'MapPlane_101000', 'MapPlane_200000')
    TimeLimit: e.Annotated[int, m.Meta(ge=5, le=240)] = 60
