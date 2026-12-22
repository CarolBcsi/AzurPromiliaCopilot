import json
from pathlib import Path
from types import SimpleNamespace

from module.notify import reset_shiny_notify_cache
from tasks.freebies.pami import (
    PAMI_TAB_BADGE_AREAS,
    builtin_special_pami_letters,
    classify_pami_letter,
    load_pami_letters,
    pami_tab_has_badge,
    process_pami_letter,
)
from tasks.freebies.trial import (
    TRIAL_STATUS_AVAILABLE,
    TRIAL_STATUS_CLAIMABLE,
    TRIAL_STATUS_CLAIMED,
    TRIAL_STATUS_EXPIRED,
    HeroTrialReward,
    HeroTrialTracker,
    is_hero_trial_tab,
    load_hero_trial_catalog,
    parse_reward_string,
    parse_trial_status_text,
)


class TestPamiLetterClassifier:
    def test_builtin_distilled_letters(self):
        specs = builtin_special_pami_letters()
        sightings = [s for s in specs.values() if s.kind == 'shiny_sighting']
        caught = [s for s in specs.values() if s.kind == 'shiny_caught']
        expired = [s for s in specs.values() if s.kind == 'shiny_expired']
        assert len(sightings) == 5
        assert len(caught) == 5
        assert len(expired) == 5
        assert specs[20101].variant == '异色'
        assert specs[20103].variant == '闪光异色'
        assert specs[20105].variant == '闪光星彩'

    def test_load_pami_letters_from_json(self, tmp_path: Path):
        plist = {
            'texts': {'zh-CN': {'1': '「星彩奇波」出没中！', '2': '寻常一日'}},
            'rows': [
                {'id': 20104, 'groupId': 201, 'type': 4, 'param': '4', 'disappear': 86400, 'title': '1'},
                {'id': 11383, 'groupId': 113, 'type': 2, 'param': '', 'disappear': 0, 'title': '2'},
            ],
        }
        ptext = {'rows': [{'id': 1138301, 'letterId': 11383, 'reward': '10#2#500'}]}
        p1 = tmp_path / 'pami_letter_list.json'
        p2 = tmp_path / 'pami_letter_text.json'
        p1.write_text(json.dumps(plist), encoding='utf-8')
        p2.write_text(json.dumps(ptext), encoding='utf-8')

        loaded = load_pami_letters(p1, p2)
        assert loaded[20104].kind == 'shiny_sighting'
        assert loaded[20104].variant == '星彩'
        assert loaded[11383].kind == 'reward'
        assert loaded[11383].has_reward is True

    def test_shiny_sighting_extracts_plane_species_and_fires_notify_shiny(self, monkeypatch):
        reset_shiny_notify_cache()
        alerts = []

        def fake_handle_notify(cfg, **kw):
            alerts.append((cfg, kw))
            return True

        monkeypatch.setattr('module.notify.handle_notify', fake_handle_notify)
        cfg = SimpleNamespace(
            config_name='apc',
            Error=SimpleNamespace(OnePushConfig='provider: bark\nkey: shiny_test'),
        )

        body = (
            '请星临者注意！\n'
            '在新芽山谷出现了闪光星彩森彩灵蝶的目击情报呱！有空的话，可以去找找看！\n'
            '这么珍稀的奇波在明天04:00以后就没有了呱！'
        )
        res = classify_pami_letter('「闪光星彩奇波」出没中！', body, config=cfg, now=1000.0)
        assert res.kind == 'shiny_sighting'
        assert res.is_shiny_sighting is True
        assert res.should_claim_reward is False
        assert res.variant == '闪光星彩'
        assert res.plane == '新芽山谷'
        assert res.species == '森彩灵蝶'
        assert res.expires_at == '明天04:00'
        assert res.letter_id == 20105
        assert res.notified is True
        assert len(alerts) == 1
        assert '闪光星彩森彩灵蝶' in alerts[0][1]['title']
        assert '新芽山谷' in alerts[0][1]['content']

    def test_caught_expired_and_normal_chat_never_false_alert(self, monkeypatch):
        calls = []
        monkeypatch.setattr('module.notify.notify_shiny', lambda *a, **kw: calls.append(kw) or True)
        cfg = 'provider: bark\nkey: k'

        # Post-catch congrats
        caught = classify_pami_letter(
            '恭喜星临者呱！',
            '恭喜星临者呱！异色迅狼可是很稀有的呱！没想到星临者居然真的能和它星结！',
            config=cfg,
        )
        assert caught.kind == 'shiny_caught'
        assert caught.is_shiny_sighting is False
        assert caught.species == '迅狼'

        # Missed / disappeared
        expired = classify_pami_letter(
            '「异色奇波」消失了呱！',
            '呱！星临者错过了异色迅狼吗？太可惜了呱！',
            config=cfg,
        )
        assert expired.kind == 'shiny_expired'
        assert expired.is_shiny_sighting is False

        # Normal companion chat mentioning 奇波 and 特别
        chat = classify_pami_letter(
            '寻常一日',
            '我曾习惯于在第一缕阳光的陪伴下醒来、和奇波们一同漫步，这是一段特别的回忆。',
            config=cfg,
        )
        assert chat.kind == 'chat'
        assert chat.is_shiny_sighting is False
        assert not calls

    def test_process_pami_letter_claims_normal_reward_and_skips_claim_on_shiny(self, monkeypatch):
        monkeypatch.setattr('module.notify.notify_shiny', lambda *a, **kw: True)
        claimed_calls = []

        # Normal reward attachment
        res_rew, claimed = process_pami_letter(
            '送你的礼物',
            '这是我随信附上的小礼物，请记得领取附件！',
            config='provider: bark\nkey: k',
            has_reward=True,
            claim_fn=lambda: claimed_calls.append('claimed') or True,
        )
        assert res_rew.kind == 'reward'
        assert res_rew.should_claim_reward is True
        assert claimed is True
        assert claimed_calls == ['claimed']

        # Active shiny sighting never clicks claim blindly
        res_sh, claimed2 = process_pami_letter(
            '「异色奇波」出没中！',
            '请星临者注意！在迷迹森林出现了异色菜鸡的目击情报呱！',
            config='provider: bark\nkey: k',
            claim_fn=lambda: claimed_calls.append('bad') or True,
        )
        assert res_sh.is_shiny_sighting is True
        assert claimed2 is False
        assert claimed_calls == ['claimed']

    def test_pami_tab_badge_detector(self):
        import numpy as np

        dark = np.full((720, 1280, 3), 40, dtype=np.uint8)
        assert not pami_tab_has_badge(dark, 'social')
        assert not pami_tab_has_badge(dark, 'companion')
        assert not pami_tab_has_badge(dark, 'unknown')

        lit = dark.copy()
        x1, y1, x2, y2 = PAMI_TAB_BADGE_AREAS['social']
        lit[y1 + 5:y1 + 18, x1 + 5:x1 + 18] = (235, 70, 65)
        assert pami_tab_has_badge(lit, 'social')
        assert not pami_tab_has_badge(lit, 'companion')


