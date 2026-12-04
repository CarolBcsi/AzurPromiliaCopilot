import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class Grow(a.GroupBase):
    DailyQuest: bool = True
    TeamLevel: bool = True
    TeamKibo: bool = True
    TeamGear: bool = False
    TeamSoul: bool = False
    TeamStar: bool = False
    TargetLevel: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    CrystalReserve: e.Annotated[int, m.Meta(ge=0, le=9999)] = 2
    FruitReserve: e.Annotated[int, m.Meta(ge=0, le=9999)] = 2
    UniReserve: e.Annotated[int, m.Meta(ge=0, le=99999999)] = 100000


LITERAL_Planner_Mode = t.Literal['auto', 'custom']


class Planner(a.GroupBase):
    Mode: LITERAL_Planner_Mode = 'auto'
    NextCap: bool = True


LITERAL_PlannerCharacter1_Character = t.Literal[
    'none', 'team1', 'team2', 'team3', 'avatar', 'CharacterKit_101003', 'CharacterKit_101007', 'CharacterKit_101008',
    'CharacterKit_101010', 'CharacterKit_101014', 'CharacterKit_102001', 'CharacterKit_103002', 'CharacterKit_107001',
    'CharacterKit_107002', 'CharacterKit_107003', 'CharacterKit_108001', 'CharacterKit_108002', 'CharacterKit_108003',
    'CharacterKit_108005', 'CharacterKit_109001', 'CharacterKit_109002', 'CharacterKit_111001', 'CharacterKit_112001',
    'CharacterKit_112002', 'CharacterKit_199003', 'CharacterKit_199008',
]


class PlannerCharacter1(a.GroupBase):
    Character: LITERAL_PlannerCharacter1_Character = 'team1'
    Level: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    Soul: bool = True
    Gear: bool = True
    Star: bool = True
    Kibo: bool = True


class PlannerCharacter2(a.GroupBase):
    Character: LITERAL_PlannerCharacter1_Character = 'team2'
    Level: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    Soul: bool = True
    Gear: bool = True
    Star: bool = True
    Kibo: bool = True


class PlannerCharacter3(a.GroupBase):
    Character: LITERAL_PlannerCharacter1_Character = 'team3'
    Level: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    Soul: bool = True
    Gear: bool = True
    Star: bool = True
    Kibo: bool = True


class PlannerCharacter4(a.GroupBase):
    Character: LITERAL_PlannerCharacter1_Character = 'none'
    Level: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    Soul: bool = True
    Gear: bool = True
    Star: bool = True
    Kibo: bool = True


class PlanOverall(a.DashboardPlanner):
    pass


class PlanExp(a.DashboardPlanner):
    Value: a.T_INT_GE0 = 0
    Total: a.T_INT_GE0 = 0


class PlanUni(a.DashboardPlanner):
    Value: a.T_INT_GE0 = 0
    Total: a.T_INT_GE0 = 0


class PlanFruit(a.DashboardPlanner):
    Value: a.T_INT_GE0 = 0
    Total: a.T_INT_GE0 = 0


class PlanCharacter1(a.DashboardPlanner):
    Value: a.T_INT_GE0 = 0
    Total: a.T_INT_GE0 = 0


class PlanCharacter2(a.DashboardPlanner):
    Value: a.T_INT_GE0 = 0
    Total: a.T_INT_GE0 = 0


class PlanCharacter3(a.DashboardPlanner):
    Value: a.T_INT_GE0 = 0
    Total: a.T_INT_GE0 = 0


class PlanCharacter4(a.DashboardPlanner):
    Value: a.T_INT_GE0 = 0
    Total: a.T_INT_GE0 = 0


class KiboPlanner(a.GroupBase):
    Mode: LITERAL_Planner_Mode = 'auto'
    MaxCodexGoals: e.Annotated[int, m.Meta(ge=0, le=20)] = 5
    MaxLabourGoals: e.Annotated[int, m.Meta(ge=0, le=10)] = 4
    DefaultTrainAttempts: e.Annotated[int, m.Meta(ge=0, le=100)] = 1
    DefaultPotentialLevel: e.Annotated[int, m.Meta(ge=1, le=9)] = 5


