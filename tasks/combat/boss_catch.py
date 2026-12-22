"""
WorldBoss / elite top HP bar meter, shiny/special boss guard, and weaken-and-catch orchestration.

Verified against 3325092 client tables (`world_bosses.json`, `pet.json`, `cellBattleBossHp.lua`,
`petManager.lua`) and calibrated against real combat screenshots in `collection/combat/`:
- Top boss HP bar (`cellBattleBossHp`): x=434..845 (412 px), y=47..54 (8 px), with the Star-link card
  threshold tick overlaid at `catch_hp / 10000` for catchable open-world bosses & elites.
- Boss / species name above the bar (`OCR_BOSS_NAME`): displays `pet.nameSp` (`异色...`) / special
  variant names when a special/shiny boss spawns.
- Catchable open-world bosses/elites: 26/27 in `WorldBoss` (`pet > 0` and `catch_hp > 0`); `1001001 巨刺凶鸟`
  is uncatchable (`pet=0, catch_hp=0`).
"""
from dataclasses import dataclass, field
import os
import re
import time

import numpy as np
from alasio.base.image.imfile import image_save
from alasio.base.timer import Timer
from alasio.ext import env
from alasio.logger import logger

from assets.kibo.catch.asset import STARLINK_SUCCESS
from module.ocr.ocr import Ocr
from tasks.kibo.card import CARDS, FAMILIES
from tasks.kibo.shiny import is_shiny_name
from tasks.kibo.stock import CardStockRecord

# Top boss / elite HP bar (`cellBattleBossHp`), 412 px wide by 8 px tall
BOSS_HP_BAR = (434, 47, 845, 54)
BOSS_HP_WIDTH = BOSS_HP_BAR[2] - BOSS_HP_BAR[0] + 1
# Name above the top boss HP bar (element icon sits to the left of the name)
OCR_BOSS_NAME = (480, 14, 800, 44)
# Stage 2 throttling window: tap gently while `catch_hp < hp <= catch_hp + STAGE2_MARGIN`
STAGE2_MARGIN = 0.30
# Seconds the top HP bar is waited for after star-link closed without a catch
HP_BAR_WAIT = 4
# Max realign/re-entry retries for flying bosses (e.g. 森彩灵蝶) on crosshair loss or knockback
MAX_BOSS_REALIGNS = 3

# Non-negotiable shiny / special keywords that must NEVER be attacked
SPECIAL_BOSS_KEYWORDS = ('异色', '星彩', '珍迹', '闪光', '特殊')
# Boss-tier Star-link cards (`bossStartNum == 1`, purple & gold: 4/6/5/9; never 1000091 幻彩)
BOSS_CARD_FAMILIES = ('purple', 'gold')
BOSS_CARDS = tuple(
    card for card in CARDS
    if card.boss_start_num and min(card.boss_start_num) == 1
)
# Letters of a name: kanji / hanzi and kana (without the middle dot), 々 and the long vowel mark
_CJK_RE = re.compile(r'[^\u4e00-\u9fff\u3041-\u3096\u30a1-\u30fa\u30fc\u3005]')


