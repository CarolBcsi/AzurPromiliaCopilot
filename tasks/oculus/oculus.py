"""
星律 offering: 织补星律 (explore_oculus).

The 星律 picked up in the world (星律·新芽山谷 100013, 星律·弗利斯城邦 100014, no other use) are submitted at a 星脉节点
of their region: in range of the node (6 m) the world HUD lists 织补星律, which opens a panel with the 星律 of that
region held (X46), 全部提交, and the levels (1阶段 0/3, 2阶段 0/4 ...), each paying 25 秘虹晶, materials and 5000-20000
尤尼 (explore_oculus: 10 levels for 56 星律 in 新芽山谷, 7 for 32 in 弗利斯城邦, 425 秘虹晶 and 215,000 尤尼 in all).
Live 12-16: 46 held on 弗利斯城邦 and 0/3 on its first level, never submitted.

Decision: a region is visited when its 星律 collected (the official 探索度 panel, ExplorePanelStore, read by
WorldExplore or here) are more than the ones it held at the last visit, until its levels are all paid. Nothing is
spent but the 星律 themselves, so the task is default-on and cheap: a day without a new 星律 costs no device time.

Follows tasks/shop/special.py (a world NPC: world_goto, then its interaction row opens a panel).
"""
from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.oculus.asset import OCULUS_ALL_DONE, OCULUS_CHECK, OCULUS_CLOSE, OCULUS_SUBMIT
from tasks.base.page import page_main, page_oculus
from tasks.explore.collectibles import OCULUS_LEVEL_COSTS
from tasks.map.interact import WorldInteract
from tasks.map.keywords import MapPlane, Teleport, WorldInteraction_10031
from tasks.map.world.world import World

# Close enough to the node: its interaction reaches 6 m, the node itself is a pillar in a basin
NODE_ARRIVE = 4.0


def parse_handled(text):
    """
    Args:
        text (str): Oculus.Handled, "100000:59;101000:46"

    Returns:
        dict[int, int]: Plane to the 星律 collected there at its last visit
    """
    out = {}
    for item in str(text or '').split(';'):
        plane, _, count = item.partition(':')
        if plane.isdigit() and count.isdigit():
            out[int(plane)] = int(count)
    return out


def dump_handled(handled):
    return ';'.join(f'{plane}:{count}' for plane, count in sorted(handled.items()))


def oculus_needed(plane):
    """
    Returns:
        int: 星律 that pay every level of the region of `plane`
    """
    return sum(OCULUS_LEVEL_COSTS.get(plane, ()))


def oculus_due(plane, collected, handled):
    """
    Args:
        plane (int):
        collected (int | None): 星律 collected on the plane, None if the panel was never read
        handled (dict[int, int]): Oculus.Handled

    Returns:
        bool: If the node of the plane is worth a visit
    """
    last = handled.get(plane)
    if last is not None and last >= oculus_needed(plane):
        return False
    if collected is None:
        return last is None
    return last is None or collected > last


