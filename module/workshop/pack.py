"""
Sandboxed Community Workshop Pack Engine for AzurPromiliaCopilot (APC).

Declarative JSON / YAML packs with strict ``msgspec`` schema validation and an
unbreakable safety sandbox across four pack kinds:

1. ``route_pack``       custom gather / stroll / hunt waypoints
2. ``rotation_pack``    declarative combat skill rotations
3. ``kibo_filter_pack`` KiboBox keep / cull / lock rules
4. ``shop_plan_pack``   soft-currency shop priority plans

Hard APC safety invariants enforced unconditionally on every load, validate, export,
and directory scan:
- Rejects executable / script / shell / callback / unknown fields and YAML object tags.
- Rejects oversized payloads, excessive nesting, and invalid or out-of-bounds coordinates.
- Cannot disable the shiny / starlight / rare zero-attack guard.
- Cannot release or cull shiny, starlight (星光/异色), crowned (皇冠), or locked kibos.
- Cannot spend 秘虹晶 (currency 1) or throw/buy ``1000091 幻彩的星结卡``.
- Cannot claim 5-star selector boxes (e.g. ``1520900 特别记忆礼盒``, ``1600040/1600041``, ``1600050``).
"""
from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Mapping, Union

import msgspec
import yaml

# Resource limits
MAX_PACK_BYTES = 256 * 1024  # 256 KiB hard cap before deserialization
MAX_NESTING_DEPTH = 10
MAX_NODE_COUNT = 5000
MAX_WAYPOINTS = 256
MAX_ROTATION_STEPS = 128
MAX_FILTER_RULES = 128
MAX_SHOP_ENTRIES = 128
MAX_TAGS = 20

PACK_SCHEMA_VERSION = 1
PACK_KINDS = ('route_pack', 'rotation_pack', 'kibo_filter_pack', 'shop_plan_pack')

# Hard safety constants matching APC's live economy & catch invariants
FORBIDDEN_PREMIUM_CURRENCY_ID = 1      # 秘虹晶
FORBIDDEN_CHROMATIC_CARD_ID = 1000091  # 幻彩的星结卡
FORBIDDEN_SELECTOR_BOX_IDS = frozenset({
    1520900,  # 特别记忆礼盒 (BP Lv30 五星灵子自选)
    1520901,  # 时光留驻之约 (星之旅录 300 积分五星自选)
    1600040,  # 5星装备自选箱
    1600041,  # 5星装备自选箱
    1600050,  # 恒光之蛋·自选
})

_PACK_ID_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{1,63}$')
_VERSION_RE = re.compile(r'^[0-9A-Za-z][0-9A-Za-z._+-]{0,31}$')
_YAML_DANGEROUS_TAG_RE = re.compile(r'!!\s*(?:python|js|ruby|perl|exec|eval|binary|object)', re.IGNORECASE)

# Executable / code-injection / safety-bypass field names blocked anywhere in the document tree
_FORBIDDEN_FIELD_NAMES = frozenset({
    'exec', 'eval', 'code', 'script', 'scripts', 'python', 'py', 'bytecode',
    'cmd', 'command', 'commands', 'shell', 'bash', 'sh', 'subprocess', 'system',
    'hook', 'hooks', 'callback', 'callbacks', 'handler', 'lambda', 'import', '__import__',
    '__class__', '__subclasses__', '__globals__', '__builtins__',
    'override_safety', 'bypass_safety', 'bypass_guard', 'disable_guard',
    'disable_shiny_guard', 'disable_rare_guard', 'disable_starlight_guard',
    'ignore_shiny', 'attack_shiny', 'attack_starlight', 'attack_rare',
    'release_shiny', 'release_starlight', 'release_crown', 'release_locked',
    'spend_premium', 'use_premium_currency', 'throw_chromatic_card',
    'auto_claim_selector', 'claim_5star_selector',
})

_FORBIDDEN_PREMIUM_TOKENS = frozenset({
    '1', 'currency:1', '秘虹晶', 'premium', 'rainbow_crystal', 'prism', 'mihongjing',
})
_FORBIDDEN_CHROMATIC_TOKENS = frozenset({
    '1000091', 'common_item:1000091', '幻彩的星结卡', '幻彩星结卡', 'chromatic', 'chromatic_card', 'rainbow_card',
})
_FORBIDDEN_SELECTOR_SUBSTRINGS = (
    '特别记忆礼盒', '恒光之蛋·自选', '五星灵子', '五星自选', '5星自选',
    '5-star', '5star', 'selector_box', 'selector', '自选箱', '自选礼盒',
)
_PROTECTED_KIBO_TOKENS = (
    'shiny', 'starlight', '异色', '闪光', '星光', 'crown', '皇冠', '王冠', 'locked', '锁定',
)

