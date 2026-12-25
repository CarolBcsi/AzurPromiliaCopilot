"""
星临图志, the kibo codex: which species the account has.

The codex is a book of cards, 6 x 2 a page, in the order of the codex numbers (CodexEntry.ordered(): NO.1 ...
NO.10, NO.11A, NO.12, NO.12A ...). A card shows its kibo on a wooden base once the account had one; otherwise a
grey silhouette on a grey base. The arrow at the right edge turns the page.

Reading a page: the labels of the first and the last card are read; when the codex order fills the cards in
between, the others are not read (a page of 12 needs 2 OCR calls instead of 12). The base of every card says
collected or not.
"""
from dataclasses import dataclass

import numpy as np
from alasio.base.image.imfile import crop
from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.button import ClickButton
from module.ocr.ocr import Ocr
from tasks.base.page import page_codex, page_menu
from tasks.base.ui import UI
from tasks.codex.keywords import CodexEntry
from tasks.codex.record import CodexRecord

# Cards of a page: the label NO.x at the top left of each card, 6 columns 194 px apart, 2 rows
LABEL_X0, LABEL_DX = 76, 194
LABEL_Y = (150, 386)
LABEL_SIZE = (92, 28)
CARD_COLUMNS = 6
CARDS_PER_PAGE = CARD_COLUMNS * len(LABEL_Y)
# The base the kibo stands on, relative to the label: wooden (brown) when collected, grey when not
BASE_OFFSET = (12, 122, 127, 154)
# Arrow at the right edge, the next page
CODEX_NEXT = ClickButton((1230, 334, 1264, 374), name='CODEX_NEXT')


@dataclass
class CodexCard:
    # Place on the page, 0 to 11, row by row
    slot: int
    entry: CodexEntry
    collected: bool

    def __str__(self):
        return f'{self.entry.label} {self.entry.cn}: {"collected" if self.collected else "missing"}'


