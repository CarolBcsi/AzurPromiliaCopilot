"""
The direct login channel of the Bilibili cloud machines beside the Access WS (`module/device/bili_cloud.py`): when it is
used, and that a machine that logs in over the Access WS still does when the direct one is silent. The working order is
the one of a player's log (issue #96, 12-29, 0.4.69), a silent direct channel was not seen yet. No network, no account.
"""
import json
import threading
from types import SimpleNamespace

import pytest

import module.device.bili_cloud as bili
from module.device.bili_cloud import BilibiliCloudDevice
from module.exception import CloudChannelError, GameMaintenanceError, GameNotRunningError, session_terminated

CID = '1234509876'
TOKEN = 'secret-access-token'
SCREEN = 'wss://machine.invalid/screen?stoken=signed'
BIND = {'status': 'MSG_SDK_WS_CONNECTED_BIND', 'from': f'm_{CID}', 'to': CID}
ACTIVE = {'hm_sys_config_channelType_ability': 1}
NOT_ACTIVE = {'hm_sys_config_channelType_ability': 0}


def game(kind, mid):
    return {'from': f'm_{CID}', 'to': CID, 'mid': str(mid), 'type': 1, 'ack': 0, 'payload': json.dumps({'type': kind})}


class Socket:
    """
    Args:
        acks (bool): What APC sends is acknowledged
        answers (bool): The token reaches the game, it confirms the login
    """
    peer = '10.0.0.8'

    def __init__(self, machine, name, acks=True, answers=True):
        self.machine, self.name, self.acks, self.answers = machine, name, acks, answers
        self.is_open, self.queue = True, []

    def send_text(self, text):
        message = json.loads(text)
        if 'payload' not in message or message['ack']:
            return
        kind, now = json.loads(message['payload'])['type'], self.machine.now
        self.machine.sent.append((round(now, 1), self.name, kind, message['mid']))
        self.machine.texts.setdefault(message['mid'], set()).add(text)
        if self.acks:
            self.machine.events.append((now, self.name, {'mid': message['mid'], 'type': 1, 'ack': 1, 'payload': ''}))
        if self.answers and kind == 'login':
            self.machine.events.append((now + 0.1, self.name, game('login', f'c{len(self.machine.sent)}')))

    def send_ping(self):
        pass

    def close(self):
        self.is_open = False

    def recv_text(self, timeout=2.0):
        if self.queue:
            return json.dumps(self.queue.pop(0))
        self.machine.dev._stop_event.set()
        return ''


class Machine:
    """A cloud machine with both channels and the real loops, step by step on one clock. The picture came at 100"""

    def __init__(self, dev, monkeypatch, access=None, direct=None):
        self.dev, self.now, self.events, self.sent, self.texts = dev, 100.0, [], [], {}
        monkeypatch.setattr(bili, 'time', SimpleNamespace(monotonic=lambda: self.now, time=lambda: self.now))
        self.access = dev._access_ws = Socket(self, 'access', **(access or {}))
        self.direct = dev._transfer_ws = Socket(self, 'direct', **(direct or {}))
        dev._stream_live_ts = self.now

    def says(self, second, channel, *messages):
        self.events += [(100 + second, channel, message) for message in messages]

    def step(self):
        due = [event for event in self.events if event[0] <= self.now + 0.01]
        self.events = [event for event in self.events if event not in due]
        for _, name, message in due:
            sock = getattr(self, name)
            sock.queue = [message]
            self.dev._stop_event.clear()
            self.dev._access_ws_loop() if name == 'access' else self.dev._transfer_ws_loop(sock)
        self.dev._stop_event.clear()
        self.dev._flush_cloud_sdk_timers()
        self.now = round(self.now + 0.1, 1)

    def run(self, seconds=60):
        """
        Returns:
            str: 'in', why the machine is given up, or '' after so many seconds
        """
        for _ in range(int(seconds * 10)):
            self.step()
            if self.dev._cloud_sso_confirmed:
                return 'in'
            reason = self.dev._cloud_sso_dead(self.now, 100.0)
            if reason:
                return reason
        return ''

    def over(self, name):
        return [kind for _, channel, kind, _ in self.sent if channel == name]


@pytest.fixture
def lines(monkeypatch):
    out = []
    for level in ('info', 'warning', 'error'):
        monkeypatch.setattr(bili.logger, level, lambda text, *_: out.append(str(text)))
    return out


