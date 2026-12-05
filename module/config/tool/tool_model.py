import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_Stroll_Maps = t.Literal['all', 'MapPlane_100000', 'MapPlane_101000', 'MapPlane_200000']


class Stroll(a.GroupBase):
    Maps: LITERAL_Stroll_Maps = 'all'
    Radius: e.Annotated[int, m.Meta(ge=50, le=150)] = 100
    Scan: bool = True
    Census: bool = True
    RadarRefresh: bool = False
