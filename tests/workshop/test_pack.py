"""Tests for the Sandboxed Community Workshop Pack Engine (module/workshop/pack.py)."""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from module.workshop.pack import (
    FORBIDDEN_CHROMATIC_CARD_ID,
    FORBIDDEN_PREMIUM_CURRENCY_ID,
    FORBIDDEN_SELECTOR_BOX_IDS,
    MAX_PACK_BYTES,
    KiboFilterPackPayload,
    PackSafetyError,
    PackSchemaError,
    RotationPackPayload,
    RoutePackPayload,
    ShopPlanPackPayload,
    export_pack,
    list_installed_packs,
    load_pack,
    validate_pack,
)


def _sample_route_dict() -> dict:
    return {
        'schema_version': 1,
        'pack_id': 'valley-wood-run',
        'kind': 'route_pack',
        'name': '新芽山谷采集路线',
        'version': '1.0.0',
        'author': 'community',
        'description': 'Safe gather route in Sprout Valley',
        'tags': ['gather', 'valley'],
        'payload': {
            'plane_id': 100000,
            'mode': 'gather',
            'loop': True,
            'waypoints': [
                {'x': -220.5, 'z': -610.0, 'y': 138.2, 'action': 'gather', 'label': 'wood_1', 'radius': 3.5},
                {'x': -110.0, 'z': -466.5, 'action': 'move', 'label': 'quarry_1'},
            ],
            'card_ids': [1000001, 1000002],
        },
    }


def _sample_rotation_dict() -> dict:
    return {
        'pack_id': 'burst-rotation-v1',
        'kind': 'rotation_pack',
        'name': 'Quickswap Rotation',
        'version': '1.2.0',
        'payload': {
            'team': [109001, '夏儿', '露米'],
            'steps': [
                {'action': 'skill', 'slot': 1, 'condition': 'skill_ready'},
                {'action': 'swap', 'slot': 2},
                {'action': 'ultimate', 'condition': 'ultimate_ready'},
                {'action': 'heavy_attack', 'hold_ms': 650, 'repeat': 3},
            ],
        },
    }


def _sample_kibo_filter_dict() -> dict:
    return {
        'pack_id': 'labour-kibo-filter',
        'kind': 'kibo_filter_pack',
        'name': 'Homestead Labour Filter',
        'version': '1.0.0',
        'payload': {
            'rules': [
                {'action': 'lock', 'name': 'keep_shiny', 'match_shiny': True},
                {'action': 'keep', 'name': 'high_labour', 'min_labour_score': 80, 'keep_count': 4},
                {'action': 'cull', 'name': 'excess_common', 'min_rarity': 1, 'max_rarity': 2, 'keep_count': 2},
            ],
        },
    }


def _sample_shop_plan_dict() -> dict:
    return {
        'pack_id': 'shiny-shop-weekly',
        'kind': 'shop_plan_pack',
        'name': '闪亮奇珍周常计划',
        'version': '1.0.0',
        'payload': {
            'shop_id': 200022,
            'filter_order': ['gacha', 'stamina', 'permanent', 'runes', 'gear', 'materials'],
            'allowed_currencies': [103, 'currency:103'],
            'priority_items': ['纯粹忆痕', '析光忆痕'],
        },
    }


def test_validate_and_roundtrip_all_four_pack_kinds(tmp_path: Path):
    samples = [
        (_sample_route_dict(), RoutePackPayload, 'json'),
        (_sample_rotation_dict(), RotationPackPayload, 'yaml'),
        (_sample_kibo_filter_dict(), KiboFilterPackPayload, 'json'),
        (_sample_shop_plan_dict(), ShopPlanPackPayload, 'yml'),
    ]
    for raw, payload_cls, ext in samples:
        pack = validate_pack(raw)
        assert isinstance(pack.payload, payload_cls)
        out = export_pack(pack, tmp_path / f'{pack.pack_id}.{ext}')
        reloaded = load_pack(out)
        assert reloaded == pack
        # Direct string loading also works
        from_text = load_pack(out.read_text(encoding='utf-8'))
        assert from_text == pack


def test_list_installed_packs_filters_and_skips_invalid(tmp_path: Path):
    export_pack(_sample_route_dict(), tmp_path / 'a_route.json')
    export_pack(_sample_shop_plan_dict(), tmp_path / 'b_shop.yaml')
    # Drop a malicious pack in the same folder
    poison = _sample_shop_plan_dict()
    poison['pack_id'] = 'poison-shop'
    poison['payload']['allow_premium_currency'] = True
    (tmp_path / 'c_poison.json').write_text(json.dumps(poison), encoding='utf-8')
    # Non-pack file ignored
    (tmp_path / 'README.txt').write_text('ignore me', encoding='utf-8')

    all_valid = list_installed_packs(tmp_path, skip_invalid=True)
    assert [item.pack.pack_id for item in all_valid] == ['valley-wood-run', 'shiny-shop-weekly']

    routes_only = list_installed_packs(tmp_path, kind='route_pack', skip_invalid=True)
    assert [item.pack.pack_id for item in routes_only] == ['valley-wood-run']

    with pytest.raises(PackSafetyError):
        list_installed_packs(tmp_path, skip_invalid=False)


def test_sandbox_rejects_executable_fields_unknown_fields_and_yaml_tags():
    # Executable field at root or nested inside payload -> PackSafetyError
    for bad_key in ('exec', 'eval', 'script', 'code', 'cmd', 'shell', 'hook', 'override_safety'):
        raw = _sample_route_dict()
        raw['payload'][bad_key] = 'os.system("id")'
        with pytest.raises(PackSafetyError):
            validate_pack(raw)

    # Arbitrary unknown field -> PackSchemaError
    raw_unk = _sample_rotation_dict()
    raw_unk['payload']['mystery_extra'] = 123
    with pytest.raises(PackSchemaError):
        validate_pack(raw_unk)

    # Dangerous YAML tag -> PackSafetyError
    malicious_yaml = (
        'pack_id: evil-yaml\n'
        'kind: route_pack\n'
        'name: Evil\n'
        'version: "1.0"\n'
        'payload: !!python/object/apply:os.system ["echo pwned"]\n'
    )
    with pytest.raises(PackSafetyError):
        load_pack(malicious_yaml)


