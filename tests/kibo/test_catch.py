from alasio.testing.screenshot import image
import numpy as np

from assets.kibo.catch.asset import STARLINK_SUCCESS

from tasks.base.page import page_get_pet, page_main, page_starlink
from tasks.kibo.catch import CardSlot, KiboCatchUI, boss_aim_sweep, card_family
from tasks.kibo.keywords import KiboSpecies

# The cards of the account the screenshots were taken on, weakest first:
# 奇特 (green) 73, 珍贵 (blue) 7, 出众 (blue, framed) 10, purple 4, gold 5
COLUMN = [('green', 73), ('blue', 7), ('blue', 10), ('purple', 4), ('gold', 5)]


def column(main):
    slots = main.starlink_cards()
    return [(slot.family, slot.count) for slot in slots], [slot.index for slot in slots if slot.selected]


class TestStarlinkMode:
    @image('kibo/starlink_day.webp')
    def test_day(self, main: KiboCatchUI):
        assert main.is_in_starlink()
        assert not main.is_in_main()
        assert main.ui_get_current_page() == page_starlink
        assert not main.is_target_locked()
        assert main.starlink_rate() == 0
        assert column(main) == (COLUMN, [0])

    @image('kibo/starlink_night.webp')
    def test_night(self, main: KiboCatchUI):
        assert main.is_in_starlink()
        assert main.ui_get_current_page() == page_starlink
        assert not main.is_target_locked()
        assert column(main) == (COLUMN, [0])

    @image('kibo/starlink_card2.webp')
    def test_second_card_selected(self, main: KiboCatchUI):
        # The selected card is drawn bigger, the cards before it move up
        assert main.is_in_starlink()
        assert column(main) == (COLUMN, [1])

    @image('kibo/starlink_bright.webp')
    def test_bright_scene(self, main: KiboCatchUI):
        # The white fur of the mount behind the translucent buttons: the card column tells
        assert main.is_in_starlink()
        assert main.ui_get_current_page() == page_starlink
        assert main.handle_starlink_exit()
        assert [button.name for button in main.device.clicks] == ['STARLINK_EXIT']

    @image('kibo/starlink_mounted.webp')
    def test_mounted(self, main: KiboCatchUI):
        # Riding a mount the throw button sits further left, a kibo is near the crosshair
        assert main.is_in_starlink()
        assert main.ui_get_current_page() == page_starlink
        assert column(main) == ([('green', 73), ('blue', 7), ('blue', 10), ('purple', 4), ('gold', 5)], [0])

    @image('kibo/world_catch_notice.webp')
    def test_catch_notice(self, main: KiboCatchUI):
        # A kibo of a species caught before: no showcase, the notice on the world HUD
        assert main.is_in_main()
        assert main.handle_catch_notice()
        assert main.caught_kibo == KiboSpecies.find('嘟噜')

    @image('kibo/world_after_catch.webp')
    def test_world(self, main: KiboCatchUI):
        # The world HUD after a catch, with the 新发现 notice of the new species
        assert not main.is_in_starlink()
        assert main.is_in_main()
        assert main.ui_get_current_page() == page_main


class TestTarget:
    @image('kibo/starlink_locked_day.webp')
    def test_locked(self, main: KiboCatchUI):
        assert main.is_target_locked()
        assert main.is_target_aimed()
        assert main.starlink_rate() == 100

    @image('kibo/starlink_locked_held.webp')
    def test_locked_aiming(self, main: KiboCatchUI):
        # While the throw button is held its glyph follows the finger, the column stays
        assert main.is_in_starlink()
        assert main.is_target_locked()
        assert main.is_target_aimed()
        assert main.starlink_rate() == 100
        assert column(main) == (COLUMN, [0])

    @image('kibo/starlink_selected_progress.webp')
    def test_selected_progress_row(self, main: KiboCatchUI):
        # Night, a species caught before: the orange 奇波星结进度 row 5/5 pushes the bonus rows down
        assert main.is_in_starlink()
        assert main.is_target_locked()
        assert main.is_target_aimed()
        assert main.starlink_rate() == 64.2

    @image('kibo/starlink_lock_fading.webp')
    def test_fading(self, main: KiboCatchUI):
        # The crosshair left the kibo (behind a tree), the rate fades to grey: no throw here
        assert not main.is_target_locked()
        assert not main.is_target_aimed()
        assert main.starlink_rate() == 0


