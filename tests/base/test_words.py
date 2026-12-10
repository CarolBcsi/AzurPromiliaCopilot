from module.base.words import has_any_word, has_word, variants, word_pattern


def test_variants_cn_first():
    assert variants('购买') == ('购买', '購入')
    assert variants('不存在的词') == ('不存在的词',)


def test_has_word_either_language():
    assert has_word('每周限购:1/1', '限购')
    assert has_word('購入', '购买')
    assert has_word('购买', '购买')
    assert not has_word('確定', '购买')
    assert has_any_word('建設', '购买', '建造')


def test_word_pattern():
    import re
    assert re.search(word_pattern('购买'), '商品を購入する')
