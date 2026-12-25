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
LITERAL_TeamSet_ActiveSquad = t.Literal['squad1', 'lagging', 'keep']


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
    ActiveSquad: LITERAL_TeamSet_ActiveSquad = 'squad1'
    DryRun: bool = False


LITERAL_PresetApply_Profile = t.Literal['casual', 'full_auto', 'shiny_hunter']
LITERAL_PresetApply_FarmSpecies = t.Literal[
    'keep', 'KiboSpecies_500537', 'KiboSpecies_500364', 'KiboSpecies_500042', 'KiboSpecies_500185',
    'KiboSpecies_500360', 'KiboSpecies_500212', 'KiboSpecies_500933', 'KiboSpecies_500187', 'KiboSpecies_500256',
    'KiboSpecies_500231', 'KiboSpecies_500814', 'KiboSpecies_500295', 'KiboSpecies_500082', 'KiboSpecies_500209',
    'KiboSpecies_500131', 'KiboSpecies_500370', 'KiboSpecies_500816', 'KiboSpecies_500053', 'KiboSpecies_500140',
    'KiboSpecies_500715', 'KiboSpecies_500068', 'KiboSpecies_500601', 'KiboSpecies_500024', 'KiboSpecies_500367',
    'KiboSpecies_500820', 'KiboSpecies_500213', 'KiboSpecies_500220', 'KiboSpecies_500313', 'KiboSpecies_500069',
    'KiboSpecies_500070', 'KiboSpecies_500304', 'KiboSpecies_500305', 'KiboSpecies_500306', 'KiboSpecies_500110',
    'KiboSpecies_500258', 'KiboSpecies_500244', 'KiboSpecies_500261', 'KiboSpecies_500399', 'KiboSpecies_500214',
    'KiboSpecies_500215', 'KiboSpecies_500216', 'KiboSpecies_500211', 'KiboSpecies_500097', 'KiboSpecies_500098',
    'KiboSpecies_500932', 'KiboSpecies_500186', 'KiboSpecies_500419', 'KiboSpecies_500420', 'KiboSpecies_500421',
    'KiboSpecies_500254', 'KiboSpecies_500255', 'KiboSpecies_500025', 'KiboSpecies_500057', 'KiboSpecies_500812',
    'KiboSpecies_500813', 'KiboSpecies_500516', 'KiboSpecies_500517', 'KiboSpecies_500518', 'KiboSpecies_500293',
    'KiboSpecies_500294', 'KiboSpecies_500040', 'KiboSpecies_500041', 'KiboSpecies_500576', 'KiboSpecies_500043',
    'KiboSpecies_500044', 'KiboSpecies_500045', 'KiboSpecies_500573', 'KiboSpecies_500574', 'KiboSpecies_500575',
    'KiboSpecies_500064', 'KiboSpecies_500065', 'KiboSpecies_500353', 'KiboSpecies_500207', 'KiboSpecies_500208',
    'KiboSpecies_500129', 'KiboSpecies_500130', 'KiboSpecies_500368', 'KiboSpecies_500369', 'KiboSpecies_500467',
    'KiboSpecies_500468', 'KiboSpecies_500357', 'KiboSpecies_500358', 'KiboSpecies_500037', 'KiboSpecies_500038',
    'KiboSpecies_500039', 'KiboSpecies_500020', 'KiboSpecies_500021', 'KiboSpecies_500022', 'KiboSpecies_500469',
    'KiboSpecies_500470', 'KiboSpecies_500058', 'KiboSpecies_500605', 'KiboSpecies_500606', 'KiboSpecies_500815',
    'KiboSpecies_500247', 'KiboSpecies_500248', 'KiboSpecies_500249', 'KiboSpecies_500135', 'KiboSpecies_500137',
    'KiboSpecies_500083', 'KiboSpecies_500084', 'KiboSpecies_500085', 'KiboSpecies_500051', 'KiboSpecies_500052',
    'KiboSpecies_500138', 'KiboSpecies_500139', 'KiboSpecies_500713', 'KiboSpecies_500714', 'KiboSpecies_500066',
    'KiboSpecies_500067', 'KiboSpecies_500117', 'KiboSpecies_500118', 'KiboSpecies_500354', 'KiboSpecies_500355',
    'KiboSpecies_500179', 'KiboSpecies_500180', 'KiboSpecies_500181', 'KiboSpecies_500557', 'KiboSpecies_500558',
    'KiboSpecies_500599', 'KiboSpecies_500600', 'KiboSpecies_500023', 'KiboSpecies_500817', 'KiboSpecies_500818',
    'KiboSpecies_500896', 'KiboSpecies_500897', 'KiboSpecies_500093', 'KiboSpecies_500156', 'KiboSpecies_500157',
    'KiboSpecies_500158', 'KiboSpecies_500001', 'KiboSpecies_500092', 'KiboSpecies_500133', 'KiboSpecies_500134',
    'KiboSpecies_500206', 'KiboSpecies_500365', 'KiboSpecies_500366', 'KiboSpecies_500095', 'KiboSpecies_500096',
    'KiboSpecies_500819', 'KiboSpecies_500371', 'KiboSpecies_500120', 'KiboSpecies_500035', 'KiboSpecies_500123',
    'KiboSpecies_500124', 'KiboSpecies_500125', 'KiboSpecies_500046', 'KiboSpecies_500047', 'KiboSpecies_500048',
    'KiboSpecies_500164', 'KiboSpecies_500165', 'KiboSpecies_500166', 'KiboSpecies_500132', 'KiboSpecies_500005',
    'KiboSpecies_500006', 'KiboSpecies_500007', 'KiboSpecies_500126', 'KiboSpecies_500127', 'KiboSpecies_500128',
    'KiboSpecies_500147', 'KiboSpecies_500148', 'KiboSpecies_500149', 'KiboSpecies_500114', 'KiboSpecies_500115',
    'KiboSpecies_500116', 'KiboSpecies_500002', 'KiboSpecies_500003', 'KiboSpecies_500004', 'KiboSpecies_500173',
    'KiboSpecies_500174', 'KiboSpecies_500175',
]


class PresetApply(a.GroupBase):
    Profile: LITERAL_PresetApply_Profile = 'casual'
    FarmSpecies: LITERAL_PresetApply_FarmSpecies = 'keep'
    DryRun: bool = False


LITERAL_Stroll_Maps = t.Literal['all', 'MapPlane_100000', 'MapPlane_101000', 'MapPlane_200000']


class Stroll(a.GroupBase):
    Maps: LITERAL_Stroll_Maps = 'all'
    Radius: e.Annotated[int, m.Meta(ge=50, le=150)] = 100
    Scan: bool = True
    Census: bool = True
    RadarRefresh: bool = False
