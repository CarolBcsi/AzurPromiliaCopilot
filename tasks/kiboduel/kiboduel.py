import math

from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import getnow
from alasio.logger import logger

from assets.kiboduel.asset import DUEL_DEFEAT, DUEL_FORFEIT_CHECK, DUEL_PAUSE, DUEL_VICTORY
from tasks.base.page import page_duel_editor, page_duel_prep
from tasks.kiboduel.duel import KiboDuelUI
from tasks.kiboduel.keywords import DuelStage, DuelStage_1001
from tasks.kiboduel.plan import choose_stage
from tasks.kiboduel.record import DuelRecord
from tasks.map.keywords import MapMarkerType_5, MapPlane
from tasks.map.world.world import World

# 燎焰, a duelist of 新芽山谷 a short walk from the landing 狼嚎平原·星脉节点: his first challenge (kibo_duel 1001)
# can always be taken again, the duel the quotas are taken part in when no challenge is left
FORFEIT_DUELIST = DuelStage_1001
# Taking part is what the quests count, a given up duel counts (seen live): 参与1次 (daily), 参与3次 (weekly,
# activity and battle pass)
WEEKLY_RESET = 'weekday1-04:00'
# Where to stand to talk to a duelist, (dx, dz) metres from his place: standing inside him shows no row
# (拉拉卡, live 12-17), 1.7 m off him does; the position read from the minimap can be a metre or two off
# (赤牙 in 夏露露村): a ring of 2.5 m around him, and of 4.5 m for one who strolls about (尼多 around his boat)
def ring(radius):
    return tuple((round(radius * math.cos(a * math.pi / 4), 1), round(radius * math.sin(a * math.pi / 4), 1))
                 for a in range(8))


TALK_SPOTS = ((-1.2, -1.2), (1.2, 1.2)) + ring(2.5)
WANDER_SPOTS = ring(4.5)
# Duel markers of the big map: one within this many metres of another duelist's place is him, a duelist
# looked for is this close to his place in the data at most
OTHER_DUELIST = 4.
LOCATE_RANGE = 200.
# Challenges at most in one run, each is a walk and a duel of up to 5 minutes
CHALLENGES_PER_RUN = 8


def duels_needed(daily, weekly, days_left):
    """
    Args:
        daily (int): Duels the daily target still misses
        weekly (int): Duels the weekly target still misses
        days_left (int): Daily runs left in the week after today's

    Returns:
        int: Duels to take part in today: one a day reaches the weekly target on the days left,
            more only when the week is short of days
    """
    return max(daily, weekly - days_left, 0)


