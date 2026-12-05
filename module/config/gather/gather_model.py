import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_Gather_Targets = t.Literal[
    'GatherNeeds', 'GatherEgg', 'GatherCategory_1', 'GatherCategory_2', 'GatherCategory_3', 'GatherCategory_4',
    'GatherCategory_5', 'GatherItem_1001', 'GatherItem_1002', 'GatherItem_1003', 'GatherItem_1004', 'GatherItem_1005',
    'GatherItem_1006', 'GatherItem_1007', 'GatherItem_1008', 'GatherItem_1009', 'GatherItem_2001', 'GatherItem_2002',
    'GatherItem_2003', 'GatherItem_2004', 'GatherItem_2005', 'GatherItem_2006', 'GatherItem_2007', 'GatherItem_2008',
    'GatherItem_2009', 'GatherItem_3001', 'GatherItem_3002', 'GatherItem_3003', 'GatherItem_3004', 'GatherItem_4001',
    'GatherItem_4002', 'GatherItem_4003', 'GatherItem_4004', 'GatherItem_4005', 'GatherItem_4006', 'GatherItem_4007',
    'GatherItem_4008', 'GatherItem_4009', 'GatherItem_4010', 'GatherItem_4011', 'GatherItem_5001', 'GatherItem_5002',
    'GatherItem_5003', 'GatherItem_5004', 'GatherItem_5006', 'GatherItem_5007', 'GatherItem_5009', 'GatherItem_5011',
    'GatherItem_5012', 'GatherItem_5013', 'GatherItem_5014', 'GatherItem_5017', 'GatherItem_5018', 'GatherItem_5023',
    'GatherItem_5025',
]
LITERAL_Gather_Planes = t.Literal['MapPlane_100000', 'MapPlane_101000']


class Gather(a.GroupBase):
    Targets: t.Tuple[LITERAL_Gather_Targets, ...] = ('GatherEgg', 'GatherCategory_5')
    Planes: t.Tuple[LITERAL_Gather_Planes, ...] = ('MapPlane_100000', 'MapPlane_101000')
    TimeLimit: e.Annotated[int, m.Meta(ge=5, le=240)] = 30
    EggTimeLimit: e.Annotated[int, m.Meta(ge=1, le=60)] = 10
