"""
Where the counter of an objective stands on the challenge HUD, `光球收集数 0 / 13` below 挑战目标.

It follows the words, and those are of another length on every server: an area measured on CN ends in the middle of the
number on JP (20042 read 0/1 of 0/13, 20202 no barrels, JP 12-31). The letters of a line are all of one width, so the
place comes from the words of the tables. Looking for the digits on the picture instead fails on the bright scene that
stands right behind them.
"""
from module.base.lang import game_lang, on_lang_change

# Words of the objectives (words.json by title), CN and JP
GOALS = {
    'altar_organ_01': ('击败守卫怪物修复石柱', '守衛モンスターを倒して石柱を修復する'),
    'altar_organ_04': ('完成巡灵踏板修复石柱', '巡霊プレートの仕掛けを解いて石柱を修復する'),
    'altar_organ_05': ('完成遗碑方阵修复石柱', '石陣ギミックを完了して石柱を修復する'),
    'clean_monster': ('清除凶兽波次', '凶獣のウェーブをクリア'),
    'notice_umi_lookingfor': ('找找乌咪藏在哪？', 'ウミィを探してみよう！'),
    'puzzle_kibo_dulu_collection': ('带回嘟噜', 'ドゥルを連れ戻す'),
    'puzzle_pressplate_challenge': ('不重复的踩下所有踏板', 'すべての踏板を重複なく踏む'),
    'puzzle_stronghold_chest': ('寻找奇波宝物', 'キボの宝物を探す'),
    'puzzle_stronghold_clean': ('清理群落内的奇波', '群落内のキボを掃討'),
    'qq_speed_circle_num': ('光球收集数', '光球の収集数'),
    'transform_into_kibo_bowling_num': ('击倒木桶数量', '倒した木樽の数'),
    'transform_into_kibo_collection_num': ('种子收集数', '種の収集数'),
    'windmill_qibomax_num': ('解救奇波', 'キボを救出'),
    'windmill_qibomax_num_02': ('带奇波到安全处', 'キボを安全な場所へ連れて行く'),
}
# px. A line begins at the left edge, or behind the circle that is ticked. Those lines are in smaller letters on CN
LEFT, LEFT_CIRCLE = 27, 55
LETTER, LETTER_CIRCLE_CN = 16., 13.3
# Between the words and the counter
GAP, GAP_CIRCLE_CN = 11, 8
# How much longer `0 / 1` is in the letters of JP behind a circle
CIRCLE_WIDER = 6
# `0 / 1`
COUNTER = 36
# A line that would be longer is shrunk to this, words and counter: 20385 on JP with 18 letters, 20400 with 14 and a
# circle. On CN none is that long
LONGEST, LONGEST_CIRCLE = 296, 203


def counter_left(goal, lang, circle=False):
    """
    Args:
        goal (str): Key of GOALS
        lang (str): 'cn' or 'jp'
        circle (bool): If a circle stands before the words

    Returns:
        int: x of the first digit
    """
    words = len(GOALS[goal][lang == 'jp'])
    if circle and lang != 'jp':
        return round(LEFT_CIRCLE + LETTER_CIRCLE_CN * words + GAP_CIRCLE_CN)
    left, longest = (LEFT_CIRCLE, LONGEST_CIRCLE) if circle else (LEFT, LONGEST)
    before = LETTER * words + GAP
    return round(left + before * min(1., longest / (before + COUNTER)))


def goal_shift(goal, circle=False, lang=None):
    """
    Args:
        goal (str): Key of GOALS
        circle (bool): If a circle stands before the words
        lang (str): Of the game by default

    Returns:
        int: px the counter is further right than on CN
    """
    return counter_left(goal, lang or game_lang(), circle) - counter_left(goal, 'cn', circle)


def behind_goal(ocr, goal, circle=False, line=False, down=0):
    """
    Keep the area of a counter behind the words of its objective in the language of the game.

    Args:
        ocr (Ocr): With the area measured on CN
        goal (str): Key of GOALS
        circle (bool): If a circle stands before the words
        line (bool): If the area has the words in it as well, only its right end moves then
        down (int): px the line is lower on JP

    Returns:
        Ocr: The same one
    """
    x1, y1, x2, y2 = ocr.area
    shift = goal_shift(goal, circle, 'jp')
    jp = (x1 if line else x1 + shift, y1 + down, x2 + shift + circle * CIRCLE_WIDER, y2 + down)

    @on_lang_change
    def move(lang):
        ocr.area = jp if lang == 'jp' else (x1, y1, x2, y2)

    move(game_lang())
    return ocr