class TestCardChoice:
    @image('kibo/starlink_day.webp')
    def test_cheapest(self, main: KiboCatchUI):
        slots = main.starlink_cards()
        assert main.card_choose(slots).index == 0
        assert main.card_choose(slots, reserve=72).index == 0
        # 73 green cards kept, the next card above the reserve is the weakest blue one
        assert main.card_choose(slots, reserve=73) is None
        assert main.card_choose(slots, reserve=6).index == 0

    @image('kibo/starlink_day.webp')
    def test_family(self, main: KiboCatchUI):
        slots = main.starlink_cards()
        assert main.card_choose(slots, card='blue').index == 1
        assert main.card_choose(slots, card='blue', reserve=7).index == 2
        assert main.card_choose(slots, card='gold').index == 4
        assert main.card_choose(slots, card='gold', reserve=5) is None
        assert main.card_choose(slots, card='white') is None

    @image('kibo/starlink_day.webp')
    def test_boss_choice_and_chromatic_excluded(self, main: KiboCatchUI):
        slots = main.starlink_cards()
        # 'boss' chooses purple before gold
        assert main.card_choose(slots, card='boss', reserve=3).family == 'purple'
        # When purple hits reserve=4, falls back to gold (count=5 > 4)
        assert main.card_choose(slots, card='boss', reserve=4).family == 'gold'
        # Both purple (4) and gold (5) <= reserve=5 -> None
        assert main.card_choose(slots, card='boss', reserve=5) is None

        # Chromatic (`1000091`) and unknown slots must NEVER be chosen by any mode
        chromatic = CardSlot(index=9, family='chromatic', count=99, selected=False, button=None)
        unknown = CardSlot(index=10, family='', count=99, selected=False, button=None)
        assert main.card_choose([chromatic, unknown], card='cheapest', reserve=0) is None
        assert main.card_choose([chromatic, unknown], card='boss', reserve=0) is None
        assert main.card_choose([chromatic, unknown], card=('purple', 'gold'), reserve=0) is None

    def test_card_family_detects_chromatic_pastel(self):
        # Simulate 1000091 幻彩的星结卡 pastel highlight pixels (magenta/cyan/gold/blue blend)
        img = np.zeros((100, 100, 3), dtype=np.uint8)
        img[:, :] = (110, 140, 220)       # Base cyan-blue hue ~105
        img[:35, :] = (240, 175, 225)     # Pastel pink highlight
        img[35:65, :] = (235, 215, 160)   # Pale gold highlight
        assert card_family(img, (10, 10, 90, 90)) == 'chromatic'


class TestGetPet:
    @image('kibo/get_pet.webp')
    def test_get_pet(self, main: KiboCatchUI):
        assert main.is_get_pet()
        assert not main.is_in_starlink()
        assert main.ui_get_current_page() == page_get_pet
        assert main.handle_get_pet()
        assert main.caught_kibo == KiboSpecies.find('嘟噜')
        assert [button.name for button in main.device.clicks] == ['GET_PET_CLOSE']


class TestSuccess:
    @image('kibo/world_starlink_success.webp')
    def test_banner(self, main: KiboCatchUI):
        # Riding a mount, a kibo caught before: the StarLink banner on the world HUD, no showcase follows
        assert main.appear(STARLINK_SUCCESS)
        assert main.is_in_main()
        assert not main.is_in_starlink()

    @image('kibo/starlink_locked_day.webp')
    def test_no_banner(self, main: KiboCatchUI):
        assert not main.appear(STARLINK_SUCCESS)


class TestSweep:
    def test_one_stroke(self):
        from tasks.kibo.catch import aim_sweep
        points = list(aim_sweep())
        # From straight ahead to the right, across to the left a row lower, back to the middle
        assert points[0] == (0, 0)
        assert max(p[0] for p in points) == 210 and min(p[0] for p in points) == -300
        assert {p[1] for p in points} == {0, 24}
        assert points[-1] == (0, 0)
        steps = [abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in zip(points, points[1:])]
        assert max(steps) <= 32

    def test_boss_aim_sweep(self):
        points = list(boss_aim_sweep())
        assert points[0] == (0, -18)
        assert max(p[0] for p in points) <= 210 and min(p[0] for p in points) >= -300
        assert {p[1] for p in points} == {-18, 0, 24}
        assert 12 < len(points) <= 45


