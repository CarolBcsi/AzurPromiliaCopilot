import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_Chest_RegionMode = t.Literal['auto', 'custom']
LITERAL_Chest_Regions = t.Literal[
    'MapRegion_100001', 'MapRegion_100002', 'MapRegion_100003', 'MapRegion_100004', 'MapRegion_100005',
    'MapRegion_101001', 'MapRegion_101002', 'MapRegion_101003', 'MapRegion_101004', 'MapPlane_200000',
]
LITERAL_Chest_Planes = t.Literal['MapPlane_100000', 'MapPlane_101000', 'MapPlane_200000']


class Chest(a.GroupBase):
    AllOneTime: bool = True
    WeeklyTarget: e.Annotated[int, m.Meta(ge=0, le=999)] = 10
    RegionMode: LITERAL_Chest_RegionMode = 'auto'
    Regions: t.Tuple[LITERAL_Chest_Regions, ...] = (
        'MapRegion_100001', 'MapRegion_100002', 'MapRegion_100003', 'MapRegion_100004', 'MapRegion_100005',
        'MapRegion_101001', 'MapRegion_101002', 'MapRegion_101003', 'MapRegion_101004', 'MapPlane_200000',
    )
    Planes: t.Tuple[LITERAL_Chest_Planes, ...] = ('MapPlane_100000', 'MapPlane_101000', 'MapPlane_200000')
    TimeLimit: e.Annotated[int, m.Meta(ge=5, le=240)] = 60