@pytest.fixture
def device():
    dev = BilibiliCloudDevice.__new__(BilibiliCloudDevice)
    dev.config = SimpleNamespace(config_name='template')
    dev._cid, dev._bili_mid, dev._bili_access_key, dev._bili_buvid = CID, '445566', TOKEN, 'XY00'
    dev._last_app_mid, dev._terminated_reason = 0, ''
    dev._stop_event, dev._stream_ready_event = threading.Event(), threading.Event()
    dev._session_lock, dev._running = threading.Lock(), True
    dev._access_ws = dev._transfer_ws = dev._rtmp = None
    dev._video_url = dev._input_url = dev._screen_url = ''
    dev._reset_cloud_sso_state()
    return dev


@pytest.fixture
def machine(device, monkeypatch, lines):
    return lambda **kwargs: Machine(device, monkeypatch, **kwargs)


class TestActive:
    """Negotiated, active, answered: the way a login worked in 0.4.69. Nothing here may change"""

    @pytest.mark.parametrize('binds', [1, 2])
    @pytest.mark.parametrize('asks', ['access', 'direct'])
    @pytest.mark.parametrize('negotiated', [ACTIVE, {'hm_sys_config_notify': 'connected', 'cli': 's_1'}])
    def test_the_login_goes_over_it_alone(self, machine, binds, asks, negotiated):
        cloud = machine(access={'acks': False, 'answers': False})
        cloud.says(0.2, 'direct', negotiated)
        cloud.says(5, 'access', BIND)
        cloud.says(5.4, 'access', *[BIND] * (binds - 1))
        cloud.says(5.9, asks, game('init', 1), game('initLogin', 2))
        assert cloud.run() == 'in'
        assert [(name, kind) for _, name, kind, _ in cloud.sent] == [('direct', 'rsa_key'), ('direct', 'login')]
        assert cloud.now < 106.5
        cloud.run(10)
        assert len(cloud.sent) == 2

    @pytest.mark.parametrize('up, down', [
        ({'hm_sys_config_notify': 'connected', 'cli': 's_1'}, {'hm_sys_config_notify': 'disconnected', 'cli': 's_1'}),
        (ACTIVE, {'hm_sys_config_notify': 'disconnected'})])
    def test_the_log_of_the_first_player(self, machine, device, lines, up, down):
        """
        Active 16.3 s after the picture, init, key, ack, initLogin, token, confirmed, and only then the first bind on
        the Access WS. The direct channel closes and opens with the game: the same once more after the update restart.
        """
        cloud = machine(access={'acks': False, 'answers': False})
        cloud.says(16.3, 'direct', up, game('init', 1), game('initLogin', 2))
        assert cloud.run() == 'in'
        assert device._cloud_sdk_bind_count == 0 and cloud.now < 100 + 17
        cloud.says(16.6, 'access', BIND)
        cloud.run(1)
        login = [('direct', 'rsa_key'), ('direct', 'login')]
        assert [message[1:3] for message in cloud.sent] == login

        restart = cloud.now
        device.channel_restarted()
        repaired = []
        device._repair_restarted_game = repaired.append
        cloud.says(restart - 100 + 0.3, 'direct', down)
        cloud.says(restart - 100 + 21.9, 'direct', up, game('init', 1), game('initLogin', 2))
        cloud.says(restart - 100 + 22.1, 'access', BIND)
        assert device.channel_restart_state() == 'wait'
        while device.channel_restart_state() == 'wait' and cloud.now < restart + 60:
            cloud.step()
        assert device.channel_restart_state() == 'ready' and cloud.now < restart + 23
        assert repaired == [] and [message[1:3] for message in cloud.sent] == login * 2
        text = '\n'.join(lines)
        assert text.count('channel: active') == 2 and text.count('channel: fallback_access') == 1
        assert 'does not answer' not in text and 'logs in, repair=none' in text

    def test_a_message_from_before_the_negotiation_follows(self, machine):
        cloud = machine(access={'acks': False, 'answers': False})
        cloud.says(5, 'access', BIND, game('init', 1), game('initLogin', 2))
        cloud.says(5.2, 'direct', ACTIVE)
        assert cloud.run() == 'in'
        assert cloud.sent[0][1:3] == ('access', 'rsa_key')

    def test_another_connection_of_it(self, machine, device, monkeypatch):
        """Lost before the acknowledgement, connected again and negotiated: the same message goes over the new one"""
        cloud = machine(access={'acks': False, 'answers': False}, direct={'acks': False, 'answers': False})
        cloud.says(0, 'direct', ACTIVE)
        cloud.says(5, 'access', BIND, BIND, game('init', 1), game('initLogin', 2))
        cloud.run(5.8)
        cloud.direct = device._transfer_ws = Socket(cloud, 'direct')
        assert cloud.run() == 'in'
        assert cloud.over('access') == []


