from dataclasses import dataclass
from typing import ClassVar, NamedTuple, Optional, Tuple

from module.ocr.keyword import Keyword


class Habitat(NamedTuple):
    """A habitat point of the 奇波栖息地 map: a big-map label or a teleport landing (world_borthpos)"""
    # world_borthpos id
    point: int
    plane: int
    # (x, z) metres
    position: tuple
    # MapPlace id, 0 if none (河间廊桥, 日渡塔遗迹, landing points outside places)
    place: int
    region: int


class KiboWork(NamedTuple):
    """A labour of a species (pet_home_talent)"""
    # KiboLabour id
    labour: int
    # (min, max) of the labour score
    score: tuple
    # (min, max) of the score upper limit (laborScoreUpperLimit)
    score_upper: tuple = ()


@dataclass(repr=False, eq=False)
class KiboLabour(Keyword):
    """A labour type of 劳作管理 (home_labor_type), e.g. 伐木, 采矿"""


@dataclass(repr=False, eq=False)
class KiboSpecies(Keyword):
    """A kibo species (pet), e.g. 迅狼"""

    # Element ids (element_type), main element first
    element: Tuple[int, ...]
    # 奇波阶别 (petrare)
    rarity: int
    catchable: bool
    # Catching parameters of the table (catchHP, catchModulus)
    catch_hp: int
    catch_modulus: int
    # Game path of the icon, e.g. 'UI/Icon/Pet/tex_icon_pet_500001.png'
    icon: str
    # 奇波栖息地 points of the habitat map (iconographyMapPos, both groups merged)
    habitat: Tuple[Habitat, ...]
    # Labours in the homestead, () if none
    labour: Tuple[KiboWork, ...]
    # Homestead body size (pet_home_size: 1 小型 ... 4 超大型), 0 if none
    size: int
    # ((plane id, number of static wild placements), ...)
    wild: Tuple[tuple, ...]
    # Enemies (enemy ids) that are this species when caught
    enemies: Tuple[int, ...]
    # Home talent groups it can have: ((HomeTalent group, min level, max level), ...)
    talents: Tuple[tuple, ...] = ()
    # Homestead satiety, speed of watering and of feeding (pet_home_talent)
    satiety: int = 0
    water_speed: int = 0
    feed_speed: int = 0
    # Evolution family & chain (pet.petGroup / evoFrom / evoNext / evoLevelNeed / evoItems)
    pet_group: int = 0
    pet_group_name: str = ''
    evo_from: int = 0
    evo_next: int = 0
    evo_level_need: int = 0
    evo_items: Tuple[tuple, ...] = ()
    # StarSoul track & Echo item id (pet.petStarSoulId / petStarSoulItem)
    starsoul_id: int = 0
    starsoul_item: int = 0
    # DNA & recommended build attributes (pet.innateDna / specialDna / attrRecommend / dnaRecommend)
    innate_dna: Tuple[int, ...] = ()
    special_dna: Tuple[int, ...] = ()
    attr_recommend: Tuple[int, ...] = ()
    dna_recommend: Tuple[int, ...] = ()
    is_mutation: bool = False

    @property
    def habitat_places(self):
        from tasks.map.keywords import MapPlace
        return [MapPlace.instances[h.place] for h in self.habitat if h.place in MapPlace.instances]


@dataclass(repr=False, eq=False)
class KiboEgg(Keyword):
    """A kibo egg (pet_egg), e.g. 苗鸡蛋"""

    rarity: int
    element: int
    # Game path of the egg icon
    icon: str
    # KiboSpecies id when the egg names its species ('苗鸡蛋', 可以孵化出苗鸡的蛋), 0 otherwise
    pet: int
    # Hatching time in seconds (eggTime)
    hatch_seconds: int
    # world_item id of the egg model, shared by several eggs
    world_item: int

    @property
    def pet_keyword(self) -> Optional[KiboSpecies]:
        return KiboSpecies.instances.get(self.pet)


@dataclass(repr=False, eq=False)
class StarlinkCardKind(Keyword):
    """
    A kind of 星结卡, the card kibo are caught with (pet_catchitem), named after its item, e.g. 普通的星结卡.
    The id is the card type (the item's subId).
    """

    # common_item id of the card, 0 for the fixed one without an item
    item: int
    # Catch value of the card (catchModulus): a kibo's catch_hp against it
    power: int
    # Item quality 0 white, 1 green, 2 blue, 3 purple, 4 gold
    quality: int
    # Order of the cards from the weakest (pet_catchitem rarityOrder)
    rarity_order: int
    # A card that always catches (fixedValue)
    fixed: bool = False
    # pet_catchitem bossStartNum and bossUpRate by boss tier
    boss_start_num: Tuple[int, ...] = ()
    boss_up_rate: Tuple[int, ...] = ()

    QUALITY_COLOURS: ClassVar = ('white', 'green', 'blue', 'purple', 'gold')

    @property
    def colour(self):
        return self.QUALITY_COLOURS[self.quality] if 0 <= self.quality < len(self.QUALITY_COLOURS) else ''