class TestHeroTrialTracker:
    def test_distilled_catalog_and_reward_parsing(self):
        entries = load_hero_trial_catalog()
        ge_entries = [e for e in entries if e.source_table == 'game_events_hero_trial']
        eh_entries = [e for e in entries if e.source_table == 'event_herotrial']
        assert len(ge_entries) == 3
        assert {e.hero_name for e in ge_entries} == {'涂山小玉', '枫糖', '艾妮丝'}
        assert len(eh_entries) == 8
        assert parse_reward_string('10#1#20|3#400001#2|10#2#2000') == (
            ('currency', 1, 20),
            ('common_item', 400001, 2),
            ('currency', 2, 2000),
        )

    def test_tracker_lifecycle_persistence_and_ocr_sync(self, tmp_path, monkeypatch):
        from alasio.ext.path import PathStr

        monkeypatch.setattr('module.config.config_file.env.PROJECT_ROOT', PathStr(str(tmp_path)))
        (tmp_path / 'config').mkdir()

        tracker = HeroTrialTracker()
        tracker.sync_catalog(active_event_ids=[110001], now=100)
        assert len(tracker.states) == 3
        assert len(tracker.available_trials()) == 3

        # Mark 涂山小玉 completed -> claimable, then claimed
        tracker.mark_completed('ge:110001:101010', now=110)
        assert [s.hero_name for s in tracker.claimable_trials()] == ['涂山小玉']
        tracker.mark_claimed('ge:110001:101010', now=120)
        assert [s.hero_name for s in tracker.claimed_trials()] == ['涂山小玉']

        # Re-syncing catalog preserves already-claimed state; stale UI text cannot regress claimed
        tracker.sync_catalog(active_event_ids=[110001], now=130)
        tracker.update_from_ui('涂山小玉', '前往试玩', now=135)
        assert tracker.get('ge:110001:101010').status == TRIAL_STATUS_CLAIMED

        # OCR token sweep updates 枫糖 -> claimable, 艾妮丝 -> available
        mixin = HeroTrialReward.__new__(HeroTrialReward)
        mixin.trial_scan_ocr_texts(['星芒预演', '枫糖', '领取', '艾妮丝', '前往'], tracker=tracker, now=140)
        assert tracker.get('ge:110001:199008').status == TRIAL_STATUS_CLAIMABLE
        assert tracker.get('ge:110001:112002').status == TRIAL_STATUS_AVAILABLE

        # Persist and reload via ConfigFile
        tracker.save('unit_trial')
        reloaded = HeroTrialTracker.load('unit_trial')
        assert reloaded.summary()['claimed'] == 1
        assert reloaded.summary()['claimable'] == 1
        assert reloaded.summary()['available'] == 1

        # Expiring old event preserves claimed status and expires unclaimed ones
        reloaded.sync_catalog(active_event_ids=[999999], expire_missing=True, now=200)
        assert reloaded.get('ge:110001:101010').status == TRIAL_STATUS_CLAIMED
        assert reloaded.get('ge:110001:112002').status == TRIAL_STATUS_EXPIRED

    def test_tab_and_status_helpers(self):
        assert is_hero_trial_tab('星芒预演') is True
        assert is_hero_trial_tab('角色试用') is True
        assert is_hero_trial_tab('奇波侦查队') is False
        assert parse_trial_status_text('领取') == TRIAL_STATUS_CLAIMABLE
        assert parse_trial_status_text('已领取') == TRIAL_STATUS_CLAIMED
        assert parse_trial_status_text('前往') == TRIAL_STATUS_AVAILABLE

    def test_trial_status_jp(self):
        assert parse_trial_status_text('受け取る') == TRIAL_STATUS_CLAIMABLE
        assert parse_trial_status_text('報酬を受け取る') == TRIAL_STATUS_CLAIMABLE
        assert parse_trial_status_text('受取済み') == TRIAL_STATUS_CLAIMED
        assert parse_trial_status_text('クリア済み') == TRIAL_STATUS_CLAIMED
        assert parse_trial_status_text('チャレンジ開始') == TRIAL_STATUS_AVAILABLE
        assert parse_trial_status_text('終了済み') == TRIAL_STATUS_EXPIRED
