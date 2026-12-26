"""
Data model and JSON persistence (`config/<name>.kibo_planner.json`) for KiboPlanner.
"""
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Tuple

from module.config.config_file import ConfigFile
from tasks.kibo.keywords import KiboDna, KiboSpecies
from tasks.planner.model import key_item, key_text

KIBO_PLANNER_SLOTS = tuple(f'KiboPlannerSlot{i}' for i in range(1, 6))
KIBO_SLOT_NONE = '_none'
KIBO_SLOT_I18N = {KIBO_SLOT_NONE: ('不使用', 'None', 'なし')}


def slot_species_options() -> List[str]:
    """Dropdown options for `KiboPlannerSlot1..5.Species`."""
    species = sorted(
        (s for s in KiboSpecies.instances.values() if s.catchable and s.rarity > 0 and s.cn),
        key=lambda s: (-s.rarity, s.pet_group or 9999, s.id),
    )
    return [KIBO_SLOT_NONE] + [s.name for s in species]


def slot_dna_options() -> List[str]:
    """Ordered `filter-order` options for `KiboPlannerSlot1..5.TargetDna`, best grade_score first."""
    dnas = sorted(
        (d for d in KiboDna.instances.values() if d.cn),
        key=lambda d: (-d.grade_score, -d.rarity, d.id),
    )
    return [d.name for d in dnas]


def slot_dna_i18n(lang: str = 'zh-CN') -> Dict[str, str]:
    """Display labels for `KiboPlannerSlot1..5.TargetDna` options (`name (+score)`)."""
    dnas = [d for d in KiboDna.instances.values() if d.cn]
    counts = Counter(d.text(lang) for d in dnas)
    out: Dict[str, str] = {}
    for dna in dnas:
        label = dna.text(lang)
        score = f'{dna.grade_score:+d}' if dna.grade_score else '0'
        if counts[label] > 1:
            out[dna.name] = f'{label} ({score}) #{dna.id}'
        else:
            out[dna.name] = f'{label} ({score})'
    return out


@dataclass
class KiboRoute:
    kind: str
    species_id: int
    plane_id: int = 0
    position: Tuple[float, ...] = ()
    boss_id: int = 0
    boss_name: str = ''
    egg_id: int = 0
    shop_id: int = 0
    good_id: int = 0
    reborn_seconds: int = 0
    unlocked: bool = True
    sure: bool = False


@dataclass
class KiboGoal:
    goal_id: str
    pillar: int  # 1 combat, 2 codex, 3 labour, 0 custom slot
    kind: str  # 'combat_build' | 'codex' | 'labour_build' | 'factor_farm'
    species_id: int
    species_name: str
    owner: str
    weight: float = 1.0
    target_count: int = 1
    done_count: int = 0
    current_species_id: int = 0
    target_level: int = 0
    current_level: int = 0
    current_exp: int = 0
    target_starsoul: int = 0
    # Presses of its 源脉 done as KiboGrow last saw them, -1 if it did not look yet
    starsoul_done: int = -1
    owned_echoes: int = 0
    train_attempts: int = 0
    target_potential: int = 0
    target_dna: Tuple[str, ...] = ()
    dna_ids: Tuple[int, ...] = ()
    route_source: str = 'auto'
    card_tier: str = 'basic'
    cards_needed: int = 0
    routes: Tuple[KiboRoute, ...] = ()
    needs: Dict[tuple, int] = field(default_factory=dict)

    @property
    def remaining(self) -> int:
        return max(self.target_count - self.done_count, 0)

    def to_dict(self) -> dict:
        data = asdict(self)
        data['target_dna'] = list(self.target_dna)
        data['dna_ids'] = list(self.dna_ids)
        data['routes'] = [
            {**asdict(r), 'position': list(r.position)} for r in self.routes
        ]
        data['needs'] = {key_text(k): int(v) for k, v in self.needs.items() if v > 0}
        return data

    @classmethod
    def from_dict(cls, data: dict) -> 'KiboGoal':
        routes = tuple(
            KiboRoute(**{**r, 'position': tuple(r.get('position') or ())})
            for r in data.get('routes') or ()
        )
        needs = {key_item(k): int(v) for k, v in (data.get('needs') or {}).items()}
        return cls(
            goal_id=data['goal_id'],
            pillar=int(data.get('pillar', 0)),
            kind=data['kind'],
            species_id=int(data['species_id']),
            species_name=data.get('species_name', ''),
            owner=data.get('owner', ''),
            weight=float(data.get('weight', 1.0)),
            target_count=int(data.get('target_count', 1)),
            done_count=int(data.get('done_count', 0)),
            current_species_id=int(data.get('current_species_id', 0)),
            target_level=int(data.get('target_level', 0)),
            current_level=int(data.get('current_level', 0)),
            current_exp=int(data.get('current_exp', 0)),
            target_starsoul=int(data.get('target_starsoul', 0)),
            starsoul_done=int(data.get('starsoul_done', -1)),
            owned_echoes=int(data.get('owned_echoes', 0)),
            train_attempts=int(data.get('train_attempts', 0)),
            target_potential=int(data.get('target_potential', 0)),
            target_dna=tuple(data.get('target_dna') or ()),
            dna_ids=tuple(int(x) for x in (data.get('dna_ids') or ())),
            route_source=data.get('route_source', 'auto'),
            card_tier=data.get('card_tier', 'basic'),
            cards_needed=int(data.get('cards_needed', 0)),
            routes=routes,
            needs=needs,
        )


