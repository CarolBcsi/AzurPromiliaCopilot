"""
Pami Letter (`帕咪来信` / `pami_letter_list`) classifier, shiny-sighting alert router,
and safe reward attachment claimer.

Distilled from AzurPromiliaData tables-3325092 (`pami_letter_list.json` [128 rows],
`pami_letter_text.json` [144 rows], `pami_letter_group.json`, `pami_letter_category.json`):
- Category 1 (`同伴来信`, type 2): 111 companion bond/chat letters (disappear=0)
- Category 2 (`交游来信`, type 4, group 201 `呱呱`): 15 shiny/starlight kibo alert letters
  (disappear=86400s):
  - 20101..20105: Active sighting alerts (`「异色/闪光/闪光异色/星彩/闪光星彩奇波」出没中！`)
  - 20106..20110: Post-catch congratulations (`恭喜星临者呱！`) — NOT active sightings
  - 20111..20115: Expired/missed notices (`「...奇波」消失了呱！`) — NOT active sightings
- Category 3 (`旅途来信`, type 3): 2 story letters (`30201 融冬湖畔的邀约`, `30301 「凶兽猎人大赛」开启！`)

Live UI note: Pami letter page assets (`PAMI_CHECK`, entry icon, category tab coords,
title/body OCR boxes, claim attachment button) have not yet been captured from live screens
and must be calibrated before wiring into the automatic `Freebies.run()` loop.
"""
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple, Union

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

import module.notify as apc_notify
from assets.base.page.asset import MENU_BACK, MENU_CLOSE
from module.base.button import ClickButton
from module.base.words import has_word, word_area
from module.ocr.ocr import Ocr
from tasks.base.page import page_menu
from tasks.base.ui import UI

# Live-calibrated 1280x720 coordinates for 帕米邮局 (page_menu -> MORE -> 帕米邮局)
MENU_MORE_BUTTON = ClickButton((615, 650, 665, 700), name='MENU_MORE')
PAMI_OPEN_TRIES = 3
OCR_MORE_DRAWER = (400, 320, 880, 420)
OCR_PAMI_TABS = (78, 196, 162, 434)
OCR_PAMI_EMPTY = (800, 440, 1060, 600)
OCR_PAMI_CARDS = (180, 460, 1100, 710)
OCR_PAMI_LETTER_BODY = (220, 90, 1080, 630)

PAMI_TAB_COMPANION = ClickButton((55, 205, 148, 240), name='PAMI_TAB_COMPANION')
PAMI_TAB_SOCIAL = ClickButton((55, 298, 148, 336), name='PAMI_TAB_SOCIAL')
PAMI_TAB_JOURNEY = ClickButton((55, 392, 148, 428), name='PAMI_TAB_JOURNEY')

# Live-calibrated coral-red unread '!' badge ROIs (live: unread = 132-134 px, empty = 0 px)
PAMI_TAB_BADGE_AREAS: Dict[str, Tuple[int, int, int, int]] = {
    'companion': (128, 198, 156, 224),
    'social': (128, 290, 156, 316),
    'journey': (128, 384, 156, 410),
}
PAMI_TAB_BADGE_THRESHOLD = 45

PAMI_CATEGORIES: Dict[int, str] = {
    1: '同伴来信',
    2: '交游来信',
    3: '旅途来信',
}

PAMI_LETTER_TYPES: Dict[int, str] = {
    1: 'daily_hero',
    2: 'bond_hero',
    3: 'story',
    4: 'npc',
}

# Ordered longest-first so compound variants ('闪光异色', '闪光星彩') match before base words
SHINY_VARIANTS: Tuple[str, ...] = (
    '闪光异色',
    '闪光星彩',
    '异色',
    '星彩',
    '闪光',
    '珍迹',
)

# `pami_letter_list.param` -> shiny variant label for group 201 (呱呱)
PARAM_TO_VARIANT: Dict[str, str] = {
    '1': '异色',
    '2': '闪光',
    '3': '闪光异色',
    '4': '星彩',
    '5': '闪光星彩',
}

