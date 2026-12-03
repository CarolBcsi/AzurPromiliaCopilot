from alasio.testing.screenshot import image

from tasks.kibo.catch import KiboCatchUI
from tasks.kibo.radar import radar_heads, radar_kibo

# The landing of 狼嚎平原·星脉节点, the player stands there after the teleport
WOLF_LANDING = (-220.018, -611.864)


class TestRadar:
    @image('kibo/radar_two.webp')
    def test_two(self, main: KiboCatchUI):
        # Two kibo near the landing of 狼嚎平原, one of them half under the arrow
        heads = radar_heads(main.device.image)
        assert [(round(dx), round(dy)) for dx, dy, _ in heads] == [(5, 12), (-14, 7)]
        kibo = radar_kibo(main.device.image, plane=100000, position=(-218.5, -611.9))
        assert [round(k.distance) for k in kibo] == [9, 11]
        # south-south-east and west-south-west of the player
        assert [round(k.bearing / 10) * 10 for k in kibo] == [160, 240]
        assert all(k.position is not None for k in kibo)

    @image('kibo/radar_far.webp')
    def test_far(self, main: KiboCatchUI):
        # One kibo 20 m south of the landing, the towers and NPC portraits of the minimap are no kibo
        kibo = radar_kibo(main.device.image, plane=100000, position=WOLF_LANDING)
        assert len(kibo) == 1
        assert 19 <= kibo[0].distance <= 21
        assert 150 <= kibo[0].bearing <= 165
        x, z = kibo[0].position
        assert abs(x - -212) < 1.5 and abs(z - -630) < 1.5

    @image('kibo/radar_far.webp')
    def test_directions_without_position(self, main: KiboCatchUI):
        kibo = radar_kibo(main.device.image, plane=100000)
        assert len(kibo) == 1 and kibo[0].position is None
        assert 19 <= kibo[0].distance <= 21

    @image('kibo/radar_village.webp')
    def test_village(self, main: KiboCatchUI):
        # 夏露露村: no wild kibo, the kibo marker there is a quest mark
        assert radar_heads(main.device.image) == []

    @image('kibo/starlink_day.webp')
    def test_starlink(self, main: KiboCatchUI):
        # Star-link mode has no minimap
        assert radar_heads(main.device.image) == []
