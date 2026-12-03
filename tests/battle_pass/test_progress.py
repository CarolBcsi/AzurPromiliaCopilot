from alasio.testing.screenshot import image

from tasks.battle_pass.progress import BattlePassProgress


class TestTaskCards:
    @image('battle_pass/task_weekly_progress.webp')
    def test_progress(self, main: BattlePassProgress):
        # The weekly tab at its start: the cards still to do, with their progress
        cards = [(c.task.name, c.current, c.total, c.claimed) for c in main.battle_pass_task_cards('weekly')]
        assert cards[:2] == [('BattlePassTask_1001203', 0, 5, False), ('BattlePassTask_1001205', 2, 5, False)]
        assert len(cards) == 3

    @image('battle_pass/task_weekly_mid.webp')
    def test_claimed(self, main: BattlePassProgress):
        # Claimed cards have no progress, 已领取 under them; the cards cut at the edges are left out
        cards = {c.task.name: c for c in main.battle_pass_task_cards('weekly')}
        assert set(cards) == {'BattlePassTask_1001204', 'BattlePassTask_1001206'}
        assert cards['BattlePassTask_1001204'].claimed and cards['BattlePassTask_1001204'].done

    @image('battle_pass/task_weekly_claimed.webp')
    def test_special_kibo(self, main: BattlePassProgress):
        # 挑战或星结3只特异体奇波 claimed in a week without field fights: 危机讨伐 bosses count
        cards = {c.task.name: c for c in main.battle_pass_task_cards('weekly')}
        assert cards['BattlePassTask_1001211'].claimed