# Distilled high-signal Pami letters from `pami_letter_list.json` (128 rows total:
# 15 NPC shiny lifecycle letters + 2 story letters; remaining 111 rows are type=2 companion bond chats).
# (letter_id, group_id, letter_type, category_id, disappear_sec, kind, variant, title)
DISTILLED_SPECIAL_LETTERS = (
    (20101, 201, 4, 2, 86400, 'shiny_sighting', '异色', '「异色奇波」出没中！'),
    (20102, 201, 4, 2, 86400, 'shiny_sighting', '闪光', '「闪光奇波」出没中！'),
    (20103, 201, 4, 2, 86400, 'shiny_sighting', '闪光异色', '「闪光异色奇波」出没中！'),
    (20104, 201, 4, 2, 86400, 'shiny_sighting', '星彩', '「星彩奇波」出没中！'),
    (20105, 201, 4, 2, 86400, 'shiny_sighting', '闪光星彩', '「闪光星彩奇波」出没中！'),
    (20106, 201, 4, 2, 86400, 'shiny_caught', '异色', '恭喜星临者呱！'),
    (20107, 201, 4, 2, 86400, 'shiny_caught', '闪光', '恭喜星临者呱！'),
    (20108, 201, 4, 2, 86400, 'shiny_caught', '闪光异色', '恭喜星临者呱！'),
    (20109, 201, 4, 2, 86400, 'shiny_caught', '星彩', '恭喜星临者呱！'),
    (20110, 201, 4, 2, 86400, 'shiny_caught', '闪光星彩', '恭喜星临者呱！'),
    (20111, 201, 4, 2, 86400, 'shiny_expired', '异色', '「异色奇波」消失了呱！'),
    (20112, 201, 4, 2, 86400, 'shiny_expired', '闪光', '「闪光奇波」消失了呱！'),
    (20113, 201, 4, 2, 86400, 'shiny_expired', '闪光异色', '「闪光异色奇波」消失了呱！'),
    (20114, 201, 4, 2, 86400, 'shiny_expired', '星彩', '「星彩奇波」消失了呱！'),
    (20115, 201, 4, 2, 86400, 'shiny_expired', '闪光星彩', '「闪光星彩奇波」消失了呱！'),
    (30201, 302, 3, 3, 0, 'story', '', '融冬湖畔的邀约'),
    (30301, 303, 3, 3, 0, 'story', '', '「凶兽猎人大赛」开启！'),
)

PAMI_TOTAL_TABLE_ROWS = 128

_VARIANT_PAT = '|'.join(SHINY_VARIANTS)

# Matches live game body template:
# "请星临者注意！\n在{0}出现了异色{1}的目击情报呱！有空的话，可以去找找看！\n这么珍稀的奇波在{2}以后就没有了呱！"
_RE_SIGHTING_BODY = re.compile(
    rf'在\s*(?P<plane>[^\s，。！!？?、\n]+?)\s*(?:出现了|发现(?:了)?|出没(?:了)?)\s*'
    rf'(?P<variant>{_VARIANT_PAT})\s*(?P<species>[^\s，。！!？?、\n]+?)?(?:的?目击情报|奇波|呱|！|!|。|$)'
)
_RE_SIGHTING_TITLE = re.compile(rf'(?P<variant>{_VARIANT_PAT})奇波[」』】\s]*出没')
_RE_EXPIRES = re.compile(r'在\s*(?P<expires>[^\n！!？?呱]+?)\s*(?:以后|之后)就没有了')
_RE_CAUGHT_BODY = re.compile(
    rf'(?:恭喜星临者|星结).*(?P<variant>{_VARIANT_PAT})\s*(?P<species>[^\s，。！!？?、\n]+?)?(?:可是|真|很|！|!|。|$)',
    re.S,
)
_RE_EXPIRED_TITLE = re.compile(rf'(?P<variant>{_VARIANT_PAT})奇波[」』】\s]*消失')
_RE_EXPIRED_BODY = re.compile(
    rf'错过了\s*(?P<variant>{_VARIANT_PAT})\s*(?P<species>[^\s，。！!？?、\n吗？?]+)?'
)
_RE_REWARD_TEXT = re.compile(r'附件奖励|领取附件|可领取|附赠|奖励如下|随信附上')


