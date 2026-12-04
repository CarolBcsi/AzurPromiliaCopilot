import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_KiboCatch_Mode = t.Literal['codex', 'farm', 'planner']
LITERAL_KiboCatch_Species = t.Literal[
    'any', 'KiboSpecies_500001', 'KiboSpecies_500003', 'KiboSpecies_500004', 'KiboSpecies_500006', 'KiboSpecies_500020',
    'KiboSpecies_500021', 'KiboSpecies_500022', 'KiboSpecies_500023', 'KiboSpecies_500024', 'KiboSpecies_500025',
    'KiboSpecies_500037', 'KiboSpecies_500038', 'KiboSpecies_500039', 'KiboSpecies_500040', 'KiboSpecies_500041',
    'KiboSpecies_500043', 'KiboSpecies_500044', 'KiboSpecies_500045', 'KiboSpecies_500046', 'KiboSpecies_500047',
    'KiboSpecies_500048', 'KiboSpecies_500057', 'KiboSpecies_500058', 'KiboSpecies_500064', 'KiboSpecies_500065',
    'KiboSpecies_500066', 'KiboSpecies_500067', 'KiboSpecies_500068', 'KiboSpecies_500069', 'KiboSpecies_500070',
    'KiboSpecies_500082', 'KiboSpecies_500083', 'KiboSpecies_500084', 'KiboSpecies_500085', 'KiboSpecies_500092',
    'KiboSpecies_500093', 'KiboSpecies_500095', 'KiboSpecies_500096', 'KiboSpecies_500097', 'KiboSpecies_500098',
    'KiboSpecies_500110', 'KiboSpecies_500115', 'KiboSpecies_500120', 'KiboSpecies_500123', 'KiboSpecies_500124',
    'KiboSpecies_500127', 'KiboSpecies_500129', 'KiboSpecies_500130', 'KiboSpecies_500132', 'KiboSpecies_500133',
    'KiboSpecies_500134', 'KiboSpecies_500138', 'KiboSpecies_500148', 'KiboSpecies_500149', 'KiboSpecies_500156',
    'KiboSpecies_500157', 'KiboSpecies_500158', 'KiboSpecies_500165', 'KiboSpecies_500166', 'KiboSpecies_500180',
    'KiboSpecies_500181', 'KiboSpecies_500182', 'KiboSpecies_500186', 'KiboSpecies_500187', 'KiboSpecies_500206',
    'KiboSpecies_500207', 'KiboSpecies_500208', 'KiboSpecies_500209', 'KiboSpecies_500213', 'KiboSpecies_500215',
    'KiboSpecies_500216', 'KiboSpecies_500220', 'KiboSpecies_500244', 'KiboSpecies_500248', 'KiboSpecies_500255',
    'KiboSpecies_500256', 'KiboSpecies_500258', 'KiboSpecies_500261', 'KiboSpecies_500293', 'KiboSpecies_500304',
    'KiboSpecies_500313', 'KiboSpecies_500354', 'KiboSpecies_500355', 'KiboSpecies_500357', 'KiboSpecies_500365',
    'KiboSpecies_500366', 'KiboSpecies_500367', 'KiboSpecies_500368', 'KiboSpecies_500369', 'KiboSpecies_500370',
    'KiboSpecies_500371', 'KiboSpecies_500399', 'KiboSpecies_500468', 'KiboSpecies_500469', 'KiboSpecies_500470',
    'KiboSpecies_500516', 'KiboSpecies_500517', 'KiboSpecies_500562', 'KiboSpecies_500574', 'KiboSpecies_500599',
    'KiboSpecies_500600',
]
LITERAL_KiboCatch_Card = t.Literal['cheapest', 'white', 'green', 'blue', 'purple', 'gold']
LITERAL_KiboCatch_FarmMethod = t.Literal['auto', 'boss_only', 'wild_only']
LITERAL_KiboCatch_ShinyBossAction = t.Literal['abort', 'starlink_only']


class KiboCatch(a.GroupBase):
    Mode: LITERAL_KiboCatch_Mode = 'codex'
    DailyTarget: e.Annotated[int, m.Meta(ge=0, le=30)] = 1
    WeeklyTarget: e.Annotated[int, m.Meta(ge=0, le=100)] = 10
    Species: LITERAL_KiboCatch_Species = 'any'
    Card: LITERAL_KiboCatch_Card = 'cheapest'
    CardReserve: e.Annotated[int, m.Meta(ge=0, le=9999)] = 5
    FarmSpecies: str = '森彩灵蝶'
    FarmFamily: bool = True
    FarmMethod: LITERAL_KiboCatch_FarmMethod = 'auto'
    FarmCount: e.Annotated[int, m.Meta(ge=1, le=99)] = 10
    BossCardReserve: e.Annotated[int, m.Meta(ge=0, le=999)] = 5
    ShinyBossAction: LITERAL_KiboCatch_ShinyBossAction = 'abort'
