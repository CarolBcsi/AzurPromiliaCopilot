"""
奇波小屋整理 (task KiboBox): the 盘点 of 奇波小屋, what each kibo is worth, and 自动放生 by the player's strategy.

A run counts the kibo of every house, looks through the houses that were not looked through for a week (BoxPages of them
a run, all of them on a full 奇波小屋), locks what is worth keeping and reports the best kibo with house and slot. Slots
that still show the score they had are not read again, so only the first round takes time.

自动放生 is off by default, and releases nothing as long as release_open() (tasks/kibo/box_inspector.py) is False: a run
then stops at the page 放生确认 and leaves by 取消. What may go is decided by tasks/kibo/release.py on the record of the
whole 奇波小屋; here every house is looked through by scores and status pills (box_marks), every kibo of the plan is
read a second time, and the first run with new settings only lists what would go. The game gives a reward for about 30
released kibo a day: the rest of a plan waits for the next day (ReleaseRewardLimit). Anything unknown, a question of the
game about one of them first of all, ends the release and turns it into 'preview' until the player has looked.
"""
import re
import time

from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from assets.kibo.box.asset import RELEASE_MODE_CHECK
from module import notify
from module.config.config_file import ConfigFile
from tasks.base.page import page_kibo
from tasks.kibo.box_full import KiboBoxFull
from tasks.kibo.box_inspector import (
    KIBO_BOX_NEXT, KIBO_BOX_PREV, KIBO_RELEASE_BUTTON, PET_BOX_LIMIT, KiboBoxInspector, kibo_slot_has_crown,
    kibo_slot_is_locked, kibo_slot_score, release_open, release_open_alone)
from tasks.kibo.box_record import RAISED_LEVEL, BoxKibo, BoxRecord
from tasks.kibo.box_rules import KIBO_SIGNS, BoxReleasePolicy, evaluate_kibo
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.release import (
    OFF, PAGE_MOST, PARTNERS_ALL, PARTNERS_PLANNED, PREVIEW, READ_ONCE, ReleasePlan, ReleasePolicy, needed_families,
    partners_compared, protected, release_due, release_page, release_plan)
from tasks.kibo.shiny import ShinyRecord
from tasks.kibo.value import PARTNER, judge
from tasks.kibo_grow.feed import KiboFeed
from tasks.kibo_grow.train import (
    kibo_named, maybe_caught, partner_houses, raised_add, raised_seen, train_rules, trained_species, training_open)
from tasks.kibo_planner.catalog import family_chain

# A house is looked through once in this many days
INVENTORY_DAYS = 7
# Times the plan of a release is made anew because kibo of it did not hold up on the second look
PLAN_ROUNDS = 3
# Kibo of Lv.20 and more a run looks at on 奇波喂食 before they go, about ten seconds each. The others wait
FEED_LOOKS = 10
# Kibo named in the report
REPORT_COUNT = 20
# Runs in a row that ended because of kibo not on the list, after which the player is told
DIFFERS_TOLD = 3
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
        per_run=cfg.ReleasePerRun, keep_purple=cfg.KeepPurpleGenes, reward_limit=cfg.ReleaseRewardLimit,
        keep_partners=cfg.ReleaseKeepPartners, caught=cfg.ReleaseCaught)


def worth_locking(kibo: BoxKibo, context, training: bool = False) -> tuple:
    """
    Why a kibo is locked, () if it is not worth it. Who carries it is no reason, that changes.

    With `training` KiboGrow uses the training partners up, and never one with a lock: they stay open, also those whose
    only gold factor is the one of their species. A release passes them by their verdict or that factor
    """
    if training:
        kibo = kibo.found()
    record = kibo.kibo_record()
    record.is_in_team = record.is_working = False
    value = judge(record, context)
    if value.lock and not (training and value.verdict == PARTNER):
        return value.reasons
    decision = evaluate_kibo(record, BoxReleasePolicy())
    return decision.reasons if decision.lock else ()


