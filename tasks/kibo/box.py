"""
奇波小屋整理 (task KiboBox): the 盘点 of 奇波小屋, what each kibo is worth, and 自动放生 by the player's strategy.

A run counts the kibo of every house, looks through the houses that were not looked through for a week (BoxPages of them
a run, all of them on a full 奇波小屋), locks what is worth keeping and reports the best kibo with house and slot. Slots
that still show the score they had are not read again, so only the first round takes time.

自动放生 is off by default, and releases nothing as long as RELEASE_LANGS (tasks/kibo/box_inspector.py) is empty: then a
run stops at the page 放生确认 and leaves by 取消. What may go is decided by tasks/kibo/release.py on the record of the
whole 奇波小屋; here every kibo of the plan is read a second time, the status pills of the 放生 mode are looked at, and
the first run with new settings only lists what would go. The game gives a reward for about 30 released kibo a day: the
rest of a plan waits for the next day (ReleaseRewardLimit).
"""
import re
import time

from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from assets.kibo.box.asset import RELEASE_MODE_CHECK
from module.base.lang import game_lang
from tasks.base.page import page_kibo
from tasks.kibo.box_full import KiboBoxFull
from tasks.kibo import box_inspector
from tasks.kibo.box_inspector import (
    KIBO_RELEASE_BUTTON, PET_BOX_LIMIT, KiboBoxInspector, kibo_slot_has_crown, kibo_slot_is_locked, kibo_slot_score)
from tasks.kibo.box_record import BoxKibo, BoxRecord
from tasks.kibo.box_rules import BoxReleasePolicy, evaluate_kibo
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.release import (
    OFF, PAGE_MOST, PREVIEW, ReleasePolicy, needed_families, release_due, release_page, release_plan)
from tasks.kibo.shiny import ShinyRecord
from tasks.kibo.value import PARTNER, found_factors, judge

# A house is looked through once in this many days
INVENTORY_DAYS = 7
# Kibo named in the report
REPORT_COUNT = 20
# Part of the slots taken, %, from which the player is told
NEARLY_FULL = 90


def species_named(text) -> tuple[frozenset, list]:
    """
    Args:
        text (str): Names of kibo, one a line or with commas between them

    Returns:
        tuple[frozenset[int], list[str]]: KiboSpecies ids, and the names that are no kibo
    """
    found, wrong = set(), []
    for name in re.split(r'[\n,，、;；]+', str(text or '')):
        name = name.strip()
        if name:
            species = KiboSpecies.find_or_none(name)
            found.add(species.id) if species is not None else wrong.append(name)
    return frozenset(found), wrong


def policy_of(config) -> ReleasePolicy:
    """The settings of 自动放生"""
    cfg = config.KiboBox
    return ReleasePolicy(
        mode=cfg.ReleaseMode, threshold=cfg.ReleaseThreshold, grade_ceiling=cfg.ReleaseGrade,
        keep_species=species_named(cfg.ReleaseKeepSpecies)[0], keep_count=cfg.ReservePerSpecies,
        per_run=cfg.ReleasePerRun, keep_purple=cfg.KeepPurpleGenes, reward_limit=cfg.ReleaseRewardLimit)


def release_open() -> bool:
    """If 自动放生 lets kibo go in this game language, else a run stops at 放生确认"""
    return game_lang() in box_inspector.RELEASE_LANGS


def worth_locking(kibo: BoxKibo, context, training: bool = False) -> tuple:
    """
    Why a kibo is locked, () if it is not worth it. With `training` KiboGrow uses the training partners up, and never
    one with a lock: they stay open, also those whose only gold factor is the one of their species. A release passes
    them by their verdict or that factor
    """
    record = kibo.kibo_record()
    value = judge(record, context)
    if value.lock and not (training and value.verdict == PARTNER):
        return value.reasons
    if training:
        record.genes = found_factors(kibo.species_id, record.genes)
    decision = evaluate_kibo(record, BoxReleasePolicy())
    return decision.reasons if decision.lock else ()