class Oculus(WorldInteract, World):
    def oculus_collected(self, plane, read=True):
        """
        Args:
            plane (int):
            read (bool): Read the 探索度 panel of the plane if it was never read

        Returns:
            int | None: 星律 collected on the plane, the sum of the 星律 counters of its sub-regions
        """
        from tasks.explore.region_plan import ExplorePanelStore

        store = ExplorePanelStore.for_config(self.config)
        stats = store.plane_stats(plane) if store is not None else []
        if not stats and read:
            from tasks.explore.panel import audit_plane_explore_panel

            stats = audit_plane_explore_panel(self, plane)
        counts = [st.astraxiom[0] for st in stats if st.astraxiom is not None]
        return sum(counts) if counts else None

    def oculus_nodes(self, plane):
        """
        Returns:
            list[Teleport]: 星脉节点 of the plane, the nearest to the player first when she is on it
        """
        nodes = [t for t in Teleport.instances.values() if t.kind == 'star_node' and t.plane_id == plane]
        here = self.world_position()
        if here is not None and here[0].id == plane:
            x, z = here[1]
            nodes.sort(key=lambda t: (t.position[0] - x) ** 2 + (t.position[1] - z) ** 2)
        return nodes

    def oculus_open(self, plane):
        """
        Returns:
            bool | None: True if the panel is open, False if the node does not list 织补星律 (nothing of the region
                held), None if no node was reached

        Pages:
            in: Any
            out: page_oculus, or page_main
        """
        # A panel left open may be the one of the other region
        self.ui_ensure(page_main)
        for node in self.oculus_nodes(plane):
            logger.info(f'星律: to {node.cn}')
            # The node stands in a basin, a walk may stop short of NODE_ARRIVE and still be in range of its 6 m
            arrived = self.world_goto(plane, node.position, threshold=NODE_ARRIVE)
            if self.oculus_row_open():
                return True
            if arrived and node.landing:
                # The row may not show at the pillar (JP 12-18: 星の律動を繕う listed at the landing of 缘岩山地, half
                # way to the pillar of 狼嚎平原, at neither pillar): half way from the landing, then the landing
                (lx, lz), (px, pz) = node.landing, node.position
                for spot in (((lx + px) / 2, (lz + pz) / 2), (lx, lz)):
                    logger.info(f'星律: no row of {node.cn} here, look from {spot[0]:.1f}, {spot[1]:.1f}')
                    self.world_goto(plane, spot, threshold=1.5)
                    if self.oculus_row_open():
                        return True
            if not arrived:
                logger.warning(f'星律: {node.cn} not reached')
                continue
            # At the node without its row: nothing of this region is held
            logger.info(f'星律: no 织补星律 at {node.cn}, nothing to submit')
            return False
        return None

    def oculus_row_open(self):
        """
        Tap the row 织补星律 of the node in range until its panel shows.

        Returns:
            bool: If the panel is open, False if no row showed within 8 s
        """
        for _ in self.loop(timeout=8):
            if self.ui_page_appear(page_oculus):
                return True
            if not self.is_in_main():
                self.ui_additional()
                continue
            row = self.interact_row(WorldInteraction_10031)
            if row is not None:
                self.click_interval(row, interval=3)
        return False

    def oculus_submit(self, skip_first_screenshot=True):
        """
        全部提交: the 星律 held fill the levels and each level reached pays at once (live 12-17: 弗利斯城邦 46 held,
        the seven levels ticked, one 获得 for all of them, 14 left over and the button turned into
        本区域星律已全部收集).

        Returns:
            bool | None: If every level of the region is paid, None if neither 全部提交 was tapped nor
                本区域星律已全部收集 shows: what is held is not handed in

        Pages:
            in: page_oculus
            out: page_oculus
        """
        # The 获得 of the levels shows a moment after the button changed
        settle = Timer(2, count=4)
        submitted = False
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=30):
            if self.appear(OCULUS_CHECK) and not self.appear(OCULUS_SUBMIT):
                settle.start()
                if settle.reached():
                    break
            else:
                settle.clear()
            if self.appear_then_click(OCULUS_SUBMIT, interval=3):
                submitted = True
                continue
            if self.handle_reward():
                continue
        done = self.appear(OCULUS_ALL_DONE)
        logger.attr('OculusAllPaid', done)
        if not done and not submitted:
            logger.warning('星律: neither 全部提交 nor 本区域星律已全部收集 on the panel')
            return None
        return done

    def oculus_close(self, skip_first_screenshot=True):
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=20):
            if self.is_in_main():
                return True
            if self.appear_then_click(OCULUS_CLOSE, interval=3):
                continue
            if self.ui_additional():
                continue
        return False

    def oculus_region(self, plane):
        """
        Returns:
            bool | None: If every level of the region is paid, None if no node of the region was reached or nothing
                was handed in: another try next time

        Pages:
            in: Any
            out: page_main
        """
        name = MapPlane.find(plane).cn
        logger.hr(f'星律 {name}', level=1)
        opened = self.oculus_open(plane)
        if not opened:
            return opened
        done = self.oculus_submit()
        if done is not None:
            logger.info(f'星律 {name}: {"every level paid" if done else "submitted what was held"}')
        self.oculus_close()
        return done

    @alasio_task('Oculus')
    def run(self):
        handled = parse_handled(self.config.Oculus.Handled)
        for plane in OCULUS_LEVEL_COSTS:
            name = MapPlane.find(plane).cn
            if handled.get(plane, -1) >= oculus_needed(plane):
                logger.info(f'星律 {name}: every level is paid')
                continue
            collected = self.oculus_collected(plane)
            logger.info(f'星律 {name}: {collected} collected, {handled.get(plane)} at the last visit, '
                        f'{oculus_needed(plane)} pay every level')
            if not oculus_due(plane, collected, handled):
                continue
            done = self.oculus_region(plane)
            if done is None:
                continue
            handled[plane] = collected if collected is not None else 0
            if done:
                handled[plane] = max(handled[plane], oculus_needed(plane))
            self.config.Oculus.Handled = dump_handled(handled)
        self.config.task_delay(server_update=True)