def pills_set(kibo, pills: dict):
    """Who has the kibo of a house and which one has a sign, by the marks the 放生 mode shows, see box_pills_read()"""
    for k in kibo:
        pill = pills.get((k.row, k.col), '')
        k.sign = pill if pill in KIBO_SIGNS else ''
        if k.sign:
            logger.info(f'奇波小屋 {k.house} 第 {k.row + 1} 行第 {k.col + 1} 个 {k.name}：'
                        f'{KIBO_SIGNS[k.sign]}，不会放生')
            pill = ''
        k.used = pill in ('出战中', '编队中', '骑乘中')
        k.working = bool(pill) and not k.used
        k.rare = k.rare or pill == '特殊'
        k.marked = int(time.time())


class KiboBox(KiboBoxInspector):
    def box_read(self, house: int, row: int, col: int, old: BoxKibo | None = None) -> BoxKibo:
        """
        Read a kibo of the box on screen.

        Args:
            house, row, col:
            old: The one recorded for the slot, its marks are not to be seen here

        Pages:
            in: page_kibo, box `house`
        """
        score = kibo_slot_score(self.device.image, row, col)
        record = self.box_inspect_slot(row, col)
        return BoxKibo.of_record(record, house=house, row=row, col=col, score=score).marks_of(old)

    def box_for_training(self) -> bool:
        """If KiboGrow uses kibo of the box up as training partners"""
        return self.config.cross_get('KiboGrow', 'KiboGrow', 'Training', False) and training_open(self.config)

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
        training = self.box_for_training()
        for row, col in slots:
            score = kibo_slot_score(image, row, col)
            locked = kibo_slot_is_locked(image, row, col)
            kibo = record.at(house, row, col)
            shown = kibo is None or not score or kibo.score != score or bool(kibo.unread)
            if shown:
                kibo = self.box_read(house, row, col, old=kibo)
                read += 1
                if 'panel' in kibo.unread and not self.box_is(house):
                    return False
            else:
                # Who carries it and who works is not to be seen here: that stays as box_marks() saw it last
                kibo.locked = locked
            if auto_lock and not kibo.locked and worth_locking(kibo, context, training):
                if not shown:
                    # Known from an earlier run: the lock is of the kibo on the panel, so it is read first
                    kibo = self.box_read(house, row, col, old=kibo)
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

    def box_uncounted(self, record: BoxRecord, fill: dict) -> set:
        """
        The count may end early or leave a house out: the game has no fewer houses than it had, and the next count may
        be short as well. Without a record only the end of the count tells that one is missing.

        Returns:
            set[int]: Houses that are not in `fill`
        """
        cut = {max(fill) + 1} if self.box_cut else set()
        return (set(record.houses) | set(range(1, max(fill) + 1)) | cut) - set(fill)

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

    def box_free_least(self, enough: int):
        """
        If at least `enough` places are free, by the first house and the last ones: a new kibo goes into the first free
        place, so the last houses fill last. Ends at the first house of them that is more than half full: then the
        places have to be counted, see box_count(). JP 12-26: with 53 free places a count of all 20 houses took 67-80 s.

        Returns:
            int | None: So many are free or more, None if that was not seen

        Pages:
            in: page_kibo
            out: page_kibo, the first house if the places have to be counted
        """
        record = BoxRecord.for_config(self.config)
        self.box_goto_first()
        house, free, seen = self.box_index_still(), 0, []
        while house is not None and house not in seen:
            seen.append(house)
            count = len(self.box_slots_still())
            # A house counted short looks like room
            if not self.slots_steady or count < len(record.houses.get(house, ())) or not self.box_is(house):
                break
            free += PET_BOX_LIMIT - count
            if free >= enough:
                logger.info(f'KiboBox: {free} free places in the houses {sorted(seen)}, the others are not counted')
                return free
            if house != 1 and count > PET_BOX_LIMIT // 2:
                break
            house = self.box_turn(KIBO_BOX_PREV, house)
        # The count starts at the first house, and goes there backwards
        for _ in seen[1:]:
            if house in (None, seen[0]):
                break
            house = self.box_turn(KIBO_BOX_NEXT, house)
        return None

    def box_inventory(self, record: BoxRecord, fill: dict, houses: int, auto_lock: bool) -> set:
        """
        Look through the houses with another number of kibo than recorded, and through at most `houses` of those not
        seen for INVENTORY_DAYS, the longest ago first.

        Returns:
            set[int]: The houses looked through

        Pages:
            in: page_kibo
            out: page_kibo
        """
        seen = set()
        changed = [h for h, count in sorted(fill.items()) if h in record.houses and len(record.houses[h]) != count]
        due = record.due([h for h in fill if h not in changed], INVENTORY_DAYS)[:houses]
        for house in self.box_tour([*changed, *due]):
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

    def box_marks(self, houses, record: BoxRecord) -> tuple[dict[int, dict], set[int]]:
        """
        Who is carried and who works in these houses: the pills under the slots, which only the 放生 mode shows. It is
        opened once for all of them and nothing is selected. A pill lies over the score of its slot, the kibo of
        the other slots are known by it.

        Returns:
            dict[int, dict[tuple[int, int], str]]: House -> (row, col) -> pill, without the houses not reached
            set[int]: Those of them that do not hold the recorded kibo and no others

        Pages:
            in: page_kibo
            out: page_kibo
        """
        marks, changed = {}, set()
        try:
            if not self.box_release_open():
                return marks, changed
            for house in self.box_tour(houses):
                if not self.box_goto(house) or not self.appear(RELEASE_MODE_CHECK):
                    continue
                pills = self.box_pills_read()
                slots = self.box_slots_still()
                image = self.device.image
                known = [kibo for slot in slots if (kibo := record.at(house, *slot)) is not None and (
                    pills.get(slot) not in (None, *KIBO_SIGNS) or kibo.score == kibo_slot_score(image, *slot))]
                locked = [slot for slot in slots if kibo_slot_is_locked(image, *slot)]
                if not self.box_is(house):
                    continue
                marks[house] = pills
                pills_set(known, pills)
                for kibo in known:
                    kibo.locked = (kibo.row, kibo.col) in locked
                if not len(known) == len(slots) == len(record.houses.get(house, ())) \
                        or any(kibo.unread for kibo in known):
                    changed.add(house)
        finally:
            self.box_release_close()
        # The mode opened, told what it knows and closed
        self.device.click_record_remove(KIBO_RELEASE_BUTTON)
        self.device.click_record_remove(RELEASE_MODE_CHECK)
        return marks, changed

    def box_training_look(self, record: BoxRecord):
        """
        Who is carried and who works in the houses with possible partners of 潜能训练, unless 自动放生 looked today: it
        does only with a kibo on its list. Not where 自动放生 is not open, the look opens its mode.

        Pages:
            in: page_kibo
            out: page_kibo
        """
        if not release_open(self.config):
            logger.info('潜能训练：自动放生没有开放，不看谁带着、谁在工作，没有陪练可用')
            return
        houses = partner_houses(record.kibo, trained_species(self.config), train_rules(self.config))
        logger.attr('KiboTrainingLook', sorted(houses))
        if houses:
            _, changed = self.box_marks(houses, record)
            # Saves the marks. What is not as recorded is read in the next run
            record.look_again(changed)

    def box_look_through(self, record: BoxRecord, fill: dict) -> bool:
        """
        Look at every house right before a release. A house with the kibo that are recorded is known by their scores and
        marks, see box_marks(), about eight seconds each; what is new in another one is read.

        Returns:
            bool: If the marks of every house were seen, and it holds as many kibo as were counted

        Pages:
            in: page_kibo
            out: page_kibo
        """
        for house, count in fill.items():
            if not count:
                record.house_set(house, [])
        there = {house for house, count in fill.items() if count}
        marks, changed = self.box_marks(there, record)
        seen = set(marks) == there
        for house in self.box_tour(changed) if seen else ():
            if self.box_goto(house) and self.box_house_look(house, record, self.config.KiboBox.AutoLockPrecious):
                pills_set(record.houses[house], marks[house])
            else:
                seen = False
        record.judge(keep=self.config.KiboBox.ReservePerSpecies)
        record.save()
        return seen and all(len(record.houses[house]) == count for house, count in fill.items())

    def box_report(self, record: BoxRecord, fill: dict):
        left = len(record.due(list(fill), INVENTORY_DAYS))
        logger.hr('奇波盘点', level=2)
        logger.attr('KiboBoxValue', record.verdict_counts())
        if left:
            logger.info(f'还有 {left} 个小屋没有盘点，之后的运行继续')
        for kibo in record.best(REPORT_COUNT):
            logger.info(kibo.text())
        self.config.KiboBoxValuable.set(record.valuable())

    def box_confirm_reads(self, house: int, kibo: list, record: BoxRecord) -> bool:
        """
        Read the kibo of a plan again on their panels. Who has them was seen by box_marks() just before.

        Returns:
            bool: If the house was reached and it was the one on screen all the time

        Pages:
            in: page_kibo
            out: page_kibo, box `house`
        """
        if not self.box_goto(house):
            return False
        read = []
        for old in kibo:
            new = self.box_read(house, old.row, old.col, old=old)
            new.locked = new.locked or kibo_slot_is_locked(self.device.image, old.row, old.col)
            new.crown = new.crown or kibo_slot_has_crown(self.device.image, old.row, old.col)
            new.reads = old.reads + 1 if old.same_read(new) else 1
            read.append(new)
        if not self.box_is(house):
            return False
        for new in read:
            record.replace(new)
        return True

    def box_maybe_caught(self, record: BoxRecord, policy: ReleasePolicy) -> set[tuple[int, int, int]]:
        """Slots of the kibo of Lv.20 and more that may stand as they were caught, none without KiboBox.ReleaseCaught"""
        raised = raised_seen(self.config)
        return {k.slot for k in record.kibo if policy.caught and maybe_caught(k, raised)}

    def box_untouched(self, kibo: BoxKibo, record: BoxRecord) -> bool:
        """
        Returns:
            bool: If 奇波喂食 shows a kibo of Lv.20 and more without exp: nothing was put into it since it was caught.
                One with exp is kept in the record of KiboGrow and never looked at again

        Pages:
            in: page_kibo
            out: page_kibo
        """
        exp = KiboFeed(self.config, device=self.device).feed_exp(kibo)
        if exp:
            raised_add(ConfigFile(self.config, 'kibo_grow'), kibo, record.kibo)
        return exp == 0

    def box_read_plan(self, record: BoxRecord, policy: ReleasePolicy, families, specials) -> ReleasePlan:
        """
        The kibo that go: the plan by what is recorded, with each of them read a second time. For one that does not
        hold up the next one is read, its house looked at first if nobody knows its marks. One of Lv.20 and more, by
        KiboBox.ReleaseCaught, has to show no exp on its 奇波喂食 in this very run.

        Pages:
            in: page_kibo
            out: page_kibo
        """
        checked, out, caught = set(), set(), set()
        looks = 0
        for _ in range(PLAN_ROUNDS):
            maybe = self.box_maybe_caught(record, policy)
            first = release_plan(record.kibo, policy, families, reads=1, specials=specials, marked=False,
                                 only={k.slot for k in record.kibo} - out, caught=maybe)
            rest = [k for k in first.go if k.slot not in checked]
            if not rest:
                break
            if unmarked := {k.house for k in rest if not k.marked}:
                self.box_marks(unmarked, record)
            for house in self.box_tour({k.house for k in rest}):
                slots = {k.slot for k in rest if k.house == house}
                if self.box_confirm_reads(house, [k for k in rest if k.house == house], record):
                    checked |= slots
                else:
                    out |= slots
            record.judge(keep=policy.keep_count)
            record.save()
            # By what was read just now: another one may stand there
            maybe = self.box_maybe_caught(record, policy)
            slots = {k.slot for k in rest} & checked
            out |= {k.slot for k in record.kibo if k.slot in slots and protected(
                k, families, partners=policy.keep_partners, caught=k.slot in maybe)}
            for kibo in [k for k in record.kibo if k.slot in (slots & maybe) - out]:
                looks += 1
                if looks <= FEED_LOOKS and self.box_untouched(kibo, record):
                    caught.add(kibo.slot)
                else:
                    out.add(kibo.slot)
        if looks > FEED_LOOKS:
            logger.info(f'自动放生：每次最多看 {FEED_LOOKS} 只的喂食页，另外 {looks - FEED_LOOKS} 只下次再看')
        plan = release_plan(record.kibo, policy, families, only=checked, specials=specials, caught=caught)
        # The one that was read once stays for the same reason as if it had been read again
        plan.stay.update({slot: first.stay[slot] for slot, why in plan.stay.items()
                          if why == READ_ONCE and slot in first.stay})
        return plan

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
        is_open = release_open(self.config)
        key = policy.key() + ('/open' if is_open else '')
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
        named, wrong = kibo_named(self.config.cross_get('KiboGrow', 'KiboGrow', 'TrainingKibo', ''))
        if wrong:
            logger.warning(f'自动放生：奇波养成「另外要训练的奇波」里这几行看不懂 {wrong}，请改正，这次不放生')
            return 0

        if is_open and not preview and not (record.deck is not None and record.deck.is_known()):
            logger.warning('自动放生：还不知道奇波对决的阵容里有谁，这次不放生。请先运行一次「奇波对决」，'
                           '开始对决前 APC 会看一遍阵容，用试用阵容的对决不算')
            return 0

        families = needed_families(self.config)
        if families is None:
            logger.warning('自动放生：没有奇波规划，不知道哪些种类还要用，请先运行奇波规划')
            return 0
        # The kibo the player wants trained, and its partners
        families |= {species.id for kibo in named for species in family_chain(kibo.species.id)}
        specials = ShinyRecord.for_config(self.config).got()
        # The marks are looked at for a list only
        plan = release_plan(record.kibo, policy, families, reads=1, specials=specials, marked=False,
                            caught=self.box_maybe_caught(record, policy))
        if plan.go:
            if preview:
                self.box_marks({k.house for k in plan.go}, record)
            # The better ones of a species that stay are taken from the record, which may be a week old
            elif not self.box_look_through(record, fill):
                logger.info('自动放生：有小屋这次没看到，不放生')
                return 0
            plan = self.box_read_plan(record, policy, families, specials)

        logger.hr('自动放生预览' if preview else '自动放生', level=2)
        logger.attr('KiboReleaseStay', plan.stay_counts())
        for kibo in plan.go:
            logger.info(f'{"会放生" if preview else "放生"}：{kibo.full_text()}')
        logger.info(f'共 {len(plan.go)} 只')
        if preview:
            both = partners_compared(
                record.kibo, policy, families, specials, caught=self.box_maybe_caught(record, policy))
            logger.info(f'「保留哪些陪练奇波」选「所有可能的陪练」总共能放 {both[PARTNERS_ALL]} 只，'
                        f'选「只留规划里奇波的陪练」总共能放 {both[PARTNERS_PLANNED]} 只')
            if policy.mode != PREVIEW:
                after = '下一次运行就会放生' if is_open else '之后的运行核对放生确认页再取消，放生功能还没有开放'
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
        rules = BoxReleasePolicy(min_purple_genes=1 if self.config.KiboBox.KeepPurpleGenes else 0,
                                 grade_ceiling=self.config.KiboBox.ReleaseGrade)
        # Those caught at Lv.20 and more on a page of their own, the last one: the game may ask about 高等级奇波
        kibo, high = [k for k in kibo if k.level < RAISED_LEVEL], [k for k in kibo if k.level >= RAISED_LEVEL]
        while kibo or high:
            if not kibo:
                kibo, high = high, []
            page = release_page(kibo, most=record.rewards_left() if respect else PAGE_MOST)
            if not page:
                logger.info('自动放生：今天的返还奖励拿满了，剩下的明天再放')
                break
            kibo = [k for k in kibo if k not in page]
            rows = {house: [(k.row, k.col, k.kibo_record(), k.score) for k in page if k.house == house]
                    for house in sorted({k.house for k in page})}
            times = record.look_again(rows)
            gone = self.box_safe_release(rows, policy=rules, dry_run=False, respect=respect, again=False)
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
            if self.release_state in ('released', 'rewards', 'asked'):
                # The kibo selected were those of the list
                record.differs = 0
            elif self.release_state == 'differs':
                logger.warning('自动放生：选中的和名单不一样，已经取消，这次不再放生')
                record.differs += 1
                if record.differs == DIFFERS_TOLD:
                    self.box_release_tell(
                        ('自动放生没有放生', 'Auto Release released nothing', '自動お別れを行いませんでした'),
                        (f'连续 {DIFFERS_TOLD} 次选中的奇波和名单不一样，都取消了',
                         f'{DIFFERS_TOLD} times in a row the kibo selected were not those of the list, all cancelled',
                         f'選んだキボが{DIFFERS_TOLD}回続けて一覧と違ったため、すべて取り消しました'),
                        ('原因在日志里，请反馈给 APC', 'The log has the reason, please report it to APC',
                         '理由はログにあります。APC に報告してください'))
            record.save()
            if self.release_state in ('asked', 'wrong'):
                self.box_release_stop()
            if self.release_state in ('rewards', 'asked', 'wrong', 'differs'):
                break
        return total

    def box_release_stop(self):
        """Something came that is not known: 自动放生 only lists from now on, until the player has seen it"""
        self.config.KiboBox.ReleaseMode = PREVIEW
        why = (f'游戏问：{self.release_question}', f'the game asked: {self.release_question}',
               f'ゲームからの確認：{self.release_question}') \
            if self.release_state == 'asked' else (
                '放生之后小屋和预期不一样', 'the house is not as expected after a release',
                'お別れの後、小屋の中身が想定と違います')
        logger.error(f'自动放生：{why[0]}。已改成「只预览」，请看一下奇波小屋，再自己改回来')
        self.box_release_tell(
            ('自动放生停下了', 'Auto Release has stopped', '自動お別れを止めました'), why, (
                '已改成「只预览」，请看一下奇波小屋，再自己改回来',
                'It only lists from now on. Have a look at the kibo house, then switch it on again',
                '「プレビューのみ」に変更しました。キボ小屋を確認してから、ご自身で元に戻してください'))

    def box_release_tell(self, title: tuple, *lines: tuple):
        """
        Args:
            title, *lines: (Chinese, English, Japanese) of the message to the player
        """
        lang = notify.notify_lang(self.config)
        notify.send(self.config, 'need_you', notify.text(lang, *title), [notify.text(lang, *line) for line in lines])

    @alasio_task('KiboBox')
    def run(self):
        cfg = self.config.KiboBox
        if release_open_alone(self.config):
            logger.info('自动放生：只为这个配置单独开放（config 文件夹里的 release_open 文件）')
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
        uncounted = self.box_uncounted(record, fill)
        # A house that was left out may have room
        full = capacity > 0 and occupied >= capacity and not uncounted
        if not uncounted:
            self.config.KiboBoxFill.set(occupied, capacity)
        known = KiboBoxFull.for_config(self.config)
        if occupied < capacity:
            known.room()
        elif full and not known.full:
            known.add()
        if full:
            logger.warning(f'奇波小屋已满 ({occupied}/{capacity})：星结与孵化会停下，请整理')
        elif capacity > 0 and occupied * 100 >= NEARLY_FULL * capacity:
            logger.warning(f'奇波小屋快满了 ({occupied}/{capacity})')

        # What is recorded of a house that was left out stays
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
            if not uncounted:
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
        if self.box_for_training() and self.release_state not in ('asked', 'wrong'):
            self.box_training_look(record)
        self.ui_goto_main()
        self.config.task_delay(server_update=True)
        if self.box_for_training():
            # It waits for the look of today at who carries a kibo and who works
            self.config.task_call('KiboGrow', force_call=False)
