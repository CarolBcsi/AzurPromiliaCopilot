"""
Start the scheduler of some configs once the backend is up, for unattended
machines:

    python gui.py --run apc
    python gui.py --run apc,apc2

It talks to the backend like a browser does: log in with the web password of
config/deploy.yaml, then ask the Worker topic to start each config. A config
that is already running is left alone, one that stopped for a reason only the
player can judge (the game reported the client, a ban, "stop until I start it")
stays stopped until they press start.
"""
import http.client
import json
import os
import socket
import threading
import time


def read_deploy(root):
    """
    Returns:
        tuple[str, int, str]: host to connect, port, password
    """
    import yaml

    host, port, password = '127.0.0.1', 22267, ''
    try:
        with open(os.path.join(root, 'config', 'deploy.yaml'), encoding='utf-8') as f:
            backend = (yaml.safe_load(f) or {}).get('Backend') or {}
    except FileNotFoundError:
        backend = {}
    if backend.get('Port'):
        port = int(backend['Port'])
    if backend.get('Password'):
        password = str(backend['Password'])
    bind = str(backend.get('Host') or '')
    if bind and bind not in ('0.0.0.0', '::'):
        host = bind
    return host, port, password


def stop_mark(root, config):
    """
    Args:
        root (str): Project root
        config (str): Config name

    Returns:
        str: Why only the player starts this config again, '' if nothing is in the way. The marker is written by
            Scheduler._mark_stop() of module/main.py and removed by the next start
    """
    file = os.path.join(root, 'config', f'{config}.stopped.json')
    if not os.path.exists(file):
        return ''
    try:
        with open(file, encoding='utf-8') as f:
            data = json.load(f)
        return '\n'.join(f'{data["time"][:16]} {data[lang]}' for lang in ('zh-CN', 'en-US'))
    except (OSError, ValueError, KeyError, TypeError) as e:
        return f'{file} can not be read: {type(e).__name__}: {e}'


def say(text):
    try:
        print(text, flush=True)
    except UnicodeEncodeError:
        # A Windows console without Chinese
        print(text.encode('ascii', 'replace').decode('ascii'), flush=True)


def wait_backend(host, port, timeout=180):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection((host, port), timeout=2):
                return True
        except OSError:
            time.sleep(1)
    return False


def login(host, port, password):
    """
    Returns:
        str: Cookie header value
    """
    conn = http.client.HTTPConnection(host, port, timeout=15)
    try:
        conn.request('POST', '/api/auth/login', body=json.dumps({'pwd': password}),
                     headers={'Content-Type': 'application/json'})
        resp = conn.getresponse()
        resp.read()
        if resp.status != 200:
            raise RuntimeError(f'login failed with HTTP {resp.status}')
        for key, value in resp.getheaders():
            if key.lower() == 'set-cookie' and value.startswith('alasio_token='):
                return value.split(';', 1)[0]
    finally:
        conn.close()
    raise RuntimeError('login returned no token')


def start_configs(host, port, cookie, configs):
    from wsproto import ConnectionType, WSConnection
    from wsproto.events import AcceptConnection, CloseConnection, Message, Ping, RejectConnection, Request, TextMessage

    ws = WSConnection(ConnectionType.CLIENT)
    sock = socket.create_connection((host, port), timeout=15)
    try:
        sock.sendall(ws.send(Request(host=f'{host}:{port}', target='/api/ws',
                                     extra_headers=[(b'cookie', cookie.encode())])))
        pending = {}
        accepted = False
        end = time.time() + 60
        while time.time() < end:
            data = sock.recv(65536)
            if not data:
                raise RuntimeError('backend closed the connection')
            ws.receive_data(data)
            for event in ws.events():
                if isinstance(event, AcceptConnection):
                    accepted = True
                    # the backend refuses an RPC on a topic the connection has not subscribed
                    sock.sendall(ws.send(TextMessage(data=json.dumps({'t': 'Worker'}))))
                    for index, config in enumerate(configs):
                        rpc = {'t': 'Worker', 'o': 'rpc', 'f': 'start', 'v': {'config': config}, 'i': str(index)}
                        pending[str(index)] = config
                        sock.sendall(ws.send(TextMessage(data=json.dumps(rpc))))
                elif isinstance(event, RejectConnection):
                    raise RuntimeError(f'websocket rejected with HTTP {event.status_code}')
                elif isinstance(event, Ping):
                    sock.sendall(ws.send(event.response()))
                elif isinstance(event, CloseConnection):
                    raise RuntimeError(f'websocket closed: {event.code} {event.reason}')
                elif isinstance(event, Message):
                    text = event.data if isinstance(event.data, str) else bytes(event.data).decode('utf-8', 'replace')
                    if text == 'ping':
                        sock.sendall(ws.send(TextMessage(data='pong')))
                        continue
                    try:
                        rows = json.loads(text)
                    except ValueError:
                        continue
                    for row in rows if isinstance(rows, list) else [rows]:
                        if not isinstance(row, dict) or row.get('t') != 'Worker':
                            continue
                        config = pending.pop(str(row.get('i')), None)
                        if config is None:
                            continue
                        if row.get('v'):
                            print(f'[Autorun] {config}: {row["v"]}', flush=True)
                        else:
                            print(f'[Autorun] {config}: scheduler started', flush=True)
            if accepted and not pending:
                return True
        raise RuntimeError(f'no answer for {sorted(pending.values())}')
    finally:
        sock.close()


def autorun(root, configs):
    marks = {config: stop_mark(root, config) for config in configs}
    for config, mark in marks.items():
        if mark:
            say(f'[Autorun] {config} is not started, it waits for you to press start in the web UI:\n{mark}')
    configs = [config for config in configs if not marks[config]]
    if not configs:
        return
    host, port, password = read_deploy(root)
    if not password:
        print('[Autorun] Backend.Password is not set in config/deploy.yaml, --run needs it to log in', flush=True)
        return
    if not wait_backend(host, port):
        print(f'[Autorun] backend did not come up on {host}:{port}', flush=True)
        return
    # The port opens a moment before the app serves requests
    for trial in range(10):
        try:
            cookie = login(host, port, password)
            start_configs(host, port, cookie, configs)
            return
        except Exception as e:
            print(f'[Autorun] {type(e).__name__}: {e}', flush=True)
            time.sleep(3)


def start_autorun_thread(root, configs):
    thread = threading.Thread(target=autorun, args=(root, configs), name='Autorun', daemon=True)
    thread.start()
    return thread