def pill_set(kibo: BoxKibo, pill: str):
    """Who has a kibo, by the pill the 放生 mode shows under its slot"""
    kibo.used = pill in ('出战中', '编队中', '骑乘中')
    kibo.working = bool(pill) and not kibo.used


class KiboBox(KiboBoxInspector):
    def box_read(self, house: int, row: int, col: int) -> BoxKibo:
        """
        Read a kibo of the box on screen.

        Pages:
            in: page_kibo, box `house`
        """
        score = kibo_slot_score(self.device.image, row, col)
        return BoxKibo.of_record(self.box_inspect_slot(row, col), house=house, row=row, col=col, score=score)

    def box_house_look(self, house: int, record: BoxRecord, auto_lock: bool):
        """
        Look through the box on screen: kibo that were read before are known by the score of their slot.

        Returns:
            bool: If the box was `house` all the time, else nothing is recorded

        Pages:
            in: page_kibo, box `house`
        """
        slots = self.box_slots_still()
        image = self.device.image
        out, read = [], 0
        context = record.context()
        training = self.config.cross_get('KiboGrow', 'KiboGrow', 'Training', False)
        for row, col in slots:
            score = kibo_slot_score(image, row, col)
            locked = kibo_slot_is_locked(image, row, col)
            kibo = record.at(house, row, col)
            shown = kibo is None or not score or kibo.score != score or bool(kibo.unread)
            if shown:
                kibo = self.box_read(house, row, col)
                read += 1
                if 'panel' in kibo.unread and not self.box_is(house):
                    return False
            else:
                # Who carries it is asked again before a release
                kibo.locked, kibo.used, kibo.working = locked, False, False
            if auto_lock and not kibo.locked and worth_locking(kibo, context, training):
                if not shown:
                    # Known from an earlier run: the lock is of the kibo on the panel, so it is read first
                    kibo = self.box_read(house, row, col)
                reasons = worth_locking(kibo, context, training)
                if reasons and not kibo.locked and 'panel' not in kibo.unread:
                    kibo.locked = self.box_lock_current()
                    logger.info(f'KiboBox: lock {kibo.name} at {row + 1}-{col + 1}: {kibo.locked}, {reasons}')
            out.append(kibo)
        if not self.box_is(house):
            return False
        record.house_set(house, out)
        logger.info(f'KiboBox box {house}: {len(out)} kibo, {read} read')
        return True

    def box_is(self, house: int) -> bool:
        """If the box on screen is `house`, a warning if not"""
        now = self.box_index_still()
        if now != house:
            logger.warning(f'KiboBox: box {now} is on screen, not {house}, what was read of it is not kept')
        return now == house

    def box_recount(self, record: BoxRecord, fill: dict) -> bool:
        """
        Look once more at the houses whose kibo did not stand still, and at those with fewer than recorded: a house
        counted short looks like room. The larger number goes into `fill`.

        Returns:
            bool: If every house was counted while its kibo stood still

        Pages:
            in: page_kibo
            out: page_kibo
        """
        steady = True
        for house, count in fill.items():
            if house not in self.box_unsteady and count >= len(record.houses.get(house, ())):
                continue
            if not self.box_goto(house):
                steady = False
                continue
            fill[house] = max(count, len(self.box_slots_still()))
            steady = steady and self.slots_steady
            logger.info(f'KiboBox: box {house} counted again, {count} and now {fill[house]} kibo')
        return steady

    @staticmethod
    def box_uncounted(record: BoxRecord, fill: dict) -> set:
        """
        The count may end early or leave a house out: the game has no fewer houses than it had, and the next count may
        be short as well.

        Returns:
            set[int]: Houses that are not in `fill`
        """
        return (set(record.houses) | set(range(1, max(fill) + 1))) - set(fill)

    def box_count(self):
        """
        Only count the kibo of every house, for kibo_box_room(), and write it down.

        Returns:
            int | None: Free places, None if a house was left out or its kibo did not stand still

        Pages:
            in: page_kibo
            out: page_kibo
        """
        start = time.time()
        fill = self.box_fill_scan()
        if not fill:
            return None
        record = BoxRecord.for_config(self.config)
        if not self.box_recount(record, fill) or self.box_uncounted(record, fill):
            return None
        occupied, capacity = sum(fill.values()), len(fill) * PET_BOX_LIMIT
        self.config.KiboBoxFill.set(occupied, capacity)
        record.filled(fill, capacity, start)
        record.save()
        return capacity - occupied

    def box_inventory(self, record: BoxRecord, fill: dict, houses: int, auto_lock: bool, days=INVENTORY_DAYS) -> set:
        """
        Look through the houses not seen for `days`, at most `houses` of them, the longest ago first.

        Returns:
            set[int]: The houses looked through

        Pages:
            in: page_kibo
            out: page_kibo
        """
        seen = set()
        for house in sorted(record.due(list(fill), days)[:houses]):
            if not fill[house]:
                record.house_set(house, [])
                seen.add(house)
            elif self.box_goto(house) and self.box_house_look(house, record, auto_lock):
                seen.add(house)
            # A run that is cut short continues with the next house
            record.save()
        record.judge(keep=self.config.KiboBox.ReservePerSpecies)
        record.save()
        return seen

    def box_look_through(self, record: BoxRecord, fill: dict) -> bool:
        """
        Look at every house right before a release. Kibo that are known are not read again, their slot has to show the
        score they had: about ten seconds a house.

        Returns:
            bool: If every house was seen and holds as many kibo as were counted

        Pages:
            in: page_kibo
            out: page_kibo
        """
        seen = self.box_inventory(
            record, fill, houses=len(fill), auto_lock=self.config.KiboBox.AutoLockPrecious, days=0)
        return seen == set(fill) and all(len(record.houses[house]) == count for house, count in fill.items())

    def box_report(self, record: BoxRecord, fill: dict):
        left = len(record.due(list(fill), INVENTORY_DAYS))
        logger.hr('奇波盘点', level=2)
        logger.attr('KiboBoxValue', record.verdict_counts())
        if left:
            logger.info(f'还有 {left} 个小屋没有盘点，之后的运行继续')
        for kibo in record.best(REPORT_COUNT):
            logger.info(kibo.text())
        self.config.KiboBoxValuable.set(record.valuable())

    def box_pills(self) -> dict | None:
        """
        The status pills of the box on screen, only the 放生 mode shows them; nothing is selected.

        Returns:
            dict[tuple[int, int], str] | None: (row, col) -> pill for the slots with one, None if the mode did not open

        Pages:
            in: page_kibo
            out: page_kibo
        """
        try:
            if not self.box_release_open():
                return None
            return self.box_pills_read()
        finally:
            self.box_release_close()

    def box_confirm_reads(self, house: int, kibo: list, record: BoxRecord) -> bool:
        """
        Look at the kibo of a plan again: the pills of their whole house, and the panel of each of them.

        Returns:
            bool: If the house was reached and its pills were seen

        Pages:
            in: page_kibo
            out: page_kibo, box `house`
        """
        if not self.box_goto(house):
            return False
        pills = self.box_pills()
        if pills is None:
            return False
        # The mode opened, told what it knows and closed; the kibo of a plan are of many houses
        self.device.click_record_remove(KIBO_RELEASE_BUTTON)
        self.device.click_record_remove(RELEASE_MODE_CHECK)
        read = []
        for old in kibo:
            pill = pills.get((old.row, old.col), '')
            new = self.box_read(house, old.row, old.col)
            new.locked = new.locked or kibo_slot_is_locked(self.device.image, old.row, old.col)
            new.crown = new.crown or kibo_slot_has_crown(self.device.image, old.row, old.col)
            new.rare = new.rare or pill == '特殊'
            pill_set(new, pill)
            new.reads = old.reads + 1 if old.same_read(new) else 1
            read.append(new)
        if not self.box_is(house):
            return False
        # A kibo of low level that a character carries counts as raised, its training partners stay
        for other in record.houses.get(house, ()):
            pill_set(other, pills.get((other.row, other.col), ''))
        for new in read:
            record.replace(new)
        return True

    def box_strategy(self, record: BoxRecord, fill: dict) -> int:
        """
        自动放生 by the player's strategy, nothing without it.

        Returns:
            int: Kibo released

        Pages:
            in: page_kibo
            out: page_kibo
        """
        cfg = self.config.KiboBox
        if cfg.AutoRelease:
            # The switch of the versions before the strategy: nobody's old "on" releases by rules he never saw
            cfg.AutoRelease = False
            if cfg.ReleaseMode == OFF:
                cfg.ReleaseMode = PREVIEW
            logger.warning('自动放生已改为策略：旧的开关是开着的，现在改成「只预览」。'
                           '旧的开关不会放生任何奇波')
        policy = policy_of(self.config)
        if policy.mode == OFF:
            # Switched on again later, the first run lists again
            if cfg.ReleasePreviewed:
                cfg.ReleasePreviewed = ''
            return 0
        # The day 放生 is opened counts as new settings: what goes was listed before
        key = policy.key() + ('/open' if release_open() else '')
        preview = policy.mode == PREVIEW or cfg.ReleasePreviewed != key
        occupied, capacity = sum(fill.values()), len(fill) * PET_BOX_LIMIT
        if not preview and not release_due(policy, occupied, capacity):
            logger.info(f'自动放生：{occupied}/{capacity}，未到 {policy.threshold}%，不放生')
            return 0
        unseen = [house for house, count in fill.items() if count and not record.times.get(house)]
        if unseen:
            logger.info(f'自动放生：还有 {len(unseen)} 个小屋没有盘点，盘点完再决定')
            return 0
        wrong = species_named(cfg.ReleaseKeepSpecies)[1]
        if wrong:
            logger.warning(f'自动放生：保留的种类里有认不出的名字 {wrong}，请改正，这次不放生')
            return 0

        families = needed_families(self.config)
        if families is None:
            logger.warning('自动放生：没有奇波规划，不知道哪些种类还要用，请先运行奇波规划')
            return 0
        specials = ShinyRecord.for_config(self.config).got()
        checked = set()
        first = release_plan(record.kibo, policy, families, reads=1, specials=specials)
        if first.go and not preview:
            # The better ones of a species that stay are taken from the record, which may be a week old
            if not self.box_look_through(record, fill):
                logger.info('自动放生：有小屋这次没看到，不放生')
                return 0
            first = release_plan(record.kibo, policy, families, reads=1, specials=specials)
        for house in sorted({k.house for k in first.go}):
            if self.box_confirm_reads(house, [k for k in first.go if k.house == house], record):
                checked |= {k.slot for k in first.go if k.house == house}
        record.judge(keep=policy.keep_count)
        record.save()
        plan = release_plan(record.kibo, policy, families, only=checked, specials=specials)

        logger.hr('自动放生预览' if preview else '自动放生', level=2)
        logger.attr('KiboReleaseStay', plan.stay_counts())
        for kibo in plan.go:
            logger.info(f'{"会放生" if preview else "放生"}：{kibo.full_text()}')
        logger.info(f'共 {len(plan.go)} 只')
        if preview:
            if policy.mode != PREVIEW:
                after = '下一次运行就会放生' if release_open() else '之后的运行核对放生确认页再取消，放生功能还没有开放'
                logger.warning(f'放生设置改动后的第一次运行只列出名单；{after}')
                cfg.ReleasePreviewed = key
            return 0
        return self.box_release_plan(plan.go, record)

    def box_release_plan(self, kibo: list, record: BoxRecord) -> int:
        """
        Release the kibo of the plan, up to ten of several houses on one page 放生确认.

        Pages:
            in: page_kibo
            out: page_kibo
        """
        total = 0
        respect = self.config.KiboBox.ReleaseRewardLimit
        rules = BoxReleasePolicy(min_purple_genes=1 if self.config.KiboBox.KeepPurpleGenes else 0)
        kibo = list(kibo)
        while kibo:
            page = release_page(kibo, most=record.rewards_left() if respect else PAGE_MOST)
            if not page:
                logger.info('自动放生：今天的返还奖励拿满了，剩下的明天再放')
                break
            kibo = [k for k in kibo if k not in page]
            rows = {house: [(k.row, k.col, k.kibo_record(), k.score) for k in page if k.house == house]
                    for house in sorted({k.house for k in page})}
            times = record.look_again(rows)
            gone = self.box_safe_release(rows, policy=rules, dry_run=False, respect=respect)
            for house, slots in gone.items():
                them = [k for k in record.houses.get(house, ()) if (k.row, k.col) in slots]
                for k in them:
                    logger.info(f'已放生：{k.full_text()}')
                record.released(house, them)
                total += len(them)
            if self.release_state != 'wrong':
                record.times.update(times)
                if record.fill:
                    # The time stays: what came in since that count is counted on top of it
                    record.fill['occupied'] -= sum(map(len, gone.values()))
            if self.release_state == 'rewards':
                record.rewards_over()
            record.save()
            if self.release_state in ('rewards', 'wrong'):
                break
        return total

    @alasio_task('KiboBox')
    def run(self):
        cfg = self.config.KiboBox
        self.ui_ensure(page_kibo)
        start = time.time()
        fill = self.box_fill_scan()
        if not fill:
            # The page closed again, or its number did not come in time
            self.ui_ensure(page_kibo)
            start = time.time()
            fill = self.box_fill_scan()
        if not fill:
            # What is recorded of the boxes stays
            self.ui_goto_main()
            self.config.task_delay(minute=60, server_update=True)
            return
        record = BoxRecord.for_config(self.config)
        steady = self.box_recount(record, fill)
        occupied, capacity = sum(fill.values()), len(fill) * PET_BOX_LIMIT
        self.config.KiboBoxFill.set(occupied, capacity)
        full = capacity > 0 and occupied >= capacity
        known = KiboBoxFull.for_config(self.config)
        if not full:
            known.room()
        elif not known.full:
            known.add()
        if full:
            logger.warning(f'奇波小屋已满 ({occupied}/{capacity})：星结与孵化会停下，请整理')
        elif capacity > 0 and occupied * 100 >= NEARLY_FULL * capacity:
            logger.warning(f'奇波小屋快满了 ({occupied}/{capacity})')

        # What is recorded of a house that was left out stays
        uncounted = self.box_uncounted(record, fill)
        if steady and not uncounted:
            record.filled(fill, capacity, start)
            record.save()
        seen = self.box_inventory(
            record, fill, houses=len(fill) if full else cfg.BoxPages, auto_lock=cfg.AutoLockPrecious)
        more = {house: len(record.houses[house]) for house in seen if len(record.houses[house]) > fill[house]}
        if more:
            # The second look at a house saw more of them
            fill.update(more)
            occupied = sum(fill.values())
            self.config.KiboBoxFill.set(occupied, capacity)
            if steady and not uncounted:
                record.filled(fill, capacity, start)
                record.save()
        self.box_report(record, fill)
        if uncounted:
            logger.warning(f'KiboBox: boxes {sorted(uncounted)} were not counted, no 自动放生 in this run')
        released = 0 if uncounted else self.box_strategy(record, fill)
        if released:
            self.config.KiboBoxFill.set(occupied - released, capacity)
            known.room()
        self.ui_goto_main()
        self.config.task_delay(server_update=True)
