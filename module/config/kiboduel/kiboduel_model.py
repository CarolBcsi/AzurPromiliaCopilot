import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class KiboDuel(a.GroupBase):
    DailyTarget: e.Annotated[int, m.Meta(ge=0, le=5)] = 1
    WeeklyTarget: e.Annotated[int, m.Meta(ge=0, le=21)] = 3
