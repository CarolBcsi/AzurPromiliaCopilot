"""
The login channel of the Bilibili cloud machines (`module/device/bili_cloud.py`): when a machine is given up, what the
player reads meanwhile (issue #71) and what the log keeps about each machine. No network, no account.
"""
import json
import time
from types import SimpleNamespace

import pytest

import module.device.bili_cloud as bili
from module.device.bili_cloud import BilibiliCloudDevice
from module.exception import CloudChannelError, GameMaintenanceError, OtherDeviceError
from module.explain import explain
from module.pause import reason_of

CID = '1234509876'
TOKEN = 'secret-access-token'


@pytest.fixture
def device():
    dev = BilibiliCloudDevice.__new__(BilibiliCloudDevice)
    dev.config = SimpleNamespace(config_name='template')
    dev._cid = CID
    dev._bili_mid = '445566'
    dev._bili_access_key = TOKEN
    dev._bili_buvid = 'XY00'
    dev._last_app_mid = 0
    dev._terminated_reason = ''
    dev._reset_cloud_sso_state()
    return dev


@pytest.fixture
def lines(monkeypatch):
    """(level, text) of every line of the log"""
    out = []
    for level in ('info', 'warning', 'error', 'critical'):
        monkeypatch.setattr(bili.logger, level, lambda text, *_, level=level: out.append((level, str(text))))
    return out


def seen(device, bind=0., bind2=0., init=0., token=0.):
    """Seconds after the picture (at 100) of what a machine did, 0 for what it did not do"""
    device._cloud_sdk_bind_count = bool(bind) + bool(bind2)
    device._cloud_sdk_first_bind_ts = bind and 100 + bind
    device._cloud_sdk_second_bind_ts = bind2 and 100 + bind2
    device._cloud_sdk_first_init_ts = init and 100 + init
    device._cloud_login_ts = token and 100 + token


def given_up_at(device):
    """Seconds after the picture when the machine is given up"""
    for step in range(1000):
        if device._cloud_sso_dead(100 + step / 10, 100):
            return step / 10


class TestGivenUp:
    def test_the_machine_of_issue_71(self, device):
        # picture 41.557, bind 55.300, init 56.163, token 56.241, given up at 58.332
        seen(device, bind=13.743, init=14.606, token=14.684)
        assert given_up_at(device) == pytest.approx(15.7, abs=0.05)
        assert device._cloud_sso_dead(115.7, 100).startswith('token_unanswered')

    def test_one_bind_and_nothing_else(self, device):
        seen(device, bind=13.7)
        # five times the longest gap to the second bind is not over yet after a second
        assert device._cloud_sso_dead(100 + 13.7 + 1.0, 100) == ''
        assert given_up_at(device) == pytest.approx(15.2, abs=0.11)

    def test_a_healthy_machine_on_a_slow_connection_is_kept(self, device):
        seen(device, bind=13.7, bind2=14.118, init=14.2, token=14.3)
        # confirmed after 0.14 s at the longest, 4 s are a very slow line and no dead machine
        assert device._cloud_sso_dead(100 + 18.3, 100) == ''
        assert device._cloud_sso_dead(100 + 19.3, 100).startswith('bound_twice')

    def test_init_without_a_question_for_the_token(self, device):
        seen(device, bind=13.7, init=14.5)
        assert given_up_at(device) == pytest.approx(16.5, abs=0.11)

    def test_no_bind_at_all(self, device):
        assert given_up_at(device) == 35.0


