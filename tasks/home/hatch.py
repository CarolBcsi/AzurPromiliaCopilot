from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CANCEL, POPUP_CONFIRM
from assets.home.hatch.asset import (
    HATCH_CARD_SHORT, HATCH_COLLECT, HATCH_EGG, HATCH_IDLE, HATCH_READY, HATCH_START, HATCH_TILE, SHOWCASE_CLOSE)
from module.base.button import ClickButton
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from tasks.base.page import page_home_building, page_home_hatch
from tasks.codex.keywords import CodexEntry
from tasks.codex.plan import egg_rank
from tasks.codex.record import CodexRecord
from tasks.home.building import BUILDING_LIST, HomeBuildingList
from tasks.home.keywords import HomeBuilding
from tasks.kibo.keywords import KiboEgg, KiboSpecies

# 孵化桩. A 高级孵化桩 has a name that ends the same
HATCHERY = HomeBuilding.find(3023)
# Name of the building on its panel, "孵化桩"
OCR_HATCH_NAME = Ocr((100, 122, 330, 156), name='OCR_HATCH_NAME')
# Question of a 提示 dialog
OCR_POPUP_TEXT = Ocr((280, 335, 1000, 382), name='OCR_POPUP_TEXT')
# Name of the selected egg on the card at the right, e.g. 普通奇波蛋·火
OCR_EGG_TITLE = Ocr((862, 144, 1010, 172), name='OCR_EGG_TITLE')
# Name of a hatched kibo on its showcase, e.g. 火花雀
OCR_SHOWCASE_NAME = Ocr((128, 64, 330, 100), name='OCR_SHOWCASE_NAME')
# Rows of the hatching queue of one hatchery
HATCH_ROWS = 4
# Rank of an egg whose label cannot be read: after every egg that can
UNKNOWN_EGG = (9,)


def area_overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def egg_candidates(text):
    """
    Eggs a label of the egg grid can be. The grid cuts a long name to five characters (普通的恩赞...): a cut
    label is every egg whose name starts with it, eggs of one family that rank alike.

    Args:
        text (str): OCR of the label, the decoration in front of it reads as dots

    Returns:
        list[KiboEgg]:
    """
    text = text.strip()
    name = normalize(text)
    if not name:
        return []
    if text.endswith(('..', '…')):
        return [e for e in KiboEgg.instances.values() if normalize(e.cn).startswith(name)]
    found = KiboEgg.find_all(text)
    if found:
        return found
    egg = KiboEgg.find_ocr(text)
    return KiboEgg.find_all(egg.cn) if egg is not None else []