LITERAL_KiboPlannerSlot1_Species = t.Literal[
    '_none', 'KiboSpecies_500220', 'KiboSpecies_500313', 'KiboSpecies_500537', 'KiboSpecies_500364',
    'KiboSpecies_500042', 'KiboSpecies_500185', 'KiboSpecies_500360', 'KiboSpecies_500069', 'KiboSpecies_500070',
    'KiboSpecies_500079', 'KiboSpecies_500080', 'KiboSpecies_500081', 'KiboSpecies_500609', 'KiboSpecies_500610',
    'KiboSpecies_500611', 'KiboSpecies_500054', 'KiboSpecies_500055', 'KiboSpecies_500056', 'KiboSpecies_500304',
    'KiboSpecies_500305', 'KiboSpecies_500306', 'KiboSpecies_500026', 'KiboSpecies_500110', 'KiboSpecies_500111',
    'KiboSpecies_500764', 'KiboSpecies_500765', 'KiboSpecies_500766', 'KiboSpecies_500544', 'KiboSpecies_500258',
    'KiboSpecies_500259', 'KiboSpecies_500260', 'KiboSpecies_500244', 'KiboSpecies_500245', 'KiboSpecies_500246',
    'KiboSpecies_500261', 'KiboSpecies_500262', 'KiboSpecies_500263', 'KiboSpecies_500399', 'KiboSpecies_500214',
    'KiboSpecies_500215', 'KiboSpecies_500216', 'KiboSpecies_500211', 'KiboSpecies_500212', 'KiboSpecies_500097',
    'KiboSpecies_500098', 'KiboSpecies_500932', 'KiboSpecies_500933', 'KiboSpecies_500186', 'KiboSpecies_500187',
    'KiboSpecies_500419', 'KiboSpecies_500420', 'KiboSpecies_500421', 'KiboSpecies_500254', 'KiboSpecies_500255',
    'KiboSpecies_500256', 'KiboSpecies_500025', 'KiboSpecies_500057', 'KiboSpecies_500231', 'KiboSpecies_500812',
    'KiboSpecies_500813', 'KiboSpecies_500814', 'KiboSpecies_500516', 'KiboSpecies_500517', 'KiboSpecies_500518',
    'KiboSpecies_500293', 'KiboSpecies_500294', 'KiboSpecies_500295', 'KiboSpecies_500319', 'KiboSpecies_500320',
    'KiboSpecies_500321', 'KiboSpecies_500040', 'KiboSpecies_500041', 'KiboSpecies_500082', 'KiboSpecies_500576',
    'KiboSpecies_500078', 'KiboSpecies_500167', 'KiboSpecies_500168', 'KiboSpecies_500043', 'KiboSpecies_500044',
    'KiboSpecies_500045', 'KiboSpecies_500573', 'KiboSpecies_500574', 'KiboSpecies_500575', 'KiboSpecies_500752',
    'KiboSpecies_500490', 'KiboSpecies_500064', 'KiboSpecies_500065', 'KiboSpecies_500353', 'KiboSpecies_500207',
    'KiboSpecies_500208', 'KiboSpecies_500209', 'KiboSpecies_500129', 'KiboSpecies_500130', 'KiboSpecies_500131',
    'KiboSpecies_500368', 'KiboSpecies_500369', 'KiboSpecies_500370', 'KiboSpecies_500467', 'KiboSpecies_500468',
    'KiboSpecies_500357', 'KiboSpecies_500358', 'KiboSpecies_500037', 'KiboSpecies_500038', 'KiboSpecies_500039',
    'KiboSpecies_500020', 'KiboSpecies_500021', 'KiboSpecies_500022', 'KiboSpecies_500469', 'KiboSpecies_500470',
    'KiboSpecies_500058', 'KiboSpecies_500605', 'KiboSpecies_500606', 'KiboSpecies_500815', 'KiboSpecies_500816',
    'KiboSpecies_500247', 'KiboSpecies_500248', 'KiboSpecies_500249', 'KiboSpecies_500135', 'KiboSpecies_500137',
    'KiboSpecies_500083', 'KiboSpecies_500084', 'KiboSpecies_500085', 'KiboSpecies_500051', 'KiboSpecies_500052',
    'KiboSpecies_500053', 'KiboSpecies_500138', 'KiboSpecies_500139', 'KiboSpecies_500140', 'KiboSpecies_500713',
    'KiboSpecies_500714', 'KiboSpecies_500715', 'KiboSpecies_500066', 'KiboSpecies_500067', 'KiboSpecies_500068',
    'KiboSpecies_500117', 'KiboSpecies_500118', 'KiboSpecies_500354', 'KiboSpecies_500355', 'KiboSpecies_500179',
    'KiboSpecies_500180', 'KiboSpecies_500181', 'KiboSpecies_500557', 'KiboSpecies_500558', 'KiboSpecies_500599',
    'KiboSpecies_500600', 'KiboSpecies_500601', 'KiboSpecies_500751', 'KiboSpecies_500753', 'KiboSpecies_500750',
    'KiboSpecies_500023', 'KiboSpecies_500024', 'KiboSpecies_500817', 'KiboSpecies_500818', 'KiboSpecies_500896',
    'KiboSpecies_500897', 'KiboSpecies_500093', 'KiboSpecies_500156', 'KiboSpecies_500157', 'KiboSpecies_500158',
    'KiboSpecies_500001', 'KiboSpecies_500092', 'KiboSpecies_500133', 'KiboSpecies_500134', 'KiboSpecies_500206',
    'KiboSpecies_500365', 'KiboSpecies_500366', 'KiboSpecies_500367', 'KiboSpecies_500095', 'KiboSpecies_500096',
    'KiboSpecies_500819', 'KiboSpecies_500820', 'KiboSpecies_500371', 'KiboSpecies_500602', 'KiboSpecies_500747',
    'KiboSpecies_500297', 'KiboSpecies_500298', 'KiboSpecies_500120', 'KiboSpecies_500035', 'KiboSpecies_500123',
    'KiboSpecies_500124', 'KiboSpecies_500125', 'KiboSpecies_500046', 'KiboSpecies_500047', 'KiboSpecies_500048',
    'KiboSpecies_500164', 'KiboSpecies_500165', 'KiboSpecies_500166', 'KiboSpecies_500748', 'KiboSpecies_500132',
    'KiboSpecies_500213', 'KiboSpecies_500005', 'KiboSpecies_500006', 'KiboSpecies_500007', 'KiboSpecies_500126',
    'KiboSpecies_500127', 'KiboSpecies_500128', 'KiboSpecies_500147', 'KiboSpecies_500148', 'KiboSpecies_500149',
    'KiboSpecies_500114', 'KiboSpecies_500115', 'KiboSpecies_500116', 'KiboSpecies_500002', 'KiboSpecies_500003',
    'KiboSpecies_500004', 'KiboSpecies_500173', 'KiboSpecies_500174', 'KiboSpecies_500175',
]
LITERAL_KiboPlannerSlot1_GoalKind = t.Literal['codex', 'combat_build', 'labour_build', 'factor_farm']
LITERAL_KiboPlannerSlot1_RouteSource = t.Literal['auto', 'boss_only', 'wild_only', 'egg_only', 'all']