@dataclass(frozen=True)
class PamiLetterSpec:
    id: int
    group_id: int
    letter_type: int
    category_id: int
    disappear_seconds: int
    kind: str  # 'shiny_sighting' | 'shiny_caught' | 'shiny_expired' | 'reward' | 'story' | 'chat'
    variant: str
    title: str
    has_reward: bool = False


@dataclass(frozen=True)
class PamiLetterClassification:
    kind: str  # 'shiny_sighting' | 'shiny_caught' | 'shiny_expired' | 'reward' | 'story' | 'chat'
    is_shiny_sighting: bool
    should_claim_reward: bool
    title: str
    variant: str = ''
    plane: str = ''
    species: str = ''
    expires_at: str = ''
    letter_id: int = 0
    notified: bool = False


@lru_cache(maxsize=1)
def builtin_special_pami_letters() -> Dict[int, PamiLetterSpec]:
    return {
        row[0]: PamiLetterSpec(
            id=row[0],
            group_id=row[1],
            letter_type=row[2],
            category_id=row[3],
            disappear_seconds=row[4],
            kind=row[5],
            variant=row[6],
            title=row[7],
        )
        for row in DISTILLED_SPECIAL_LETTERS
    }


def _classify_table_row(letter_id: int, letter_type: int, param: str, title: str, has_reward: bool) -> Tuple[str, str]:
    variant = PARAM_TO_VARIANT.get(str(param or '').strip(), '')
    if letter_type == 4:
        if '出没' in title:
            return 'shiny_sighting', variant or _extract_variant(title)
        if '消失' in title:
            return 'shiny_expired', variant or _extract_variant(title)
        if '恭喜' in title:
            return 'shiny_caught', variant or _extract_variant(title)
    if has_reward:
        return 'reward', ''
    if letter_type == 3:
        return 'story', ''
    return 'chat', ''


def load_pami_letters(
    list_path: Optional[Union[str, Path]] = None,
    text_path: Optional[Union[str, Path]] = None,
) -> Dict[int, PamiLetterSpec]:
    """
    Load Pami letter specs from `pami_letter_list.json` (and optional `pami_letter_text.json`).
    Falls back to the built-in distilled special-letter catalog when `list_path` is omitted.
    """
    if list_path is None:
        return dict(builtin_special_pami_letters())

    raw_list = json.loads(Path(list_path).read_text(encoding='utf-8'))
    texts = raw_list.get('texts', {}).get('zh-CN', {})
    reward_letters = set()
    if text_path is not None and Path(text_path).exists():
        raw_text = json.loads(Path(text_path).read_text(encoding='utf-8'))
        for trow in raw_text.get('rows', ()):
            if trow.get('reward'):
                reward_letters.add(int(trow['letterId']))

    out: Dict[int, PamiLetterSpec] = {}
    for row in raw_list.get('rows', ()):
        lid = int(row['id'])
        ltype = int(row.get('type', 2) or 2)
        gid = int(row.get('groupId', 0) or 0)
        title = texts.get(str(row.get('title', '')), '')
        has_reward = lid in reward_letters
        kind, variant = _classify_table_row(lid, ltype, str(row.get('param', '') or ''), title, has_reward)
        cat_id = 2 if ltype == 4 else (3 if ltype == 3 else 1)
        out[lid] = PamiLetterSpec(
            id=lid,
            group_id=gid,
            letter_type=ltype,
            category_id=cat_id,
            disappear_seconds=int(row.get('disappear', 0) or 0),
            kind=kind,
            variant=variant,
            title=title,
            has_reward=has_reward,
        )
    return out


def _extract_variant(text: str) -> str:
    for v in SHINY_VARIANTS:
        if v in text:
            return v
    return ''


def _clean_species(raw: Optional[str]) -> str:
    if not raw:
        return ''
    cleaned = raw.strip().strip('「」『』【】""\'’。，,！!？?呱 ')
    if cleaned.endswith('的目击情报'):
        cleaned = cleaned[:-5]
    if cleaned.endswith('的'):
        cleaned = cleaned[:-1]
    if cleaned in ('奇波', ''):
        return ''
    return cleaned