class HomeHatch(HomeBuildingList):
    # Set for the rest of the run when the default 星结卡 is used up or no egg is left to start
    hatch_cards_out = False
    hatch_eggs_out = False
    # The codex record of this run: which species the account lacks (tasks/codex)
    _hatch_codex = None

    def hatch_codex(self):
        """
        Returns:
            CodexRecord: Loaded once a run
        """
        if self._hatch_codex is None:
            self._hatch_codex = CodexRecord.for_config(self.config.config_name)
        return self._hatch_codex

    def hatch_showcase_note(self):
        """
        The showcase of a hatched kibo: put its species into the codex record, the codex shows it now
        (a new one says 该奇波图鉴已解锁).

        Returns:
            KiboSpecies | None:
        """
        name = OCR_SHOWCASE_NAME.ocr_single_line(self.device.image)
        species = KiboSpecies.find_ocr(name, candidates=[e.species_keyword for e in CodexEntry.instances.values()])
        if species is None:
            return None
        record = self.hatch_codex()
        if record.add(species):
            logger.info(f'New in the codex: {species.cn}')
            record.save()
            self.config.KiboCodex.set(len(record.collected), len(CodexEntry.instances))
        return species

    def hatch_tiles(self):
        """
        The hatcheries in view: by the egg on their nest, the name is hidden under a bubble when eggs
        have hatched; and by the name, for a hatchery the template does not know.

        Returns:
            list[tuple[ClickButton, str]]: Tiles and the text of their state ribbon (待收取, 空闲中, ...),
                from top to bottom

        Pages:
            in: page_home_building
        """
        tiles = [ClickButton(result.area, name='HATCH_TILE')
                 for result in self.match_multi(HATCH_TILE, search=BUILDING_LIST)]
        target = normalize(HATCHERY.cn)
        for result in self.building_names():
            if not normalize(result.ocr_text).endswith(target):
                continue
            # the building is drawn under its name
            x1, y1 = result.box[:2]
            sprite = (x1 + 55, y1 + 67, x1 + 104, y1 + 116)
            if sprite[3] < BUILDING_LIST[3] and not any(area_overlap(sprite, t.area) for t in tiles):
                tiles.append(ClickButton(sprite, name='HATCH_TILE'))
        out = []
        for tile in sorted(tiles, key=lambda t: t.area[1]):
            x1, y1 = tile.area[:2]
            if y1 + 86 > BUILDING_LIST[3]:
                # ribbon cut by the end of the view, the tile is whole after the next drag
                continue
            state = Ocr((x1 - 10, y1 + 56, x1 + 85, y1 + 86), name='OCR_HATCH_STATE').ocr_single_line(
                self.device.image)
            out.append((tile, state))
        return out

    def hatch_ready_rows(self):
        return len(self.match_multi(HATCH_READY, search=None))

    def hatch_idle_rows(self):
        return len(self.match_multi(HATCH_IDLE, search=None))

    def hatch_open(self, tile):
        """
        Pages:
            in: page_home_building
            out: page_home_hatch, the queue settled
        """
        for _ in self.loop(skip_first=False):
            if self.ui_page_appear(page_home_hatch):
                break
            if self.ui_page_appear(page_home_building):
                timer = self.get_interval_timer(tile, interval=3)
                if timer.reached():
                    self.device.click(tile)
                    timer.reset()
                continue
            if self.ui_additional():
                continue
        # the rows fade in with the panel
        self.wait_until_stable(ClickButton((150, 370, 345, 645), name='HATCH_QUEUE'))
        logger.attr('Hatchery', OCR_HATCH_NAME.ocr_single_line(self.device.image))

    def hatch_collect(self):
        """
        Take every hatched kibo: 完成孵化, then close the showcase of the kibo.
        The panel selects a hatched egg by itself, the one taken next.

        Returns:
            int: Kibo taken

        Pages:
            in: page_home_hatch
            out: page_home_hatch
        """
        logger.hr('Hatch collect', level=2)
        taken = 0
        showcase = False
        ready_last = -1
        # no 孵化完成! row on a few settled frames, the rows fade in after the showcase
        empty = Timer(1.5, count=3)
        for _ in self.loop(skip_first=False):
            if self.appear(SHOWCASE_CLOSE):
                if not showcase:
                    self.hatch_showcase_note()
                # the new kibo; a click on the blank bottom, away from 一键放生
                showcase = True
                self.appear_then_click(SHOWCASE_CLOSE, interval=2)
                empty.clear()
                continue
            if not self.on_page(page_home_hatch):
                # the animation of the hatching
                empty.clear()
                continue
            if showcase:
                showcase = False
                taken += 1
                logger.info(f'Took kibo {taken}')
            ready = self.hatch_ready_rows()
            if ready != ready_last:
                logger.attr('HatchReady', ready)
                ready_last = ready
            if not ready:
                if not empty.started():
                    empty.start()
                if empty.reached():
                    break
                continue
            empty.clear()
            if self.appear(HATCH_COLLECT):
                # waits out its interval while the hatching starts
                self.appear_then_click(HATCH_COLLECT, interval=3)
                continue
            # the egg of the card has not hatched yet, select the slot of a hatched one
            row = self.match_multi(HATCH_READY, search=None)[0]
            timer = self.get_interval_timer(HATCH_READY, interval=3)
            if timer.reached():
                logger.info('Select a hatched slot')
                self.device.click(row)
                timer.reset()
        return taken

    def handle_hatch_popup(self):
        """
        The 提示 dialogs of 开始孵化: the hatching cost is confirmed, the used up 星结卡 stops
        incubating for the rest of the run, any other question is cancelled.

        Returns:
            bool: If clicked
        """
        if not self.appear(POPUP_CANCEL):
            return False
        text = OCR_POPUP_TEXT.ocr_single_line(self.device.image)
        if '用尽' in text:
            # 原本选定的星结卡已在游戏中被用尽，是否调整本次孵化使用的星结卡？
            if not self.hatch_cards_out:
                logger.warning('The default star bond card is used up, no more eggs are started in this run. '
                               'Craft more cards or choose another default card in the game')
            self.hatch_cards_out = True
            return self.appear_then_click(POPUP_CANCEL, interval=2)
        if '孵化' in text and '消耗' in text:
            # 本次孵化将消耗...
            return self.appear_then_click(POPUP_CONFIRM, interval=2)
        logger.warning(f'Unexpected dialog, cancel it: {text}')
        return self.appear_then_click(POPUP_CANCEL, interval=2)

    def hatch_egg_options(self):
        """
        Returns:
            list[tuple[tuple, ClickButton, list[KiboEgg]]]: (rank, the nest to tap, the eggs it can be) of the
                eggs in no slot, the best first

        Pages:
            in: page_home_hatch
        """
        record = self.hatch_codex()
        out = []
        for nest in self.match_multi(HATCH_EGG, search=None):
            x1, y1, x2, y2 = nest.area
            center = (x1 + x2) // 2
            text = Ocr((center - 46, y2 + 3, center + 46, y2 + 21), name='OCR_EGG_LABEL').ocr_single_line(
                self.device.image)
            eggs = egg_candidates(text)
            out.append((min((egg_rank(egg, record) for egg in eggs), default=UNKNOWN_EGG), nest, eggs))
        out.sort(key=lambda option: option[0])
        return out

    def hatch_selected(self):
        """
        Returns:
            tuple[tuple, list[KiboEgg]]: Rank and the eggs it can be of the egg on the card at the right
        """
        eggs = egg_candidates(OCR_EGG_TITLE.ocr_single_line(self.device.image))
        return min((egg_rank(egg, self.hatch_codex()) for egg in eggs), default=UNKNOWN_EGG), eggs

    def hatch_incubate(self):
        """
        Start an egg in each free slot, the best one first (tasks/codex/plan.egg_rank): eggs of species the codex
        lacks, then of species with a strong labour score, random eggs last.

        Returns:
            int: Eggs started

        Pages:
            in: page_home_hatch
            out: page_home_hatch
        """
        logger.hr('Hatch incubate', level=2)
        started = 0
        idle_last = -1
        for _ in self.loop(skip_first=False):
            if self.handle_hatch_popup():
                continue
            if not self.on_page(page_home_hatch):
                continue
            if self.hatch_cards_out:
                break
            idle = self.hatch_idle_rows()
            if idle != idle_last:
                if 0 <= idle < idle_last:
                    started += idle_last - idle
                logger.attr('HatchIdle', idle)
                idle_last = idle
            if not idle:
                break
            if self.appear(HATCH_CARD_SHORT):
                # 当前选择的星结卡不足, 开始孵化 would only ask to change the card
                logger.warning('The default star bond card is used up, no more eggs are started in this run. '
                               'Craft more cards or choose another default card in the game')
                self.hatch_cards_out = True
                break
            options = self.hatch_egg_options()
            if self.appear(HATCH_START):
                # the panel selects an egg by itself, it is started only if no other egg in no slot is better
                rank, eggs = self.hatch_selected()
                if not options or rank <= options[0][0]:
                    if self.appear_then_click(HATCH_START, interval=3):
                        logger.info(f'Hatch start: {eggs[0].cn if eggs else "an unreadable egg"}')
                    continue
            if not options:
                logger.info('No egg left to start')
                self.hatch_eggs_out = True
                break
            timer = self.get_interval_timer(HATCH_EGG, interval=3)
            if timer.reached():
                rank, nest, eggs = options[0]
                logger.info(f'Hatch select: {eggs[0].cn if eggs else "an unreadable egg"} {rank}')
                self.device.click(nest)
                timer.reset()
        return started

    def hatch_record(self):
        """
        Returns:
            tuple[int, int]: Eggs in no slot, rows in use (hatching or hatched)

        Pages:
            in: page_home_hatch
        """
        # the selected egg is drawn brighter than the nest template
        eggs = len(self.match_multi(HATCH_EGG, search=None)) + int(self.appear(HATCH_START))
        busy = HATCH_ROWS - self.hatch_idle_rows()
        logger.attr('HatchEggs', eggs)
        logger.attr('HatchBusy', f'{busy}/{HATCH_ROWS}')
        return eggs, busy

    def hatchery_visit(self, tile):
        """
        Returns:
            tuple[int, int, int]: Kibo taken, eggs in no slot, rows in use

        Pages:
            in: page_home_building
            out: page_home_building, the list where it was
        """
        self.hatch_open(tile)
        taken = self.hatch_collect()
        if self.config.HomeHatch.Incubate and not self.hatch_cards_out:
            self.hatch_incubate()
        eggs, busy = self.hatch_record()
        self.ui_goto(page_home_building)
        return taken, eggs, busy

    def hatch(self):
        """
        Take the kibo of every hatchery and, if enabled, start new eggs.

        Returns:
            int: Kibo taken

        Pages:
            in: Any
            out: page_home_building
        """
        logger.hr('Home hatch', level=1)
        incubate = self.config.HomeHatch.Incubate
        self.hatch_cards_out = False
        self.hatch_eggs_out = False
        self.building_list_enter()

        taken = 0
        eggs = None
        busy = rows = 0
        for _ in range(12):
            for tile, state in self.hatch_tiles():
                logger.attr('HatchState', state)
                # 待收取: kibo to take; 空闲中: free rows for new eggs; a busy hatchery is left alone
                fill = incubate and '空闲' in state and not self.hatch_cards_out and not self.hatch_eggs_out
                if '待收取' in state or fill:
                    got, eggs, used = self.hatchery_visit(tile)
                    taken += got
                    busy += used
                    rows += HATCH_ROWS
            if not self.building_scroll(down=True):
                break

        logger.attr('HatchTaken', taken)
        if eggs is not None:
            with self.config.batch_set():
                self.config.HomeEgg.set(eggs)
                self.config.HomeHatching.set(busy, rows)
        return taken