class TestStart:
    @pytest.fixture
    def closed(self):
        """Reasons of the closed sessions"""
        return []

    @pytest.fixture
    def start(self, device, monkeypatch, closed):
        """
        app_start() on machines that log in (True) or not (False), bind twice without an answer (2) or are ended by
        the platform (its message), and the pauses between them
        """
        pauses = []

        def next_machine(*args):
            device._terminated_reason = ''
            device._reset_cloud_sso_state()

        def run(*healthy):
            machines = iter(healthy)

            def wait_for_login():
                machine = next(machines)
                if isinstance(machine, str):
                    device._terminated_reason = machine
                    return False, f'terminated: {machine}'
                device._cloud_sdk_bind_count = 2 if machine == 2 else 1
                return (True, 'confirmed') if machine is True else (False, 'dead')

            monkeypatch.setattr(bili, 'load_bili_token', lambda name: {'mid': '1', 'access_token': TOKEN})
            monkeypatch.setattr(bili, 'sync_bili_session_meta', lambda *args, **kwargs: {})
            monkeypatch.setattr(bili.BiliCloudApiClient, 'get_balance', lambda api: {})
            device.app_is_running = lambda: False
            device.stuck_record_clear = device.click_record_clear = lambda: None
            device._app_start_once = next_machine
            device._close_session = lambda reason='': closed.append(reason)
            device._sleep_interruptible = pauses.append
            device._wait_for_cloud_sso = wait_for_login
            device.app_start()
            return pauses

        return run

    def test_the_player_reads_that_it_goes_on(self, start, lines):
        assert len(start(False, False, True)) == 2
        # Yellow lines were taken for an error
        assert {level for level, _ in lines} == {'info'}
        told = [text for _, text in lines if '云端机器' in text]
        assert len(told) == 4
        assert '通常要换几台' in told[0] and '不用停止' in told[0]
        for number, text in enumerate(told[1:3], 1):
            assert f'第 {number} 台' in text and '最多试 25 台' in text
            assert '不是出错' in text and '自己继续' in text and '不用停止' in text
        assert '第 3 台云端机器可以登录' in told[3]
        # The technical values have a line of their own, readable without Chinese
        english = [text for _, text in lines if text.startswith('Cloud machine')]
        assert [text.split(':')[0] for text in english] == [
            'Cloud machine 1/25 can not log in, this is common, trying the next one',
            'Cloud machine 2/25 can not log in, this is common, trying the next one',
            'Cloud machine 3/25 logs in']

    def test_none_of_them_logs_in(self, start, lines):
        with pytest.raises(CloudChannelError) as e:
            start(*[False] * 25)
        assert not any('换下一台' in text for _, text in lines[-2:])
        assert reason_of(e.value) == 'cloud_channel'
        reason = explain(e.value)
        assert 'B 站云游戏' in reason.title() and '不用处理' in reason.step()
        assert 'Bilibili' in reason.title('en-US') and 'Nothing to do' in reason.step('en-US')

    @pytest.mark.parametrize('message,error', [
        ('您的账号已在其他设备上登录', OtherDeviceError),
        ('服务器维护中', GameMaintenanceError),
    ])
    def test_not_a_matter_of_the_machine(self, start, closed, lines, message, error):
        """The player on the phone: the next machine would throw them out again"""
        with pytest.raises(error):
            start(False, message, True)
        assert closed == ['SSO_CHANNEL_UNHEALTHY', 'START_FAILED']
        assert not any('第 2 台' in text for _, text in lines)

    @pytest.mark.parametrize('machine,chinese,english', [
        ('access ws closed', '断开了', 'was closed by the platform'),
        (2, '没有回应登录', 'did not answer the login'),
    ])
    def test_rare_cases_are_not_called_common(self, start, lines, machine, chinese, english):
        assert len(start(machine, True)) == 1
        told = next(text for _, text in lines if '第 1 台' in text)
        assert chinese in told and '自己继续' in told and '很常见' not in told
        technical = next(text for _, text in lines if text.startswith('Cloud machine 1/25'))
        assert english in technical and 'common' not in technical


class FakeWS:
    """The access websocket: messages of a machine in their order, and what APC sent"""
    peer = '192.0.2.7'

    def __init__(self, device, messages):
        self.device = device
        self.messages = list(messages)
        self.sent = []

    is_open = True

    def send_text(self, text):
        self.sent.append(json.loads(text))

    def recv_text(self, timeout=2.0):
        if not self.messages:
            self.device._stop_event.set()
            return ''
        message = self.messages.pop(0)
        return json.dumps(message(self) if callable(message) else message)