@dataclass(repr=False, eq=False)
class KiboSource(Keyword):
    """
    Where a codex species can be obtained (kibo_sources of the projection), named after the species; the id is the
    KiboSpecies id. Positions are world (x, z) metres. In the open world that is a fight or a world boss, nothing else:
    the kibo figures of a scene (category 'kibo' of objects.json) have no enemy group, they wait for a quest or live in
    a town (docs/DATA.md). Those with changing kibo have a condition, random_fights; which camps wait for the main
    story is in RouteTarget.appear, see tasks/kibo/camp_story.py.
    """

    # Codex number and suffix (NO.12A)
    codex: int
    codex_suffix: str
    rarity: int
    catchable: bool
    # ((plane, x, z, kind, world_enemy_group, levels), ...) the fights it is in (kind enemy_fixed or boss) but those a
    # quest turns on; the highest level there at the map levels I to VII, 0 where the map has none
    fights: Tuple[tuple, ...] = ()
    # ((plane, x, z, world_enemy_group, levels, trial, hours, weight), ...) the lists it is on at the camps with
    # changing kibo (enemy_random, world_enemy_group_random). A camp has one of its groups at a time, by the weight in
    # percent; trial 'before' / 'after': until / once 群星的试炼·一 is done; hours 'day' / 'night'; '' for always
    random_fights: Tuple[tuple, ...] = ()
    # WorldBoss ids
    bosses: Tuple[int, ...] = ()
    # KiboEgg ids of the eggs that hatch it
    eggs: Tuple[int, ...] = ()
    # ((egg, shop good, shop), ...) the shop goods selling those eggs
    egg_shops: Tuple[tuple, ...] = ()
    # ((egg, plane, x, z), ...) their wild placements
    egg_wild: Tuple[tuple, ...] = ()
    # world_borthpos ids of its points on the codex habitat map
    habitat: Tuple[int, ...] = ()
    # The codex's hint for a species not found yet, and its map / region (MapRegion ids, 0 if none)
    hint: str = ''
    hint_plane: int = 0
    hint_region: int = 0
    # Raw petDailyRefreshProb of the species
    refresh: str = ''


class StarSoulNode(NamedTuple):
    """One node of a 奇波星魂 track (pet_starsoul)"""
    id: int
    group: int
    node: int
    type: int
    unlock_level: int
    echo_count: int
    cost: Tuple[tuple, ...] = ()
    return_echo: int = 0
    return_items: Tuple[tuple, ...] = ()
    skill_gain: int = 0
    attributes: str = ''


@dataclass(repr=False, eq=False)
class KiboStarSoul(Keyword):
    """A 奇波星魂 upgrade track (pet_starsoul), keyed by starsoul_id (e.g. 1000, 2100)"""

    nodes: Tuple[StarSoulNode, ...] = ()


@dataclass(repr=False, eq=False)
class KiboDna(Keyword):
    """A kibo DNA factor (pet_dna), e.g. 全能"""

    rarity: int = 0
    grade_score: int = 0
    type: int = 0
    talent_type: int = 0
    evo_dna: int = 0
    element: int = 0
    fruit_item: int = 0
    is_rarity: bool = False


class TrainLevel(NamedTuple):
    level: int
    weights: Tuple[int, ...]


@dataclass(repr=False, eq=False)
class KiboTrainCost(Keyword):
    """Kibo sparring (特训) training cost by rarity (pet_train_cost)"""

    rarity: int = 0
    recommend_cost: Tuple[tuple, ...] = ()
    not_recommend_cost: Tuple[tuple, ...] = ()
    levels: Tuple[TrainLevel, ...] = ()


class PotentialLevel(NamedTuple):
    level: int
    next_exp: int
    min: int = 0
    max: int = 0
    next_value: int = 0


@dataclass(repr=False, eq=False)
class KiboPotential(Keyword):
    """A kibo potential dimension (pet_learningenum), e.g. 攻击, 生命"""

    attribute: int = 0
    order: int = 0
    fruit_item: int = 0
    fruit_exp: int = 0
    levels: Tuple[PotentialLevel, ...] = ()
