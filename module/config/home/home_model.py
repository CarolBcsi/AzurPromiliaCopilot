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


LITERAL_HomeFarm_Seed = t.Literal['GoldWheat']


class HomeFarm(a.GroupBase):
    Enable: bool = True
    Seed: LITERAL_HomeFarm_Seed = 'GoldWheat'
    SeedsPerRun: e.Annotated[int, m.Meta(ge=1, le=99)] = 16
    SeedReserve: e.Annotated[int, m.Meta(ge=0, le=9999)] = 0


LITERAL_HomeCook_Recipe = t.Literal['SmallBiscuit']


class HomeCook(a.GroupBase):
    Enable: bool = True
    Recipe: LITERAL_HomeCook_Recipe = 'SmallBiscuit'
    TargetStock: e.Annotated[int, m.Meta(ge=1, le=999)] = 20
    MaterialReserve: e.Annotated[int, m.Meta(ge=0, le=9999)] = 0


class HomeFeed(a.GroupBase):
    Enable: bool = True
    TargetSatiety: e.Annotated[int, m.Meta(ge=0, le=99999)] = 1000
    UseBiscuit: bool = True
    UseMushroom: bool = False
    UseBlueberry: bool = False
    UseSprout: bool = False
    UseApple: bool = False


class HomeOrder(a.GroupBase):
    Enable: bool = True
    MaxSubmit: e.Annotated[int, m.Meta(ge=0, le=15)] = 15