@dataclass
class KiboBillRow:
    item: tuple
    have: int
    need: int
    short: int
    eta: float = -1.0
    sources: Tuple[str, ...] = ()

    @property
    def progress(self) -> int:
        if self.need <= 0:
            return 100
        return min(100, int(100 * self.have / self.need))

    def to_dict(self) -> dict:
        return {
            'item': key_text(self.item),
            'have': int(self.have),
            'need': int(self.need),
            'short': int(self.short),
            'eta': float(self.eta),
            'sources': list(self.sources),
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'KiboBillRow':
        return cls(
            item=key_item(data['item']),
            have=int(data.get('have', 0)),
            need=int(data.get('need', 0)),
            short=int(data.get('short', 0)),
            eta=float(data.get('eta', -1.0)),
            sources=tuple(data.get('sources') or ()),
        )


@dataclass
class KiboPlan:
    version: int = 1
    time: int = 0
    mode: str = 'auto'
    player_level: int = 0
    level_cap: int = 0
    goals: List[KiboGoal] = field(default_factory=list)
    rows: List[KiboBillRow] = field(default_factory=list)
    stock: Dict[tuple, int] = field(default_factory=dict)
    card_floors: Dict[str, int] = field(default_factory=dict)
    shop_wants: Dict[int, int] = field(default_factory=dict)
    egg_priority: Dict[int, float] = field(default_factory=dict)
    catch_queue: List[Dict[str, Any]] = field(default_factory=list)
    farm_hints: Dict[str, Any] = field(default_factory=dict)
    # 回响 of each kibo that is raised, see bill.echo_rows()
    echoes: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def shortfall(self) -> Dict[tuple, int]:
        return {r.item: r.short for r in self.rows if r.short > 0}

    def total_have(self) -> int:
        return sum(min(r.have, r.need) for r in self.rows)

    def total_need(self) -> int:
        return sum(r.need for r in self.rows)

    def to_dict(self) -> dict:
        return {
            'version': self.version,
            'time': self.time,
            'mode': self.mode,
            'player_level': self.player_level,
            'level_cap': self.level_cap,
            'goals': [g.to_dict() for g in self.goals],
            'rows': [r.to_dict() for r in self.rows],
            'stock': {key_text(k): int(v) for k, v in self.stock.items() if v > 0},
            'card_floors': {str(k): int(v) for k, v in self.card_floors.items()},
            'shop_wants': {str(k): int(v) for k, v in self.shop_wants.items()},
            'egg_priority': {str(k): float(v) for k, v in self.egg_priority.items()},
            'catch_queue': list(self.catch_queue),
            'farm_hints': dict(self.farm_hints),
            'echoes': list(self.echoes),
            'warnings': list(self.warnings),
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'KiboPlan':
        if not data:
            return cls()
        return cls(
            version=int(data.get('version', 1)),
            time=int(data.get('time', 0)),
            mode=data.get('mode', 'auto'),
            player_level=int(data.get('player_level', 0)),
            level_cap=int(data.get('level_cap', 0)),
            goals=[KiboGoal.from_dict(g) for g in data.get('goals') or ()],
            rows=[KiboBillRow.from_dict(r) for r in data.get('rows') or ()],
            stock={key_item(k): int(v) for k, v in (data.get('stock') or {}).items()},
            card_floors={str(k): int(v) for k, v in (data.get('card_floors') or {}).items()},
            shop_wants={int(k): int(v) for k, v in (data.get('shop_wants') or {}).items()},
            egg_priority={int(k): float(v) for k, v in (data.get('egg_priority') or {}).items()},
            catch_queue=list(data.get('catch_queue') or ()),
            farm_hints=dict(data.get('farm_hints') or {}),
            echoes=list(data.get('echoes') or ()),
            warnings=list(data.get('warnings') or ()),
        )


def kibo_plan_file(config) -> ConfigFile:
    """`config/<name>.kibo_planner.json`"""
    return ConfigFile(config, 'kibo_planner')


def kibo_plan_load(config) -> KiboPlan:
    return KiboPlan.from_dict(kibo_plan_file(config).load())


def kibo_plan_save(config, plan: KiboPlan):
    kibo_plan_file(config).save(plan.to_dict())


def kibo_plan_hints(config) -> dict:
    """
    Safely read `config/<name>.kibo_planner.json` without failing on template or mock configs.
    """
    if getattr(config, 'is_template_config', None) is True:
        return {}
    if not (isinstance(config, str) or isinstance(getattr(config, 'config_name', None), str)):
        return {}
    return kibo_plan_file(config).load()
