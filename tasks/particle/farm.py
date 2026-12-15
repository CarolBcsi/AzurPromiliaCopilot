"""
全图锄大地 for 元素微粒 (ParticleFarm, GitHub issue #43): defeat the wild kibo camps of the maps whose kibo drop the
particles the account needs most, on a route from the landings, within a time budget.

One run:
1. The amounts and caps of the nine particles are read from the game (tasks/particle/ui.py) and shown on the
   dashboard; the weights and the camps follow from them (tasks/particle/plan.py).
2. With CombatSquad on, the strongest trio becomes the active squad (TeamSet.team_combat), and goes back at the end.
3. Each map's big map is looked at for special and rare kibo (异色 / 珍迹, the census, again every KIBO_RESCAN
   seconds); camps near them are left out. The route planner orders each map's camps into legs, and the legs of
   both maps go by weighted particles per second.
4. At each camp the field fight provokes the camp (its kibo stand still until attacked) and fights it out; camps
   beaten on the way count for their stop. A cleared camp is back in 600 s (RouteRecord, spawnerReborn 6|600).
5. The run ends on the time budget, when the expected amounts reach the targets, when no camp is left, or when the
   team is low. The amounts are read again: the gain of the run goes to the dashboard.

The owner's rule (never attack a 异色 / 星彩 / 珍迹 / special kibo) holds as in every open-world fight: camps within
PROTECTED_CAMP_M of a census sighting are not planned, nothing is pressed near one (FieldWorldGuard), a kibo plate
next to a fight is run away from (FieldCombat), passive wild kibo are never provoked (they show plates). No card is
thrown, nothing is bought.

WorldFight (tasks/combat/world_fight.py) is the model: route_run over a RoutePlan, a stop handler that provokes
the field fight, a fight on the way near the stop counting for it.
"""
import math
import time

from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from module.config.config_file import ConfigFile
from tasks.combat.field import FIELD_RETREAT_HP, FieldCombat, FieldWorldGuard
from tasks.map.keywords import MapPlane
from tasks.map.route.planner import RoutePlan, plan_route
from tasks.map.route.record import RouteRecord
from tasks.map.world.world import DONE, FAILED, SKIP, World
from tasks.particle.plan import (
    CURRENCY_PARTICLE, PARTICLE_OPTIONS, PARTICLE_PLANES, PROTECTED_CAMP_M, ParticleGain, camp_elements,
    leg_seconds, leg_value, particle_targets, particle_targets_of, particle_weights, particles_reached, sort_legs,
    target_camp,
)
from tasks.particle.ui import ParticleUI
from tasks.stroll.census import CENSUS_MERGE, KIBO_KINDS, PROTECTED_KINDS, Census

# A fight on the way this close to the camp the route goes to is that camp's (aggro range of a camp)
CAMP_DOMAIN = 20.
# Seconds between two looks at the big map for special kibo (as the 全图逛街)
KIBO_RESCAN = 1800
# Sightings of special kibo count this long (a 异色 kibo stays up to a day)
KIBO_FRESH = 86400
# Minutes to the next run when the targets are not reached (the camps are back 10 min after their fight)
NEXT_RUN_MINUTES = 60
KIBO_NAMES = {'special_kibo': '异色奇波', 'rare_kibo': '珍迹奇波'}


class ParticleFarmOver(Exception):
    pass


