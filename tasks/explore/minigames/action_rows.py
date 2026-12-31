"""
The column of actions beside the character, given in the words of the CN client whatever the server.

The solvers compare the rows with CN words and with the places the short CN words stand at. A JP row comes back as the
CN word with the box this word would have (the text starts at the same x on both), so none of them needs a JP branch.
"""
import re

from module.base.lang import game_lang
from module.base.words import is_row
from module.ocr.ocr import BoxedResult, Ocr

# Actions of the open world, CN. Only words a JP row can mean one thing for: 挑戦開始 is 开启挑战, 开始挑战 and
# 挑战开始. 開く is 打开 at a door as well, but no solver looks for that word
ACTIONS = (
    '开启宝箱', '对话', '调查', '开启玩法', '坐骑挑战', '奇波变身', '滚地飞犰', '开启', '获取', '修复', '拾取',
    '数浮云', '堆叠抱枕', '搭建祖赞卡之梯', '拆除祖赞卡之梯',
)
# A tablet and a pillar of a board (T13): both are 押す on JP, see monument.py which_actions()
PUSH_OR_PRESS = ('推动', '按压')
PUSH_OR_PRESS_JP = '押す'
UNKNOWN = '?'
# While a board is played: the star and the distance of the tracked goal lay on the す, 「押」 and 「押15m」 for 11 s
# (10202, 01-01 00:26:35). No other row of JP begins with it
COVERED = re.compile(r'押す?\d*[mM]?')
# 開く was read so for 12 s on end (10202, 12-31)
OPEN = str.maketrans('开<＜〈', '開くくく')
# px. The box of a word, CN and JP: 押す and 开启 42, キボ変身 72, コンテンツ解放 120
WIDTH, LETTER = 11, 15.5


class ActionRows(Ocr):
    # What tells the rows of PUSH_OR_PRESS_JP apart while a board is played, a function of their number that returns
    # a CN word or None for each from the top
    push_or_press = None

    def detect_and_ocr(self, image, direct_ocr=False):
        rows = super().detect_and_ocr(image, direct_ocr)
        if game_lang() != 'jp':
            return rows
        texts = [''.join(row.ocr_text.split()) for row in rows]
        pushes = [i for i, text in enumerate(texts)
                  if text == PUSH_OR_PRESS_JP or self.push_or_press is not None and COVERED.fullmatch(text)]
        words = {}
        if pushes and self.push_or_press is not None:
            pushes.sort(key=lambda i: rows[i].center[1])
            # What nobody can tell is neither of them: 押す alone would pass for 推动
            words = {i: word or UNKNOWN for i, word in zip(pushes, self.push_or_press(len(pushes)))}
        return [in_cn(row, words.get(i)) for i, row in enumerate(rows)]


def in_cn(row, word=None):
    """
    Args:
        row (BoxedResult): A row of the JP client
        word (str | None): The CN word it is, looked up if None

    Returns:
        BoxedResult: The CN word at its place, or the row as it is
    """
    text = ''.join(row.ocr_text.split())
    if word is None:
        text = text.translate(OPEN)
        word = next((w for w in ACTIONS if is_row(text, w)), None)
    if word is None:
        return row
    x1, y1, _, y2 = row.box
    return BoxedResult((x1, y1, x1 + WIDTH + LETTER * len(word), y2), word, row.score)
