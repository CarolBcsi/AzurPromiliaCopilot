import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class Home(a.GroupBase):
    RunInterval: e.Annotated[int, m.Meta(ge=1, le=24)] = 4


class HomeCollect(a.GroupBase):
    Enable: bool = True


LITERAL_HomeFarm_Seed = t.Literal['HomeSeed_1']


class HomeFarm(a.GroupBase):
    Enable: bool = True
    Seed: LITERAL_HomeFarm_Seed = 'HomeSeed_1'
    SeedsPerRun: e.Annotated[int, m.Meta(ge=1, le=99)] = 16
    SeedReserve: e.Annotated[int, m.Meta(ge=0, le=9999)] = 0


LITERAL_HomeCook_Recipe = t.Literal[
    'HomeCooking_1001', 'HomeCooking_1002', 'HomeCooking_1003', 'HomeCooking_1004', 'HomeCooking_1005',
    'HomeCooking_1006', 'HomeCooking_1007', 'HomeCooking_1008', 'HomeCooking_1009', 'HomeCooking_1010',
    'HomeCooking_1011', 'HomeCooking_1012', 'HomeCooking_1013', 'HomeCooking_1014', 'HomeCooking_1015',
    'HomeCooking_1016', 'HomeCooking_1017', 'HomeCooking_1018', 'HomeCooking_1019', 'HomeCooking_1020',
    'HomeCooking_1021', 'HomeCooking_1022', 'HomeCooking_1023', 'HomeCooking_1024', 'HomeCooking_1025',
    'HomeCooking_1026', 'HomeCooking_1027', 'HomeCooking_1028', 'HomeCooking_1029', 'HomeCooking_1030',
    'HomeCooking_1031', 'HomeCooking_1032', 'HomeCooking_1033', 'HomeCooking_1034', 'HomeCooking_1035',
    'HomeCooking_1037', 'HomeCooking_1038', 'HomeCooking_1039', 'HomeCooking_1041', 'HomeCooking_1043',
    'HomeCooking_1044', 'HomeCooking_1045', 'HomeCooking_1046', 'HomeCooking_1048', 'HomeCooking_1049',
    'HomeCooking_1051', 'HomeCooking_1054', 'HomeCooking_1055', 'HomeCooking_1062', 'HomeCooking_1063',
]


class HomeCook(a.GroupBase):
    Enable: bool = True
    Recipe: LITERAL_HomeCook_Recipe = 'HomeCooking_1051'
    TargetStock: e.Annotated[int, m.Meta(ge=1, le=999)] = 20
    MaterialReserve: e.Annotated[int, m.Meta(ge=0, le=9999)] = 0


LITERAL_HomeFeed_Foods = t.Literal[
    'HomeFood_9002901', 'HomeFood_306006', 'HomeFood_306004', 'HomeFood_306001', 'HomeFood_306000',
]


class HomeFeed(a.GroupBase):
    Enable: bool = True
    TargetSatiety: e.Annotated[int, m.Meta(ge=0, le=99999)] = 1000
    Foods: t.Tuple[LITERAL_HomeFeed_Foods, ...] = ('HomeFood_9002901',)


class HomeOrder(a.GroupBase):
    Enable: bool = True
    MaxSubmit: e.Annotated[int, m.Meta(ge=0, le=15)] = 15