def card_origin(slot):
    """
    Returns:
        tuple[int, int]: Top left of the label of a card
    """
    return LABEL_X0 + LABEL_DX * (slot % CARD_COLUMNS), LABEL_Y[slot // CARD_COLUMNS]


def card_label_area(slot):
    x, y = card_origin(slot)
    return x, y, x + LABEL_SIZE[0], y + LABEL_SIZE[1]


def card_collected(image, slot):
    """
    The wooden base under a collected kibo is the only coloured part of a card, a silhouette stands on grey.
    Measured on page 1: 29-37 % coloured pixels on a collected base, 0.0 % on a missing one.

    Returns:
        bool:
    """
    x, y = card_origin(slot)
    area = crop(image, (x + BASE_OFFSET[0], y + BASE_OFFSET[1], x + BASE_OFFSET[2], y + BASE_OFFSET[3]),
                copy=False).astype(np.int16)
    high, low = area.max(axis=2), area.min(axis=2)
    coloured = ((high - low) > 50) & (high > 90)
    return float(coloured.mean()) > 0.1


def fill_page(labels):
    """
    Entries of the cards of a page from the labels that were read.

    Args:
        labels (dict[int, CodexEntry | None]): Slot -> entry read on its label, slots not read are absent

    Returns:
        dict[int, CodexEntry]: Slot -> entry, the cards between two labels read in the codex order are filled
    """
    ordered = CodexEntry.ordered()
    known = sorted((slot, entry) for slot, entry in labels.items() if entry is not None)
    out = dict(known)
    for (slot_a, entry_a), (slot_b, entry_b) in zip(known, known[1:]):
        if entry_b.order - entry_a.order != slot_b - slot_a:
            # not consecutive in the codex: a filter or a misread, keep what was read
            continue
        for slot in range(slot_a + 1, slot_b):
            out[slot] = ordered[entry_a.order + slot - slot_a]
    return out


class KiboCodexUI(UI):
    def codex_label(self, slot):
        """
        Returns:
            CodexEntry | None: The entry of the card in a slot, None if no card or unreadable
        """
        text = Ocr(card_label_area(slot), name=f'OCR_CODEX_{slot}').ocr_single_line(self.device.image)
        return CodexEntry.find_label(text)

    def codex_last_slot(self):
        """
        Returns:
            tuple[int, CodexEntry | None]: The last card of the page and its entry; the last page is not full
        """
        for slot in reversed(range(CARDS_PER_PAGE)):
            entry = self.codex_label(slot)
            if entry is not None:
                return slot, entry
        return -1, None

    def codex_cards(self):
        """
        The cards of the page on screen.

        Returns:
            list[CodexCard]: In slot order

        Pages:
            in: page_codex, the page settled
        """
        first = self.codex_label(0)
        last_slot, last = self.codex_last_slot()
        labels = {0: first, last_slot: last}
        entries = fill_page(labels)
        if len(entries) < last_slot + 1:
            # the two ends do not span the page in the codex order, read every label
            logger.info('Codex page not in order, read every card')
            labels = {slot: self.codex_label(slot) for slot in range(last_slot + 1)}
            entries = fill_page(labels)
        cards = [CodexCard(slot=slot, entry=entry, collected=card_collected(self.device.image, slot))
                 for slot, entry in sorted(entries.items())]
        logger.attr('CodexPage', ', '.join(f'{c.entry.label}{"+" if c.collected else "-"}' for c in cards))
        return cards

    def codex_page_next(self, first):
        """
        Turn the page.

        Args:
            first (CodexEntry | None): First card of the page on screen

        Returns:
            bool: If the next page shows, False on the last page

        Pages:
            in: page_codex
            out: page_codex, the next page settled
        """
        timeout = Timer(4, count=8).start()
        clicked = False
        for _ in self.loop():
            entry = self.codex_label(0)
            if entry is not None and (first is None or entry.order > first.order):
                # the cards slide in, read once they stopped
                self.wait_until_stable(ClickButton(card_label_area(0), name='CODEX_LABEL'))
                # a turned page is progress, not a click repeated in vain
                self.device.click_record_remove(CODEX_NEXT)
                return True
            if timeout.reached():
                logger.info('Codex: no next page')
                return False
            if not clicked or self.get_interval_timer(CODEX_NEXT, interval=2).reached():
                self.device.click(CODEX_NEXT)
                self.interval_reset(CODEX_NEXT, interval=2)
                clicked = True

    def codex_read(self):
        """
        Read every page of the codex, save the record and the dashboard.

        Returns:
            CodexRecord:

        Pages:
            in: Any
            out: page_codex
        """
        logger.hr('Kibo codex read', level=1)
        self.ui_ensure(page_codex)
        self.wait_until_stable(ClickButton((60, 140, 1220, 580), name='CODEX_CARDS'))
        first = self.codex_label(0)
        if first is None or first.order != 0:
            # left open on another page (live: on the last one, after a read); it opens on its first page
            logger.info(f'Codex shows {first.label if first else "an unknown page"}, open it again')
            self.ui_goto(page_menu)
            self.ui_goto(page_codex)
            self.wait_until_stable(ClickButton((60, 140, 1220, 580), name='CODEX_CARDS'))
        total = len(CodexEntry.instances)
        ordered = CodexEntry.ordered()
        seen = {}
        first = None
        for _ in range(total // CARDS_PER_PAGE + 3):
            cards = self.codex_cards()
            for card in cards:
                seen[card.entry.species] = card.collected
            if not cards or ordered[-1].species in seen:
                break
            first = cards[0].entry
            if not self.codex_page_next(first):
                break

        if len(seen) < total:
            logger.warning(f'Codex: {total - len(seen)} cards not read, '
                           f'e.g. {[e.label for e in ordered if e.species not in seen][:10]}')
        record = CodexRecord.for_config(self.config.config_name)
        collected = {species for species, got in seen.items() if got}
        # cards not read keep what the record knew
        collected |= {s for s in record.collected if s not in seen}
        record.update(collected)
        record.save()
        record.read = set(seen)
        logger.attr('KiboCodex', f'{len(collected)}/{total}')
        self.config.KiboCodex.set(len(collected), total)
        return record


class KiboCodex(KiboCodexUI):
    @alasio_task('KiboCodex')
    def run(self):
        self.codex_read()
        # A new kibo comes in by hatching (HomeHatch updates the record) or catching; a full read every week
        self.config.task_delay(server_update='weekday1-04:00')
