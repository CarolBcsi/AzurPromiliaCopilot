import os
from datetime import timedelta
from types import SimpleNamespace

import pytest

from alasio.base.image.imfile import crop, image_load
from alasio.base.timer import getnow
from alasio.testing.screenshot import image

from assets.freebies.asset import (
    CODEX_LEVEL_UP, CODEX_REWARD, MENU_GOTO_CODEX, MENU_GOTO_JOURNEY, MENU_GOTO_SHOP, SHOP_CHECK, SHOP_DAY_CLAIM,
    SHOP_DIALOG_CLOSE, SHOP_FREE_CLAIM, SHOP_GOTO_FEATURED, SHOP_GOTO_GIFT, SHOP_TAB_FEATURED_ON, SHOP_TAB_GIFT_ON)
from module.config.config import Config
from module.ocr.ocr import Ocr
from tasks.base.page import page_codex, page_event, page_journey, page_menu, page_shop
from tasks.freebies.event import EVENT_CONTENT, EVENT_TAB_DOTS, EVENT_TAB_LIST
from tasks.freebies.freebies import Freebies
from tasks.freebies.notice import red_dots
from tasks.freebies.shop import FREE_CLAIM_TEXT, SHOP_DIALOG_CONFIRM, SHOP_PACK_TRIES
from tests.sim import GuardDevice

# 前往查看 of event_delivery_dot
GOLDEN = (980, 636, 1160, 664)
FRAMES = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'collection', 'freebies')


def shop_sub_tab(main):
    return [name for name, _ in main.shop_sub_tabs()]


