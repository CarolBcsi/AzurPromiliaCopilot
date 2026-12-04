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
