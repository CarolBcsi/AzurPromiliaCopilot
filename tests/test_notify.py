from types import SimpleNamespace

import module.notify as notify_mod
from module.notify import notify_shiny, reset_shiny_notify_cache


def test_notify_shiny_formats_dedups_and_respects_ttl(monkeypatch):
    reset_shiny_notify_cache()
    sent = []

    def fake_handle(cfg, **kwargs):
        sent.append((cfg, kwargs))
        return True

    monkeypatch.setattr(notify_mod, 'handle_notify', fake_handle)
    cfg = SimpleNamespace(
        config_name='apc',
        Error=SimpleNamespace(OnePushConfig='provider: bark\nkey: secret'),
    )

    # 1. First sighting sends immediately with rich Chinese title, location, action and screenshot
    ok = notify_shiny(
        cfg,
        label='异色森彩灵蝶',
        plane='新芽山谷',
        position=(-301.2, 24.4),
        action='已零攻击立刻撤退保护，等待你上线收服',
        screenshot='log/bug/shiny_boss_1.png',
        now=1000.0,
    )
    assert ok is True
    assert len(sent) == 1
    assert '异色森彩灵蝶' in sent[0][1]['title']
    assert '新芽山谷' in sent[0][1]['title']
    assert '(-301, 24)' in sent[0][1]['content']
    assert 'log/bug/shiny_boss_1.png' in sent[0][1]['content']

    # 2. Same shiny within 35 m & 12 h is deduplicated (no phone spam)
    ok2 = notify_shiny(
        cfg,
        label='异色森彩灵蝶',
        plane='新芽山谷',
        position=(-295.0, 30.0),
        now=1600.0,
    )
    assert ok2 is False
    assert len(sent) == 1

    # 3. Different location (> 35 m away) sends a new alert
    ok3 = notify_shiny(
        cfg,
        label='异色森彩灵蝶',
        plane='新芽山谷',
        position=(-100.0, 200.0),
        now=1700.0,
    )
    assert ok3 is True
    assert len(sent) == 2

    # 4. After 12 h TTL expires, original spot alerts again
    ok4 = notify_shiny(
        cfg,
        label='异色森彩灵蝶',
        plane='新芽山谷',
        position=(-301.0, 24.0),
        now=1000.0 + notify_mod.SHINY_NOTIFY_TTL + 10.0,
    )
    assert ok4 is True
    assert len(sent) == 3

    # 5. Missing / empty OnePushConfig silently no-ops
    empty_cfg = SimpleNamespace(config_name='apc', Error=SimpleNamespace(OnePushConfig=''))
    assert notify_shiny(empty_cfg, label='异色奇波', plane='新芽山谷', now=2000.0) is False
    assert len(sent) == 3

    # 6. Provider exceptions never crash the calling task
    def boom(cfg, **kwargs):
        raise RuntimeError('network down')

    monkeypatch.setattr(notify_mod, 'handle_notify', boom)
    assert notify_shiny(cfg, label='珍迹奇波', plane='弗利斯城邦', position=(10.0, 20.0), now=3000.0) is False
    reset_shiny_notify_cache()


def test_field_combat_notify_shiny_boss_helper(monkeypatch):
    from tasks.combat.field import FieldCombat

    reset_shiny_notify_cache()
    sent = []
    monkeypatch.setattr(notify_mod, 'handle_notify', lambda cfg, **kw: sent.append(kw) or True)

    fake = SimpleNamespace(
        config=SimpleNamespace(
            config_name='apc',
            Error=SimpleNamespace(OnePushConfig='provider: bark\nkey: test'),
        ),
        minimap=SimpleNamespace(plane=100000, position=(-301.2, 24.4)),
    )
    ok = FieldCombat._notify_shiny_boss(fake, '异色森彩灵蝶', shot='log/bug/shiny.png', shiny_action='abort')
    assert ok is True
    assert len(sent) == 1
    assert '异色森彩灵蝶' in sent[0]['title']
    assert '新芽山谷' in sent[0]['title']
    assert '撤退保护' in sent[0]['content']
    assert 'log/bug/shiny.png' in sent[0]['content']
    reset_shiny_notify_cache()
