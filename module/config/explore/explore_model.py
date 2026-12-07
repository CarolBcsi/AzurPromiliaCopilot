import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_Explore_Planes = t.Literal['MapPlane_100000', 'MapPlane_101000']


class Explore(a.GroupBase):
    Planes: t.Tuple[LITERAL_Explore_Planes, ...] = ('MapPlane_100000', 'MapPlane_101000')
    TimeLimit: e.Annotated[int, m.Meta(ge=5, le=240)] = 30


LITERAL_WorldExplore_Categories = t.Literal[
    'astraxiom', 'wumi', 'readable', 'scenic', 'facility', 'boss', 'puzzle', 'kibo_egg', 'chest', 'minigame',
]
LITERAL_WorldExplore_BossAction = t.Literal['catch_missing', 'catch_all', 'kill_only']
LITERAL_WorldExplore_PuzzleGrid = t.Literal['auto_setup', 'use_existing', 'squad_only']
LITERAL_WorldExplore_MinigameMode = t.Literal['after_pure', 'always', False]
LITERAL_WorldExplore_RegionMode = t.Literal['auto', 'custom']
LITERAL_WorldExplore_Regions = t.Literal[
    'MapRegion_100001', 'MapRegion_100002', 'MapRegion_100003', 'MapRegion_100004', 'MapRegion_100005',
    'MapRegion_101001', 'MapRegion_101002', 'MapRegion_101003', 'MapRegion_101004', 'MapPlane_200000',
]
LITERAL_WorldExplore_Planes = t.Literal['MapPlane_100000', 'MapPlane_101000', 'MapPlane_200000']


class WorldExplore(a.GroupBase):
    Categories: t.Tuple[LITERAL_WorldExplore_Categories, ...] = (
        'astraxiom', 'wumi', 'readable', 'scenic', 'facility', 'boss', 'puzzle', 'kibo_egg', 'chest',
    )
    BossAction: LITERAL_WorldExplore_BossAction = 'catch_missing'
    BossCardReserve: e.Annotated[int, m.Meta(ge=0, le=100)] = 5
    PuzzleGrid: LITERAL_WorldExplore_PuzzleGrid = 'auto_setup'
    PuzzleGridOrder: str = '火,风,地,木,冰,水,雷,光,暗'
    IncludeChests: bool = True
    MinigameMode: LITERAL_WorldExplore_MinigameMode = 'after_pure'
    RegionMode: LITERAL_WorldExplore_RegionMode = 'auto'
    Regions: t.Tuple[LITERAL_WorldExplore_Regions, ...] = (
        'MapRegion_100001', 'MapRegion_100002', 'MapRegion_100003', 'MapRegion_100004', 'MapRegion_100005',
        'MapRegion_101001', 'MapRegion_101002', 'MapRegion_101003', 'MapRegion_101004', 'MapPlane_200000',
    )
    Planes: t.Tuple[LITERAL_WorldExplore_Planes, ...] = ('MapPlane_100000', 'MapPlane_101000', 'MapPlane_200000')
    AutoContinue: bool = True
    TimeLimit: e.Annotated[int, m.Meta(ge=5, le=240)] = 30
