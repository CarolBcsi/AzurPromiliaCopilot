import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class StoryQuest(a.GroupBase):
    Status: str = ''
    TryAgain: bool = False
    TimeLimit: e.Annotated[int, m.Meta(ge=5, le=240)] = 30
