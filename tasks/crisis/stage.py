"""
The stages of 危机讨伐 (crisis), by tier (the difficulty column at the left of the catalog).
Every stage of a tier costs 1 ticket of that tier: tier II gold feathers, tier III blue crystals.

The option names of `Crisis.Stage` in module/config/combat/combat.args.yaml are the `name` here.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class CrisisStage:
    name: str
    # I, II, III
    tier: str
    cn: str
    en: str


STAGES = [
    CrisisStage('BlockedRoute', 'II', '被阻截的路线', 'Blocked Route'),
    CrisisStage('SaveTheHerbs', 'II', '管管奇波，救救草药', 'Kibo, Save the Herbs'),
    CrisisStage('WindDance', 'III', '逐风舞步', 'Dance with the Wind'),
    CrisisStage('FavorOnTheWay', 'III', '顺路帮个忙', 'A Favor on the Way'),
    CrisisStage('BoarKing', 'III', '猪王争霸', 'Boar King Contest'),
    CrisisStage('GoodChance', 'III', '好机会', 'Good Chance'),
    CrisisStage('WrongStep', 'III', '我踩错地方了', 'Wrong Step'),
    CrisisStage('DizzyDance', 'III', '迷幻之舞', 'Dizzy Dance'),
]


def find_stage(name):
    """
    Raises:
        KeyError:
    """
    for stage in STAGES:
        if stage.name == name:
            return stage
    raise KeyError(f'No such crisis stage: {name}')