class KiboPlannerSlot1(a.GroupBase):
    Species: LITERAL_KiboPlannerSlot1_Species = '_none'
    GoalKind: LITERAL_KiboPlannerSlot1_GoalKind = 'combat_build'
    TargetCount: e.Annotated[int, m.Meta(ge=1, le=999)] = 1
    TargetLevel: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    TargetStarSoul: e.Annotated[int, m.Meta(ge=0, le=21)] = 21
    TrainAttempts: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    TargetPotential: e.Annotated[int, m.Meta(ge=0, le=9)] = 5
    TargetDna: str = ''
    RouteSource: LITERAL_KiboPlannerSlot1_RouteSource = 'auto'


class KiboPlannerSlot2(a.GroupBase):
    Species: LITERAL_KiboPlannerSlot1_Species = '_none'
    GoalKind: LITERAL_KiboPlannerSlot1_GoalKind = 'combat_build'
    TargetCount: e.Annotated[int, m.Meta(ge=1, le=999)] = 1
    TargetLevel: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    TargetStarSoul: e.Annotated[int, m.Meta(ge=0, le=21)] = 21
    TrainAttempts: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    TargetPotential: e.Annotated[int, m.Meta(ge=0, le=9)] = 5
    TargetDna: str = ''
    RouteSource: LITERAL_KiboPlannerSlot1_RouteSource = 'auto'


class KiboPlannerSlot3(a.GroupBase):
    Species: LITERAL_KiboPlannerSlot1_Species = '_none'
    GoalKind: LITERAL_KiboPlannerSlot1_GoalKind = 'combat_build'
    TargetCount: e.Annotated[int, m.Meta(ge=1, le=999)] = 1
    TargetLevel: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    TargetStarSoul: e.Annotated[int, m.Meta(ge=0, le=21)] = 21
    TrainAttempts: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    TargetPotential: e.Annotated[int, m.Meta(ge=0, le=9)] = 5
    TargetDna: str = ''
    RouteSource: LITERAL_KiboPlannerSlot1_RouteSource = 'auto'


class KiboPlannerSlot4(a.GroupBase):
    Species: LITERAL_KiboPlannerSlot1_Species = '_none'
    GoalKind: LITERAL_KiboPlannerSlot1_GoalKind = 'combat_build'
    TargetCount: e.Annotated[int, m.Meta(ge=1, le=999)] = 1
    TargetLevel: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    TargetStarSoul: e.Annotated[int, m.Meta(ge=0, le=21)] = 21
    TrainAttempts: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    TargetPotential: e.Annotated[int, m.Meta(ge=0, le=9)] = 5
    TargetDna: str = ''
    RouteSource: LITERAL_KiboPlannerSlot1_RouteSource = 'auto'


class KiboPlannerSlot5(a.GroupBase):
    Species: LITERAL_KiboPlannerSlot1_Species = '_none'
    GoalKind: LITERAL_KiboPlannerSlot1_GoalKind = 'combat_build'
    TargetCount: e.Annotated[int, m.Meta(ge=1, le=999)] = 1
    TargetLevel: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    TargetStarSoul: e.Annotated[int, m.Meta(ge=0, le=21)] = 21
    TrainAttempts: e.Annotated[int, m.Meta(ge=0, le=100)] = 0
    TargetPotential: e.Annotated[int, m.Meta(ge=0, le=9)] = 5
    TargetDna: str = ''
    RouteSource: LITERAL_KiboPlannerSlot1_RouteSource = 'auto'
