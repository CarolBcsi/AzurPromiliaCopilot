"""A start without a device: the player reads why, and a stop during it is a clean one"""
from types import SimpleNamespace

import pytest

from module.exception import EmulatorNotRunningError, EmulatorStartError, NeedPlayerError, TaskStop
from module.explain import LANGS, explain
from tests.scheduler import test_messages, test_pause

project = test_pause.project
sent = test_messages.sent
scheduler = test_messages.scheduler


@pytest.fixture
def lines(monkeypatch):
    out = []
    for level in ('critical', 'warning'):
        monkeypatch.setattr(f'module.main.logger.{level}', lambda line: out.append(str(line)))
    return out


def start(scheduler, error, run):
    def create_device():
        raise error

    del scheduler.__dict__['device']
    scheduler.create_device = create_device
    return run()


@pytest.mark.parametrize('error, key', [
    (NeedPlayerError('no_device'), 'no_device'),
    (EmulatorStartError('several_emulators'), 'several_emulators'),
    # What is said about a device that is lost later on promises another try
    (EmulatorNotRunningError('Unable to connect to 127.0.0.1:5555'), 'device_no_answer'),
])
def test_the_reason_is_told(scheduler, sent, lines, error, key):
    with pytest.raises(SystemExit) as e:
        start(scheduler, error, scheduler.run)
    assert e.value.code == 1
    (event, title, _), = sent
    reason = explain(key)
    assert (event, title) == ('stop', f'APC 停了：{reason.title()}')
    for lang in LANGS:
        assert f'Scheduler stopped [{lang}]: {reason.title(lang)} | {reason.cause(lang)} | {reason.step(lang)}' in lines


def test_a_tool_says_it_in_its_log(scheduler, sent, lines, monkeypatch):
    scheduler.config.single_task = False
    assert start(scheduler, EmulatorStartError('emulator_admin'), lambda: scheduler.run_task('Dungeon')) is False
    assert any(explain('emulator_admin').step() in line for line in lines)
    assert sent == []


@pytest.mark.parametrize('tool', [False, True])
def test_the_player_stops_apc_while_the_emulator_opens(scheduler, sent, tool):
    run = (lambda: scheduler.run_task('Dungeon')) if tool else scheduler.run
    with pytest.raises(SystemExit) as e:
        start(scheduler, TaskStop('stopping'), run)
    assert e.value.code == 0 and sent == []


def test_an_emulator_that_fails_later_on_is_waited_for(scheduler, sent):
    """Nobody stops: it is tried again, and the player may open it himself meanwhile"""
    scheduler.config.ErrorHandling = SimpleNamespace(OtherDeviceMinutes=30)
    for _ in range(5):
        scheduler._restart_failed('RestartDevice', EmulatorStartError('emulator_fails', 'in vain'), seconds=300)
    entry = scheduler.pause_record.get('RestartDevice')
    assert entry.reason == 'emulator_fails' and entry.failures == 5
    assert scheduler.waits[-1] >= 10
    (event, title, _), = sent
    assert event == 'pause' and explain('emulator_fails').title() in title