class TestSilent:
    """2 s without an acknowledgement or an answer: a machine that logs in over the Access WS still does"""

    @pytest.mark.parametrize('acks', [False, True])
    @pytest.mark.parametrize('binds', [1, 2])
    def test_the_same_messages_go_over_the_access_ws(self, machine, acks, binds, lines, device):
        cloud = machine(direct={'acks': acks, 'answers': False})
        cloud.says(0, 'direct', ACTIVE)
        cloud.says(5, 'access', BIND)
        cloud.says(5.4, 'access', *[BIND] * (binds - 1))
        cloud.says(5.9, 'access', game('init', 1), game('initLogin', 2))
        assert cloud.run() == 'in'
        assert cloud.now <= 100 + 5.9 + 2 + 0.5
        # The key before the token, the numbers and the contents are those of the first try
        first, again = [m[2:] for m in cloud.sent if m[1] == 'direct'], [m[2:] for m in cloud.sent if m[1] == 'access']
        assert first == again and [kind for kind, _ in again] == ['rsa_key', 'login']
        assert all(len(texts) == 1 for texts in cloud.texts.values())
        text = '\n'.join(lines) + device._cloud_sso_facts()
        assert 'does not answer' in text and 'transfer=silent' in text and 'token over=access' in text
        for private in (CID, TOKEN, '445566'):
            assert private not in text

    def test_it_stays_there_until_the_game_starts_again(self, machine, device):
        cloud = machine(access={'answers': False}, direct={'acks': False, 'answers': False})
        cloud.says(0, 'direct', ACTIVE)
        cloud.says(5, 'access', BIND, BIND, game('init', 1), game('initLogin', 2))
        cloud.says(8, 'direct', ACTIVE)
        cloud.says(8.5, 'access', game('init', 3), game('initLogin', 4))
        assert 'unanswered' in cloud.run()
        assert cloud.over('direct') == ['rsa_key', 'login']
        # Another start of the game: the direct channel is tried first again
        device._reset_cloud_channel()
        cloud.direct.acks = cloud.direct.answers = True
        cloud.sent.clear()
        cloud.says(cloud.now - 100 + 1, 'access', game('init', 1), game('initLogin', 2))
        cloud.run(3)
        assert device._cloud_sso_confirmed
        assert cloud.over('direct') == ['rsa_key', 'login'] and cloud.over('access') == []

    def test_a_dead_machine_is_still_given_up(self, machine):
        cloud = machine(access={'answers': False}, direct={'acks': False, 'answers': False})
        cloud.says(0, 'direct', ACTIVE)
        cloud.says(5, 'access', BIND, game('init', 1), game('initLogin', 2))
        # Two seconds for the direct channel, one for the token over the Access WS as without a direct channel
        assert cloud.run().startswith('token_unanswered')
        assert cloud.now < 109

    def test_lost_with_the_messages(self, machine, device):
        cloud = machine(direct={'acks': False, 'answers': False})
        cloud.says(0, 'direct', ACTIVE)
        cloud.says(5, 'access', BIND, game('init', 1), game('initLogin', 2))
        assert cloud.run(5.6) == ''
        device._transfer_ws, device._transfer_active = None, False
        assert cloud.run() == 'in'
        assert cloud.over('access') == ['rsa_key', 'login']

    def test_the_old_game_says_nothing_about_the_channel(self, machine, device):
        """It goes away without an answer. Its restart may only log in over the direct channel, so that stays first"""
        cloud = machine(access={'answers': False}, direct={'acks': False, 'answers': False})
        cloud.says(0, 'direct', ACTIVE)
        cloud.step()
        device.channel_restarted()
        cloud.says(3, 'access', game('init', 1), game('initLogin', 2))
        cloud.says(14, 'access', game('init', 7), game('initLogin', 8))
        # The last repeat of what the old game got is at 20 s
        for _ in range(210):
            cloud.step()
            device.channel_restart_state()
        cloud.direct.acks = cloud.direct.answers = True
        cloud.sent.clear()
        cloud.says(22, 'access', BIND, game('init', 1), game('initLogin', 2))
        for _ in range(30):
            cloud.step()
        assert device.channel_restart_state() == 'ready'
        assert cloud.over('direct') == ['rsa_key', 'login'] and cloud.over('access') == []

    def test_the_restarted_game_gets_the_time_for_both(self, machine, device):
        cloud = machine(direct={'acks': False, 'answers': False})
        cloud.access.answers = False
        cloud.says(0, 'direct', ACTIVE)
        cloud.step()
        device.channel_restarted()
        repaired = []
        device._repair_restarted_game = lambda reason: repaired.append(cloud.now)
        cloud.says(22, 'access', BIND, game('init', 1), game('initLogin', 2))
        while not repaired and cloud.now < 140:
            cloud.step()
            device.channel_restart_state()
        assert cloud.over('access') == ['rsa_key', 'login']
        assert repaired[0] - 122 == pytest.approx(2 + bili.CLOUD_RESTART_ANSWER_TIMEOUT, abs=0.3)


