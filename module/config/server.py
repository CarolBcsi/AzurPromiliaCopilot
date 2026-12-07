"""
Multi-channel & server registry for Azur Promilia (国服官服 / B服 / 主流安卓渠道服 / 云游戏).

Centralizes Android package names, channel display names, SDK overlay package prefixes,
OCR/asset language metadata, and daily 04:00 server reset metadata.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from alasio.base.servertime import ServerTime

DEFAULT_SERVER = 'cn_official'

# Bilibili Android clients capable of hosting B服 Cloud Game (`游戏中心 -> 云试玩 / 秒玩`)
BILIBILI_CLOUD_HOST_PACKAGES: Tuple[str, ...] = (
    'com.bilibili.cloudgame',
    'tv.danmaku.bili',
    'tv.danmaku.bilibilihd',
    'com.bilibili.app.in',
)
BILIBILI_GAME_CENTER_DETAIL_URI = 'bilibili://game_center/detail?id=111392'


@dataclass(frozen=True)
class ServerSpec:
    """Metadata for a single Azur Promilia server or distribution channel."""
    id: str
    name: str
    name_en: str
    packages: Tuple[str, ...]
    ocr_lang: str = 'zh-CN'
    asset_lang: str = 'cn'
    utc_offset: int = 8
    reset_hour: int = 4
    reset_minute: int = 0
    timezone_name: str = 'UTC+8'
    is_cloud_host: bool = False

    @property
    def primary_package(self) -> str:
        return self.packages[0]

    @property
    def reset_time_str(self) -> str:
        return f'{self.reset_hour:02d}:{self.reset_minute:02d}'

    def servertime(self) -> ServerTime:
        return ServerTime(self.utc_offset)


SERVERS: Dict[str, ServerSpec] = {
    'cn_official': ServerSpec(
        id='cn_official',
        name='国服官服',
        name_en='CN Official',
        packages=('com.manjuu.promilia',),
    ),
    'cn_bilibili': ServerSpec(
        id='cn_bilibili',
        name='B服（哔哩哔哩）',
        name_en='CN Bilibili',
        packages=('com.manjuu.promilia.bilibili', 'com.bilibili.promilia'),
    ),
    'cn_bilibili_cloud': ServerSpec(
        id='cn_bilibili_cloud',
        name='B服云游戏（哔哩哔哩云试玩）',
        name_en='CN Bilibili Cloud',
        packages=BILIBILI_CLOUD_HOST_PACKAGES,
        is_cloud_host=True,
    ),
    'cn_huawei': ServerSpec(
        id='cn_huawei',
        name='华为渠道服',
        name_en='CN Huawei',
        packages=('com.manjuu.promilia.huawei',),
    ),
    'cn_honor': ServerSpec(
        id='cn_honor',
        name='荣耀渠道服',
        name_en='CN Honor',
        packages=('com.manjuu.promilia.honor',),
    ),
    'cn_xiaomi': ServerSpec(
        id='cn_xiaomi',
        name='小米渠道服',
        name_en='CN Xiaomi',
        packages=('com.manjuu.promilia.mi', 'com.manjuu.promilia.xiaomi'),
    ),
    'cn_oppo': ServerSpec(
        id='cn_oppo',
        name='OPPO 渠道服',
        name_en='CN OPPO',
        packages=('com.manjuu.promilia.nearme.gamecenter', 'com.manjuu.promilia.oppo'),
    ),
    'cn_vivo': ServerSpec(
        id='cn_vivo',
        name='vivo 渠道服',
        name_en='CN vivo',
        packages=('com.manjuu.promilia.vivo',),
    ),
    'cn_aligames': ServerSpec(
        id='cn_aligames',
        name='九游 / 阿里渠道服',
        name_en='CN AliGames / UC',
        packages=('com.manjuu.promilia.uc', 'com.manjuu.promilia.aligames'),
    ),
    'cn_ysdk': ServerSpec(
        id='cn_ysdk',
        name='应用宝渠道服',
        name_en='CN Tencent MyApp',
        packages=('com.tencent.tmgp.manjuu.promilia', 'com.tencent.tmgp.promilia'),
    ),
    'cn_douyin': ServerSpec(
        id='cn_douyin',
        name='抖音渠道服',
        name_en='CN Douyin',
        packages=('com.manjuu.promilia.bytedance.gamecenter', 'com.manjuu.promilia.douyin'),
    ),
    'cn_m4399': ServerSpec(
        id='cn_m4399',
        name='4399 渠道服',
        name_en='CN 4399',
        packages=('com.manjuu.promilia.m4399',),
    ),
    'cn_cloud': ServerSpec(
        id='cn_cloud',
        name='安卓云游戏',
        name_en='CN Android Cloud',
        packages=('com.manjuu.promilia.cloud',),
    ),
}

CN_WILDCARD_CHANNEL = ServerSpec(
    id='cn_channel',
    name='国服渠道服',
    name_en='CN Channel',
    packages=(),
)

PACKAGE_TO_SERVER: Dict[str, ServerSpec] = {
    pkg.lower(): spec
    for spec in SERVERS.values()
    if not spec.is_cloud_host
    for pkg in spec.packages
}
PACKAGE_TO_SERVER['com.bilibili.cloudgame'] = SERVERS['cn_bilibili_cloud']
PACKAGE_TO_SERVER['cn_bilibili_cloud'] = SERVERS['cn_bilibili_cloud']

# Wildcard pattern matching any Azur Promilia Android channel package suffix/prefix
_PROMILIA_PKG_RE = re.compile(
    r'^com\.(?:[\w.]+\.)?(?:manjuu\.promilia|bilibili\.promilia|jimi\.azurpromilia)(?:\.[\w.]+)?$',
    re.IGNORECASE,
)

# Transient foreground SDK packages that may briefly take window focus during channel SSO login
CHANNEL_SDK_PACKAGE_PREFIXES: Tuple[str, ...] = (
    'tv.danmaku.bili',
    'com.bilibili.',
    'com.bsgamesdk.',
    'com.huawei.hwid',
    'com.huawei.hms',
    'com.hihonor.id',
    'com.xiaomi.gamecenter',
    'com.xiaomi.account',
    'com.vivo.sdkplugin',
    'com.bbk.account',
    'com.nearme.',
    'com.heytap.',
    'com.oppo.',
    'com.coloros.',
    'com.aligames.',
    'cn.uc.',
    'com.tencent.ysdk',
    'com.tencent.msdk',
    'com.m4399.',
    'com.bytedance.sdk',
)


def is_promilia_package(pkg: Optional[str]) -> bool:
    """Return True if `pkg` is a known or wildcard Azur Promilia Android package."""
    if not pkg or not isinstance(pkg, str):
        return False
    norm = pkg.strip().lower()
    if not norm or norm in ('auto', 'custom'):
        return False
    return norm in PACKAGE_TO_SERVER or bool(_PROMILIA_PKG_RE.match(norm))


def is_channel_sdk_package(pkg: Optional[str]) -> bool:
    """Return True if `pkg` belongs to a known Android channel login/account SDK."""
    if not pkg or not isinstance(pkg, str):
        return False
    norm = pkg.strip().lower()
    if not norm or is_promilia_package(norm):
        return False
    return any(norm == pref.rstrip('.') or norm.startswith(pref) for pref in CHANNEL_SDK_PACKAGE_PREFIXES)


def is_bilibili_cloud_host_package(pkg: Optional[str]) -> bool:
    """Return True if `pkg` is a Bilibili Android client / container hosting Bilibili Cloud Game."""
    if not pkg or not isinstance(pkg, str):
        return False
    norm = pkg.strip().lower()
    return norm == 'cn_bilibili_cloud' or norm in BILIBILI_CLOUD_HOST_PACKAGES


def detect_server_from_package(pkg: Optional[str]) -> Optional[ServerSpec]:
    """Detect the `ServerSpec` for an Android package name (including unlisted channel suffixes)."""
    if not pkg or not isinstance(pkg, str):
        return None
    norm = pkg.strip().lower()
    if not norm or norm in ('auto', 'custom'):
        return None
    if norm in BILIBILI_CLOUD_HOST_PACKAGES:
        return SERVERS['cn_bilibili_cloud']
    direct = PACKAGE_TO_SERVER.get(norm)
    if direct is not None:
        return direct
    if not _PROMILIA_PKG_RE.match(norm):
        return None
    if 'bilibili' in norm or norm.endswith('.bili') or 'bili' in norm.split('.'):
        return SERVERS['cn_bilibili']
    if 'huawei' in norm:
        return SERVERS['cn_huawei']
    if 'honor' in norm:
        return SERVERS['cn_honor']
    if '.mi' in norm or 'xiaomi' in norm:
        return SERVERS['cn_xiaomi']
    if 'nearme' in norm or 'oppo' in norm or 'heytap' in norm:
        return SERVERS['cn_oppo']
    if 'vivo' in norm:
        return SERVERS['cn_vivo']
    if '.uc' in norm or 'aligames' in norm:
        return SERVERS['cn_aligames']
    if 'tmgp' in norm or 'tencent' in norm or 'ysdk' in norm:
        return SERVERS['cn_ysdk']
    if 'bytedance' in norm or 'douyin' in norm:
        return SERVERS['cn_douyin']
    if '4399' in norm:
        return SERVERS['cn_m4399']
    if 'cloud' in norm:
        return SERVERS['cn_cloud']
    return CN_WILDCARD_CHANNEL


def all_valid_packages(include_cloud_hosts: bool = False) -> Dict[str, str]:
    """
    Return `{package_name: server_id}` in canonical priority order across all registered channels.

    General-purpose video apps (`tv.danmaku.bili*`) are excluded when `include_cloud_hosts=False` so
    having the Bilibili video app installed alongside a native game APK never triggers a false
    multi-package conflict during `Game.PackageName == 'auto'` detection.
    """
    out: Dict[str, str] = {}
    for spec in SERVERS.values():
        if spec.is_cloud_host and not include_cloud_hosts:
            if 'com.bilibili.cloudgame' in spec.packages:
                out['com.bilibili.cloudgame'] = spec.id
            continue
        for pkg in spec.packages:
            out[pkg] = spec.id
    return out
