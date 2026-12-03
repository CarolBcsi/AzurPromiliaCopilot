import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class Grow(a.GroupBase):
    DailyQuest: bool = True
    TeamLevel: bool = True
    TeamKibo: bool = True
    TeamGear: bool = False
    TeamSoul: bool = False
    TeamStar: bool = False
    TargetLevel: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    CrystalReserve: e.Annotated[int, m.Meta(ge=0, le=9999)] = 2
    FruitReserve: e.Annotated[int, m.Meta(ge=0, le=9999)] = 2
    UniReserve: e.Annotated[int, m.Meta(ge=0, le=99999999)] = 100000