class TestNegotiation:
    def test_an_answer_before_the_game_runs_is_no_bind(self, machine, device):
        """0.4.69 counted the 1.5 s of a single bind from here and threw the machine away"""
        cloud = machine()
        cloud.says(0.2, 'direct', NOT_ACTIVE)
        cloud.says(8, 'access', BIND)
        cloud.says(8.4, 'access', BIND)
        cloud.says(8.9, 'access', game('init', 1), game('initLogin', 2))
        assert cloud.run() == 'in'
        assert device._cloud_sdk_first_bind_ts == 108.0
        assert cloud.over('access') == ['rsa_key', 'login'] and cloud.over('direct') == []

    def test_nor_for_the_restarted_game(self, machine, device):
        cloud = machine()
        cloud.step()
        device.channel_restarted()
        repaired = []
        device._repair_restarted_game = repaired.append
        cloud.says(16, 'direct', NOT_ACTIVE)
        cloud.says(24, 'access', BIND, game('init', 1), game('initLogin', 2))
        while cloud.now < 126:
            cloud.step()
            device.channel_restart_state()
        assert repaired == [] and device._cloud_sso_confirmed

    @pytest.mark.parametrize('message', [
        {'hm_sys_config_channelType_ability': 0}, {'hm_sys_config_channelType_ability': 2},
        {'hm_sys_config_channelType': 2}, {'hm_sys_config_notify': 'connected'}, {'cli': ' '},
        {'anything': 1}, {'type': 'heartbeat'}, {'type': 'ignore', 'cli': 's_1'},
        {'mid': '9', 'type': 1, 'ack': 1, 'payload': ''}, game('init', 1)])
    def test_no_other_message_switches_the_channel(self, machine, device, message):
        cloud = machine()
        cloud.says(0, 'direct', message)
        cloud.step()
        assert not device._transfer_active
        cloud.says(1, 'direct', game('init', 5), game('initLogin', 6))
        cloud.run(3)
        assert device._cloud_sso_confirmed
        assert 'login' in cloud.over('access') and cloud.over('direct') == []

    @pytest.mark.parametrize('message', [
        {'hm_sys_config_channelType_ability': 1}, {'hm_sys_config_channelType_ability': 3},
        {'hm_sys_config_notify': 'connected', 'cli': 's_1'}, {'cli': 's_1'}])
    def test_what_does(self, machine, device, message):
        cloud = machine()
        cloud.says(0, 'direct', message)
        cloud.step()
        assert device._transfer_active

    def test_a_game_that_does_not_ask(self, machine):
        """Active, one bind and nothing more: not the 45 s of 0.4.69 for each dead machine"""
        cloud = machine()
        cloud.says(0, 'direct', ACTIVE)
        cloud.says(5, 'access', BIND)
        assert cloud.run().startswith('single_bind_no_init')
        assert cloud.now == pytest.approx(110, abs=0.2)


