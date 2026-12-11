from module.base.number import parse_amount, scale
from tasks.home.panel import parse_material
from tasks.home.scene import parse_wan
from tasks.shop.ui import parse_price


def test_amount_units():
    assert parse_amount('2850') == 2850
    assert parse_amount('2.1万') == 21000
    assert parse_amount('4.2K') == 4200
    assert parse_amount('1.5M') == 1500000
    assert parse_amount('1,234') == 1234
    assert parse_amount('なし') is None
    assert scale('') == 1 and scale('k') == 1000 and scale('億') == 100_000_000


def test_cn_and_jp_counters_read_alike():
    assert parse_material('2.1万/1') == (21000, 1)
    assert parse_material('4.2K/4') == (4200, 4)
    assert parse_material('0/2') == (0, 2)
    assert parse_wan('10万') == 100000 and parse_wan('3.5K') == 3500
    assert parse_price('2.5万') == 25000 and parse_price('2.5K') == 2500