def _match_letter_id(kind: str, variant: str, title: str) -> int:
    for spec in builtin_special_pami_letters().values():
        if spec.kind == kind and variant and spec.variant == variant:
            return spec.id
        if title and spec.title and spec.title == title.strip():
            return spec.id
    return 0


# The JP client writes the same letters of 呱呱 (コロコロ) in its own words. The longer variant names first
JP_VARIANTS: Tuple[Tuple[str, str], ...] = (
    ('輝く異彩', '闪光异色'),
    ('輝く星彩', '闪光星彩'),
    ('異彩', '异色'),
    ('星彩', '星彩'),
    ('輝く', '闪光'),
    ('キラキラ', '闪光'),
    ('珍種', '珍迹'),
)
_JP_VARIANT_PAT = '|'.join(jp for jp, _ in JP_VARIANTS)
_RE_JP_SIGHTING = re.compile(
    rf'(?P<plane>[^！!。]+?)で(?P<variant>{_JP_VARIANT_PAT})の?(?P<species>.+?)の目撃情報')
_RE_JP_EXPIRES = re.compile(r'キボは、?(?P<expires>.+?)(?:を過ぎたら|以降は)いなくな')
_RE_JP_MISSED = re.compile(rf'(?P<variant>{_JP_VARIANT_PAT})の?(?P<species>.+?)を逃して')
_RE_JP_CAUGHT = re.compile(rf'(?P<variant>{_JP_VARIANT_PAT})の?(?P<species>.+?)はとても希少')


def letter_to_cn(title: str, body: str) -> Tuple[str, str]:
    """
    A letter of 呱呱 on the JP client in the words of the CN one, the names of places and kibo stay JP.

    Returns:
        tuple[str, str]: Title and body, unchanged when it is no such letter
    """
    # Lines wrap inside words, 。！ end the sentences
    text = re.sub(r'\s', '', body)

    def variant_of(match):
        found = match.group('variant') if match else next((jp for jp, _ in JP_VARIANTS if jp in title), '')
        return dict(JP_VARIANTS).get(found, '')

    if '出現中' in title or '目撃情報' in text:
        match = _RE_JP_SIGHTING.search(text)
        variant = variant_of(match)
        if not variant:
            return title, body
        lines = []
        if match:
            lines.append(f'在{match.group("plane")}出现了{variant}{match.group("species")}的目击情报呱！')
        expires = _RE_JP_EXPIRES.search(text)
        if expires:
            lines.append(f'这么珍稀的奇波在{expires.group("expires")}以后就没有了呱！')
        return f'「{variant}奇波」出没中！', '\n'.join(lines)
    if '消えた' in title or '消えちゃった' in title or 'を逃して' in text:
        match = _RE_JP_MISSED.search(text)
        variant = variant_of(match)
        if not variant:
            return title, body
        return f'「{variant}奇波」消失了呱！', f'错过了{variant}{match.group("species")}吗？' if match else ''
    if 'おめでとうケロ' in title:
        match = _RE_JP_CAUGHT.search(text)
        variant = variant_of(match)
        return '恭喜星临者呱！', f'恭喜星临者呱！{variant}{match.group("species")}可是很稀有的呱！' if match else ''
    return title, body


