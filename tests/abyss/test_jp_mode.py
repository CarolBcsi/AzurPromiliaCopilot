from tasks.abyss.abyss import card_numeral, mode_text
from tasks.abyss.keywords import AbyssMode


def test_mode_label_in_cn_and_jp():
    mode = AbyssMode.find(1)
    assert mode_text('·塑流圜影V', mode) == '塑流圜影V'
    assert mode_text(f'·{mode.jp}Ⅴ', mode) == f'{mode.jp}Ⅴ'
    assert card_numeral('塑流圜影IV', mode) == 4
    assert card_numeral(f'{mode.jp}Ⅳ', mode) == 4
    assert mode_text('悠久の円環', mode) is None
