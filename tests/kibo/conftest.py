import pytest


@pytest.fixture(autouse=True)
def kibo_box_of_a_catch(monkeypatch, kibo_box_file):
    """The catches of these tests have no config, see kibo_box_file"""
    from tasks.kibo.box_full import KiboBoxFull
    from tasks.kibo.catch import KiboCatchUI
    monkeypatch.setattr(KiboCatchUI, 'kibo_box_full_record', lambda self: KiboBoxFull(kibo_box_file))


@pytest.fixture(autouse=True)
def own_kibo_never_read(monkeypatch):
    from tasks.kibo import special_way
    monkeypatch.setattr(special_way, '_FOLLOWER_READ', [])