class TestAccessOperations:
    def test_an_early_address_does_not_start_the_session(self, machine, device):
        cloud = machine()
        addresses = {'videoUrl': 'rtmp://early.invalid/1', 'inputUrl': 'wss://early.invalid/i', 'screenUrl': SCREEN}
        cloud.says(0, 'access', {'type': 2, 'payload': json.dumps({'operation': 62, 'data': addresses})})
        cloud.step()
        assert not device._stream_ready_event.is_set()
        assert (device._video_url, device._input_url, device._screen_url) == ('', '', '')
        cloud.says(1, 'access', {'type': 2, 'payload': json.dumps({'operation': 5, 'data': addresses})})
        cloud.run(1.5)
        assert device._stream_ready_event.is_set() and device._screen_url == SCREEN

    @pytest.mark.parametrize('error, kind', [('服务器维护中', GameMaintenanceError), ('', GameNotRunningError)])
    def test_a_change_of_state_keeps_its_text(self, machine, device, error, kind):
        cloud = machine()
        cloud.says(0, 'access', {'type': 2, 'payload': json.dumps(
            {'operation': 58, 'errorMsg': error, 'data': {'stateChangeReason': 'openapi_released'}})})
        cloud.step()
        assert 'openapi_released' in device._terminated_reason and error in device._terminated_reason
        assert type(session_terminated('x', device._terminated_reason)) is kind

    @pytest.mark.parametrize('op, tries', [(32, 25), (3, 1)])
    def test_a_machine_still_saving_does_not_end_the_search(self, device, monkeypatch, lines, op, tries):
        started, pauses = [], []

        def next_machine(*args):
            started.append(1)
            device._terminated_reason, device._terminated_op = f'operation={op}', op
            raise session_terminated('Haima session terminated while waiting', device._terminated_reason)

        monkeypatch.setattr(bili, 'load_bili_token', lambda name: {'mid': '1', 'access_token': TOKEN})
        monkeypatch.setattr(bili, 'sync_bili_session_meta', lambda *args, **kwargs: {})
        monkeypatch.setattr(bili.BiliCloudApiClient, 'get_balance', lambda api: {})
        monkeypatch.setattr(device, '_app_start_once', next_machine)
        monkeypatch.setattr(device, 'app_is_running', lambda: False)
        monkeypatch.setattr(device, '_sleep_interruptible', pauses.append)
        with pytest.raises(CloudChannelError if op == 32 else GameNotRunningError):
            device.app_start()
        assert len(started) == tries and len(pauses) == tries - 1

    def test_the_old_game_does_not_use_up_the_numbers(self, machine, device):
        """Its messages in the first 15 s after the restart have the numbers the new game begins with"""
        cloud = machine()
        cloud.step()
        device.channel_restarted()
        cloud.says(3, 'access', game('init', 1), game('initLogin', 2))
        cloud.access.answers = False
        while cloud.now < 120:
            cloud.step()
            device.channel_restart_state()
        cloud.access.answers = True
        cloud.says(22, 'access', BIND, game('init', 1), game('initLogin', 2))
        cloud.run(3)
        assert device._cloud_sso_confirmed


