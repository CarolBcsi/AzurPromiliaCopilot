import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_MapSettings_IdleAction = t.Literal['stay_there', 'goto_main', 'stop_game']


class MapSettings(a.GroupBase):
    Serial: str = ''
    IntervalMinutes: e.Annotated[int, m.Meta(ge=5, le=1440)] = 60
    IdleAction: LITERAL_MapSettings_IdleAction = 'stay_there'