def test_sandbox_rejects_oversized_payload_and_bad_pack_id():
    huge = '{"pack_id":"x","pad":"' + ('a' * (MAX_PACK_BYTES + 10)) + '"}'
    with pytest.raises(PackSchemaError):
        load_pack(huge)

    bad_id = _sample_route_dict()
    bad_id['pack_id'] = '../escape'
    with pytest.raises(PackSchemaError):
        validate_pack(bad_id)


def test_sandbox_rejects_invalid_route_coordinates_and_guard_overrides():
    # Out-of-bounds coordinates
    oob = _sample_route_dict()
    oob['payload']['waypoints'] = [{'x': 99999.0, 'z': 0.0}]
    with pytest.raises(PackSchemaError):
        validate_pack(oob)

    # NaN / Inf coordinates
    nan_wp = _sample_route_dict()
    nan_wp['payload']['waypoints'] = [{'x': math.nan, 'z': 0.0}]
    with pytest.raises(PackSchemaError):
        validate_pack(nan_wp)

    # Unknown plane
    bad_plane = _sample_route_dict()
    bad_plane['payload']['plane_id'] = 999999
    with pytest.raises(PackSchemaError):
        validate_pack(bad_plane)

    # Disabling shiny / starlight / rare zero-attack guard
    for flag in ('shiny_guard', 'starlight_guard', 'rare_guard', 'zero_attack_rare_guard'):
        raw = _sample_route_dict()
        raw['payload'][flag] = False
        with pytest.raises(PackSafetyError):
            validate_pack(raw)

    # Throwing forbidden card 1000091 (幻彩的星结卡)
    chroma = _sample_route_dict()
    chroma['payload']['card_ids'] = [FORBIDDEN_CHROMATIC_CARD_ID]
    with pytest.raises(PackSafetyError):
        validate_pack(chroma)


def test_sandbox_rejects_rotation_shiny_guard_bypass():
    for flag in ('shiny_guard', 'starlight_guard', 'rare_guard', 'abort_on_shiny'):
        raw = _sample_rotation_dict()
        raw['payload'][flag] = False
        with pytest.raises(PackSafetyError):
            validate_pack(raw)

    # Invalid slot or action
    bad_step = _sample_rotation_dict()
    bad_step['payload']['steps'] = [{'action': 'attack', 'slot': 9}]
    with pytest.raises(PackSchemaError):
        validate_pack(bad_step)


def test_sandbox_rejects_releasing_protected_kibos():
    # Disabling top-level protection flags
    for flag in ('protect_shiny', 'protect_starlight', 'protect_crown', 'protect_locked'):
        raw = _sample_kibo_filter_dict()
        raw['payload'][flag] = False
        with pytest.raises(PackSafetyError):
            validate_pack(raw)

    # Culling shiny / starlight / crown / locked kibos via match flags
    for match_flag in ('match_shiny', 'match_starlight', 'match_crown', 'match_locked'):
        raw = _sample_kibo_filter_dict()
        raw['payload']['rules'] = [{'action': 'cull', match_flag: True}]
        with pytest.raises(PackSafetyError):
            validate_pack(raw)

    # Culling via tag / name targeting protected traits
    for token in ('shiny', 'starlight', '异色', '闪光', '皇冠', '锁定'):
        raw = _sample_kibo_filter_dict()
        raw['payload']['rules'] = [{'action': 'cull', 'tags': [token]}]
        with pytest.raises(PackSafetyError):
            validate_pack(raw)


def test_sandbox_rejects_premium_currency_chromatic_card_and_selector_boxes():
    # Spending 秘虹晶
    for bad_cur in (FORBIDDEN_PREMIUM_CURRENCY_ID, 'currency:1', '秘虹晶', 'premium'):
        raw = _sample_shop_plan_dict()
        raw['payload']['allowed_currencies'] = [bad_cur]
        with pytest.raises(PackSafetyError):
            validate_pack(raw)

    flag_prem = _sample_shop_plan_dict()
    flag_prem['payload']['allow_premium_currency'] = True
    with pytest.raises(PackSafetyError):
        validate_pack(flag_prem)

    # Buying / throwing 1000091 幻彩的星结卡
    for bad_item in (FORBIDDEN_CHROMATIC_CARD_ID, '1000091', '幻彩的星结卡', 'chromatic_card'):
        raw = _sample_shop_plan_dict()
        raw['payload']['priority_items'] = [bad_item]
        with pytest.raises(PackSafetyError):
            validate_pack(raw)

    # Claiming 5-star selector boxes
    flag_sel = _sample_shop_plan_dict()
    flag_sel['payload']['claim_selector_boxes'] = True
    with pytest.raises(PackSafetyError):
        validate_pack(flag_sel)

    for box_id in sorted(FORBIDDEN_SELECTOR_BOX_IDS):
        raw = _sample_shop_plan_dict()
        raw['payload']['priority_items'] = [box_id]
        with pytest.raises(PackSafetyError):
            validate_pack(raw)

    for bad_tok in ('特别记忆礼盒', '恒光之蛋·自选', '五星自选', '5-star_selector'):
        raw = _sample_shop_plan_dict()
        raw['payload']['filter_order'] = ['gacha', bad_tok]
        with pytest.raises(PackSafetyError):
            validate_pack(raw)
