"""
The 采集 interaction at a node.

On the world HUD the interactions in range are listed right of the character, one light row each, centred on
y 364, 49 px apart: an icon and a name. A hand (GATHER_PICK) picks a plant at once; a pickaxe (GATHER_HIT)
swings at a stone or an ore, an axe (GATHER_CHOP) at a tree, until it breaks, about 5 s. A single tap does any
of them and the row goes away; what was gathered then shows as toasts left of the character, stacking upwards:
岚灵花x1, 尘石x10; a tree drops for 5 s more (软木x6, 纤维x3 ...), an ore crystal too (细碎的星结之辉x8 ...).
Several nodes in range make several rows (狼椒, 岚灵花, 狼椒): the one with the node's name is tapped. The row
shows the name of the plant, which can be shorter than the item (狼椒 for 普通狼椒); a tree (悠荡树) or an ore
(星辉矿) is named after itself, not its items (node_row_names of the game data), else the only row of its tool is
its row. Wild eggs have the row 神秘的蛋？？.
"""
import re
from dataclasses import dataclass

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.gather.asset import GATHER_CHOP, GATHER_HIT, GATHER_PICK
from module.base.button import ClickButton
from module.ocr.ocr import Ocr
from tasks.base.ui import UI
from tasks.gather.keywords import GatherItem
from tasks.map.route.extra import node_row_names

# Column of the row icons, the list grows up and down from y 364
GATHER_ROWS = (720, 110, 800, 620)
# Toast of what was gathered, icon at x 148
GATHER_TOAST = (160, 548, 345, 578)
OCR_GATHER_TOAST = Ocr(GATHER_TOAST, name='OCR_GATHER_TOAST')
OCR_EGG_ROW = Ocr((720, 150, 1080, 560), name='OCR_EGG_ROW')


@dataclass
class GatherRow:
    button: ClickButton
    # 'pick' (hand), 'hit' (pickaxe) or 'chop' (axe)
    kind: str
    # Name on the row, e.g. 岚灵花
    name: str

    def __str__(self):
        return f'GatherRow({self.kind}, {self.name})'


def _spawner_items():
    out = {}
    for item in GatherItem.instances.values():
        for spawner in item.spawners:
            out.setdefault(spawner, []).append(item)
    return out


SPAWNER_ITEMS = _spawner_items()


# Names of a wild egg on its row and its toast, e.g. 神秘的蛋？？, 普通的恩赞奇波蛋x1
# The row of a wild egg, CN then JP (謎のタマゴ？？)
EGG_NAMES = ['神秘的蛋', '奇波蛋', '謎のタマゴ', 'キボのタマゴ']
# Tools of the categories whose rows are not named after their items: a single row of that tool is theirs
NODE_TOOLS = {'stone': ('hit',), 'ore': ('hit',), 'tree': ('chop',), 'fruit': ('hit', 'chop')}
# Rows of these tools go on dropping after the first toast
SWING_TOOLS = ('hit', 'chop')


def node_names(stop):
    """
    Names the toast of a node can show: the items its spawner yields. Its row can also say row_names().

    Returns:
        list[str]:
    """
    target = stop.target
    if target is None:
        return []
    if target.kind == 'kibo_egg':
        return list(EGG_NAMES)
    # The row and the toast are in the language of the game, the item has its name in every language
    return [name for item in SPAWNER_ITEMS.get(target.spawner, []) for name in (item.cn, item.jp) if name]


def row_names(stop):
    """
    Names the row of a node can show: its items, and its own name where it has one (派派树 for 普通派派)

    Returns:
        list[str]:
    """
    target = stop.target
    return node_names(stop) + (node_row_names(target.spawner) if target is not None else [])


def name_match(text, names):
    """
    Returns:
        bool: If the OCR text is one of the names, or a part of one of at least two characters (狼椒, 普通狼椒)
    """
    text = text.replace(' ', '')
    return any(name and (name in text or (len(text) >= 2 and text in name)) for name in names)


def node_row(rows, names, kind=''):
    """
    Args:
        rows (list[GatherRow]):
        names (list[str]): row_names()
        kind (str): Category of the node, e.g. 'tree'

    Returns:
        GatherRow | None: The first row with one of the names, else the only pickaxe row of a node that takes
            the pickaxe
    """
    row = next((row for row in rows if name_match(row.name, names)), None)
    if row is None and kind in NODE_TOOLS:
        tools = [row for row in rows if row.kind in NODE_TOOLS[kind]]
        if len(tools) == 1:
            row = tools[0]
    return row


def toast_name(text):
    """
    Returns:
        str: The name on a toast, without the amount, e.g. 尘石 of 尘石x10
    """
    return re.split(r'[xX×]\s*\d', text)[0].strip()


def toast_amount(text):
    """
    Args:
        text (str): OCR of a toast, e.g. 尘石x10

    Returns:
        int: The amount, 1 if none is read
    """
    found = re.search(r'[xX×]\s*(\d+)', text)
    return int(found.group(1)) if found else 1