class ParticleFarm(FieldWorldGuard, FieldCombat, World, ParticleUI):
    # Camp kibo start their fight within a few metres, a walk blocked closer than 12 m fights from there
    STOP_THRESHOLD = 3.
    STOP_BLOCKED = 12.

    particle_amounts: dict = None
    particle_caps: dict = None
    particle_weights: dict = None
    particle_gain: ParticleGain = None
    particle_record: RouteRecord = None
    # The stop the route walks to, and the camp a fight on the way near it beat
    particle_walking = None
    particle_beaten_on_way = None
    particle_kibo_timer: Timer = None

    """
    Settings
    """

    @property
    def particle_chosen(self):
        if self.config.ParticleFarm.ElementMode == 'custom':
            chosen = tuple(e for e in self.config.ParticleFarm.Elements if e in PARTICLE_OPTIONS)
            if chosen:
                return chosen
            logger.warning('No particle chosen, farming all of them')
        return PARTICLE_OPTIONS

    @property
    def particle_target(self):
        return int(self.config.ParticleFarm.Target)

    """
    Amounts
    """

    def particle_update(self):
        """
        Read the particles and update the weights and the dashboard

        Pages:
            in: Any
            out: page_main
        """
        amounts, caps = self.particle_read()
        self.particle_amounts, self.particle_caps = amounts, caps
        self.particle_weights = particle_weights(amounts, caps, self.particle_target, self.particle_chosen)
        self.particle_dashboard()
        self.ui_goto_main()

    def particle_dashboard(self, gain=0):
        amounts, caps = self.particle_amounts or {}, self.particle_caps or {}
        if not amounts:
            return
        goals = particle_targets_of(caps, self.particle_target)
        chosen = [c for c in CURRENCY_PARTICLE if CURRENCY_PARTICLE[c] in self.particle_chosen]
        done = sum(min(amounts.get(c, 0), goals[c]) for c in chosen)
        total = sum(goals[c] for c in chosen)
        lowest = min(chosen, key=lambda c: amounts.get(c, 0) / max(goals[c], 1))
        eta = f'{self.particle_name(lowest)} {amounts.get(lowest, 0)}/{goals[lowest]}'
        with self.config.batch_set():
            card = self.config.ParticleOverall
            card.Progress = round(100 * done / total) if total else 0
            card.Eta = eta
            card.Value = sum(amounts.values())
            card.Total = sum(goals.values())
            from alasio.base.timer import getnow
            card.Time = getnow()
        if gain:
            self.config.ParticleFarmToday.update()
            self.config.ParticleFarmToday.add(gain)

    """
    Special kibo
    """

    def particle_census(self):
        return Census(ConfigFile(self.config, 'census'))

    def particle_kibo_scan(self, plane):
        """
        Special and rare kibo of the big map into the census (as Stroll.stroll_kibo_scan): each new one is logged
        and sent to the owner, the camps around them are not farmed.

        Pages:
            in: Any
            out: page_main
        """
        census = self.particle_census()
        since = time.time() - KIBO_FRESH
        for marker in self.bigmap_scan(plane):
            kind = KIBO_KINDS.get(marker.kind.id) if marker.kind is not None else None
            if kind is None or marker.position is None:
                continue
            if census.near(plane.id, marker.position, (kind,), CENSUS_MERGE, since=since) is None:
                x, z = marker.position
                logger.warning(f'发现{KIBO_NAMES[kind]} at ({x:.0f}, {z:.0f}) on {plane.cn}, never attacked')
                from module.notify import notify_shiny
                notify_shiny(self.config, label=KIBO_NAMES[kind], plane=plane.cn, position=marker.position,
                             action='锄大地已避开它附近的奇波营地，零攻击')
            census.add(plane.id, kind, marker.position)
        census.save()
        self.particle_kibo_timer = Timer(KIBO_RESCAN).start()
        self.ui_goto_main()

    def particle_protected(self, plane):
        """
        Returns:
            list[tuple]: (x, z) of the special and rare kibo of the census on a plane
        """
        since = time.time() - KIBO_FRESH
        return [(row[1], row[2]) for row in self.particle_census().rows(plane, since=since)
                if row[0] in PROTECTED_KINDS]

    """
    Route
    """

    def particle_team_ok(self):
        """
        Returns:
            bool: If the team can fight (as WorldFight.world_fight_team_ok, without the swap)

        Pages:
            in: page_main
        """
        self.device.screenshot()
        active = self.hp_ratio() if self.is_hp_bar() else None
        known = [hp for hp in [active] + self.team_side_hp() if hp is not None]
        if known and max(known) < FIELD_RETREAT_HP + 0.1:
            logger.warning('The whole team is low, no fight now')
            return False
        return True

    def route_walk(self, via, stop, threshold=None, height=None):
        self.particle_walking = stop
        try:
            return super().route_walk(via, stop, threshold=threshold, height=height)
        finally:
            self.particle_walking = None

    def handle_walk_combat(self):
        """
        A camp on the way attacked: fought; near the camp the route goes to, it is that camp
        """
        stop = self.particle_walking
        here = self.minimap.position
        near = (stop is not None and stop.target is not None and here is not None
                and math.dist(here, stop.target.position) <= CAMP_DOMAIN)
        self.combat_enemies = camp_elements(target_camp(stop.target)) if near else ()
        try:
            result = self.field_fight()
        finally:
            self.combat_enemies = ()
        here = self.minimap.position
        if result == 'win' and stop is not None and stop.target is not None and here is not None:
            if math.dist(here, stop.target.position) <= CAMP_DOMAIN:
                self.particle_beaten_on_way = stop.target
        return result in ('win', 'none', 'avoid', 'shiny')

    def particle_enough(self):
        """
        Returns:
            bool: If the expected amounts reach the targets
        """
        estimate = self.particle_gain.estimate(self.particle_amounts or {})
        return bool(estimate) and particles_reached(estimate, self.particle_caps or {}, self.particle_target,
                                                    self.particle_chosen)

    def particle_stop(self, stop):
        """
        Route handler at a camp: provoke it and fight it out.

        Returns:
            str: DONE if cleared, SKIP if nobody is there (cleared lately, by someone else), FAILED otherwise

        Raises:
            ParticleFarmOver: When the team cannot go on

        Pages:
            in: page_main, at the camp
            out: page_main
        """
        target = stop.target
        camp = target_camp(target)
        logger.hr(f'Particle camp {camp.cn if camp else target.ref} at {stop}', level=2)
        if not self.particle_team_ok():
            raise ParticleFarmOver('team low')
        self.combat_enemies = camp_elements(camp)
        try:
            result = self.field_fight(provoke=True)
        finally:
            self.combat_enemies = ()
        if result == 'none' and self.particle_beaten_on_way is target:
            logger.info('Nothing here, the fight on the way was the camp')
            result = 'win'
        self.particle_beaten_on_way = None
        logger.attr('ParticleCamp', result)
        if result == 'win':
            if camp is not None:
                self.particle_gain.add(camp)
            logger.attr('ParticleFarmCleared', f'{self.particle_gain.cleared}, about {self.particle_gain.total} '
                                               f'particles')
            return DONE
        if result == 'retreat':
            self.particle_record.failed(target, reached=True)
            raise ParticleFarmOver('retreat')
        if result == 'none':
            # Respawning, or beaten by another task: rests SKIPPED_RETRY, no failure day
            return SKIP
        # 'avoid' / 'shiny': a kibo stayed next to it, 'timeout'
        return FAILED

    def particle_plan(self, plane):
        """
        Returns:
            RoutePlan | None: The camps of a plane worth farming, the best legs first
        """
        targets = self.particle_record.filter(
            particle_targets(plane.id, self.particle_weights, protected=self.particle_protected(plane.id)))
        teleports = self.world_teleports(plane)
        if not targets or not teleports:
            logger.info(f'{plane.cn}: no particle camp to farm')
            return None
        plan = plan_route(targets, teleports, plane=plane)
        sort_legs(plan, self.particle_weights)
        logger.info(f'{plane.cn}: {len(targets)} camps in {len(plan.legs)} legs')
        return plan

    def particle_legs(self):
        """
        The legs of every map, by weighted particles per second across the maps (弗利斯城邦's camps of three gave ~9.7
        a minute against ~6.7 on 新芽山谷 in the plan of 12-15)

        Returns:
            list[tuple[MapPlane, RouteLeg]]:
        """
        legs = []
        for plane_id in PARTICLE_PLANES:
            plane = MapPlane.find(plane_id)
            self.particle_kibo_scan(plane)
            plan = self.particle_plan(plane)
            if plan is not None:
                legs += [(plane, leg) for leg in plan.legs]
        legs.sort(key=lambda p: leg_value(p[1], self.particle_weights) / leg_seconds(p[1]), reverse=True)
        return legs

    def particle_sweep(self, deadline):
        """
        Farm the camps of every map until the deadline or the targets

        Returns:
            str: Why it ended: 'time', 'enough', 'team', 'camps'

        Pages:
            in: Any
            out: page_main
        """
        self.particle_kibo_timer = None
        misses = 0
        try:
            legs = self.particle_legs()
            for plane, leg in legs:
                if deadline.reached():
                    return 'time'
                if self.particle_enough():
                    return 'enough'
                if self.particle_kibo_timer.reached():
                    # A special kibo may have come since
                    self.particle_kibo_scan(plane)
                protected = self.particle_protected(plane.id)
                if any(math.dist(t.position, p) <= PROTECTED_CAMP_M for t in leg.targets for p in protected):
                    logger.info(f'A special kibo near the leg of {leg.teleport.cn}, it is skipped')
                    continue
                run = self.route_run(RoutePlan(plane=plane.id, legs=[leg], unreachable=[]),
                                     self.particle_stop, record=self.particle_record, deadline=deadline,
                                     enough=self.particle_enough)
                self.ui_goto_main()
                if run.done:
                    misses = 0
                elif run.failed:
                    misses += 1
                if misses >= self.FAILURES_IN_ROW:
                    logger.warning('Too many legs without a camp cleared in a row')
                    return 'camps'
                if run.aborted in ('time', 'enough'):
                    return run.aborted
        except ParticleFarmOver as e:
            logger.info(f'Particle farm over: {e}')
            return 'team'
        return 'camps'

    def particle_squad(self, enable):
        """The strongest trio for the camps, and back afterwards (TeamSet.team_combat)"""
        if not self.config.ParticleFarm.CombatSquad:
            return
        from tasks.tool.team import TeamSet, combat_pending
        if not enable and not combat_pending(self.config.config_name):
            return
        TeamSet(config=self.config, device=self.device).team_combat(enable)

    @alasio_task('ParticleFarm')
    def run(self):
        self.particle_update()
        before = dict(self.particle_amounts or {})
        if before and particles_reached(before, self.particle_caps, self.particle_target, self.particle_chosen):
            logger.info('Every chosen particle is at its target')
            self.config.task_delay(server_update=True)
            return
        weights = {CURRENCY_PARTICLE[c]: round(w, 2) for c, w in self.particle_weights.items()}
        logger.attr('ParticleWeights', weights)

        self.particle_record = RouteRecord.for_config(self.config.config_name)
        self.particle_gain = ParticleGain()
        deadline = Timer(self.config.ParticleFarm.TimeLimit * 60).start()
        teleports = self.world_teleports_load()
        self.particle_squad(True)
        ended = self.particle_sweep(deadline)
        self.particle_record.save()
        self.world_teleports_save(teleports)
        self.particle_squad(False)
        logger.attr('ParticleFarmEnd', f'{ended}, {self.particle_gain.cleared} camps')

        self.particle_update()
        gain = 0
        if before and self.particle_amounts:
            gain = sum(max(self.particle_amounts.get(c, 0) - before.get(c, 0), 0) for c in CURRENCY_PARTICLE)
            logger.attr('ParticleGain', {CURRENCY_PARTICLE[c]: self.particle_amounts.get(c, 0) - before.get(c, 0)
                                         for c in CURRENCY_PARTICLE})
        self.particle_dashboard(gain=gain)
        if self.particle_gain.cleared:
            self.config.task_call('DailyQuest', force_call=False)
            self.config.task_call('BattlePass', force_call=False)
        if self.particle_amounts and particles_reached(self.particle_amounts, self.particle_caps,
                                                       self.particle_target, self.particle_chosen):
            self.config.task_delay(server_update=True)
        else:
            self.config.task_delay(minute=NEXT_RUN_MINUTES, server_update=True)