class KiboDuel(KiboDuelUI, World):
    def duel_need(self):
        """
        Returns:
            int: Duels to take part in now
        """
        self.config.KiboDuelToday.update()
        self.config.KiboDuelWeek.update()
        today = self.config.KiboDuelToday.Value
        week = self.config.KiboDuelWeek.Value
        daily = max(self.config.KiboDuel.DailyTarget - today, 0)
        weekly = max(self.config.KiboDuel.WeeklyTarget - week, 0)
        # Daily runs left in the week after today's
        left = (self.config.servertime.get_next_update(WEEKLY_RESET) - getnow()).days
        need = duels_needed(daily, weekly, left)
        logger.attr('KiboDuel', f'today {today}, week {week}, days left {left}, need {need}')
        return need

    def duel_joined(self):
        with self.config.batch_set():
            self.config.KiboDuelToday.add()
            self.config.KiboDuelWeek.add()

    def duel_leftover(self):
        """
        A duel, its dialog or its result left on screen by an interrupted run: give it up and leave,
        like combat_leftover(). Other tasks leave it through the popup handling and the page graph.

        Returns:
            bool: If a duel was left over, it was taken part in
        """
        self.device.screenshot()
        if not (self.appear(DUEL_PAUSE) or self.appear(DUEL_FORFEIT_CHECK) or self.appear(DUEL_DEFEAT)
                or self.appear(DUEL_VICTORY)):
            return False
        logger.hr('Duel leftover', level=2)
        if not (self.appear(DUEL_DEFEAT) or self.appear(DUEL_VICTORY)):
            self.duel_forfeit()
        self.duel_exit()
        return True

    def duel_reach(self, stage):
        """
        Walk to a duelist and open his prep page.

        Args:
            stage (DuelStage):

        Returns:
            bool: If the prep page is open

        Pages:
            in: Any
            out: page_duel_prep
        """
        if self.ui_page_appear(page_duel_prep) or self.ui_page_appear(page_duel_editor):
            return True
        places = list(stage.positions)
        located = False
        while places:
            x, z = places.pop(0)
            for dx, dz in TALK_SPOTS + (WANDER_SPOTS if stage.wanders else ()):
                if not self.world_goto(stage.plane, (x + dx, z + dz), threshold=0.6):
                    logger.warning(f'Duelist {stage.cn} not reached')
                    return False
                if self.duel_talk(stage, timeout=5):
                    return True
            if not places and not located:
                # Not where the data puts him (阿拿 of 夏露露村 is placed in a layer of the village only)
                located = True
                place = self.duel_locate(stage)
                if place is not None:
                    places.append(place)
        logger.warning(f'Duelist {stage.cn} not found')
        return False

    def duel_locate(self, stage):
        """
        Where the big map shows a duelist: the duel markers (奇波对决) around his place in the data, without the
        ones standing where other duelists of the map are, the nearest.

        Args:
            stage (DuelStage):

        Returns:
            tuple[float, float] | None: World (x, z)

        Pages:
            in: Any
            out: page_main
        """
        logger.hr(f'Duel locate {stage.cn}', level=2)
        found = None
        if self.bigmap_plane_set(MapPlane.find(stage.plane)) and self.bigmap_goto(stage.position) is not None:
            others = [p for s in DuelStage.instances.values()
                      if s.plane == stage.plane and s.spawner != stage.spawner for p in s.positions]
            markers = [m.position for m in self.bigmap_markers(kinds=[MapMarkerType_5]) if m.position is not None]
            markers = [m for m in markers if all(math.dist(m, p) > OTHER_DUELIST for p in others)
                       and math.dist(m, stage.position) < LOCATE_RANGE]
            logger.info(f'Duel markers near {stage.cn}: {markers}')
            if markers:
                found = min(markers, key=lambda m: math.dist(m, stage.position))
        self.ui_goto_main()
        return found

    def duel_once(self):
        """
        Go to the duelist, take part in one duel and give it up.

        Returns:
            bool: If a duel was taken part in

        Pages:
            in: Any
            out: page_main
        """
        if not self.duel_reach(FORFEIT_DUELIST):
            return False
        if not self.duel_start():
            return False
        if not self.duel_forfeit():
            return False
        self.duel_exit()
        return True

    def duel_challenge(self, stage, record):
        """
        Duel a duelist to win: on a defeat the same duel again right away from the defeat page, until the stage
        is parked (DuelRecord: lost twice with this deck).

        Args:
            stage (DuelStage):
            record (DuelRecord):

        Returns:
            tuple[str, int]: 'victory', 'defeat' or 'failed' (not reached, not started), and the duels taken part in

        Pages:
            in: Any
            out: page_main
        """
        logger.hr(f'Duel challenge {stage.cn} {stage.difficulty} Lv.{stage.recommend_level}', level=1)
        if not self.duel_reach(stage) or not self.duel_start():
            self.ui_goto_main()
            return 'failed', 0
        joined = 0
        while 1:
            result = self.duel_play()
            joined += 1
            self.duel_joined()
            record.deck(sum(self.duel_deck))
            if result == 'victory':
                record.won(stage)
                break
            record.lost(stage, sum(self.duel_deck))
            if not result or record.parked(stage) or not self.duel_retry():
                result = result or 'failed'
                break
        logger.attr('DuelChallenge', f'{stage.cn}: {result} after {joined} duels')
        self.duel_exit()
        return result, joined

    def duel_challenges(self):
        """
        Beat the duelists of the region levels one after the other, the easiest first (tasks/kiboduel/plan.py).

        Returns:
            int: Duels taken part in

        Pages:
            in: Any
            out: page_main
        """
        record = DuelRecord.for_config(self.config)
        joined = 0
        # Duelists not found or whose duel did not start, left for the next run
        skip = set()
        for _ in range(CHALLENGES_PER_RUN):
            if not self.duel_map_open():
                break
            tier, rows = self.duel_map_read()
            if self.duel_map_panel_close():
                self.duel_region_claim()
            stage = choose_stage(rows, tier, record, skip=skip)
            self.duel_map_leave()
            if stage is None:
                logger.info('No duel challenge left to win now')
                break
            result, count = self.duel_challenge(stage, record)
            joined += count
            if result == 'failed':
                skip.add(stage.id)
        return joined

    @alasio_task('KiboDuel')
    def run(self):
        done = 0
        if self.duel_leftover():
            done += 1
            self.duel_joined()
        if self.config.KiboDuel.Challenge:
            done += self.duel_challenges()
        need = self.duel_need()
        forfeits = 0
        while forfeits < need:
            if self.duel_leftover():
                pass
            elif not self.duel_once():
                break
            forfeits += 1
            self.duel_joined()
        done += forfeits
        logger.attr('KiboDuelDone', done)
        self.ui_goto_main()
        if done:
            self.config.task_call('DailyQuest', force_call=False)
            self.config.task_call('BattlePass', force_call=False)
        if forfeits >= need:
            self.config.task_delay(server_update=True)
        else:
            # The duelist was not reached or the duel did not start, try again later today
            self.config.task_delay(minute=60, server_update=True)