def boss_hp_ratio(image):
    """
    Measure the top boss/elite HP bar fill ratio in [0.0, 1.0].

    Handles the Star-link card threshold tick icon overlaid on the bar at `catch_hp` (which covers ~19 px
    of red fill while leaving red pixels both left and right of the tick when HP > catch_hp).

    Args:
        image (np.ndarray | None): 1280x720 RGB screenshot

    Returns:
        float | None: Fill ratio 0.0..1.0 if the top boss HP bar is visible, None otherwise
    """
    if image is None or len(image.shape) < 3 or image.shape[0] < 60 or image.shape[1] < 855:
        return None
    x1, y1, x2, y2 = BOSS_HP_BAR
    bar = image[y1:y2 + 1, x1:x2 + 1].astype(np.int16)
    r, g, b = bar[..., 0], bar[..., 1], bar[..., 2]
    red_px = (r > 155) & (r - g > 65) & (r - b > 65)
    red_cols = red_px.sum(axis=0) >= 4
    dark_px = (bar.max(axis=2) < 115) & (r - b <= 50)
    dark_cols = dark_px.sum(axis=0) >= 4
    # Must span the 412 px boss track (allowing ~25 px for the card tick / hit flash)
    if int((red_cols | dark_cols).sum()) < 375:
        return None
    # Left ornament diamond cap is brighter than the frame notch separating it from the bar
    cap = int(image[49:53, 428:431].max())
    notch = float(image[49:53, 432:435].mean())
    if cap < 120 or cap - notch < 25:
        return None
    # Bright stagger underline bar at y=57..58 below the dark lower border y=55..56
    stagger = float(image[57:59, 440:840].mean())
    border_bot = float(image[55:57, 440:840].mean())
    if stagger - border_bot < 15:
        return None

    if red_cols.any():
        xs = np.where(red_cols)[0]
        if xs[0] > 25:
            return None
        # Allow a single <=30 px gap for the Star-link card threshold tick icon inside the red bar
        end = int(xs[0])
        for idx in xs[1:]:
            idx_i = int(idx)
            if idx_i - end <= 30:
                end = idx_i
            else:
                break
        filled = np.zeros(len(red_cols), dtype=bool)
        filled[:end + 1] = red_cols[:end + 1]
        if int(filled.sum()) >= 5:
            fill_luma = float(bar[:, filled].max(axis=2).mean())
            edge_top = float(image[45, x1:x2 + 1][filled].max(axis=1).mean())
            edge_bot = float(image[56, x1:x2 + 1][filled].max(axis=1).mean())
            if fill_luma - max(edge_top, edge_bot) < 40:
                return None
        if end + 35 < BOSS_HP_WIDTH:
            # Reject upper orange-red layers (`hpIndex="4|7"`) draining over a colored lower bar (e.g. `[52, 84, 126]`
            # in `result.webp`), while preserving translucent empty tracks over sky (`[58, 65, 92]` in `hp_blue.webp`).
            right_med = np.median(bar[:, end + 30:, :], axis=(0, 1))
            if float(right_med.max()) >= 115.0 or float(right_med.max() - right_med.min()) >= 45.0:
                return None
        return round(min(max((end + 1) / float(BOSS_HP_WIDTH), 0.0), 1.0), 4)
    return 0.0


def boss_active_layer_ratio(image):
    """
    Measure the active top HP layer fill ratio in ``[0.0, 1.0]`` across multi-bar World Bosses
    (e.g. ``hpIndex="4|7"`` / ``"3|7"`` where an Orange/Yellow/Green/Blue/Purple upper bar drains
    over a colored lower bar instead of a dark empty track).

    Unlike ``boss_hp_ratio`` (which intentionally stays ``1.0`` until the final Red bar exposes the
    dark empty track so ``catch_hp`` never stops early on an upper bar), ``boss_active_layer_ratio``
    tracks the active upper bar boundary so ``CombatController`` never falsely declares HP-lock
    while an upper bar is actively draining.
    """
    if image is None or len(image.shape) < 3 or image.shape[0] < 60 or image.shape[1] < 855:
        return None
    cap = int(image[49:53, 428:431].max())
    notch = float(image[49:53, 432:435].mean())
    if cap < 120 or cap - notch < 25:
        return None
    stagger = float(image[57:59, 440:840].mean())
    border_bot = float(image[55:57, 440:840].mean())
    if stagger - border_bot < 15:
        return None
    x1, y1, x2, y2 = BOSS_HP_BAR
    bar = image[y1:y2 + 1, x1:x2 + 1].astype(np.float32)
    chroma = bar.max(axis=2) - bar.min(axis=2)
    color_cols = ((bar.max(axis=2) > 125) & (chroma > 45)).sum(axis=0) >= 4
    dark_cols = ((bar.max(axis=2) < 115) & (bar[..., 0] - bar[..., 2] <= 50)).sum(axis=0) >= 4
    if int((color_cols | dark_cols).sum()) < 375:
        return None
    if int(dark_cols.sum()) >= 20:
        base = boss_hp_ratio(image)
        if base is not None:
            return base
        if not color_cols.any():
            return 0.0
        xs = np.where(color_cols)[0]
    else:
        left_rgb = np.median(bar[:, 4:24, :], axis=(0, 1))
        right_rgb = np.median(bar[:, -24:-4, :], axis=(0, 1))
        diff = left_rgb - right_rgb
        if float(np.linalg.norm(diff)) < 32.0:
            base = boss_hp_ratio(image)
            return base if base is not None else 1.0
        col_rgb = np.median(bar, axis=0)
        mid = 0.5 * (left_rgb + right_rgb)
        upper_cols = ((col_rgb - mid) @ diff) >= 0.0
        if not upper_cols.any():
            return 1.0
        xs = np.where(upper_cols)[0]
    if xs[0] > 25:
        return None
    end = int(xs[0])
    for idx in xs[1:]:
        idx_i = int(idx)
        if idx_i - end <= 30:
            end = idx_i
        else:
            break
    return round(min(max((end + 1) / float(BOSS_HP_WIDTH), 0.0), 1.0), 4)