class _StubTimer:
    """Deterministic frame-driven Timer replacement for catch() loop unit tests."""

    def __init__(self, limit, count=0):
        self.limit = limit
        self._ticks = 0
        self._started = False

    def start(self):
        if not self._started:
            self._started = True
            self._ticks = 0
        return self

    def reset(self):
        self._started = True
        self._ticks = 0
        return self

    def clear(self):
        self._started = False
        self._ticks = 0
        return self

    def started(self):
        return self._started

    def reached(self):
        if not self._started:
            return False
        self._ticks += 1
        # Map real seconds to deterministic tick counts so throw_timer(3) < settle_timer(7) < miss_timer(8)
        return self._ticks >= int(self.limit)


class _StubStock:
    def __init__(self, counts):
        self.counts = dict(counts)
        self.saved = 0

    def set_card(self, card_id, count):
        self.counts[card_id] = count

    def consume(self, card_id, amount=1):
        self.counts[card_id] = max(0, self.counts.get(card_id, 0) - amount)

    def save(self):
        self.saved += 1


class _StubCatchUI(KiboCatchUI):
    def __init__(self, *, aim_rate=100.0, card_counts=(25, 24), locked_seq=(), notice_species=None):
        self.in_starlink = True
        self.aim_rate_val = aim_rate
        self.card_counts = list(card_counts)
        self.count_calls = 0
        self.locked_seq = list(locked_seq)
        self.locked_idx = 0
        self.notice_species = notice_species
        self.notice_calls = 0
        self.exit_calls = 0
        self.kibo_sighted = {'plate_y': 340, 'bearing': 120, 'runs': 0}
        self._last_slot_cards = {2: 1000083}
        self._stock = _StubStock({1000083: self.card_counts[0]})
        self.aim_offsets = []

    def loop(self, skip_first=True):
        for i in range(60):
            yield i

    def is_in_main(self):
        return not self.in_starlink

    def is_in_starlink(self):
        return self.in_starlink

    def handle_get_pet(self, interval=3):
        return False

    def appear(self, button, *args, **kwargs):
        return False

    def handle_catch_notice(self):
        self.notice_calls += 1
        if not self.in_starlink and self.notice_species is not None:
            self.caught_kibo = self.notice_species
            return True
        return False

    def handle_starlink_exit(self):
        self.exit_calls += 1
        self.in_starlink = False
        return True

    def is_target_locked(self):
        if self.locked_idx < len(self.locked_seq):
            val = self.locked_seq[self.locked_idx]
            self.locked_idx += 1
            return val
        return False

    def starlink_card_set(self, card='cheapest', reserve=0, skip_first_screenshot=True):
        return CardSlot(index=2, family='blue', count=self.card_counts[0], selected=True, button=None)

    def starlink_card_count(self):
        idx = min(self.count_calls + 1, len(self.card_counts) - 1)
        self.count_calls += 1
        return self.card_counts[idx]

    def starlink_aim(self, sweep=None, centre=False, offset=(0, 0), use_plates=True):
        self.aim_offsets.append(offset)
        self.aim_last = None
        self.aim_how = 'sweep'
        self.aim_rate = self.aim_rate_val
        return True

    def kibo_card_stock(self):
        return self._stock