class GatherInteract(UI):
    # Seconds to wait for the rows after arriving
    GATHER_ROW_WAIT = 2
    # Seconds from the tap to the toast, a pickaxe swings about 4 s
    GATHER_TOAST_WAIT = 10
    # A row still there this many seconds after a tap is tapped again, GATHER_TAPS times at most
    GATHER_RETAP = 2.5
    GATHER_TAPS = 3
    # After the first toast of a swing, wait until no toast showed for GATHER_SETTLE seconds, the drops of a
    # tree or a crystal are picked up one after another; GATHER_SETTLE_MAX at most
    GATHER_SETTLE = 2
    GATHER_SETTLE_MAX = 10

    def gather_rows(self):
        """
        Returns:
            list[GatherRow]: 采集 rows on screen, from top to bottom
        """
        rows = []
        for asset, kind in ((GATHER_PICK, 'pick'), (GATHER_HIT, 'hit'), (GATHER_CHOP, 'chop')):
            for icon in self.match_multi(asset, search=GATHER_ROWS):
                x1, y1, x2, y2 = icon.area
                name = Ocr((x2 + 14, y1 - 6, x2 + 170, y2 + 6), name='OCR_GATHER_ROW').ocr_single_line(
                    self.device.image
                )
                # Tap the name, the right end of the row is under the skill buttons
                button = ClickButton((x2 + 14, y1, x2 + 110, y2), name=f'GATHER_ROW_{kind.upper()}')
                rows.append(GatherRow(button=button, kind=kind, name=name))
        rows.sort(key=lambda r: r.button.area[1])
        return rows

    # OCR of the last toast that confirmed a node, e.g. 尘石x10
    gather_toast_text = ''

    def gather_toast(self, names):
        """
        Returns:
            bool: If the toast of one of the names shows
        """
        text = OCR_GATHER_TOAST.ocr_single_line(self.device.image)
        if name_match(toast_name(text), names):
            self.gather_toast_text = text
            return True
        return False

    def gather_interact(self, stop):
        """
        Use the 采集 row of the node at a stop.

        Returns:
            str: 'done' if gathered, 'failed' if the node's row did not show up or stayed after the taps

        Pages:
            in: page_main, at the node
            out: page_main
        """
        names = node_names(stop)
        on_row = row_names(stop)
        kind = stop.target.kind if stop.target is not None else stop.kind
        logger.info(f'Gather {stop}: {names}')
        self.gather_toast_text = ''
        appear = Timer(self.GATHER_ROW_WAIT, count=3).start()
        toast = Timer(self.GATHER_TOAST_WAIT)
        retap = Timer(self.GATHER_RETAP)
        settle = Timer(self.GATHER_SETTLE)
        settled = Timer(self.GATHER_SETTLE_MAX)
        tapped = None
        taps = 0
        # The toast of the node before, e.g. two 岚灵花 side by side, has to go before this one counts
        stale = False
        # Picking up a wild Kibo egg shows a full-screen '获得!' splash with no left-side toast
        saw_popup = False
        for _ in self.loop():
            # End
            if taps:
                if saw_popup and self.is_in_main():
                    logger.info(f'Gathered {names} (popup dismissed)')
                    return 'done'
                shown = self.gather_toast(names)
                if stale:
                    stale = shown
                elif settle.started():
                    if shown:
                        settle.reset()
                    if settle.reached() or settled.reached():
                        logger.info(f'Gathered {names}, last {self.gather_toast_text}')
                        return 'done'
                    continue
                elif shown:
                    if tapped.kind not in SWING_TOOLS:
                        logger.info(f'Gathered {names}')
                        return 'done'
                    # The drops follow
                    settle.start()
                    settled.start()
                    continue

            if not self.is_in_main():
                if self.ui_additional():
                    saw_popup = True
                    continue
                continue
            rows = self.gather_rows()
            row = node_row(rows, on_row, kind=kind)
            if row is None and kind == 'kibo_egg':
                # Wild egg fallback: if the hand icon template is occluded by bright terrain/grass,
                # still match the 神秘的蛋 / 奇波蛋 row directly by OCR.
                for res in OCR_EGG_ROW.detect_and_ocr(self.device.image):
                    if name_match(res.ocr_text, names):
                        row = GatherRow(button=res.button, kind='pick', name=res.ocr_text)
                        break
            if row is not None:
                # The row goes away within a second of a tap that took
                if taps and not retap.reached():
                    continue
                if taps >= self.GATHER_TAPS:
                    logger.warning(f'Gather {row}: still there after {taps} taps')
                    return 'failed'
                stale = self.gather_toast(names)
                self.device.click(row.button)
                tapped = row
                taps += 1
                retap.reset()
                toast.reset()
                continue
            if taps:
                if toast.reached():
                    # The row went away with the tap, the toast was missed
                    logger.warning(f'Gather {names}: no toast')
                    return 'done'
                continue
            if appear.reached():
                logger.warning(f'Gather {stop}: no row of {on_row}, rows: {[str(r) for r in rows]}')
                return 'failed'