def classify_pami_letter(
    title: str,
    body: str = '',
    *,
    config=None,
    has_reward: bool = False,
    notify: Optional[bool] = None,
    now: Optional[float] = None,
) -> PamiLetterClassification:
    """
    Classify a Pami letter from its OCR/table `title` and `body`.

    - Detects active shiny / starlight / rare kibo sightings (`shiny_sighting`), extracts
      `variant`, `plane`, `species`, and `expires_at`, and immediately fires
      `module.notify.notify_shiny(...)` when `config` is supplied (unless `notify=False`).
    - Distinguishes post-catch congrats (`shiny_caught`) and missed/expired notices
      (`shiny_expired`) so they NEVER trigger false-positive sighting alerts.
    - Flags normal letters with attachments (`reward`) as `should_claim_reward=True`.
    """
    t, b = letter_to_cn((title or '').strip(), (body or '').strip())

    # 1. Expired / missed rare kibo notice (check before active sighting)
    m_exp_title = _RE_EXPIRED_TITLE.search(t)
    m_exp_body = _RE_EXPIRED_BODY.search(b)
    if m_exp_title or ('消失了' in t and _extract_variant(t)) or m_exp_body:
        variant = (
            (m_exp_body.group('variant') if m_exp_body else '')
            or (m_exp_title.group('variant') if m_exp_title else '')
            or _extract_variant(t + b)
        )
        species = _clean_species(m_exp_body.group('species') if m_exp_body else '')
        return PamiLetterClassification(
            kind='shiny_expired',
            is_shiny_sighting=False,
            should_claim_reward=bool(has_reward),
            title=t,
            variant=variant,
            species=species,
            letter_id=_match_letter_id('shiny_expired', variant, t),
        )

    # 2. Caught congratulations notice (not an active sighting)
    if '恭喜星临者' in t or ('恭喜星临者' in b and '星结' in b):
        m_caught = _RE_CAUGHT_BODY.search(b)
        variant = (m_caught.group('variant') if m_caught else '') or _extract_variant(t + b)
        species = _clean_species(m_caught.group('species') if m_caught else '')
        return PamiLetterClassification(
            kind='shiny_caught',
            is_shiny_sighting=False,
            should_claim_reward=bool(has_reward),
            title=t,
            variant=variant,
            species=species,
            letter_id=_match_letter_id('shiny_caught', variant, t),
        )

    # 3. Active shiny / starlight / rare kibo sighting letter!
    m_title = _RE_SIGHTING_TITLE.search(t)
    m_body = _RE_SIGHTING_BODY.search(b)
    has_sighting_cue = bool(
        m_title
        or m_body
        or ('出没中' in t and _extract_variant(t))
        or ('目击情报' in b and _extract_variant(t + b))
    )
    if has_sighting_cue:
        variant = (
            (m_body.group('variant') if m_body else '')
            or (m_title.group('variant') if m_title else '')
            or _extract_variant(t + b)
            or '异色'
        )
        plane = (m_body.group('plane').strip() if m_body and m_body.group('plane') else '')
        species = _clean_species(m_body.group('species') if m_body else '')
        m_expires = _RE_EXPIRES.search(b)
        expires_at = m_expires.group('expires').strip() if m_expires else ''
        letter_id = _match_letter_id('shiny_sighting', variant, t)

        should_notify = (config is not None) if notify is None else bool(notify)
        notified = False
        if should_notify and config is not None:
            label = f'{variant}{species}' if species else f'{variant}奇波'
            until = ('', '', '') if not expires_at else (
                f'（有效期至 {expires_at}）', f' (until {expires_at})', f'（{expires_at} まで）')
            action = (f'帕咪来信目击警报{until[0]}，请尽快上线前往收服',
                      f'seen by the Pami post{until[1]}, please go and catch it soon',
                      f'パミー郵便局の目撃情報です{until[2]}。早めに捕まえに行ってください')
            notified = bool(
                apc_notify.notify_shiny(
                    config,
                    label=label,
                    plane=plane,
                    action=action,
                    now=now,
                )
            )

        return PamiLetterClassification(
            kind='shiny_sighting',
            is_shiny_sighting=True,
            should_claim_reward=False,
            title=t,
            variant=variant,
            plane=plane,
            species=species,
            expires_at=expires_at,
            letter_id=letter_id,
            notified=notified,
        )

    # 4. Story letters
    for spec in builtin_special_pami_letters().values():
        if spec.kind == 'story' and spec.title and spec.title == t:
            return PamiLetterClassification(
                kind='story',
                is_shiny_sighting=False,
                should_claim_reward=bool(has_reward or _RE_REWARD_TEXT.search(b)),
                title=t,
                letter_id=spec.id,
            )

    # 5. Normal reward attachment vs plain chat
    is_reward = bool(has_reward or _RE_REWARD_TEXT.search(t + '\n' + b))
    return PamiLetterClassification(
        kind='reward' if is_reward else 'chat',
        is_shiny_sighting=False,
        should_claim_reward=is_reward,
        title=t,
    )