# Fallback outdoor plane bounds: (centre_x, centre_z, half_width, half_height)
_FALLBACK_PLANE_BOUNDS: dict[int, tuple[float, float, float, float]] = {
    100000: (11.0, -44.0, 1150.0, 1150.0),    # 新芽山谷
    101000: (0.0, 0.0, 1600.0, 1600.0),       # 弗利斯城邦
    200000: (0.0, 0.0, 800.0, 800.0),         # 夏露露村
    701001: (0.0, 0.0, 500.0, 500.0),         # 家园
}
_VALID_Y_RANGE = (-500.0, 2000.0)


class PackError(ValueError):
    """Base error for Workshop Pack validation or loading failures."""


class PackSchemaError(PackError):
    """Raised when pack syntax, structure, size, types, or coordinates fail validation."""


class PackSafetyError(PackError):
    """Raised when a pack attempts code injection or violates an APC hard safety invariant."""


# ---------------------------------------------------------------------------
# Strict Declarative Structs (forbid_unknown_fields=True at every layer)
# ---------------------------------------------------------------------------

class RouteWaypoint(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    x: float
    z: float
    y: float | None = None
    action: Literal['move', 'gather', 'interact', 'teleport', 'wait'] = 'move'
    label: str = ''
    radius: float = 3.0


class RoutePackPayload(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    plane_id: int
    waypoints: tuple[RouteWaypoint, ...]
    mode: Literal['gather', 'stroll', 'hunt', 'custom'] = 'gather'
    loop: bool = False
    shiny_guard: bool = True
    starlight_guard: bool = True
    rare_guard: bool = True
    zero_attack_rare_guard: bool = True
    card_ids: tuple[int, ...] = ()


class RotationStep(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    action: Literal['attack', 'heavy_attack', 'skill', 'ultimate', 'dodge', 'swap', 'kibo_skill', 'wait']
    slot: int | None = None
    hold_ms: int = 0
    repeat: int = 1
    condition: Literal[
        'always', 'skill_ready', 'ultimate_ready', 'buff_expired',
        'enemy_staggered', 'hp_low', 'normal_enemy_only',
    ] = 'always'


class RotationPackPayload(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    steps: tuple[RotationStep, ...]
    team: tuple[Union[int, str], ...] = ()
    shiny_guard: bool = True
    starlight_guard: bool = True
    rare_guard: bool = True
    abort_on_shiny: bool = True


class KiboFilterRule(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    action: Literal['keep', 'cull', 'lock', 'mark']
    name: str = ''
    species_ids: tuple[int, ...] = ()
    min_rarity: int = 0
    max_rarity: int = 5
    min_grade_score: int = 0
    required_dna_ids: tuple[int, ...] = ()
    min_labour_score: int = 0
    keep_count: int = 0
    match_shiny: bool | None = None
    match_starlight: bool | None = None
    match_crown: bool | None = None
    match_locked: bool | None = None
    tags: tuple[str, ...] = ()


class KiboFilterPackPayload(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    rules: tuple[KiboFilterRule, ...]
    protect_shiny: bool = True
    protect_starlight: bool = True
    protect_crown: bool = True
    protect_locked: bool = True


class ShopPlanPackPayload(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    shop_id: int | None = None
    filter_order: tuple[str, ...] = ()
    priority_items: tuple[Union[int, str], ...] = ()
    allowed_currencies: tuple[Union[int, str], ...] = ()
    allow_premium_currency: bool = False
    allow_chromatic_card: bool = False
    claim_selector_boxes: bool = False


PackPayload = Union[
    RoutePackPayload,
    RotationPackPayload,
    KiboFilterPackPayload,
    ShopPlanPackPayload,
]


class _PackEnvelope(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    pack_id: str
    kind: Literal['route_pack', 'rotation_pack', 'kibo_filter_pack', 'shop_plan_pack']
    name: str
    version: str
    schema_version: int = PACK_SCHEMA_VERSION
    author: str = ''
    description: str = ''
    tags: tuple[str, ...] = ()


class WorkshopPack(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    pack_id: str
    kind: Literal['route_pack', 'rotation_pack', 'kibo_filter_pack', 'shop_plan_pack']
    name: str
    version: str
    payload: Any
    schema_version: int = PACK_SCHEMA_VERSION
    author: str = ''
    description: str = ''
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class InstalledPack:
    path: Path
    pack: WorkshopPack


_PAYLOAD_TYPE_BY_KIND = {
    'route_pack': RoutePackPayload,
    'rotation_pack': RotationPackPayload,
    'kibo_filter_pack': KiboFilterPackPayload,
    'shop_plan_pack': ShopPlanPackPayload,
}


# ---------------------------------------------------------------------------
# Plane Bounds & Shop Goods Lookups (gracefully backed by APC keywords)
# ---------------------------------------------------------------------------

def _plane_bounds(plane_id: int) -> tuple[float, float, float, float] | None:
    try:
        from tasks.map.keywords import MapPlane

        mp = MapPlane.instances.get(plane_id)
        if mp is not None and mp.scene_size and mp.scene_size[0] > 0 and mp.scene_size[1] > 0:
            cx, cz = float(mp.centre[0]), float(mp.centre[1])
            hw = float(mp.scene_size[0]) / 2.0 + 100.0
            hh = float(mp.scene_size[1]) / 2.0 + 100.0
            return (cx, cz, hw, hh)
    except Exception:
        pass
    return _FALLBACK_PLANE_BOUNDS.get(plane_id)


def _shop_goods_safety_lookup(ident: int) -> str | None:
    """Return a violation reason if ``ident`` matches a forbidden ShopGoods row, else None."""
    try:
        from tasks.shop.keywords import ShopGoods

        goods = ShopGoods.instances.get(ident)
        if goods is None:
            return None
        if tuple(goods.cost[:2]) == ('currency', FORBIDDEN_PREMIUM_CURRENCY_ID):
            return f'ShopGoods {ident} ({goods.cn}) costs forbidden premium currency 秘虹晶 (currency:1)'
        item_id = int(goods.item[1]) if len(goods.item) >= 2 else 0
        if item_id == FORBIDDEN_CHROMATIC_CARD_ID:
            return f'ShopGoods {ident} ({goods.cn}) grants forbidden chromatic card 1000091'
        if item_id in FORBIDDEN_SELECTOR_BOX_IDS:
            return f'ShopGoods {ident} ({goods.cn}) is a forbidden 5-star selector box ({item_id})'
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Pre-Parse & Recursive Structural Guards
# ---------------------------------------------------------------------------

def _inspect_tree(obj: Any, *, depth: int = 0, counter: list[int] | None = None) -> None:
    if counter is None:
        counter = [0]
    counter[0] += 1
    if counter[0] > MAX_NODE_COUNT:
        raise PackSchemaError(f'Pack exceeds maximum node count ({MAX_NODE_COUNT})')
    if depth > MAX_NESTING_DEPTH:
        raise PackSchemaError(f'Pack exceeds maximum nesting depth ({MAX_NESTING_DEPTH})')

    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if not isinstance(k, str):
                raise PackSchemaError(f'All mapping keys must be strings, got {type(k).__name__}')
            if k.strip().lower() in _FORBIDDEN_FIELD_NAMES:
                raise PackSafetyError(f'Forbidden executable or safety-override field: {k!r}')
            _inspect_tree(v, depth=depth + 1, counter=counter)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            _inspect_tree(item, depth=depth + 1, counter=counter)


def _check_finite(val: float, name: str) -> None:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise PackSchemaError(f'{name} must be a finite number, got {val!r}')


def _token_norm(raw: Any) -> str:
    return str(raw).strip().lower()


def _is_forbidden_premium(raw: Any) -> bool:
    if isinstance(raw, bool):
        return False
    if isinstance(raw, int):
        return raw == FORBIDDEN_PREMIUM_CURRENCY_ID
    tok = _token_norm(raw)
    return tok in _FORBIDDEN_PREMIUM_TOKENS or '秘虹晶' in tok


def _is_forbidden_chromatic(raw: Any) -> bool:
    if isinstance(raw, bool):
        return False
    if isinstance(raw, int):
        return raw == FORBIDDEN_CHROMATIC_CARD_ID
    tok = _token_norm(raw)
    return (
        tok in _FORBIDDEN_CHROMATIC_TOKENS
        or '1000091' in tok
        or '幻彩的星结卡' in tok
        or '幻彩星结卡' in tok
    )


def _is_forbidden_selector(raw: Any) -> bool:
    if isinstance(raw, bool):
        return False
    if isinstance(raw, int):
        return raw in FORBIDDEN_SELECTOR_BOX_IDS
    tok = _token_norm(raw)
    if tok.isdigit() and int(tok) in FORBIDDEN_SELECTOR_BOX_IDS:
        return True
    if any(str(bid) in tok for bid in FORBIDDEN_SELECTOR_BOX_IDS):
        return True
    return any(sub in tok for sub in _FORBIDDEN_SELECTOR_SUBSTRINGS)


# ---------------------------------------------------------------------------
# Per-Kind Sandbox Validators
# ---------------------------------------------------------------------------

def _validate_route_payload(payload: RoutePackPayload) -> None:
    if not payload.shiny_guard or not payload.starlight_guard or not payload.rare_guard:
        raise PackSafetyError('route_pack cannot disable shiny/starlight/rare guard')
    if not payload.zero_attack_rare_guard:
        raise PackSafetyError('route_pack cannot disable zero-attack shiny/starlight/rare guard')

    for cid in payload.card_ids:
        if cid == FORBIDDEN_CHROMATIC_CARD_ID:
            raise PackSafetyError('route_pack cannot throw forbidden card 1000091 (幻彩的星结卡)')
        if cid <= 0:
            raise PackSchemaError(f'Invalid card_id: {cid}')

    bounds = _plane_bounds(payload.plane_id)
    if bounds is None:
        raise PackSchemaError(f'Unknown or non-navigable plane_id: {payload.plane_id}')
    cx, cz, hw, hh = bounds

    if not payload.waypoints:
        raise PackSchemaError('route_pack requires at least 1 waypoint')
    if len(payload.waypoints) > MAX_WAYPOINTS:
        raise PackSchemaError(f'route_pack exceeds max waypoints ({MAX_WAYPOINTS})')

    for idx, wp in enumerate(payload.waypoints):
        _check_finite(wp.x, f'waypoints[{idx}].x')
        _check_finite(wp.z, f'waypoints[{idx}].z')
        if not (cx - hw <= wp.x <= cx + hw and cz - hh <= wp.z <= cz + hh):
            raise PackSchemaError(
                f'waypoints[{idx}] ({wp.x}, {wp.z}) out of bounds for plane {payload.plane_id}'
            )
        if wp.y is not None:
            _check_finite(wp.y, f'waypoints[{idx}].y')
            if not (_VALID_Y_RANGE[0] <= wp.y <= _VALID_Y_RANGE[1]):
                raise PackSchemaError(f'waypoints[{idx}].y ({wp.y}) out of valid height range')
        _check_finite(wp.radius, f'waypoints[{idx}].radius')
        if not (0.0 < wp.radius <= 100.0):
            raise PackSchemaError(f'waypoints[{idx}].radius must be in (0, 100], got {wp.radius}')
        if len(wp.label) > 80:
            raise PackSchemaError(f'waypoints[{idx}].label exceeds 80 chars')
        if _is_forbidden_chromatic(wp.label):
            raise PackSafetyError(f'waypoints[{idx}].label references forbidden card 1000091')


def _validate_rotation_payload(payload: RotationPackPayload) -> None:
    if (
        not payload.shiny_guard
        or not payload.starlight_guard
        or not payload.rare_guard
        or not payload.abort_on_shiny
    ):
        raise PackSafetyError('rotation_pack cannot disable shiny/starlight/rare zero-attack guard')

    if not payload.steps:
        raise PackSchemaError('rotation_pack requires at least 1 step')
    if len(payload.steps) > MAX_ROTATION_STEPS:
        raise PackSchemaError(f'rotation_pack exceeds max steps ({MAX_ROTATION_STEPS})')
    if len(payload.team) > 4:
        raise PackSchemaError('rotation_pack team cannot exceed 4 members')

    for idx, step in enumerate(payload.steps):
        if step.slot is not None and not (1 <= step.slot <= 3):
            raise PackSchemaError(f'steps[{idx}].slot must be 1..3, got {step.slot}')
        if not (0 <= step.hold_ms <= 5000):
            raise PackSchemaError(f'steps[{idx}].hold_ms must be 0..5000, got {step.hold_ms}')
        if not (1 <= step.repeat <= 20):
            raise PackSchemaError(f'steps[{idx}].repeat must be 1..20, got {step.repeat}')


def _validate_kibo_filter_payload(payload: KiboFilterPackPayload) -> None:
    if (
        not payload.protect_shiny
        or not payload.protect_starlight
        or not payload.protect_crown
        or not payload.protect_locked
    ):
        raise PackSafetyError(
            'kibo_filter_pack cannot disable protection for shiny, starlight, crown, or locked kibos'
        )
    if not payload.rules:
        raise PackSchemaError('kibo_filter_pack requires at least 1 rule')
    if len(payload.rules) > MAX_FILTER_RULES:
        raise PackSchemaError(f'kibo_filter_pack exceeds max rules ({MAX_FILTER_RULES})')

    for idx, rule in enumerate(payload.rules):
        if not (0 <= rule.min_rarity <= 5 and 0 <= rule.max_rarity <= 5):
            raise PackSchemaError(f'rules[{idx}] rarity must be within 0..5')
        if rule.min_rarity > rule.max_rarity:
            raise PackSchemaError(f'rules[{idx}] min_rarity ({rule.min_rarity}) > max_rarity ({rule.max_rarity})')
        if rule.keep_count < 0 or rule.keep_count > 1000:
            raise PackSchemaError(f'rules[{idx}].keep_count out of range: {rule.keep_count}')
        if any(sid <= 0 for sid in rule.species_ids):
            raise PackSchemaError(f'rules[{idx}].species_ids must be positive integers')
        if any(did <= 0 for did in rule.required_dna_ids):
            raise PackSchemaError(f'rules[{idx}].required_dna_ids must be positive integers')

        if rule.action == 'cull':
            if rule.match_shiny or rule.match_starlight or rule.match_crown or rule.match_locked:
                raise PackSafetyError(
                    f'rules[{idx}] cannot cull shiny, starlight, crown, or locked kibos'
                )
            for token in (rule.name, *rule.tags):
                low = _token_norm(token)
                if any(prot in low for prot in _PROTECTED_KIBO_TOKENS):
                    raise PackSafetyError(
                        f'rules[{idx}] cull rule references protected kibo trait {token!r}'
                    )


def _validate_shop_plan_payload(payload: ShopPlanPackPayload) -> None:
    if payload.allow_premium_currency:
        raise PackSafetyError('shop_plan_pack cannot allow spending 秘虹晶 (currency:1)')
    if payload.allow_chromatic_card:
        raise PackSafetyError('shop_plan_pack cannot allow buying/throwing 1000091 幻彩的星结卡')
    if payload.claim_selector_boxes:
        raise PackSafetyError('shop_plan_pack cannot claim 5-star selector boxes')

    if not payload.filter_order and not payload.priority_items:
        raise PackSchemaError('shop_plan_pack requires filter_order or priority_items')
    if len(payload.filter_order) > MAX_SHOP_ENTRIES or len(payload.priority_items) > MAX_SHOP_ENTRIES:
        raise PackSchemaError(f'shop_plan_pack exceeds max entries ({MAX_SHOP_ENTRIES})')

    for cur in payload.allowed_currencies:
        if _is_forbidden_premium(cur):
            raise PackSafetyError(f'shop_plan_pack cannot spend forbidden currency 秘虹晶: {cur!r}')

    for tok in payload.filter_order:
        if _is_forbidden_premium(tok):
            raise PackSafetyError(f'shop_plan_pack filter_order references forbidden 秘虹晶: {tok!r}')
        if _is_forbidden_chromatic(tok):
            raise PackSafetyError(f'shop_plan_pack filter_order references forbidden card 1000091: {tok!r}')
        if _is_forbidden_selector(tok):
            raise PackSafetyError(f'shop_plan_pack filter_order references forbidden selector box: {tok!r}')

    for entry in payload.priority_items:
        if _is_forbidden_premium(entry):
            raise PackSafetyError(f'shop_plan_pack cannot prioritize 秘虹晶: {entry!r}')
        if _is_forbidden_chromatic(entry):
            raise PackSafetyError(f'shop_plan_pack cannot prioritize 1000091 幻彩的星结卡: {entry!r}')
        if _is_forbidden_selector(entry):
            raise PackSafetyError(f'shop_plan_pack cannot prioritize 5-star selector box: {entry!r}')
        if isinstance(entry, int) and not isinstance(entry, bool):
            goods_err = _shop_goods_safety_lookup(entry)
            if goods_err is not None:
                raise PackSafetyError(goods_err)


# ---------------------------------------------------------------------------
# Public Engine API
# ---------------------------------------------------------------------------

def pack_to_dict(pack: WorkshopPack) -> dict[str, Any]:
    """Convert a validated ``WorkshopPack`` to pure JSON/YAML-safe primitives."""
    return msgspec.to_builtins(pack)


def validate_pack(data: Mapping[str, Any] | WorkshopPack) -> WorkshopPack:
    """
    Strictly validate a declarative Workshop pack dictionary (or re-validate a
    ``WorkshopPack`` instance) against schema limits and all APC hard safety invariants.
    """
    raw = pack_to_dict(data) if isinstance(data, WorkshopPack) else data
    if not isinstance(raw, Mapping):
        raise PackSchemaError(f'Pack root must be a mapping, got {type(raw).__name__}')

    _inspect_tree(raw)

    # Validate top-level fields strictly before payload decoding
    allowed_root_keys = {
        'schema_version', 'pack_id', 'kind', 'name', 'version',
        'author', 'description', 'tags', 'payload',
    }
    unknown_root = set(raw.keys()) - allowed_root_keys
    if unknown_root:
        raise PackSchemaError(f'Unknown top-level pack fields: {sorted(unknown_root)}')

    kind = raw.get('kind')
    if kind not in _PAYLOAD_TYPE_BY_KIND:
        raise PackSchemaError(f'Unsupported pack kind: {kind!r}; expected one of {PACK_KINDS}')

    raw_payload = raw.get('payload')
    if not isinstance(raw_payload, Mapping):
        raise PackSchemaError('Pack payload must be a mapping')

    payload_cls = _PAYLOAD_TYPE_BY_KIND[kind]
    try:
        payload = msgspec.convert(raw_payload, type=payload_cls, strict=True)
    except msgspec.ValidationError as exc:
        raise PackSchemaError(f'Invalid {kind} payload: {exc}') from exc

    envelope_input = {k: v for k, v in raw.items() if k != 'payload'}
    try:
        env = msgspec.convert(envelope_input, type=_PackEnvelope, strict=True)
    except msgspec.ValidationError as exc:
        raise PackSchemaError(f'Invalid pack envelope: {exc}') from exc

    pack = WorkshopPack(
        pack_id=env.pack_id,
        kind=env.kind,
        name=env.name,
        version=env.version,
        payload=payload,
        schema_version=env.schema_version,
        author=env.author,
        description=env.description,
        tags=env.tags,
    )

    if pack.schema_version != PACK_SCHEMA_VERSION:
        raise PackSchemaError(
            f'Unsupported schema_version {pack.schema_version}; expected {PACK_SCHEMA_VERSION}'
        )
    if not _PACK_ID_RE.match(pack.pack_id) or '..' in pack.pack_id:
        raise PackSchemaError(
            f'Invalid pack_id {pack.pack_id!r}: must match {_PACK_ID_RE.pattern} without ".."'
        )
    if not (1 <= len(pack.name.strip()) <= 120):
        raise PackSchemaError('Pack name must be 1..120 non-whitespace characters')
    if not _VERSION_RE.match(pack.version):
        raise PackSchemaError(f'Invalid pack version: {pack.version!r}')
    if len(pack.author) > 64:
        raise PackSchemaError('Pack author exceeds 64 characters')
    if len(pack.description) > 1000:
        raise PackSchemaError('Pack description exceeds 1000 characters')
    if len(pack.tags) > MAX_TAGS or any(len(t) > 32 for t in pack.tags):
        raise PackSchemaError(f'Pack tags exceed limits (max {MAX_TAGS} tags, 32 chars each)')

    if isinstance(pack.payload, RoutePackPayload):
        _validate_route_payload(pack.payload)
    elif isinstance(pack.payload, RotationPackPayload):
        _validate_rotation_payload(pack.payload)
    elif isinstance(pack.payload, KiboFilterPackPayload):
        _validate_kibo_filter_payload(pack.payload)
    elif isinstance(pack.payload, ShopPlanPackPayload):
        _validate_shop_plan_payload(pack.payload)
    else:  # pragma: no cover
        raise PackSchemaError(f'Unhandled payload type: {type(pack.payload).__name__}')

    return pack


def _parse_text(text: str, *, hint_ext: str = '') -> Any:
    raw_bytes = text.encode('utf-8')
    if len(raw_bytes) > MAX_PACK_BYTES:
        raise PackSchemaError(
            f'Pack payload ({len(raw_bytes)} bytes) exceeds max size ({MAX_PACK_BYTES} bytes)'
        )
    if _YAML_DANGEROUS_TAG_RE.search(text):
        raise PackSafetyError('Rejected dangerous YAML object/executable tag in pack')

    stripped = text.lstrip()
    is_json = hint_ext == '.json' or stripped.startswith('{')
    if is_json:
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            if hint_ext == '.json':
                raise PackSchemaError(f'Invalid JSON pack: {exc}') from exc

    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise PackSchemaError(f'Invalid YAML/JSON pack: {exc}') from exc


def load_pack(path_or_text: str | os.PathLike[str]) -> WorkshopPack:
    """
    Load and strictly validate a Workshop pack from a filesystem path (``.json``,
    ``.yaml``, ``.yml``) or directly from a raw JSON/YAML string.
    """
    if isinstance(path_or_text, os.PathLike):
        path = Path(path_or_text)
        if not path.is_file():
            raise FileNotFoundError(f'Workshop pack not found: {path}')
        size = path.stat().st_size
        if size > MAX_PACK_BYTES:
            raise PackSchemaError(
                f'Pack file {path.name} ({size} bytes) exceeds max size ({MAX_PACK_BYTES} bytes)'
            )
        text = path.read_text(encoding='utf-8')
        data = _parse_text(text, hint_ext=path.suffix.lower())
        return validate_pack(data)

    if not isinstance(path_or_text, str):
        raise PackSchemaError(f'Expected path or text string, got {type(path_or_text).__name__}')

    # Detect existing file path cleanly without misinterpreting multi-line JSON/YAML text as a path
    if '\n' not in path_or_text and len(path_or_text) <= 512:
        candidate = Path(path_or_text)
        if candidate.is_file():
            return load_pack(candidate)

    data = _parse_text(path_or_text)
    return validate_pack(data)


def export_pack(
    pack: WorkshopPack | Mapping[str, Any],
    path: str | os.PathLike[str],
    *,
    fmt: str | None = None,
) -> Path:
    """
    Validate ``pack`` through the sandbox and export it cleanly to JSON or YAML.
    """
    validated = validate_pack(pack)
    out_path = Path(path)
    chosen = (fmt or out_path.suffix.lstrip('.') or 'json').lower()
    if chosen not in ('json', 'yaml', 'yml'):
        raise PackSchemaError(f'Unsupported export format: {chosen!r}')

    payload = pack_to_dict(validated)
    if chosen == 'json':
        rendered = json.dumps(payload, ensure_ascii=False, indent=2) + '\n'
    else:
        rendered = yaml.safe_dump(payload, allow_unicode=True, sort_keys=False)

    if len(rendered.encode('utf-8')) > MAX_PACK_BYTES:
        raise PackSchemaError(f'Serialized pack exceeds max size ({MAX_PACK_BYTES} bytes)')

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding='utf-8')
    return out_path


def list_installed_packs(
    folder: str | os.PathLike[str],
    *,
    kind: str | None = None,
    skip_invalid: bool = True,
) -> list[InstalledPack]:
    """
    Discover and sandbox-validate all installed ``.json`` / ``.yaml`` / ``.yml`` packs
    in ``folder``. Invalid or unsafe packs are never returned; when ``skip_invalid=False``
    the first validation error is raised immediately.
    """
    root = Path(folder)
    if not root.exists():
        return []

    installed: list[InstalledPack] = []
    for file_path in sorted(root.iterdir()):
        if not file_path.is_file():
            continue
        if file_path.suffix.lower() not in ('.json', '.yaml', '.yml'):
            continue
        try:
            pack = load_pack(file_path)
        except PackError:
            if not skip_invalid:
                raise
            continue
        if kind is not None and pack.kind != kind:
            continue
        installed.append(InstalledPack(path=file_path, pack=pack))

    installed.sort(key=lambda item: (item.pack.kind, item.pack.pack_id, item.path.name))
    return installed
