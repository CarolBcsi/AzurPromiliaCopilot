"""Every option the GUI shows has a label a player can read, not the value of the code."""
import json
import re
from pathlib import Path

import pytest

CONFIG = Path(__file__).resolve().parents[2] / 'module/config'
FILES = sorted(CONFIG.glob('*/*_i18n.json'))
LANGS = ('zh-CN', 'en-US', 'ja-JP')
# The same in every language: numbers, codes with a number (1-10), roman numerals of the difficulties
SAME_IN_ALL = re.compile(r'[\d\-.:]+|[IVX]+')


@pytest.mark.parametrize('file', FILES, ids=lambda f: f.parent.name)
def test_no_raw_option_labels(file):
    raw = []
    for group, args in json.loads(file.read_text(encoding='utf-8')).items():
        for arg, texts in args.items():
            for lang in LANGS:
                for option, label in texts.get(lang, {}).get('option_i18n', {}).items():
                    if not label.strip() or label == option and not SAME_IN_ALL.fullmatch(option):
                        raw.append(f'{group}.{arg} {lang}: {option}')
    assert raw == [], f'write a label in {file.name}'


def code_name(name, group, arg, lang):
    """
    Returns:
        bool: If `name` is the one of the code: Dungeon.MaxRuns, MaxRuns, Dungeon. One English word may be both
    """
    if not name.strip() or name == f'{group}.{arg}':
        return True
    return name in (group, arg) and (lang != 'en-US' or len(re.findall('[A-Z]', name)) > 1)


@pytest.mark.parametrize('file', FILES, ids=lambda f: f.parent.name)
def test_every_setting_has_a_name(file):
    missing = []
    for group, args in json.loads(file.read_text(encoding='utf-8')).items():
        for arg, texts in args.items():
            missing += [f'{group}.{arg} {lang}' for lang in LANGS
                        if code_name(texts.get(lang, {}).get('name', ''), group, arg, lang)]
    assert missing == []


def test_every_task_has_a_name():
    index = json.loads((CONFIG / '_index/queue.index.json').read_text(encoding='utf-8'))
    raw = [task for task, names in index.items() if any(names.get(lang, '') in ('', task) for lang in LANGS)]
    # English names that are one word are the name of the task
    raw = [task for task in raw if index[task]['zh-CN'] in ('', task) or not re.fullmatch(r'[A-Z][a-z]+', task)]
    assert raw == []
