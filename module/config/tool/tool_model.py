import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class GameSettings(a.GroupBase):
    AutoCalibrate: bool = True
    DisableBossIntro: bool = True
    LockMinimapDirection: bool = True
    HideDamageNumbers: bool = False


LITERAL_TeamSet_Action = t.Literal['plan', 'kibo', 'restore']
LITERAL_TeamSet_Mode = t.Literal['auto', 'custom']
LITERAL_TeamSet_KiboMode = t.Literal['guide', 'mark', 'keep']
LITERAL_TeamSet_KiboHome = t.Literal['skip', 'use']
LITERAL_TeamSet_ActiveSquad = t.Literal['lagging', 'squad1', 'keep']


class TeamSet(a.GroupBase):
    Action: LITERAL_TeamSet_Action = 'plan'
    Mode: LITERAL_TeamSet_Mode = 'auto'
    Squads: e.Annotated[int, m.Meta(ge=1, le=3)] = 2
    Squad1: str = ''
    Squad2: str = ''
    Squad3: str = ''
    Exclude: str = ''
    KiboMode: LITERAL_TeamSet_KiboMode = 'guide'
    KiboHome: LITERAL_TeamSet_KiboHome = 'skip'
    ActiveSquad: LITERAL_TeamSet_ActiveSquad = 'lagging'
    DryRun: bool = False


LITERAL_PresetApply_Profile = t.Literal['casual', 'full_auto', 'shiny_hunter']


class PresetApply(a.GroupBase):
    Profile: LITERAL_PresetApply_Profile = 'casual'
    DryRun: bool = False


LITERAL_Stroll_Maps = t.Literal['all', 'MapPlane_100000', 'MapPlane_101000', 'MapPlane_200000']


class Stroll(a.GroupBase):
    Maps: LITERAL_Stroll_Maps = 'all'
    Radius: e.Annotated[int, m.Meta(ge=50, le=150)] = 100
    Scan: bool = True
    Census: bool = True
    RadarRefresh: bool = False