def process_pami_letter(
    title: str,
    body: str = '',
    *,
    config=None,
    has_reward: bool = False,
    claim_fn: Optional[Callable[[], bool]] = None,
    now: Optional[float] = None,
) -> Tuple[PamiLetterClassification, bool]:
    """
    Classify one Pami letter, alert immediately on shiny sightings, and claim normal reward
    attachments via `claim_fn` when applicable.

    Returns:
        (classification, claimed)
    """
    result = classify_pami_letter(
        title,
        body,
        config=config,
        has_reward=has_reward,
        notify=(config is not None),
        now=now,
    )
    claimed = False
    if result.is_shiny_sighting:
        logger.warning(
            f'Pami shiny sighting: {result.variant}{result.species or "奇波"} '
            f'at {result.plane or "未知地图"} (expires={result.expires_at or "?"}, notified={result.notified})'
        )
        return result, False

    if result.should_claim_reward and claim_fn is not None:
        claimed = bool(claim_fn())
        if claimed:
            logger.info(f'Pami reward claimed: {result.title}')
    return result, claimed


def pami_tab_has_badge(
    image: Optional[np.ndarray],
    tab: str = 'social',
    threshold: int = PAMI_TAB_BADGE_THRESHOLD,
) -> bool:
    """
    Detect the coral-red unread '!' badge on a left category tab of 帕米邮局.
    Live-calibrated on 1280x720: unread tabs measure 132-134 red HSV pixels; empty tabs measure 0.
    """
    if image is None or not isinstance(image, np.ndarray) or image.ndim < 3:
        return False
    area = PAMI_TAB_BADGE_AREAS.get(tab)
    if area is None:
        return False
    x1, y1, x2, y2 = area
    if image.shape[0] < y2 or image.shape[1] < x2:
        return False
    hsv = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_RGB2HSV)
    mask = ((hsv[:, :, 0] <= 12) | (hsv[:, :, 0] >= 165)) & (hsv[:, :, 1] >= 110) & (hsv[:, :, 2] >= 140)
    return int(mask.sum()) >= threshold


