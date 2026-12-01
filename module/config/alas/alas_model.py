import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_Game_PackageName = t.Literal['auto', 'com.manjuu.promilia']


class Game(a.GroupBase):
    PackageName: LITERAL_Game_PackageName = 'auto'
