import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_Game_Platform = t.Literal['android', 'cloud_web', 'win_pc']
LITERAL_Game_PackageName = t.Literal[
    'auto', 'com.manjuu.promilia', 'com.manjuu.promilia.bilibili', 'com.manjuu.promilia.jp', 'com.manjuu.promilia.en',
]


class Game(a.GroupBase):
    Platform: LITERAL_Game_Platform = 'android'
    PackageName: LITERAL_Game_PackageName = 'auto'


LITERAL_CloudGame_Quality = t.Literal['raw', 'uhd', 'hd', 'sd']
LITERAL_CloudGame_Fps = t.Literal['30', '60']


class CloudGame(a.GroupBase):
    BrowserPath: str = 'auto'
    Headless: bool = True
    Quality: LITERAL_CloudGame_Quality = 'raw'
    Fps: LITERAL_CloudGame_Fps = '30'
    IdleExit: bool = True