class TestEvent:
    @image('freebies/event.webp')
    def test_hub(self, main: Freebies):
        assert main.ui_get_current_page() == page_event
        # The hub has 前往 buttons only, one with a red dot, nothing to claim
        assert main.event_claim_buttons() == []
        assert [title for title, _ in main.event_tabs()] == ['小小侠客养成记', '花会缘结之约', '新芽初萌之旅']

    @image('freebies/event.webp')
    def test_no_dot_on_a_red_banner(self, main: Freebies):
        # JP live 12-30: a blob of the banner of the opened tab was taken for the dot of another tab, 20 s for nothing
        main.device.image = main.device.image.copy()
        main.device.image[348:400, 40:320] = (205, 145, 148)
        main.device.image[357:370, 219:232] = (215, 120, 124)
        assert (225, 363) in red_dots(main.device.image, EVENT_TAB_DOTS)
        assert [title for title, _ in main.event_tabs()] == ['小小侠客养成记', '新芽初萌之旅']

    @image('freebies/event.webp')
    def test_tab_unvisited(self, main: Freebies):
        assert main.event_tab_unvisited(set())[0] == '小小侠客养成记'
        assert main.event_tab_unvisited({'小小侠客养成记'})[0] == '花会缘结之约'
        assert main.event_tab_unvisited({'小小侠客养成记', '花会缘结之约', '新芽初萌之旅'}) is None
        # A tab on screen is found without a drag
        tab = EVENT_TAB_LIST.insight(main, find=lambda: main.event_tab_unvisited({'小小侠客养成记'}))
        assert tab[0] == '花会缘结之约'
        assert main.device.drags == []

    def test_drags(self):
        # The gestures of the lists before DragList: tabs (150, 520) -> (150, 220), content (800, 560) -> (800, 300)
        for _ in range(20):
            (x1, y1), (x2, y2) = EVENT_TAB_LIST.drag_points()
            assert 140 <= x1 == x2 <= 160 and 200 <= y2 < y1 <= 540
            assert 270 <= y1 - y2 <= 330
            (x1, y1), (x2, y2) = EVENT_CONTENT.drag_points()
            assert 790 <= x1 == x2 <= 810 and 280 <= y2 < y1 <= 580
            assert 235 <= y1 - y2 <= 290

    @image('freebies/event_task_claimable.webp')
    def test_task_claimable(self, main: Freebies):
        assert main.ui_get_current_page() == page_event
        buttons = main.event_claim_buttons()
        # Rows 星结30种不同的奇波 30/30 and 挑战或星结6只头目或特异体奇波 6/6, not 进行中 / 前往
        assert len(buttons) == 2
        assert all(860 <= b.area[0] + 30 <= 900 for b in buttons)
        assert [(b.area[1] + b.area[3]) // 2 for b in buttons] == [342, 443]
        # 第1天 .. 第5天 and 30/30 are no countdown: this event stays
        assert main.event_tab_end is None
        # The selected tab is not listed again
        assert [title for title, _ in main.event_tabs()] == ['花会缘结之约']

    @image('freebies/event.webp')
    def test_claim_texts(self, main: Freebies, monkeypatch):
        # The JP client says 受け取る; the claimed and the open states of both languages stay untouched
        import tasks.freebies.event as event
        texts = ['领取', '受け取る', '已领取', '受取済み', '进行中', '前往']
        rows = [SimpleNamespace(ocr_text=text, center=(900, 200 + 50 * i)) for i, text in enumerate(texts)]
        monkeypatch.setattr(event.OCR_EVENT_CLAIM, 'text_lines', lambda image: SimpleNamespace(read=lambda keep: rows))
        assert [button.name for button in main.event_claim_buttons()] == ['EVENT_CLAIM_900_200', 'EVENT_CLAIM_900_250']

    @image('freebies/event_task_claimed.webp')
    def test_a_page_is_read_once(self, main: Freebies, monkeypatch):
        import tasks.freebies.event as event
        reads, read = [], event.OCR_EVENT_CLAIM.text_lines
        monkeypatch.setattr(event.OCR_EVENT_CLAIM, 'text_lines', lambda image: reads.append(1) or read(image))
        monkeypatch.setattr(main.device, 'screenshot', lambda: main.device.image)
        assert main.event_claim_visible() == 0
        assert len(reads) == 1
        # A button more, the smallest is 60x20
        main.device.image = main.device.image.copy()
        main.device.image[300:320, 900:960] = (250, 200, 80)
        assert main.event_claim_buttons() == [] and len(reads) == 2

    @image('event/event_delivery_dot.webp')
    def test_a_shine_is_not_read_again(self, main: Freebies, monkeypatch):
        # Over the golden button runs a shine all the time (JP 12-26: the page was read three times, 8 s)
        import module.ocr.ocr as ocr
        read, rec_lines = [], ocr.OCR_MODEL.rec_lines
        monkeypatch.setattr(ocr.OCR_MODEL, 'rec_lines', lambda images: read.append(len(images)) or rec_lines(images))
        monkeypatch.setattr(ocr.OCR_MODEL, 'det_rec', lambda image: pytest.fail('the whole page was read'))
        assert main.event_claim_buttons() == [] and len(read) == 1
        shine = main.device.image = main.device.image.copy()
        x1, y1, x2, y2 = GOLDEN
        shine[y1:y2, x1:x1 + 90] = 255 - (255 - shine[y1:y2, x1:x1 + 90]) // 3
        assert main.event_claim_buttons() == [] and sum(read[1:]) <= 1
        # A button that comes up where nothing was is read
        claim = image_load(os.path.join(FRAMES, 'event_task_claimable.webp'))[330:355, 850:910]
        main.device.image = shine.copy()
        main.device.image[330:355, 850:910] = claim
        button, = main.event_claim_buttons()
        assert 860 < button.area[0] + 30 < 900 and 330 < button.area[1] + 15 < 355

    @image('freebies/event_task_claimed.webp')
    def test_task_claimed(self, main: Freebies):
        # 已完成 / 进行中 / 前往
        assert main.event_claim_buttons() == []

    @image('freebies/event_calendar_claimable.webp')
    def test_calendar_claimable(self, main: Freebies, monkeypatch):
        now = getnow().replace(minute=30)
        monkeypatch.setattr('tasks.event.page.getnow', lambda: now)
        # Login calendar 星临旅记: day 05 领取, days 01-04 已领取
        buttons = main.event_claim_buttons()
        assert len(buttons) == 1
        # Its countdown says 34日04时
        assert timedelta(days=34, hours=4) < main.event_tab_end - now <= timedelta(days=34, hours=5)
        assert (buttons[0].area[1] + buttons[0].area[3]) // 2 == 646
        assert [title for title, _ in main.event_tabs()] == ['飘浮的美梦', '星之旅录·启程', '官方社媒资讯']

    @image('freebies/event_social.webp')
    def test_social(self, main: Freebies):
        # "关注任一账号，领取【秘虹晶】*80" opens other apps, it is not a claim button.
        # The red selected banner is not a dot.
        assert main.event_claim_buttons() == []
        assert [title for title, _ in main.event_tabs()] == ['星临旅记']

    @pytest.mark.parametrize('frame, waits', [
        # The dot of the opened tab, 花会缘结之约 and others below have one as well
        ('freebies/event_task_claimed.webp', True), ('event/jp_event_hub_stage_tab.webp', True),
        # A red banner, live 12-26: before and after the deliveries of the day
        ('event/event_delivery_dot.webp', True), ('event/event_delivery_no_dot.webp', False),
        ('freebies/event.webp', False), ('freebies/event_social.webp', False)])
    def test_tab_keeps_its_dot(self, frame, waits):
        picture = image_load(os.path.join(os.path.dirname(FRAMES), frame))
        ui = Freebies.__new__(Freebies)
        ui.device = SimpleNamespace(image=picture, stuck_record_add=lambda button: None)
        ui.loop = lambda timeout: iter(range(2))
        assert ui.event_tab_waits() is waits
        # One look is not enough
        ui.loop = lambda timeout: iter(range(1))
        assert not ui.event_tab_waits()

    def test_event_claim_all_seven_tabs_do_not_trip_click_guard(self, monkeypatch):
        import collections
        from module.base.button import ClickButton
        from module.device.device import StuckAndClickMixin
        from tasks.freebies import event as event_mod

        guard = StuckAndClickMixin()
        guard.click_record = collections.deque(maxlen=30)

        ui = Freebies.__new__(Freebies)
        ui.device = guard
        tabs = [(f'活动{i}', ClickButton((60, 100, 215, 130), name='EVENT_TAB')) for i in range(7)]
        idx = {'i': 0}

        monkeypatch.setattr(ui, 'ui_ensure', lambda page: None)
        monkeypatch.setattr(ui, 'wait_until_stable', lambda *a, **kw: None)
        monkeypatch.setattr(
            event_mod.EVENT_TAB_LIST,
            'insight',
            lambda self_, find: tabs[idx['i']] if idx['i'] < len(tabs) else None,
        )

        def open_tab(title, button):
            idx['i'] += 1
            guard.click_record_add(str(button))
            guard.click_record_check()

        def claim_tab():
            guard.click_record_add(f'{event_mod.EVENT_CONTENT.name}_DRAG')
            guard.click_record_check()
            return 0

        monkeypatch.setattr(ui, 'event_tab_open', open_tab)
        monkeypatch.setattr(ui, 'event_claim_tab', claim_tab)
        kept = []
        ui.config = None
        monkeypatch.setattr(event_mod, 'event_tabs_seen', lambda config, seen: kept.extend(seen))
        monkeypatch.setattr(ui, 'event_tab_waits', lambda: idx['i'] > 4)

        assert ui.event_claim_all() == 0
        assert idx['i'] == 7
        assert list(guard.click_record) == []
        # Only those that keep their dot
        assert kept == [(f'活动{i}', None) for i in (4, 5, 6)]

    @pytest.mark.parametrize('claims', [1, 0])
    def test_event_that_is_done_goes_to_the_end(self, monkeypatch, claims):
        # The view goes there with it: the tabs between are found on the way back
        ui = Freebies.__new__(Freebies)
        ui.config, ui.device = None, SimpleNamespace()
        tabs, view, opened, looks = ['原初的星灯', '星影的预兆', '栗栗花的大计划'], [0], [], []

        def insight(self_, find, forward=True):
            looks.append(forward)
            while 0 <= view[0] < len(tabs):
                found = find()
                if found is not None:
                    return found
                view[0] += 1 if forward else -1
            view[0] = min(max(view[0], 0), len(tabs) - 1)
            return None

        def claim_tab():
            if opened[-1] == '原初的星灯' and claims:
                tabs.append(tabs.pop(0))
                view[0] = len(tabs) - 1
                return claims
            return 0

        for name in ('ui_ensure', 'wait_until_stable'):
            monkeypatch.setattr(ui, name, lambda *args, **kwargs: None)
        monkeypatch.setattr(EVENT_TAB_LIST, 'insight', insight)
        monkeypatch.setattr(ui, 'event_tabs', lambda: [(tabs[view[0]], None)])
        monkeypatch.setattr(ui, 'event_tab_open', lambda title, button: opened.append(title))
        monkeypatch.setattr(ui, 'event_claim_tab', claim_tab)
        monkeypatch.setattr(ui, 'event_tab_waits', lambda: False)
        monkeypatch.setattr('tasks.freebies.event.event_tabs_seen', lambda config, seen: None)
        assert ui.event_claim_all() == claims
        assert sorted(opened) == sorted(tabs) and ui.event_dotted >= {30001}
        # Without a claim nothing moved, and nobody looks back
        assert (False in looks) is bool(claims)


class TestJourney:
    @image('freebies/journey_claimable.webp')
    def test_claimable(self, main: Freebies):
        assert main.ui_get_current_page() == page_journey
        row = main.journey_claimable_row()
        assert row is not None
        # 完成交易订单·二 (2/2)
        assert 240 <= row.area[1] <= 260 and 300 <= row.area[3] <= 325
        # 50 / 120 / 190 claimed, 220 not reached at 213 points
        assert main.journey_claimable_chest() is None
        assert [title for title, _ in main.journey_tabs()] == ['筑梦据点']

    @image('freebies/journey_tab2_claimable.webp')
    def test_tab2_claimable(self, main: Freebies):
        row = main.journey_claimable_row()
        assert row is not None
        # 收取家园产出 (10/10), the first row of the tab
        assert 90 <= row.area[1] <= 110 and 165 <= row.area[3] <= 185
        assert [title for title, _ in main.journey_tabs()] == ['星轨旅录']

    def test_journey_tab_of_jp(self, monkeypatch):
        # 旅仲間の手記 begins at x 107, at 135 it was read 中間の手記
        import tasks.freebies.journey as journey
        areas = []
        monkeypatch.setattr(journey, 'red_dots', lambda image, area: [(210, 305)])
        monkeypatch.setattr(journey, 'Ocr', lambda area, name: areas.append(area) or SimpleNamespace(
            ocr_single_line=lambda image: '旅仲間の手記'))
        ui = journey.JourneyReward.__new__(journey.JourneyReward)
        ui.device = SimpleNamespace(image=None)
        assert [title for title, _ in ui.journey_tabs()] == ['旅仲間の手記']
        assert areas[0][0] <= 105 and areas[0][2] >= 210

    @image('freebies/journey_nothing.webp')
    def test_nothing(self, main: Freebies):
        assert main.ui_get_current_page() == page_journey
        assert main.journey_claimable_row() is None
        assert main.journey_claimable_chest() is None
        # NEW tags beside the tabs are not dots
        assert [title for title, _ in main.journey_tabs()] == ['星轨旅录', '筑梦据点']

    def test_300_selector_box_never_claimed(self):
        """300-point grand prize (1520901 时光留驻之约, 5-star 灵子 selector) must never be auto-claimed."""
        import numpy as np
        from types import SimpleNamespace
        from tasks.freebies.journey import JOURNEY_CHESTS, JourneyReward

        assert len(JOURNEY_CHESTS) == 5
        assert all(x < 1040 for _, _, x in JOURNEY_CHESTS)

        # Synthetic 300/300 track: 50..260 all claimed (dark green check), 300 pill bright orange & chest light
        img = np.zeros((720, 1280, 3), dtype=np.uint8)
        for x1, x2, x in JOURNEY_CHESTS:
            img[656:668, x1:x2] = (250, 180, 90)
            img[650:670, x - 10:x + 10] = (73, 116, 99)
        img[656:668, 1047:1087] = (250, 180, 90)
        img[650:670, 1140:1160] = (180, 180, 180)
        ui = JourneyReward.__new__(JourneyReward)
        ui.device = SimpleNamespace(image=img)
        assert ui.journey_claimable_chest() is None

    @image('freebies/shop_featured.webp')
    def test_journey_tab_open_breaks_once_claimable_row_shows(self, main: Freebies):
        from module.base.button import ClickButton
        btn = ClickButton((60, 200, 200, 250), name='JOURNEY_TAB')
        clicks = []
        main.handle_reward = lambda: False
        main.appear = lambda asset: True
        main.journey_tabs = lambda: [('大冒险家', btn)]
        main.journey_claimable_row = lambda: ClickButton((300, 120, 560, 170), name='JOURNEY_ROW') if clicks else None
        main.device.screenshot = lambda: main.device.image
        main.device.click = lambda b: clicks.append(b)
        main.journey_tab_open('大冒险家', btn)
        assert len(clicks) == 1


class TestShop:
    @image('freebies/shop_featured.webp')
    def test_featured(self, main: Freebies):
        from tasks.freebies.shop import SHOP_TAB

        assert main.ui_get_current_page() == page_shop
        assert SHOP_TAB.get(main) == '新星优荐'
        assert main.appear(SHOP_TAB_FEATURED_ON)
        assert main.appear(SHOP_GOTO_GIFT)
        assert not main.appear(SHOP_TAB_GIFT_ON)
        assert shop_sub_tab(main) == ['飞信订', '启程补', '限时珍', '涂山小']
        # Monthly card: 今日已领取, 签订 is a purchase
        assert not main.appear(SHOP_FREE_CLAIM)
        assert not main.appear(SHOP_DAY_CLAIM)

    @image('freebies/shop_daily_paid.webp')
    def test_paid_packs(self, main: Freebies):
        from tasks.freebies.shop import SHOP_TAB

        # 日常珍供: paid packs carry red dots too, prices are never clicked
        assert SHOP_TAB.get(main) == '甄选星品'
        assert main.appear(SHOP_TAB_GIFT_ON)
        assert main.appear(SHOP_GOTO_FEATURED)
        assert shop_sub_tab(main) == ['初见赠', '启程补', '限时珍', '日常珍']
        assert not main.appear(SHOP_FREE_CLAIM)
        assert not main.appear(SHOP_DAY_CLAIM)

    def test_shop_tab_scrolled_right_swipes_back_left(self, monkeypatch):
        from types import SimpleNamespace
        import numpy as np
        from tasks.freebies.shop import ShopTabSwitch

        sw = ShopTabSwitch()
        clicks = []
        swipes = []
        fake_main = SimpleNamespace(
            device=SimpleNamespace(
                image=np.zeros((720, 1280, 3), dtype=np.uint8),
                click=lambda b: clicks.append(b),
            ),
            appear=lambda _btn: False,
        )
        monkeypatch.setattr(sw, 'read', lambda _m: {})
        monkeypatch.setattr(sw.drag, 'drag', lambda _m, forward=True: swipes.append(forward))
        assert sw.click('新星优荐', fake_main) is False
        assert clicks == []
        assert sw.handle_swipe('新星优荐', fake_main) is True
        assert swipes == [False]

    @image('freebies/shop_free_pack.webp')
    def test_free_pack(self, main: Freebies):
        # 启程补给: Lv.20见闻凭证 免费领取, beside packs priced in yuan and in crystals
        assert shop_sub_tab(main) == ['初见赠', '启程补', '限时珍', '日常珍']
        packs = main.shop_free_packs()
        assert len(packs) == 1
        x1, y1, x2, y2 = packs[0].area
        assert 1040 <= x1 and x2 <= 1190 and 240 <= y1 and y2 <= 280
        # The text rule: a price in yuan or in crystals never reads 免费领取
        for area in ((670, 247, 772, 275), (1060, 413, 1162, 441), (670, 413, 772, 441)):
            assert Ocr(area).ocr_single_line(main.device.image) != FREE_CLAIM_TEXT
        assert not main.handle_shop_dialog()
        assert not main.appear(SHOP_DAY_CLAIM)

    @image('freebies/shop_daily_free.webp')
    def test_daily_free(self, main: Freebies):
        # 限时珍藏: 每日惊喜盒子 免费领取, the other cards are priced in yuan
        assert shop_sub_tab(main) == ['初见赠', '启程补', '限时珍', '日常珍']
        packs = main.shop_free_packs()
        assert len(packs) == 1
        x1, y1, x2, y2 = packs[0].area
        assert 650 <= x1 and x2 <= 800 and 240 <= y1 and y2 <= 280
        for area in ((1060, 247, 1162, 275), (670, 413, 772, 441), (1060, 579, 1162, 607)):
            assert Ocr(area).ocr_single_line(main.device.image) != FREE_CLAIM_TEXT

    @image('freebies/shop_daily_paid.webp')
    def test_paid_packs_no_free(self, main: Freebies):
        # 日常珍供: only priced cards, some with red dots
        assert main.shop_free_packs() == []
        assert not main.handle_shop_dialog()

    @image('freebies/shop_dialog_free_pack.webp')
    def test_dialog_free_pack(self, main: Freebies):
        # Dialog of Lv.20见闻凭证: "购买后获得以下道具", confirmed by 免费领取
        assert main.appear(SHOP_DIALOG_CLOSE)
        assert not main.appear(SHOP_CHECK)
        assert main.handle_shop_dialog() == 'claim'
        assert str(main.device.clicks[-1]) == 'SHOP_DIALOG_CONFIRM'

    @image('freebies/shop_dialog_daily_box.webp')
    def test_dialog_daily_box(self, main: Freebies):
        # Dialog of 每日惊喜盒子 with a quantity selector at 1, confirmed by 免费领取, quantity untouched
        assert main.appear(SHOP_DIALOG_CLOSE)
        assert main.handle_shop_dialog() == 'claim'
        assert [str(c) for c in main.device.clicks] == ['SHOP_DIALOG_CONFIRM']

    @image('freebies/shop_day_claimable.webp')
    def test_day_claimable(self, main: Freebies):
        # 初见赠礼: day 03 可领取 of a pack bought already, 已领取 / 已购买 are not clicked
        assert shop_sub_tab(main) == ['初见赠', '启程补', '限时珍', '日常珍']
        assert main.appear_then_click(SHOP_DAY_CLAIM)
        x1, y1, x2, y2 = main.device.clicks[-1].area
        assert 720 <= x1 and x2 <= 800
        assert not main.appear(SHOP_FREE_CLAIM)


class TestCodex:
    @image('freebies/codex_reward.webp')
    def test_reward(self, main: Freebies):
        assert main.ui_get_current_page() == page_codex
        assert main.appear(CODEX_REWARD)

    @image('freebies/codex.webp')
    def test_claimed(self, main: Freebies):
        assert main.ui_get_current_page() == page_codex
        assert not main.appear(CODEX_REWARD)

    @image('freebies/codex_level_up.webp')
    def test_level_up(self, main: Freebies):
        assert main.appear(CODEX_LEVEL_UP)
        assert not main.ui_page_appear(page_codex)
        assert main.ui_additional()
        assert str(main.device.clicks[-1]) == 'CODEX_LEVEL_UP'


class TestMenu:
    @image('base/menu.webp')
    def test_menu_entries(self, main: Freebies):
        assert main.ui_get_current_page() == page_menu
        assert main.appear(MENU_GOTO_JOURNEY)
        assert main.appear(MENU_GOTO_SHOP)
        assert main.appear(MENU_GOTO_CODEX)


class TestShopClaimed:
    @image('freebies/shop_dialog_confirming.webp')
    def test_dialog_confirming(self, main: Freebies):
        # Right after 免费领取 was confirmed, a press ripple covers the text: wait, neither confirm nor close
        assert main.appear(SHOP_DIALOG_CLOSE)
        main.interval_reset(SHOP_DIALOG_CONFIRM, interval=6)
        assert not main.handle_shop_dialog()
        assert not main.device.clicks
        # Without a confirm before, a dialog that does not read 免费领取 is closed
        main.interval_clear(SHOP_DIALOG_CONFIRM, interval=6)
        assert main.handle_shop_dialog() == 'close'
        assert str(main.device.clicks[-1]) == 'SHOP_DIALOG_CLOSE'

    @image('freebies/shop_free_pack_claimed.webp')
    def test_free_pack_claimed(self, main: Freebies):
        # 启程补给 after Lv.20见闻凭证 was claimed: Lv.30见闻凭证 is locked (星识等级提升至30级)
        assert main.ui_get_current_page() == page_shop
        assert main.shop_free_packs() == []

    @image('freebies/shop_daily_free_claimed.webp')
    def test_daily_free_claimed(self, main: Freebies):
        # 限时珍藏 after 每日惊喜盒子 was claimed, only priced cards are left
        assert main.ui_get_current_page() == page_shop
        assert main.shop_free_packs() == []
        assert not main.appear(SHOP_DAY_CLAIM)


class PackShop(GuardDevice):
    """
    启程补给 with the card of 限时珍藏 in its first place: two free packs beside paid ones

    Attributes:
        free (list[str]): Packs that still say 免费领取 on their card
        broken (set[str]): Those whose dialog never does
        kept (set[str]): Those the game does not give, the button of their dialog cannot be read after the claim
        show, late (float): Seconds from the tap on a card until its dialog is there, from then until its button reads
    """
    DIALOGS = {'每日惊喜盒子': 'shop_dialog_daily_box', 'Lv.20见闻凭证': 'shop_dialog_free_pack'}

    def __init__(self, clock, broken=(), kept=(), show=0., late=0.):
        self.frames = {name: image_load(os.path.join(FRAMES, f'{name}.webp')) for name in (
            'shop_free_pack', 'shop_free_pack_claimed', 'shop_daily_free', 'shop_dialog_confirming',
            *self.DIALOGS.values())}
        self.free = list(self.DIALOGS)
        self.broken, self.kept, self.show, self.late = set(broken), kept, show, late
        self.open, self.open_at, self.confirmed = None, 0., False
        self.opened = []
        super().__init__(clock)

    def render(self):
        if self.dialog:
            read = self.open not in self.broken and not self.confirmed and self.clock.now >= self.open_at + self.late
            return self.frames[self.DIALOGS[self.open] if read else 'shop_dialog_confirming']
        image = self.frames['shop_free_pack' if 'Lv.20见闻凭证' in self.free else 'shop_free_pack_claimed'].copy()
        if '每日惊喜盒子' in self.free:
            image[140:290, 430:800] = self.frames['shop_daily_free'][140:290, 430:800]
        return image

    @property
    def dialog(self):
        return self.open is not None and self.clock.now >= self.open_at

    def on_click(self, button):
        if button.name == 'SHOP_FREE_PACK' and self.open is None:
            self.open, self.open_at = list(self.DIALOGS)[button.area[0] > 800], self.clock.now + self.show
            self.confirmed = False
            self.opened.append(self.open)
        elif button.name == 'SHOP_DIALOG_CLOSE' and self.dialog:
            self.open = None
        elif button.name == 'SHOP_DIALOG_CONFIRM' and self.dialog:
            if self.open in self.kept:
                self.confirmed = True
                return
            self.free.remove(self.open)
            self.open = None


class TestShopClaim:
    @pytest.fixture(autouse=True)
    def read_once(self, monkeypatch):
        """A few frames shown for minutes: the same crop is read once"""
        texts, read = {}, Ocr.ocr_single_line

        def ocr_single_line(ocr, img, direct_ocr=False):
            key = ocr.name, crop(img, ocr.area).tobytes()
            if key not in texts:
                texts[key] = read(ocr, img)
            return texts[key]

        monkeypatch.setattr(Ocr, 'ocr_single_line', ocr_single_line)

    @pytest.mark.parametrize('broken', [
        # Closed without 免费领取: no claim (issue #75), not opened again, the others are still claimed
        (), ('每日惊喜盒子',), ('Lv.20见闻凭证',), ('每日惊喜盒子', 'Lv.20见闻凭证'),
    ], ids=['none', 'first', 'second', 'both'])
    def test_not_free(self, clock, broken):
        device = PackShop(clock, broken)
        assert Freebies(Config('template'), device=device).shop_claim_free() == 2 - len(broken)
        assert sorted(device.opened) == sorted(device.DIALOGS)
        assert sorted(device.free) == sorted(broken)
        assert [str(click) for click in device.clicks].count('SHOP_DIALOG_CLOSE') == len(broken)

    @pytest.mark.parametrize('show, late', [(0., 1.5), (2.6, 0.3), (2.9, 0.3), (2.9, 1.5), (5., 1.)])
    def test_dialog_fades_in(self, clock, show, late):
        # Not closed for a button that cannot be read yet, also when it took the dialog 3 s to come
        device = PackShop(clock, show=show, late=late)
        assert Freebies(Config('template'), device=device).shop_claim_free() == 2
        assert device.free == [] and 'SHOP_DIALOG_CLOSE' not in map(str, device.clicks)

    def test_claimed_but_not_given(self, clock):
        # Open, confirm, close in turn: the click guard does not see it
        device = PackShop(clock, kept=['每日惊喜盒子'])
        Freebies(Config('template'), device=device).shop_claim_free()
        assert device.opened.count('每日惊喜盒子') == SHOP_PACK_TRIES
        assert device.free == ['每日惊喜盒子']

    def test_skipped_is_named(self, clock, monkeypatch):
        lines = []
        monkeypatch.setattr('tasks.freebies.shop.logger.warning', lines.append)
        Freebies(Config('template'), device=PackShop(clock, ['每日惊喜盒子'])).shop_claim_free()
        assert [line for line in lines if '每日惊喜盒子' in line and 'skipped' in line] == lines[-1:]
