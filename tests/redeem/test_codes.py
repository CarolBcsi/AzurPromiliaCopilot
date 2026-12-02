from tasks.redeem.codes import (
    EXPIRED, INELIGIBLE, INVALID, REDEEMED, TOO_FAST, USED, parse_codes, parse_record, record_line, result_match)


def test_parse_codes():
    text = '\n'.join([
        'LSXY520',
        '  LSXYFULI , LSXYGONGCE',
        '# a comment line',
        '',
        'LSXY520',
        'lsxy520',
    ])
    assert parse_codes(text) == ['LSXY520', 'LSXYFULI', 'LSXYGONGCE', 'lsxy520']
    assert parse_codes('') == []


def test_record():
    line = record_line('LSXY520', REDEEMED)
    assert line.startswith('LSXY520 兑换成功 20')
    assert parse_record('\n'.join([line, 'APCTEST 兑换码不存在 2026-12-02', ''])) == {'LSXY520', 'APCTEST'}


def test_result_match():
    # Seen on the device, OCR turns the full-width comma into a half-width one
    assert result_match('兑换成功,请前往邮件查看奖励') is REDEEMED
    assert result_match('兑换码不存在') is INVALID
    assert result_match('兑换码已超过可兑换次数') is USED
    # From the text table of the game
    assert result_match('兑换成功！已将物品发送至邮箱。') is REDEEMED
    assert result_match('兑换失败！兑换码无效。') is INVALID
    assert result_match('兑换码已被使用') is USED
    assert result_match('不符合兑换码使用条件') is INELIGIBLE
    assert result_match('兑换码已过期') is EXPIRED
    assert result_match('点击过快，请稍后尝试') is TOO_FAST
    assert not TOO_FAST.final
    assert result_match('请输入兑换码') is None
