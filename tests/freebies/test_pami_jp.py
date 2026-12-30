"""Letters of コロコロ on the JP client, texts of pami_letter_list / pami_letter_text with names filled in"""
import pytest
from alasio.testing.screenshot import image

from module.ocr.ocr import Ocr
from tasks.freebies import pami
from tasks.freebies.pami import PamiLetterReward, classify_pami_letter

SIGHTING = ('星臨者ー！\n{0}で{3}の{1}の目撃情報があったんだケロ！'
            '時間があったら、\n探しに行ってみて！\n'
            'こんなにめずらしいキボは、{2}を過ぎたらいなくなっちゃうケロ！')
SIGHTING_2 = ('星臨者、注意してほしいケロ！\n{0}で{3}の{1}の目撃情報が出たんだケロ！'
              '時間があるなら、\n探しに行ってみて！\n'
              'こんなに希少なキボは{2}以降はいなくなるケロ！')


@pytest.mark.parametrize('title, body, word, variant', [
    ('『異彩キボ』が出現中！', SIGHTING, '異彩', '异色'),
    ('『輝くキボ』が出現中！', SIGHTING, 'キラキラ', '闪光'),
    ('『輝く異彩キボ』が出現中！', SIGHTING_2, '輝く異彩', '闪光异色'),
    ('『星彩のキボ』が出現中！', SIGHTING_2, '星彩', '星彩'),
    ('『輝く星彩キボ』が出現中！', SIGHTING_2, '輝く星彩', '闪光星彩'),
])
def test_sighting_alerts(monkeypatch, title, body, word, variant):
    alerts = []
    monkeypatch.setattr(pami.apc_notify, 'notify_shiny', lambda config, **kwargs: alerts.append(kwargs) or True)
    letter = classify_pami_letter(title, body.format('フリスシティ', 'ハルウ', '12月25日04:00', word), config=object())
    assert (letter.kind, letter.variant) == ('shiny_sighting', variant)
    assert (letter.plane, letter.species, letter.expires_at) == ('フリスシティ', 'ハルウ', '12月25日04:00')
    assert alerts[0]['plane'] == 'フリスシティ' and 'ハルウ' in alerts[0]['label']


def test_title_alone_alerts():
    # The body unread: the title says which kind
    assert classify_pami_letter('『輝くキボ』が出現中！').variant == '闪光'


@pytest.mark.parametrize('title, body, kind', [
    ('『異彩キボ』が消えたケロ！', 'ケロ！星臨者は異彩のハルウを逃してしまったのかケロ？', 'shiny_expired'),
    ('『星彩のキボ』が消えちゃったケロ！', '', 'shiny_expired'),
    ('星臨者、おめでとうケロ！', '星臨者、おめでとうケロ！異彩のハルウはとても希少なんだケロ！', 'shiny_caught'),
])
def test_no_alert(monkeypatch, title, body, kind):
    monkeypatch.setattr(pami.apc_notify, 'notify_shiny', lambda config, **kwargs: pytest.fail('alert'))
    letter = classify_pami_letter(title, body, config=object())
    assert letter.kind == kind and not letter.is_shiny_sighting
    if body:
        assert (letter.variant, letter.species) == ('异色', 'ハルウ')


def test_other_letters_stay():
    assert classify_pami_letter('メルトレイク畔の誘い', 'また遊びに来てね！').kind == 'chat'


@pytest.mark.parametrize('text, box, left, right', [
    # The label and the one beside it are one text (12-25), the post stands from 421 to 530
    ('・パミー郵便局・・欲しいものリスト・', (407, 380, 726, 402), 415, 535),
    ('・パミー郵便局・', (407, 380, 545, 402), 415, 535),
    ('·帕米邮局·', (430, 380, 520, 402), 435, 515),
])
def test_drawer_entry(monkeypatch, text, box, left, right):
    from types import SimpleNamespace
    drawer = [SimpleNamespace(ocr_text='• CS •', box=(775, 380, 830, 402)), SimpleNamespace(ocr_text=text, box=box)]
    monkeypatch.setattr(pami, 'Ocr', lambda *args, **kwargs: SimpleNamespace(detect_and_ocr=lambda image: drawer))
    post = object.__new__(pami.PamiLetterReward)
    clicks = []
    post.device = SimpleNamespace(image=None)
    post.ui_ensure = lambda page: None
    post.ui_page_appear = lambda page: False
    post.is_in_pami_post = lambda: bool(clicks)
    post.click_interval = lambda button, interval: clicks.append(button.area) or True
    post.loop = lambda timeout=None: iter(range(3))
    assert post.pami_post_open()
    (x1, y1, x2, y2), = clicks
    assert left <= x1 < x2 <= right and (y1, y2) == (340, 402)


class TestPage:
    """The page of the JP client, live 12-30: 仲間の手紙 / 交流の手紙 / 旅の手紙, the boxes of the CN one fit"""

    @image('freebies/jp_pami_post.webp')
    def test_tabs_and_badges(self, main: PamiLetterReward):
        assert main.is_in_pami_post()
        assert [pami.pami_tab_has_badge(main.device.image, tab) for tab in ('companion', 'social', 'journey')] \
            == [True, False, True]

    @image('freebies/jp_pami_empty.webp')
    def test_no_letter(self, main: PamiLetterReward):
        # なし on the ring, its letters apart: no line that a letter would be opened by
        assert main.is_in_pami_post()
        lines = Ocr(pami.OCR_PAMI_CARDS, name='OCR_PAMI_CARDS').detect_and_ocr(main.device.image)
        assert not [line.ocr_text for line in lines if len(line.ocr_text.strip()) >= 2]