class PamiLetterReward(UI):
    """
    Live-calibrated UI mixin for 帕米邮局 (`page_menu` -> `MORE` -> `帕米邮局`):
    scans `交游来信` for unread `呱呱` shiny/starlight/rare kibo sighting letters and
    immediately routes active sightings to `module.notify.notify_shiny(...)`.
    """

    def is_in_pami_post(self) -> bool:
        """True when the 帕米邮局 screen (with 同伴来信 / 交游来信 / 旅途来信 sidebar) is visible."""
        texts = [r.ocr_text for r in Ocr(OCR_PAMI_TABS, name='OCR_PAMI_TABS').detect_and_ocr(self.device.image)]
        joined = ''.join(texts)
        hits = sum(1 for tok in ('同伴', '交游', '旅途') if has_word(joined, tok))
        return hits >= 2

    def pami_post_open(self) -> bool:
        """
        Navigate from anywhere via `page_menu` -> `MORE` -> `帕米邮局`.

        Returns:
            bool: True if 帕米邮局 opened cleanly
        """
        self.ui_ensure(page_menu)
        # Slow OCR can stretch a frame-count timeout until the repeated-click guard trips.
        menu_taps = post_taps = 0
        for _ in self.loop(timeout=Timer(18)):
            if self.is_in_pami_post():
                return True
            if self.ui_page_appear(page_menu):
                if menu_taps < PAMI_OPEN_TRIES and self.click_interval(MENU_MORE_BUTTON, interval=2.5):
                    menu_taps += 1
                continue
            # Inside the MORE radial drawer, tap 帕米邮局
            drawer = Ocr(OCR_MORE_DRAWER, name='OCR_MORE_DRAWER').detect_and_ocr(self.device.image)
            areas = (word_area(r, word) for r in drawer for word in ('帕米', '邮局'))
            area = next((area for area in areas if area is not None), None)
            if area is not None:
                # The icon above the label moves as entries are added to the drawer on either server.
                x1, y1, x2, y2 = area
                entry = ClickButton((x1, y1 - 40, x2, y2), name='MORE_PAMI_POST')
                if post_taps < PAMI_OPEN_TRIES and self.click_interval(entry, interval=2.5):
                    post_taps += 1
                continue
            if self.ui_additional():
                continue
        logger.warning('Pami: 帕米邮局 did not open in time')
        return False

    def pami_post_close(self) -> None:
        """Exit 帕米邮局 (and the MORE drawer) cleanly back to `page_menu`."""
        for _ in self.loop(timeout=15):
            if self.ui_page_appear(page_menu):
                return
            if self.appear_then_click(MENU_CLOSE, interval=1.5):
                continue
            if self.appear_then_click(MENU_BACK, interval=1.5):
                continue
            if self.ui_additional():
                continue

    def pami_check_shiny_sightings(self) -> list[PamiLetterClassification]:
        """
        Open 帕米邮局, inspect `交游来信` for unread `呱呱` shiny/starlight sighting letters,
        fire deduplicated `notify_shiny()` alerts immediately on any active sighting, and return
        cleanly to `page_menu`.

        Returns:
            list[PamiLetterClassification]: Active or parsed letters inspected in `交游来信`
        """
        logger.hr('Pami post', level=2)
        found: list[PamiLetterClassification] = []
        if not self.pami_post_open():
            self.pami_post_close()
            return found

        try:
            has_social_badge = pami_tab_has_badge(self.device.image, 'social')
            logger.attr('PamiSocialBadge', has_social_badge)
            if not has_social_badge:
                return found

            # Open 交游来信 tab and inspect cards
            self.device.click(PAMI_TAB_SOCIAL)
            wait = Timer(1.2, count=3).start()
            for _ in self.loop(timeout=8):
                if wait.reached():
                    break
            empty_txt = ''.join(
                r.ocr_text for r in Ocr(OCR_PAMI_EMPTY, name='OCR_PAMI_EMPTY').detect_and_ocr(self.device.image)
            )
            if '什么也没有' in empty_txt:
                logger.info('Pami: 交游来信 is empty')
                return found

            cards = Ocr(OCR_PAMI_CARDS, name='OCR_PAMI_CARDS').detect_and_ocr(self.device.image)
            # Tap first envelope card along bottom fan to read title & body
            card_btn = next((r.button for r in cards if len(r.ocr_text.strip()) >= 2), None)
            if card_btn is not None:
                self.device.click(card_btn)
                settle = Timer(1.2, count=3).start()
                for _ in self.loop(timeout=6):
                    if settle.reached():
                        break
                lines = [
                    r.ocr_text.strip()
                    for r in Ocr(OCR_PAMI_LETTER_BODY, name='OCR_PAMI_LETTER_BODY').detect_and_ocr(self.device.image)
                    if r.ocr_text.strip()
                ]
                if lines:
                    title = lines[0]
                    body = '\n'.join(lines[1:])
                    cls, _ = self.pami_handle_open_letter(title, body)
                    found.append(cls)
            else:
                # JP: なし, its two letters apart on the ring, each read on its own
                logger.info('Pami: no letter in 交游来信')
        finally:
            self.pami_post_close()
        return found

    def pami_handle_open_letter(
        self,
        title: str,
        body: str,
        *,
        has_reward: bool = False,
        claim_button=None,
        now: Optional[float] = None,
    ) -> Tuple[PamiLetterClassification, bool]:
        """Handle an already-opened Pami letter: alert on shiny sighting or claim attachment."""
        def _do_claim() -> bool:
            if claim_button is None:
                return False
            claimed_any = False
            wait = Timer(2, count=4)
            clicked = False
            for _ in self.loop(timeout=15):
                if self.handle_reward():
                    claimed_any = True
                    wait.reset()
                    continue
                if not clicked:
                    if self.click_interval(claim_button, interval=2):
                        clicked = True
                        wait.reset()
                    continue
                if wait.reached():
                    break
            return claimed_any

        return process_pami_letter(
            title,
            body,
            config=self.config,
            has_reward=has_reward,
            claim_fn=_do_claim if claim_button is not None else None,
            now=now,
        )
