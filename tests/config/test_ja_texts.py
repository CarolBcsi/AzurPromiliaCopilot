"""A Japanese player reads the same facts as a Chinese one, in the words of the JP game."""
import json
import re
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[2] / 'module/config'
NUMBER = re.compile(r'\d+(?:[.,:]\d+)*')
# Numbers of the zh-CN texts that ja-JP says without a digit or in another form
NUMBER_ELSEWHERE = {
    'CloudGame.Provider.help': {'2'},  # the version of a protocol
    'KiboRare._info.help': {'4'},  # 凌晨 4 点 is 05:00 in Japan
}
# Written this way in the game: the word that is not used -> the one that is
GAME_WORDS = {
    '閃光': '輝く', '放生': 'お別れ', '色違い': '異彩', '異色': '異彩', '珍迹': '珍種', 'フリス城邦': '都市国家フリス',
    '星結': 'スターリンク', '星賜': '星祝', '霊粹': '霊精', '部隊': 'チーム', '任務': 'クエスト', '家園': '農園',
    'トーテムポール': 'トーテム', 'エリート挑戦': 'ボス戦', '引換コード': '引き換えコード', '祖霊の戦歌': '御霊の戦歌',
}
# Once as the word players search for, behind the one of the game
GAME_WORDS_KEPT = {('SpecialKibo._info.help', '色違い')}
# Characters that are no Japanese ones: the name of the CN cloud game and its pass, and the values of a setting
NOT_JAPANESE = {'·', '蓝', '畅', '卡', '风', '✓'}


def setting_texts():
    """
    Yields:
        str, str, str: Group.arg.name / .help / .option_i18n.option, the zh-CN and the ja-JP text, None for one left out
    """
    for file in sorted(CONFIG.glob('*/*_i18n.json')):
        for group, args in json.loads(file.read_text(encoding='utf-8')).items():
            for arg, langs in args.items():
                zh, ja = flat(langs.get('zh-CN', {})), flat(langs.get('ja-JP', {}))
                for key in {**zh, **ja}:
                    yield f'{group}.{arg}.{key}', zh.get(key), ja.get(key)


def flat(texts):
    out = {k: '\n'.join(v) if isinstance(v, list) else v for k, v in texts.items() if k != 'option_i18n'}
    out.update({f'option_i18n.{k}': v for k, v in texts.get('option_i18n', {}).items()})
    return out


def numbers(text):
    return {n.replace(',', '') for n in NUMBER.findall(text)}


def test_every_text_has_a_ja_one():
    missing = [key for key, zh, ja in setting_texts() if zh is None or ja is None or bool(zh) != bool(ja)]
    assert missing == []


def test_the_numbers_are_the_same():
    """The day of the server begins at 04:00 in China, 05:00 in Japan"""
    wrong = {}
    for key, zh, ja in setting_texts():
        # 22 labels of the dashboard are still the name of the code in zh-CN
        if key.startswith('ExploreRegion') and key.split('.')[1] in ('Value', 'Total'):
            continue
        lost = numbers(zh.replace('04:00', '05:00')) - numbers(ja) - NUMBER_ELSEWHERE.get(key, set())
        if lost:
            wrong[key] = sorted(lost)
    assert wrong == {}


def test_the_words_of_the_jp_game():
    wrong = [f'{key}: {word} is {right} in the game' for key, _, ja in setting_texts()
             for word, right in GAME_WORDS.items() if word in ja and (key, word) not in GAME_WORDS_KEPT]
    assert wrong == []


def test_no_chinese_left():
    """A simplified character has no place in the Japanese code page"""
    wrong = {}
    for key, _, ja in setting_texts():
        left = {c for c in ja if c not in NOT_JAPANESE and not c.encode('cp932', 'ignore')}
        if left:
            wrong[key] = sorted(left)
    assert wrong == {}