def game(mid, kind):
    return {'from': f'm_{CID}', 'to': CID, 'mid': mid, 'type': 1, 'ack': 0, 'payload': json.dumps({'type': kind})}


def ack_of_rsa_key(sender):
    def message(ws):
        key = next(m for m in ws.sent if '"rsa_key"' in m['payload'])
        return {'from': sender, 'to': CID, 'mid': key['mid'], 'type': 1, 'ack': 1, 'payload': key['payload']}
    return message


BIND = {'status': 'MSG_SDK_WS_CONNECTED_BIND', 'from': f'm_{CID}', 'to': CID, 'uid': '445566'}


class TestFacts:
    def talk(self, device, *messages):
        import threading
        device._stop_event = threading.Event()
        device._stream_ready_event = threading.Event()
        device._access_ws = ws = FakeWS(device, messages)
        device._access_server = ws.peer
        device._stream_live_ts = time.monotonic()
        device._access_ws_loop()
        return ws

    def test_a_healthy_machine(self, device, lines):
        self.talk(device, BIND, BIND, game('1', 'init'), ack_of_rsa_key(f'm_{CID}'), game('2', 'initLogin'),
                  game('3', 'login'))
        assert device._cloud_sso_confirmed
        facts = device._cloud_sso_facts()
        assert 'server=192.0.2.7' in facts and 'binds=2' in facts and 'rsa_key ack from=game' in facts
        assert '-' not in facts.replace('192.0.2.7', '')

    def test_a_dead_machine_whose_server_answers_for_the_game(self, device, lines):
        self.talk(device, BIND, game('1', 'init'), ack_of_rsa_key('gateway'), game('2', 'initLogin'),
                  game('3', 'init'))
        facts = device._cloud_sso_facts()
        assert 'binds=1' in facts and 'bind>bind2=-' in facts and 'token>answer=-' in facts
        assert 'rsa_key ack from=other' in facts and 'init>token=0.0' in facts

    def test_a_status_of_another_form(self, device, lines):
        """It is only named in the log, the messages after it still count"""
        self.talk(device, BIND, BIND, {'status': {'code': 1}}, {'status': {'code': 1}}, game('1', 'init'),
                  game('2', 'initLogin'), game('3', 'login'))
        assert device._cloud_sso_confirmed
        assert len([text for _, text in lines if 'access status' in text and 'code' in text]) == 1

    def test_nothing_private_in_the_log(self, device, lines):
        self.talk(device, BIND, {'status': 'MSG_SOMETHING_NEW', 'uid': '445566'}, {'status': 'MSG_SOMETHING_NEW'},
                  game('1', 'init'), ack_of_rsa_key(CID), game('2', 'initLogin'), game('3', 'login'))
        text = '\n'.join(text for _, text in lines) + device._cloud_sso_facts()
        assert 'from game to apc' in text and 'rsa_key ack from=apc' in text
        assert text.count('MSG_SOMETHING_NEW') == 1
        for private in (CID, TOKEN, '445566', device._cloud_aes_key):
            assert private not in text


@pytest.mark.parametrize('old', [True, False])
def test_the_last_connection_does_not_end_the_next_session(device, lines, old):
    import threading
    device._stop_event = threading.Event()
    device._stream_ready_event = threading.Event()
    ws = FakeWS(device, [])

    def closed(timeout=2.0):
        if old:
            # closed by the change of the machine, whose new connection is there already
            device._access_ws = FakeWS(device, [])
        return None

    ws.recv_text = closed
    device._access_ws = ws
    device._access_ws_loop()
    assert bool(device._terminated_reason) is not old
    assert device._stream_ready_event.is_set() is not old
