from tasks.map.keywords import SceneDoor, ScenePoint


class TestSceneDoors:
    def test_house_door(self):
        # 弗利斯领主家 (263000) has one door, in 弗利斯城邦
        doors = SceneDoor.into(263000)
        assert [d.object for d in doors] == [600877]
        door = doors[0]
        assert door.cn == '弗利斯领主家' and door.plane_id == 101000 and door.action == '传送'
        assert door.position == (188.045, 622.635) and door.target == 26301
        assert door.landing == (119.9, 123.539) and door.target_point.plane_id == 263000
        # Its exit leads back to 弗利斯城邦
        assert [d.arrival_plane_id for d in SceneDoor.out_of(263000)] == [101000]

    def test_other_rooms(self):
        # 拍卖行, 对战场馆, the airship's 船长室 and 货仓: a door in and a door out each
        for plane in (268000, 269000, 270000, 271000):
            assert [d.plane_id for d in SceneDoor.into(plane)] == [101000], plane
            assert [d.arrival_plane_id for d in SceneDoor.out_of(plane)] == [101000], plane

    def test_quest_transfers(self):
        # The quest moves the player inside the house and back out next to its door
        inside = ScenePoint.find(1013904)
        assert (inside.scene, inside.plane_id, inside.position) == (263, 263000, (119.9, 86.32))
        outside = ScenePoint.find(1013905)
        assert (outside.scene, outside.plane_id) == (101, 101000)
        assert ScenePoint.find(26301).plane_id == 263000
