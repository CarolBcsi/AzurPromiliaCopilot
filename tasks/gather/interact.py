"""
The 采集 interaction at a node.

On the world HUD the interactions in range are listed right of the character, one light row each, centred on
y 364, 49 px apart: an icon and a name. A hand (GATHER_PICK) picks a plant at once; a pickaxe (GATHER_HIT)
swings at a stone, an ore or a tree until it breaks, about 4 s. A single tap does either and the row goes away;
what was gathered then shows as a toast left of the character for a second or two: 岚灵花x1, 尘石x10.
Several nodes in range make several rows (狼椒, 岚灵花, 狼椒): the one with the node's name is tapped.
"""
from dataclasses import dataclass

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.gather.asset import GATHER_HIT, GATHER_PICK
from module.base.button import ClickButton
from module.ocr.ocr import Ocr
from tasks.base.ui import UI
from tasks.gather.keywords import GatherItem

# Column of the row icons, the list grows up and down from y 364
GATHER_ROWS = (720, 110, 800, 620)
# Toast of what was gathered, icon at x 148
GATHER_TOAST = (160, 548, 345, 578)


@dataclass
class GatherRow:
    button: ClickButton
    # 'pick' or 'hit'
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


def node_names(stop):
    """
    Names the row and the toast of a node can show: the items its spawner yields.

    Returns:
        list[str]:
    """
    target = stop.target
    if target is None:
        return []
    return [item.cn for item in SPAWNER_ITEMS.get(target.spawner, [])]


def name_match(text, names):
    text = text.replace(' ', '')
    return any(name and name in text for name in names)


def node_row(rows, names):
    """
    Returns:
        GatherRow | None: The first row with one of the names
    """
    return next((row for row in rows if name_match(row.name, names)), None)


class GatherInteract(UI):
    # Seconds to wait for the rows after arriving
    GATHER_ROW_WAIT = 2
    # Seconds from the tap to the toast, a pickaxe swings about 4 s
    GATHER_TOAST_WAIT = 8
    # A row still there this many seconds after a tap is tapped again, GATHER_TAPS times at most
    GATHER_RETAP = 2.5
    GATHER_TAPS = 3

    def gather_rows(self):
        """
        Returns:
            list[GatherRow]: 采集 rows on screen, from top to bottom
        """
        rows = []
        for asset, kind in ((GATHER_PICK, 'pick'), (GATHER_HIT, 'hit')):
            for icon in self.match_multi(asset, search=GATHER_ROWS):
                x1, y1, x2, y2 = icon.area
                name = Ocr((x2 + 14, y1 - 6, x2 + 170, y2 + 6)).ocr_single_line(self.device.image)
                # Tap the name, the right end of the row is under the skill buttons
                button = ClickButton((x2 + 14, y1, x2 + 110, y2), name=f'GATHER_ROW_{kind.upper()}')
                rows.append(GatherRow(button=button, kind=kind, name=name))
        rows.sort(key=lambda r: r.button.area[1])
        return rows

    def gather_toast(self, names):
        """
        Returns:
            bool: If the toast of one of the names shows
        """
        text = Ocr(GATHER_TOAST).ocr_single_line(self.device.image)
        return name_match(text, names)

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
        logger.info(f'Gather {stop}: {names}')
        appear = Timer(self.GATHER_ROW_WAIT, count=3).start()
        toast = Timer(self.GATHER_TOAST_WAIT)
        retap = Timer(self.GATHER_RETAP)
        taps = 0
        # The toast of the node before, e.g. two 岚灵花 side by side, has to go before this one counts
        stale = False
        for _ in self.loop():
            # End
            if taps:
                shown = self.gather_toast(names)
                if stale:
                    stale = shown
                elif shown:
                    logger.info(f'Gathered {names}')
                    return 'done'

            if not self.is_in_main():
                if self.ui_additional():
                    continue
                continue
            rows = self.gather_rows()
            row = node_row(rows, names)
            if row is not None:
                # The row goes away within a second of a tap that took
                if taps and not retap.reached():
                    continue
                if taps >= self.GATHER_TAPS:
                    logger.warning(f'Gather {row}: still there after {taps} taps')
                    return 'failed'
                stale = self.gather_toast(names)
                self.device.click(row.button)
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
                logger.warning(f'Gather {stop}: no row of {names}, rows: {[str(r) for r in rows]}')
                return 'failed'
