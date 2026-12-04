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
    instances: ClassVar = {}


@dataclass(repr=False, eq=False)
class KiboSpecies(Keyword):
    """A kibo species (pet), e.g. 迅狼"""
    instances: ClassVar = {}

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

    @property
    def habitat_places(self):
        from tasks.map.keywords import MapPlace
        return [MapPlace.instances[h.place] for h in self.habitat if h.place in MapPlace.instances]


@dataclass(repr=False, eq=False)
class KiboEgg(Keyword):
    """A kibo egg (pet_egg), e.g. 苗鸡蛋"""
    instances: ClassVar = {}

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
    instances: ClassVar = {}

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
    KiboSpecies id. Positions are world (x, z) metres. The server refreshes which species stand at the wild
    placements every day (refresh), so a placement is where it lives by the data, not a promise for today. The
    game's tables have no day / night or weather condition for any source.
    """
    instances: ClassVar = {}

    # Codex number and suffix (NO.12A)
    codex: int
    codex_suffix: str
    rarity: int
    catchable: bool
    # ((plane, x, z), ...) the scene's kibo spawners of the species
    wild: Tuple[tuple, ...] = ()
    # ((plane, x, z, kind, world_enemy_group), ...) the fights it is in (kind enemy_fixed, enemy_random, elite ...)
    fights: Tuple[tuple, ...] = ()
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
