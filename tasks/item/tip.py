"""
The tip of an item, a card over the dimmed page with its name and 拥有数量. It writes the count in full, also where the
page behind it shortens it (1m).
"""
from assets.kibo_grow.asset import ITEM_TIP
from module.base.button import ClickButton
from module.base.words import variants
from module.ocr.ocr import Digit, Ocr
from tasks.base.ui import UI

# 拥有数量 and the title (尤尼)
OCR_TIP_COUNT = Digit((164, 207, 320, 229), name='OCR_TIP_COUNT')
OCR_TIP_NAME = Ocr((524, 212, 760, 246), name='OCR_TIP_NAME')
TIP_CLOSE = ClickButton((1138, 186, 1174, 222), name='TIP_CLOSE')
# Kanji that OCR reads for the kana that look the same: ユ二 for ユニ on every look (JP 12-31)
_KANA = str.maketrans('夕力口工二八卜', 'タカロエニハト')


def cjk(text):
    """Text of a label without the icons OCR reads around it: CJK, the kana of a JP name and the dot of 好胜·优良."""
    for dot in '.・-—一':
        if dot != '一':
            text = (text or '').replace(dot, '·')
    return ''.join(c for c in (text or '') if '一' <= c <= '鿿' or '぀' <= c <= 'ヿ' or c in '·々')


class ItemTip(UI):
    def tip_parse(self, name):
        """
        Returns:
            int: Owned count of the item tip on the current screenshot, 0 if it is not `name` or not read
        """
        image = self.device.image
        shown = cjk(OCR_TIP_NAME.ocr_single_line(image)).translate(_KANA)
        if shown not in [word.translate(_KANA) for word in variants(name)]:
            return 0
        return OCR_TIP_COUNT.ocr_single_line(image)

    def tip_count(self, button, name):
        """
        Owned count of the material behind `button`, from its item tip, if the tip is `name`.

        Returns:
            int: 0 if it is another item or not read
        """
        return self.tip_look(button, lambda: self.tip_parse(name)) or 0

    def tip_name(self, button):
        """
        Returns:
            str: Name of the material behind `button`, from its item tip, '' if there is none or it is not read
        """
        return self.tip_look(button, lambda: cjk(OCR_TIP_NAME.ocr_single_line(self.device.image))) or ''

    def tip_look(self, button, read):
        """
        Open the item tip behind `button` and close it.

        Args:
            button (ClickButton):
            read (Callable): Reads the tip on the current screenshot

        Returns:
            What it read twice in a row, None without a tip or if it did not
        """
        count, looks, done = None, [], False
        # A tap between two icons opens nothing
        for _ in self.loop(timeout=6):
            if self.appear(ITEM_TIP):
                if not done:
                    looks.append(read())
                    # The tip fades in: what two looks in a row say
                    if looks[-2:] == [looks[-1]] * 2:
                        count = looks[-1]
                    elif len(looks) < 6:
                        continue
                    done = True
                self.click_interval(TIP_CLOSE, interval=2)
                continue
            if done:
                break
            self.click_interval(button, interval=3)
        return count