class TestCatchCardConsumption:
    def test_100pct_card_consumed_is_caught_and_reads_notice_on_main(self, monkeypatch):
        import tasks.kibo.catch as catch_mod
        monkeypatch.setattr(catch_mod, 'Timer', _StubTimer)
        species = KiboSpecies.find('嘟噜')
        ui = _StubCatchUI(aim_rate=100.0, card_counts=(25, 24), notice_species=species)
        res = ui.catch(card='blue', reserve=5, throws=3)
        assert res == 'caught'
        assert ui.exit_calls == 1
        assert ui.notice_calls >= 1
        assert ui.caught_kibo == species
        assert len(ui.throws_log) == 1
        assert ui.throws_log[0]['result'] == 'caught'
        # Stock must be synced once to 24 (not double-decremented to 23)
        assert ui._stock.counts[1000083] == 24
        assert ui._stock.saved == 1

    def test_low_rate_card_consumed_remains_hit_failed_or_escaped(self, monkeypatch):
        import tasks.kibo.catch as catch_mod
        monkeypatch.setattr(catch_mod, 'Timer', _StubTimer)
        ui = _StubCatchUI(aim_rate=48.2, card_counts=(25, 24))
        res = ui.catch(card='blue', reserve=5, throws=3, stop_on_escape=True)
        assert res == 'escaped'
        assert len(ui.throws_log) == 1
        assert ui.throws_log[0]['result'] == 'hit_failed'
        assert ui._stock.counts[1000083] == 24

    def test_inflight_miss_refunding_after_throw_timer_is_not_false_catch(self, monkeypatch):
        import tasks.kibo.catch as catch_mod
        monkeypatch.setattr(catch_mod, 'Timer', _StubTimer)
        # Locked stays True -> throw_timer(3) fires before settle_timer(7).
        # First card count read sees 22 (in-flight), second read after settle sees 23 (refunded).
        ui = _StubCatchUI(
            aim_rate=100.0,
            card_counts=(23, 22, 23),
            locked_seq=[True] * 20,
        )
        res = ui.catch(card='blue', reserve=5, throws=1)
        assert res == 'missed'
        assert len(ui.throws_log) == 1
        assert ui.throws_log[0]['result'] == 'miss_refunded'
        assert ui._stock.counts[1000083] == 23

    def test_retry_aim_uses_half_offset_ahead(self):
        class _DummyHold:
            def __init__(self):
                self.offset = (0, 0)
                self.released = False
                self.cancelled = False

            def release(self):
                self.released = True

            def cancel(self):
                self.cancelled = True

        hold = _DummyHold()
        probed = []

        class _AimStub(KiboCatchUI):
            def __init__(self):
                pass

            def aim_hold(self):
                return hold

            def aim_probe(self, h, pt, settle=None):
                probed.append(pt)
                h.offset = pt
                return True

            def starlink_rate(self):
                return 100.0

        ui = _AimStub()
        assert ui.starlink_aim(offset=(0, 28))
        assert probed == [(0, 14)]
        assert ui.aim_how == 'ahead+offset'
        assert hold.released is True

    def test_catch_notice_dynamic_ocr_offset(self, monkeypatch):
        import tasks.kibo.catch as catch_mod
        from types import SimpleNamespace

        seen_areas = []

        class _FakeOcr:
            def __init__(self, area, name=''):
                seen_areas.append(area)

            def ocr_single_line(self, img):
                return '嘟噜'

        monkeypatch.setattr(catch_mod, 'Ocr', _FakeOcr)
        monkeypatch.setattr('module.base.base.get_button', lambda btn: SimpleNamespace(button=(65, 454, 150, 490)))

        class _NoticeStub(KiboCatchUI):
            def __init__(self):
                self.caught_kibo = None
                self.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8))

            def appear(self, button, *args, **kwargs):
                return True

        ui = _NoticeStub()
        assert ui.handle_catch_notice() is True
        assert ui.caught_kibo == KiboSpecies.find('嘟噜')
        # Shifted by dx=+10, dy=+10 from base (110, 382, 350, 410)
        assert seen_areas == [(120, 392, 360, 420)]

    def test_aim_find_keeps_lock_without_plate_drift_and_recovers_on_retry(self):
        class _DummyHold:
            def __init__(self):
                self.offset = (0, 0)
                self.moves = []
                self.released = False

            def move(self, pt, wait=0):
                self.offset = pt
                self.moves.append(pt)

            def release(self):
                self.released = True

            def cancel(self):
                pass

        # 1. On offset=(0, 0), aim_find lock throws immediately without letting aim_plate drift camera away
        hold1 = _DummyHold()
        plate_called = []

        class _SweepKeepStub(KiboCatchUI):
            def __init__(self):
                pass

            def aim_hold(self):
                return hold1

            def aim_lock_still(self, h):
                return h.offset == (102, 24)

            def aim_nudge(self, h):
                return False

            def aim_plate(self, h, offset=(0, 0)):
                plate_called.append((h.offset, offset))
                h.move((300, 0))
                return False

            def aim_find(self, h, sweep=None):
                h.move((102, 24))
                return True

            def starlink_rate(self):
                return 100.0

        ui1 = _SweepKeepStub()
        assert ui1.starlink_aim(offset=(0, 0))
        assert ui1.aim_how == 'sweep'
        # Only tried pre-sweep at (0, 0), never after aim_find locked at (102, 24)
        assert plate_called == [((0, 0), (0, 0))]
        assert hold1.offset == (102, 24)

        # 2. On retry offset!=(0, 0), if aim_plate drifts and fails, restore found_offset before final lock check
        plate_called.clear()
        hold2 = _DummyHold()

        class _SweepRecoverStub(_SweepKeepStub):
            def aim_hold(self):
                return hold2

            def aim_probe(self, h, pt, settle=None):
                return False

        ui2 = _SweepRecoverStub()
        assert ui2.starlink_aim(offset=(0, 14))
        assert ui2.aim_how == 'sweep'
        assert plate_called == [((0, 0), (0, 14)), ((102, 24), (0, 14))]
        assert hold2.offset == (102, 24)
        assert hold2.moves[-1] == (102, 24)