class TestConnect:
    @pytest.fixture
    def opened(self, monkeypatch, device, lines):
        """The connections made; `opened.wait` holds the next ones up, `opened.fails` breaks their first message"""
        class Opened(list):
            wait, fails = None, False
        out = Opened()
        out.begun = threading.Event()

        class Fake:
            peer = '10.0.0.8'

            def __init__(self, url, timeout=0):
                self.url, self.is_open = url, True
                out.append(self)
                out.begun.set()
                if out.wait is not None:
                    out.wait.wait(10)

            def send_text(self, text):
                if out.fails:
                    raise OSError('broken')

            def close(self):
                self.is_open = False

            def recv_text(self, timeout=2.0):
                self.is_open = False

        monkeypatch.setattr(bili, '_HaimaWS', Fake)
        monkeypatch.setattr(bili, 'CLOUD_TRANSFER_RECONNECT_PAUSE', 0)
        device._screen_url = SCREEN
        return out

    @staticmethod
    def ends(names):
        for thread in threading.enumerate():
            if thread.name in names:
                thread.join(10)
                assert not thread.is_alive()

    def test_nothing_waits_for_it(self, device, opened, monkeypatch):
        monkeypatch.setattr(device, '_transfer_ws_loop', lambda ws: None)
        opened.wait = threading.Event()
        device._start_transfer_ws()
        # The same address is not connected twice
        device._start_transfer_ws()
        assert device._transfer_ws is None
        opened.wait.set()
        self.ends(['BiliTransferConnect'])
        assert len(opened) == 1 and device._transfer_ws is opened[0] and device._transfer_connecting == ''

    @pytest.mark.parametrize('following', ['', 'wss://next.invalid/screen?stoken=other'])
    def test_a_connection_for_a_session_that_ended(self, device, opened, monkeypatch, following):
        monkeypatch.setattr(device, '_transfer_ws_loop', lambda ws: None)
        opened.wait = threading.Event()
        device._start_transfer_ws()
        assert opened.begun.wait(10)
        # Ended, and the next machine has begun
        device._reset_cloud_sso_state()
        device._screen_url = following
        opened.wait.set()
        self.ends(['BiliTransferConnect'])
        assert device._transfer_ws is None and not opened[0].is_open

    def test_no_socket_is_left_open(self, device, opened):
        opened.fails = True
        assert device._connect_transfer_ws() is False
        assert device._transfer_ws is None and [ws.is_open for ws in opened] == [False]

    def test_closed_until_the_game_runs(self, device, monkeypatch, lines):
        """
        The log of issue #96 does not say if the connection stayed open for the 16.3 s before the game was there, or was
        closed and made again all the time: the login has to work both ways, and after the restart
        """
        clock = SimpleNamespace(now=100.0, runs=116.3)
        monkeypatch.setattr(bili, 'time', SimpleNamespace(monotonic=lambda: clock.now, time=lambda: clock.now))
        monkeypatch.setattr(bili.threading, 'Thread', lambda **kwargs: SimpleNamespace(start=lambda: None))
        opened = []

        class Closing:
            peer = '10.0.0.8'

            def __init__(self, url, timeout=0):
                self.is_open, self.queue = True, [ACTIVE, game('init', 1), game('initLogin', 2)]
                opened.append(clock.now)

            def send_text(self, text):
                message = json.loads(text)
                if 'payload' in message:
                    self.queue.insert(0, {'mid': message['mid'], 'type': 1, 'ack': 1})
                    if json.loads(message['payload'])['type'] == 'login':
                        self.queue.append(game('login', 3))

            def send_ping(self):
                pass

            def close(self):
                self.is_open = False

            def recv_text(self, timeout=2.0):
                clock.now += 0.05
                if clock.now < clock.runs:
                    self.close()
                    return None
                if self.queue:
                    return json.dumps(self.queue.pop(0))
                device._stop_event.set()
                return ''

        def wait(seconds):
            clock.now += seconds
            return clock.now > clock.runs + 5 and device._stop_event.set()
        monkeypatch.setattr(bili, '_HaimaWS', Closing)
        device._stop_event.wait = wait
        device._screen_url, device._stream_live_ts = SCREEN, 100.0
        assert device._connect_transfer_ws()
        device._transfer_ws_loop(device._transfer_ws)
        assert device._cloud_sso_confirmed and clock.now < 118
        assert f'transfer reconnects={len(opened) - 1}' in device._cloud_sso_facts()
        # Three times a second at first, then once
        assert 20 < len(opened) < 35

        device._stop_event.clear()
        device._transfer_ws.close()
        device.channel_restarted()
        clock.runs = clock.now + 21.9
        device._transfer_ws_loop(device._transfer_ws)
        assert device._cloud_sso_confirmed and clock.now < clock.runs + 2

    def test_lost_while_the_game_ran(self, device, opened, monkeypatch):
        """The restarted game does not wait for a repair to find it again"""
        monkeypatch.setattr(device, '_transfer_ws_loop', lambda ws: None)
        device.channel_restarted()
        self.ends(['BiliTransferConnect'])
        assert device._transfer_ws is opened[0]
        device.channel_restarted()
        self.ends(['BiliTransferConnect'])
        assert len(opened) == 1

    def test_a_machine_that_closes_each_connection(self, device, opened, lines):
        """0.4.69 connected it again three times a second for the whole session"""
        limit = 20
        device._cloud_sso_confirmed = True
        real = device._stop_event.wait

        def wait(seconds):
            # Only so that a loop without an end fails here
            if len(opened) > 3 * limit:
                device._stop_event.set()
            return real(0)
        device._stop_event.wait = wait
        assert device._connect_transfer_ws() is True
        self.ends(['BiliTransferWS'])
        assert len(opened) == limit + 1 and device._transfer_ws is None
        assert not any(ws.is_open for ws in opened)
        assert 'signed' not in '\n'.join(lines)

    @pytest.mark.parametrize('answer', [b'', b'HTTP/1.1 403 Forbidden\r\n\r\n', None])
    def test_a_failed_handshake_closes_the_socket(self, monkeypatch, answer):
        closed = []

        class Raw:
            def getpeername(self):
                return ('10.0.0.8', 80)

            def setblocking(self, on):
                pass

            settimeout = sendall = setblocking

            def recv(self, size):
                if answer is None:
                    raise TimeoutError
                return answer

            def close(self):
                closed.append(1)
        monkeypatch.setattr(bili.socket, 'create_connection', lambda *args, **kwargs: Raw())
        with pytest.raises((ConnectionError, TimeoutError)):
            bili._HaimaWS('ws://machine.invalid/screen')
        assert closed
