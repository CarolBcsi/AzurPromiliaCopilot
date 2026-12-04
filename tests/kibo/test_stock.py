from alasio.testing.screenshot import image

from tasks.base.ui import UI
from tasks.kibo.card import CARDS
from tasks.kibo.catch import CardSlot
from tasks.kibo.keywords import StarlinkCardKind
from tasks.kibo.stock import ALL_CARD_ITEMS, CardStockRecord, card_item_id, scan_bag_cards


def test_card_stock_record_persistence(tmp_path):
    record = CardStockRecord.for_config('cards_test', folder=str(tmp_path))
    assert not record.known
    assert record.count(1000001) == 0

    record.update_counts({1000002: 5, 1000003: 12}, full=False, now=1000)
    record.mark_locked(501008, home_level=15, now=1000)
    record.save()

    reloaded = CardStockRecord.for_config('cards_test', folder=str(tmp_path))
    assert reloaded.known
    assert reloaded.count(StarlinkCardKind.find('奇特的星结卡')) == 5
    assert reloaded.count(1000003) == 12
    assert not reloaded.has(1000001)
    assert reloaded.stock_dict() == {('common_item', 1000002): 5, ('common_item', 1000003): 12}
    assert reloaded.is_locked(501008, home_level=15, now=1200)
    # Invalidated on home level increase or after TTL
    assert not reloaded.is_locked(501008, home_level=16, now=1200)
    assert not reloaded.is_locked(501008, home_level=15, now=1000 + 13 * 3600)

    # Full bag scan zeros absent cards and sets bag_time
    reloaded.update_counts({1000001: 20}, full=True, now=2000)
    assert reloaded.bag_time == 2000
    assert len(reloaded.counts) == len(ALL_CARD_ITEMS)
    assert reloaded.count(1000001) == 20
    assert reloaded.count(1000002) == 0


def test_card_stock_consume_and_slots(tmp_path):
    record = CardStockRecord.for_config('slots_test', folder=str(tmp_path))
    record.set_card(1000003, 10, now=500)
    record.consume(1000003, delta=3, now=510)
    assert record.count(1000003) == 7

    slots = [
        CardSlot(index=0, family='green', count=4, selected=True, button=None),
        CardSlot(index=1, family='green', count=9, selected=False, button=None),
        CardSlot(index=2, family='blue', count=6, selected=False, button=None),
    ]
    matched = record.update_slots(slots, now=600)
    assert record.count(CARDS[0]) == 0  # white absent -> 0
    assert record.count(1000002) == 4  # 奇特
    assert record.count(1000007) == 9  # 精美
    # Only 1 blue slot; previously strong (1000008) was 0 & 1000003 had count -> attributed to weak (1000003)
    assert record.count(1000003) == 6
    assert record.count(1000008) == 0
    assert matched[2].item == 1000003

    # If prior state had only the strong card in a 2-card family, preserve that attribution
    record.update_counts({1000003: 0, 1000008: 15}, full=False, now=650)
    record.update_slots([CardSlot(index=0, family='blue', count=14, selected=True, button=None)], now=700)
    assert record.count(1000008) == 14 and record.count(1000003) == 0


def test_card_item_id_variants():
    assert card_item_id(1000004) == 1000004
    assert card_item_id(('common_item', 1000004, 2)) == 1000004
    assert card_item_id(StarlinkCardKind.find('闪耀的星结卡')) == 1000004


class TestBagCardScan:
    @image('item/bag.webp')
    def test_scan_bag(self, main: UI):
        counts = scan_bag_cards(main.device.image)
        assert {k: v for k, v in counts.items() if v} == {
            1000002: 73,
            1000003: 4,
            1000008: 10,
            1000004: 4,
            1000005: 5,
            1000091: 1,
        }

    @image('battle_pass/bag_soul_box.webp')
    def test_scan_bag_soul_box(self, main: UI):
        counts = scan_bag_cards(main.device.image)
        assert {k: v for k, v in counts.items() if v} == {
            1000002: 61,
            1000008: 3,
            1000004: 21,
            1000006: 2,
            1000005: 4,
            1000091: 1,
        }