def boss_name_ocr(image):
    """
    Read the top boss/elite name text above the boss HP bar.

    Args:
        image (np.ndarray): 1280x720 RGB screenshot

    Returns:
        str: OCR text ('' if unreadable)
    """
    return Ocr(OCR_BOSS_NAME, name='OCR_BOSS_NAME').ocr_single_line(image).strip()


def _cjk_only(text):
    return _CJK_RE.sub('', text or '')


def boss_name_says_special(text):
    """
    Args:
        text (str): Name of a boss read off the screen

    Returns:
        bool: If it holds a word of the special variants, CN or JP (異彩の.. / 星彩の..)
    """
    text = text or ''
    return any(token in text for token in SPECIAL_BOSS_KEYWORDS) or is_shiny_name(text)


def boss_name_is_special(text, boss=None):
    """
    Check whether a boss/elite OCR name indicates a special / shiny variant (`异色`, `星彩`, `珍迹`, `闪光`).

    Checks:
    1. Any special/shiny word of either client (`异色` / `異彩`, `星彩`, `珍迹`, `闪光`, `特殊`) anywhere in `text`.
    2. `KiboSpecial` / `KiboSpecies` names combined with special prefixes/suffixes.
    3. When `boss` (`WorldBoss`) is given, detects a >=2-CJK-char prefix/suffix attached to the CN or JP
       name of `boss` or its pet (handles minor OCR misreads of the `异色`/`星彩` prefix like `异也森彩灵蝶`).

    Args:
        text (str): OCR string read from `OCR_BOSS_NAME`
        boss (WorldBoss | None): Expected boss keyword if known

    Returns:
        bool: True if special/shiny (MUST NOT BE ATTACKED), False otherwise
    """
    text = (text or '').strip()
    if not text:
        return False
    if boss_name_says_special(text):
        return True

    clean_text = _cjk_only(text)
    if not clean_text:
        return False

    if boss is not None:
        normal_names = set()
        for keyword in (boss, getattr(boss, 'pet_keyword', None)):
            for lang in ('cn', 'jp'):
                normal_names.add(_cjk_only(getattr(keyword, lang, '')))
        normal_names.discard('')
        if clean_text in normal_names:
            return False
        for base in normal_names:
            if len(base) >= 2 and base in clean_text and len(clean_text) - len(base) >= 2:
                return True
    return False


def is_boss_catchable(boss):
    """
    Whether a `WorldBoss` can be caught with Star-link cards (`pet > 0` and `catch_hp > 0`).
    """
    if boss is None or not getattr(boss, 'pet', 0) or not getattr(boss, 'catch_hp', 0):
        return False
    pet_kw = getattr(boss, 'pet_keyword', None)
    if pet_kw is not None and not getattr(pet_kw, 'catchable', True):
        return False
    return True


def boss_catch_hp_ratio(boss):
    """
    HP threshold ratio `(0.0..1.0)` at or below which `boss` becomes catchable (`boss.catch_hp / 10000`).
    Returns 0.0 if `boss` is None or uncatchable.
    """
    if not is_boss_catchable(boss):
        return 0.0
    return round(float(boss.catch_hp) / 10000.0, 4)


