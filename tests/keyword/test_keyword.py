from dataclasses import dataclass
from typing import ClassVar

import pytest

from module.ocr.keyword import Keyword, KeywordNotFound, normalize


@dataclass(repr=False, eq=False)
class Stage(Keyword):
    instances: ClassVar = {}

    stamina: int


@dataclass(repr=False, eq=False)
class Other(Keyword):
    instances: ClassVar = {}


SILVER = Stage(id=101, name='Stage_101', cn='银光闪闪', en='Silver Shine', jp='', stamina=30)
CRYSTAL = Stage(id=102, name='Stage_102', cn='结晶萃取', en='', jp='', stamina=30)
HERBS = Stage(id=10201, name='Stage_10201', cn='管管奇波，救救草药', en='', jp='', stamina=0)
ORDER_A = Other(id=1, name='Other_1', cn='浮音风铃委托', en='', jp='')
ORDER_B = Other(id=2, name='Other_2', cn='浮音风铃委托', en='', jp='')


def test_normalize():
    assert normalize('管管奇波，救救草药') == normalize('管管奇波,救救草药 ') == '管管奇波救救草药'
    assert normalize('ＡＢＣ１２３') == 'abc123'
    assert normalize('银光闪闪 Ⅱ') == '银光闪闪ii'
    assert normalize('前往>') == '前往'
    assert normalize('「好机会」！') == '好机会'


def test_registry_per_class():
    assert set(Stage.instances) == {101, 102, 10201}
    assert set(Other.instances) == {1, 2}
    assert 101 not in Keyword.instances


def test_find():
    assert Stage.find(101) is SILVER
    assert Stage.find('101') is SILVER
    assert Stage.find('Stage_102') is CRYSTAL
    assert Stage.find('管管奇波,救救草药') is HERBS
    assert Stage.find('silver shine') is SILVER
    assert Stage.find('Silver Shine', lang='en') is SILVER
    assert Stage.find_or_none('Silver Shine', lang='cn') is None
    assert Stage.find(SILVER) is SILVER
    with pytest.raises(KeywordNotFound):
        Stage.find('不存在')


def test_find_all_duplicates():
    assert Other.find_all('浮音风铃委托') == [ORDER_A, ORDER_B]


def test_find_ocr():
    # Exact after normalisation
    assert Stage.find_ocr('结晶萃取') is CRYSTAL
    # OCR line with a difficulty suffix
    assert Stage.find_ocr('银光闪闪 II') is SILVER
    # One wrong character
    assert Stage.find_ocr('管管奇波，救救草要') is HERBS
    assert Stage.find_ocr('毫不相干的文字') is None
    assert Stage.find_ocr('') is None
    assert Stage.find_ocr('银光闪闪', candidates=[CRYSTAL]) is None


def test_text_and_eq():
    assert SILVER.text('en-US') == 'Silver Shine'
    assert CRYSTAL.text('en') == '结晶萃取'
    assert SILVER != CRYSTAL and SILVER == Stage.find(101)
    assert str(SILVER) == 'Stage(Stage_101)'
    assert len({SILVER, Stage.find(101)}) == 1