def _stock_known_for_pool(stock_record, pool):
    """
    Whether `stock_record` has authoritative information for at least one card in `pool`
    (from a full bag scan or an explicit count/bottom-of-column update), rather than only
    cheaper cards observed in a truncated 5-slot Star-link viewport.
    """
    if stock_record is None or not stock_record.known:
        return False
    if getattr(stock_record, 'bag_time', 0) > 0:
        return True
    has_fn = getattr(stock_record, 'has', None)
    if has_fn is None:
        return True
    return any(not c.fixed and has_fn(c) for c in pool)


def boss_card_families(card='boss', stock_record=None, reserve=0):
    """
    Ordered Star-link card families eligible for `card` choice, excluding `1000091 幻彩的星结卡`.

    Args:
        card (str | tuple[str, ...]): 'boss' (purple then gold), 'cheapest', one of FAMILIES, or a sequence of families
        stock_record (CardStockRecord | None): Optional card stock cache
        reserve (int): Minimum cards of a kind to keep

    Returns:
        list[str]: Candidate card family colours in throw order
    """
    if isinstance(card, (tuple, list)):
        families = [f for f in card if f in FAMILIES]
        if not families:
            raise ValueError(f'Unknown boss card choice: {card}')
        pool = tuple(c for c in CARDS if c.colour in families)
    elif card == 'boss':
        families = list(BOSS_CARD_FAMILIES)
        pool = BOSS_CARDS
    elif card == 'cheapest':
        families = list(FAMILIES)
        pool = CARDS
    elif card in FAMILIES:
        families = [card]
        pool = tuple(c for c in CARDS if c.colour == card)
    else:
        raise ValueError(f'Unknown boss card choice: {card}')

    if _stock_known_for_pool(stock_record, pool):
        return [
            fam for fam in families
            if any(not c.fixed and c.colour == fam and stock_record.count(c) > reserve for c in pool)
        ]
    return families


def boss_card_choice(stock_record=None, reserve=0, card='boss'):
    """
    Select the best available Star-link card family (and specific `StarlinkCardKind` when stock is known).

    For `card == 'boss'`, strictly selects from `bossStartNum == 1` purple/gold cards (`4/6/5/9`),
    preferring purple (`闪耀`/`卓然`) before gold (`鎏光`/`无瑕`), and NEVER `1000091 幻彩的星结卡`.

    Returns:
        tuple[str, StarlinkCardKind | None]: `(family, kind)` where `family == ''` if known out of stock
    """
    if card == 'boss':
        pool = BOSS_CARDS
        default_family = BOSS_CARD_FAMILIES[0]
    elif card == 'cheapest':
        pool = CARDS
        default_family = FAMILIES[0]
    elif card in FAMILIES:
        pool = tuple(c for c in CARDS if c.colour == card)
        default_family = card
    else:
        raise ValueError(f'Unknown boss card choice: {card}')

    if _stock_known_for_pool(stock_record, pool):
        for c in pool:
            if not c.fixed and stock_record.count(c) > reserve:
                return c.colour, c
        return '', None
    return default_family, None


def mask_and_save_boss_screenshot(image, prefix='shiny_boss'):
    """
    Save a UID-masked screenshot under `log/bug/` when a shiny/special boss is encountered.

    Returns:
        str: Saved file path, or '' if saving failed / image invalid
    """
    if image is None or len(image.shape) < 2 or image.shape[0] < 720 or image.shape[1] < 280:
        return ''
    try:
        masked = image.copy()
        h, w = masked.shape[:2]
        masked[max(0, h - 32):h, :min(280, w)] = 0
        masked[max(0, h - 32):h, max(0, w - 280):w] = 0
        folder = os.path.join(str(env.PROJECT_ROOT), 'log', 'bug')
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f'{prefix}_{time.strftime("%Y%m%d_%H%M%S")}.webp')
        image_save(path, masked)
        logger.warning(f'Saved masked boss screenshot: {path}')
        return path
    except Exception as e:
        logger.warning(f'Failed to save masked boss screenshot: {e}')
        return ''


@dataclass
class BossCatchOutcome:
    """Result of a weaken-and-catch attempt against a WorldBoss / elite."""
    status: str
    throws: int = 0
    cards_spent: int = 0
    shiny_name: str = ''
    screenshot: str = ''
    caught_kibo: object = None
    throw_results: list = field(default_factory=list)


class BossCatchMixin:
    """
    Mixin shared by `WorldFight` and `KiboCatch` (requires `FieldCombat`, `KiboCatchUI`).
    """

    def boss_lock_camera(self):
        """
        Lock on to the boss so the camera faces it, a moment for the camera to turn.

        Pages:
            in: page_main, in the boss fight
        """
        if not hasattr(self, 'is_field_locked_on') or not hasattr(self.device, 'screenshot'):
            return
        from tasks.combat.field import FIGHT_LOCKON
        timer = Timer(1.2, count=3).start()
        tapped = False
        for _ in self.loop(timeout=4):
            if self.is_field_locked_on():
                if timer.reached():
                    break
                continue
            if not tapped:
                self.field_tap(FIGHT_LOCKON)
                tapped = True
                timer.reset()
                continue
            if timer.reached():
                logger.info('Boss lock-on not shown, star-link from here')
                break

    def boss_weaken_and_catch(
        self,
        boss,
        card='boss',
        reserve=5,
        max_throws=5,
        shiny_action='abort',
        on_shiny=None,
    ):
        """
        Weaken a catchable open-world boss/elite to `boss.catch_hp` with 2-stage attack throttling,
        enforcing the zero-attack shiny/special guard, then switch into in-battle Star-link mode
        and throw `boss`-tier Star-link cards (`4/6/5/9`, never `1000091`).

        Args:
            boss (WorldBoss): Target boss or elite
            card (str): 'boss' | 'purple' | 'gold' | 'cheapest'
            reserve (int): Minimum cards of each kind to keep
            max_throws (int): Max card-consuming throws before giving up
            shiny_action (str): 'abort' (retreat safely without attacking) | 'starlink_only'
            on_shiny (callable | None): Optional callback `(name: str, screenshot: str) -> None`

        Returns:
            BossCatchOutcome:
        """
        if not is_boss_catchable(boss):
            logger.info(f'Boss {getattr(boss, "cn", boss)} is not catchable')
            return BossCatchOutcome(status='uncatchable')

        if self.field_must_leave(boss=boss):
            # A boss is caught below its catch HP only, there is no star-link without hitting it first
            logger.warning(f'{boss.cn} is not proven ordinary (SpecialKibo.Unproven strict): not weakened')
            return BossCatchOutcome(status='avoid')

        stock = self.kibo_card_stock() if hasattr(self, 'kibo_card_stock') else CardStockRecord.for_config(self.config)
        if not boss_card_choice(stock_record=stock, reserve=reserve, card=card)[0]:
            logger.warning(f'No {card} Star-link cards left above reserve {reserve}, skip catching {boss.cn}')
            return BossCatchOutcome(status='no_boss_cards')

        target_hp = boss_catch_hp_ratio(boss)
        throws_spent = 0
        throw_results = []
        shiny_starlink = False
        skip_next_weaken = False
        realigns = 0
        shiny_info = {'name': '', 'screenshot': ''}

        def _on_shiny(name, screenshot=''):
            shiny_info['name'] = name
            shiny_info['screenshot'] = screenshot
            if on_shiny is not None:
                on_shiny(name, screenshot)

        self.combat_enemies = getattr(boss, 'element', ()) or ()
        if hasattr(self, 'kibo_follower_away'):
            # The follower fights on its own and finishes a boss near its catch threshold
            self.kibo_follower_away()
        attempts = 0
        try:
            while throws_spent < max_throws:
                attempts += 1
                if attempts > max_throws + MAX_BOSS_REALIGNS + 2:
                    # Star-link opened and left again without a throw that counts (JP live 12-20: ナイトフォール at
                    # ~10 %, STARLINK_ENTER / EXIT until GameTooManyClickError)
                    logger.warning(f'Boss {boss.cn}: {attempts - 1} star-link attempts without a catch, giving up')
                    break
                # Each attempt is a new star-link on purpose, not the same button tapped into a stuck screen
                if hasattr(self.device, 'click_record_clear'):
                    self.device.click_record_clear()
                if not skip_next_weaken and not shiny_starlink:
                    fight_res = self.field_fight(
                        timeout=300,
                        provoke=True,
                        catch_hp=target_hp,
                        boss=boss,
                        shiny_action=shiny_action,
                        on_shiny=_on_shiny,
                    )
                    if fight_res == 'shiny':
                        return BossCatchOutcome(
                            status='shiny',
                            throws=len(throw_results),
                            cards_spent=throws_spent,
                            shiny_name=shiny_info['name'],
                            screenshot=shiny_info['screenshot'],
                            throw_results=throw_results,
                        )
                    if fight_res == 'shiny_starlink':
                        shiny_starlink = True
                    elif fight_res == 'win':
                        return BossCatchOutcome(
                            status='died',
                            throws=len(throw_results),
                            cards_spent=throws_spent,
                            throw_results=throw_results,
                        )
                    elif fight_res in ('none', 'retreat', 'avoid', 'timeout'):
                        return BossCatchOutcome(
                            status=fight_res,
                            throws=len(throw_results),
                            cards_spent=throws_spent,
                            throw_results=throw_results,
                        )

                # The camera on the boss before star-link mode opens: star-link aims along the camera, a flying boss
                # is often above or behind it after the fight (live 12-20: 森彩灵蝶 at 5 %, star-link swept the
                # ground)
                self.boss_lock_camera()

                stock = self.kibo_card_stock()
                if not boss_card_choice(stock_record=stock, reserve=reserve, card=card)[0]:
                    logger.warning(f'Out of {card} cards above reserve {reserve}')
                    return BossCatchOutcome(
                        status='no_boss_cards',
                        throws=len(throw_results),
                        cards_spent=throws_spent,
                        throw_results=throw_results,
                    )

                remaining = max(1, max_throws - throws_spent)
                catch_res = self.catch(
                    card=card,
                    reserve=reserve,
                    throws=remaining,
                    boss=True,
                    stop_on_escape=True,
                )
                for entry in self.throws_log:
                    res_tag = entry.get('result', 'unknown')
                    throw_results.append(res_tag)
                    if res_tag in ('hit_failed', 'caught'):
                        throws_spent += 1

                if catch_res == 'caught':
                    logger.info(f'Boss {boss.cn} caught ({self.caught_kibo}) after {len(throw_results)} throws')
                    return BossCatchOutcome(
                        status='caught',
                        throws=len(throw_results),
                        cards_spent=throws_spent,
                        caught_kibo=self.caught_kibo,
                        shiny_name=shiny_info['name'],
                        screenshot=shiny_info['screenshot'],
                        throw_results=throw_results,
                    )
                if catch_res == 'no_card':
                    return BossCatchOutcome(
                        status='no_boss_cards',
                        throws=len(throw_results),
                        cards_spent=throws_spent,
                        throw_results=throw_results,
                    )
                if catch_res == 'box_full':
                    logger.warning('奇波小屋已满，停止星结（不会自动放生）')
                    return BossCatchOutcome(
                        status='box_full',
                        throws=len(throw_results),
                        cards_spent=throws_spent,
                        shiny_name=shiny_info['name'],
                        screenshot=shiny_info['screenshot'],
                        throw_results=throw_results,
                    )
                if catch_res == 'none' and not shiny_starlink and realigns < MAX_BOSS_REALIGNS:
                    realigns += 1
                    logger.info(
                        f'Boss {boss.cn} out of crosshair, re-locking via field_fight '
                        f'({realigns}/{MAX_BOSS_REALIGNS})'
                    )
                    skip_next_weaken = False
                    continue
                if catch_res == 'missed' and realigns < MAX_BOSS_REALIGNS:
                    realigns += 1
                    logger.info(
                        f'Boss {boss.cn} Star-link interrupted/missed, re-checking HP '
                        f'({realigns}/{MAX_BOSS_REALIGNS})'
                    )
                elif catch_res in ('refused', 'none', 'missed', 'card_unreadable'):
                    return BossCatchOutcome(
                        status=catch_res,
                        throws=len(throw_results),
                        cards_spent=throws_spent,
                        shiny_name=shiny_info['name'],
                        screenshot=shiny_info['screenshot'],
                        throw_results=throw_results,
                    )

                # Back on world HUD after escape/knockback: wait briefly for the top boss HP bar (or catch notice)
                hp = boss_hp_ratio(self.device.image)
                if hp is None and hasattr(self.device, 'screenshot'):
                    # The bar comes back once the camera is on the boss again (live 12-21: 森彩灵蝶 left at 12 %
                    # after 1.5 s without its bar); locking on is no attack
                    hp_wait = Timer(HP_BAR_WAIT, count=10).start()
                    relocked = False
                    frames = self.loop(timeout=HP_BAR_WAIT + 2) if hasattr(self, 'loop') else range(5)
                    for _ in frames:
                        if (hasattr(self, 'handle_catch_notice') and self.handle_catch_notice()) or (
                                hasattr(self, 'appear') and self.appear(STARLINK_SUCCESS)):
                            logger.info(f'Boss {boss.cn} catch notice seen on HUD after Star-link exit -> caught')
                            return BossCatchOutcome(
                                status='caught',
                                throws=len(throw_results),
                                cards_spent=throws_spent,
                                caught_kibo=self.caught_kibo or getattr(boss, 'pet_keyword', None),
                                shiny_name=shiny_info['name'],
                                screenshot=shiny_info['screenshot'],
                                throw_results=throw_results,
                            )
                        if not hasattr(self, 'loop'):
                            self.device.screenshot()
                        hp = boss_hp_ratio(self.device.image)
                        if hp is not None or hp_wait.reached():
                            break
                        if not relocked and hasattr(self, 'is_field_locked_on') and hasattr(self, 'loop'):
                            relocked = True
                            self.boss_lock_camera()
                if hp is None:
                    last_entry = self.throws_log[-1] if getattr(self, 'throws_log', None) else {}
                    if last_entry.get('result') == 'hit_failed' and float(last_entry.get('rate') or 0.0) >= 99.0:
                        logger.info(
                            f'Boss {boss.cn} vanished after {last_entry.get("rate")}% card hit -> caught'
                        )
                        return BossCatchOutcome(
                            status='caught',
                            throws=len(throw_results),
                            cards_spent=throws_spent,
                            caught_kibo=self.caught_kibo or getattr(boss, 'pet_keyword', None),
                            shiny_name=shiny_info['name'],
                            screenshot=shiny_info['screenshot'],
                            throw_results=throw_results,
                        )
                    if catch_res == 'missed':
                        logger.info(f'Boss {boss.cn} HP bar gone after missed Star-link -> missed')
                        return BossCatchOutcome(
                            status='missed',
                            throws=len(throw_results),
                            cards_spent=throws_spent,
                            shiny_name=shiny_info['name'],
                            screenshot=shiny_info['screenshot'],
                            throw_results=throw_results,
                        )
                    logger.info(f'Boss {boss.cn} HP bar gone after throw without capture -> died')
                    return BossCatchOutcome(
                        status='died',
                        throws=len(throw_results),
                        cards_spent=throws_spent,
                        throw_results=throw_results,
                    )
                name = boss_name_ocr(self.device.image)
                if boss_name_is_special(name, boss=boss):
                    self.control_release()
                    logger.warning(f'发现异色/特殊头目 {name}')
                    path = mask_and_save_boss_screenshot(self.device.image)
                    self._notify_shiny_boss(name, shot=path, shiny_action=shiny_action)
                    _on_shiny(name, path)
                    if shiny_action != 'starlink_only':
                        self.field_retreat()
                        return BossCatchOutcome(
                            status='shiny',
                            throws=len(throw_results),
                            cards_spent=throws_spent,
                            shiny_name=name,
                            screenshot=path,
                            throw_results=throw_results,
                        )
                    shiny_starlink = True
                    continue
                if not shiny_starlink and hp > target_hp:
                    logger.info(f'Boss {boss.cn} escaped with HP {hp:.1%} > {target_hp:.1%}, re-weakening')
                    skip_next_weaken = False
                    continue
                skip_next_weaken = True
        finally:
            self.combat_enemies = ()

        return BossCatchOutcome(
            status='escaped',
            throws=len(throw_results),
            cards_spent=throws_spent,
            shiny_name=shiny_info['name'],
            screenshot=shiny_info['screenshot'],
            throw_results=throw_results,
        )
