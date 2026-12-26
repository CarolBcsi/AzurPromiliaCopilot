"""
The way of the updater to its servers: direct, and after an error once more through the proxy of the system. Runs in the
backend.

The client of Alasio knows no proxy, on purpose: a proxy tool that was closed leaves its settings behind, and every
request would fail. But a player whose browser opens GitHub through such a tool got no update either (12-26). So the
direct way is first and as fast as before, and a proxy that does not work costs a few seconds once a minute.

An error that is raised here says what happened, a timeout of httpx2 has no text at all. module/gui/update_page.py has
the words for the player.
"""
import errno
import os
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request

import httpx2
import trio
from alasio.logger import logger

# Seconds a proxy has for its first answer, and to be there at all
PROXY_WAIT = 5
LISTEN_WAIT = 2
# Seconds for an answer of the server once it is connected. Alasio waits 5 s, a slow line needs 8
READ_WAIT = 10
# Seconds the way that worked is taken first. The checks are 300 s apart, a download takes minutes
KEEP = 600
# Seconds a proxy that did not work is left alone: Alasio sends a request three times
REST = 60
# Where urllib finds the settings of the system
SETTINGS = {'win32': 'registry', 'darwin': 'macosx_sysconf'}
_NO_NETWORK = {errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN, 10050, 10051, 10065}


class Failure:
    """Why a request, or an update, did not work"""

    def __init__(self, kind, host='', status=0, detail='', proxy='', address=''):
        """
        Args:
            kind (str): Of update_page.REASONS
            host (str): Of the server
            status (int): Of its answer
            detail (str): Type of the error, for the kinds that do not say it all. Never its text, that may have a url
            proxy (str): Of the system. 'none', 'dead' if it cannot be reached itself, 'failed', 'socks'. '' if it makes
                no difference
            address (str): '127.0.0.1:7890', never with the user or the password
        """
        self.kind = kind
        self.host = host
        self.status = status
        self.detail = detail
        self.proxy = proxy
        self.address = address

    def __str__(self):
        text = {
            'timeout': 'no answer', 'dns': 'name not found', 'refused': 'connection refused', 'cut': 'connection cut',
            'tls': 'no encrypted connection', 'cert': 'wrong certificate', 'offline': 'no network',
            'http': f'HTTP {self.status}', 'content': 'the answer is no update',
        }.get(self.kind, self.kind)
        out = f'{text} ({self.host})' if self.host else text
        if self.detail:
            out += f' [{self.detail}]'
        proxy = {
            'none': 'the system has no proxy', 'socks': 'the proxy of the system is SOCKS only',
            'dead': f'the proxy of the system {self.address} does not answer',
            'failed': f'nor through the proxy of the system {self.address}',
        }.get(self.proxy)
        return f'{out}, {proxy}' if proxy else out


def causes(error):
    """
    Returns:
        list[BaseException]: The error and everything behind it, the errors of a group as well
    """
    todo, out = [error], []
    while todo:
        e = todo.pop(0)
        if e is None or any(e is seen for seen in out):
            continue
        out.append(e)
        # httpcore raises its errors "from None", what was behind one is its argument
        todo += [*getattr(e, 'exceptions', ()), *(arg for arg in e.args if isinstance(arg, BaseException)),
                 e.__cause__, None if e.__suppress_context__ else e.__context__]
    return out


def classify(error):
    """
    Args:
        error (BaseException):

    Returns:
        Failure:
    """
    from alasio.deploy.httpclient.probe_mirrors import RangeUnsupportedError
    from alasio.deploy.pack.decode_base import PackDecodeError

    chain = causes(error)
    for e in chain:
        if isinstance(getattr(e, 'failure', None), Failure):
            return e.failure
    name = type(error).__name__

    def has(*types):
        return next((e for e in chain if isinstance(e, types)), None)
    status = has(httpx2.HTTPStatusError)
    if status is not None:
        return Failure('http', status.request.url.host, status=status.response.status_code)
    if has(PackDecodeError, RangeUnsupportedError):
        return Failure('content', detail=name)
    if has(ssl.SSLCertVerificationError):
        return Failure('cert', detail=name)
    if has(ssl.SSLError):
        return Failure('tls', detail=name)
    if has(socket.gaierror):
        return Failure('dns', detail=name)
    if has(ConnectionRefusedError):
        return Failure('refused', detail=name)
    if any(isinstance(e, OSError) and e.errno in _NO_NETWORK for e in chain):
        return Failure('offline', detail=name)
    if has(httpx2.TimeoutException):
        return Failure('timeout', detail=name)
    if has(httpx2.TransportError):
        return Failure('cut', detail=name)
    if isinstance(error, OSError):
        return Failure('disk', detail=name)
    return Failure('other', detail=name)


def system_proxies(host):
    """
    What the player set in Windows or macOS, else the variables of gui.py: Alasio drops HTTPS_PROXY at every start.
    getproxies() does not look at the settings if any variable ends with _PROXY, npm has such.

    Args:
        host (str):

    Returns:
        dict[str, str]: Scheme to proxy, {} if this host has none
    """
    kind = SETTINGS.get(sys.platform)
    proxies = getattr(urllib.request, f'getproxies_{kind}')() if kind else {}
    if proxies:
        return {} if getattr(urllib.request, f'proxy_bypass_{kind}')(host) else proxies
    proxies = {name: os.environ.get(f'APC_PROXY_{name.upper()}', '') for name in ('https', 'all', 'no')}
    return {} if urllib.request.proxy_bypass_environment(host, proxies) else proxies


def system_proxy(url):
    """
    For a thread, Windows may ask a DNS server. A script (PAC) is not read.

    Args:
        url (httpx2.URL):

    Returns:
        str: Url of the proxy, 'socks' if there is one of a kind that is not supported, '' if there is none
    """
    try:
        proxies = system_proxies(url.host)
        proxy = proxies.get(url.scheme) or proxies.get('all') or ''
        if not proxy:
            return 'socks' if proxies.get('socks') else ''
        if '://' not in proxy:
            proxy = f'http://{proxy}'
        return proxy if proxy.startswith(('http://', 'https://')) else 'socks'
    except Exception as e:
        # Never further up: Alasio logs an error with the values of every frame, and here they have the password
        logger.warning(f'[Update] The proxy of the system cannot be read: {type(e).__name__}')
        return ''


def address_of(proxy):
    """
    Returns:
        str: '127.0.0.1:7890', without the user and the password that may be in the url. '' if it is no address
    """
    try:
        url = httpx2.URL(proxy)
    except httpx2.InvalidURL:
        return ''
    if b'@' in url.raw_path or '@' in url.fragment:
        # "http://user:12/34@host": a password with a slash is taken for an address
        return ''
    return f'{url.host}:{url.port}' if url.port else url.host


class Ways:
    """Which way goes to a server, for all clients of the process"""

    def __init__(self):
        # Host to the time until which its requests go to the proxy first
        self.first = {}
        # Host and proxy that worked together
        self.worked = set()
        # Host and proxy to the time until which it is left alone, and how it failed
        self.failed = {}

    def proxy_first(self, host):
        return self.first.get(host, 0) > time.monotonic()

    def prefer(self, host, proxy=True):
        if proxy:
            self.first[host] = time.monotonic() + KEEP
        else:
            self.first.pop(host, None)

    def rest(self, host, proxy, how):
        self.worked.discard((host, proxy))
        self.failed[host, proxy] = (time.monotonic() + REST, how)

    def resting(self, host, proxy):
        """
        Returns:
            str: How it failed, '' if it may be tried
        """
        until, how = self.failed.get((host, proxy), (0, ''))
        return how if until > time.monotonic() else ''


WAYS = Ways()


class Watched(httpx2.AsyncByteStream):
    """Body of an answer. If it breaks off the next try begins with the other way"""

    def __init__(self, stream, host, proxy=''):
        """
        Args:
            stream (httpx2.AsyncByteStream):
            host (str):
            proxy (str): Url of the one it came through
        """
        self.stream = stream
        self.host = host
        self.proxy = proxy

    async def __aiter__(self):
        try:
            async for part in self.stream:
                yield part
        except httpx2.TransportError as e:
            WAYS.prefer(self.host, proxy=not self.proxy)
            if self.proxy:
                WAYS.rest(self.host, self.proxy, 'failed')
            error = explained(e, self.host)
        else:
            return
        raise error

    async def aclose(self):
        await self.stream.aclose()


def explained(error, host, proxy='', address=''):
    """
    Args:
        error (httpx2.TransportError):
        host (str):
        proxy (str): As in Failure
        address (str):

    Returns:
        httpx2.TransportError: The same with a text, and without the frames it came through: Alasio logs their values,
            behind the proxy its password is one of them
    """
    failure = classify(error)
    failure.host, failure.proxy, failure.address = host, proxy, address
    error.failure = failure
    error.args = (str(failure),)
    error.__cause__ = error.__context__ = error.__traceback__ = None
    return error


async def listens(proxy):
    """
    Args:
        proxy (str): Url

    Returns:
        bool: If something is there. The settings of a proxy tool that was closed lead to nothing
    """
    url = httpx2.URL(proxy)
    with trio.move_on_after(LISTEN_WAIT):
        try:
            stream = await trio.open_tcp_stream(url.host, url.port or (443 if url.scheme == 'https' else 80))
        except OSError:
            return False
        await stream.aclose()
        return True
    return False


class Network(httpx2.AsyncBaseTransport):
    """Between an HTTP client and the network"""

    def __init__(self, once=False, **options):
        """
        Args:
            once (bool): For requests that must not arrive twice, the ones to Mirror酱: another way is only tried if the
                request never left, and one that is under way through the proxy is not given up early
            **options: Of httpx2.AsyncHTTPTransport
        """
        self.once = once
        self.options = {'trust_env': False, 'verify': httpx2.create_ssl_context(trust_env=False), **options}
        self.direct = httpx2.AsyncHTTPTransport(**self.options)
        # Url of a proxy to its transport
        self.proxies = {}

    async def aclose(self):
        for transport in (self.direct, *self.proxies.values()):
            await transport.aclose()

    def may_repeat(self, error):
        return error is None or not self.once or \
            isinstance(error, (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.ProxyError))

    async def handle_async_request(self, request):
        host, how, address = request.url.host, '', ''
        timeout = request.extensions.get('timeout', {})
        if timeout.get('read') is not None:
            timeout['read'] = max(timeout['read'], READ_WAIT)
        if WAYS.proxy_first(host):
            response, how, address, error = await self.proxied(request)
            if response is not None:
                return response
            WAYS.prefer(host, proxy=False)
            if not self.may_repeat(error):
                raise explained(error, host, how, address)
        try:
            response = await self.direct.handle_async_request(request)
            response.stream = Watched(response.stream, host)
            return response
        except httpx2.TransportError as e:
            direct = e
        if not how and self.may_repeat(direct):
            response, how, address, _ = await self.proxied(request)
            if response is not None:
                return response
        raise explained(direct, host, how, address)

    async def proxied(self, request):
        """
        Returns:
            tuple[httpx2.Response | None, str, str, httpx2.TransportError | None]: The answer. Else what is wrong with
                the proxy, its address, and the error if the request may have left
        """
        host = request.url.host
        proxy = await trio.to_thread.run_sync(system_proxy, request.url, abandon_on_cancel=True)
        if proxy in ('', 'socks'):
            return None, proxy or 'none', '', None
        address = address_of(proxy)
        how, error = WAYS.resting(host, proxy), None
        if how or not address:
            return None, how or 'failed', address, None
        known = (host, proxy) in WAYS.worked
        try:
            if not known and not await listens(proxy):
                how = 'dead'
            else:
                if proxy not in self.proxies:
                    self.proxies[proxy] = httpx2.AsyncHTTPTransport(proxy=proxy, **self.options)
                with trio.fail_after(float('inf') if known or self.once else PROXY_WAIT):
                    response = await self.proxies[proxy].handle_async_request(request)
                WAYS.prefer(host)
                WAYS.worked.add((host, proxy))
                if not known:
                    logger.info(f'[Update] {host} is reached through the proxy of the system, {address}')
                response.stream = Watched(response.stream, host, proxy)
                return response, '', address, None
        except httpx2.TransportError as e:
            how, error = 'failed', e
        except trio.TooSlowError:
            how, error = 'failed', httpx2.ReadTimeout('')
        except Exception as e:
            # A port of 99999. Not further up, as in system_proxy()
            how, error = 'failed', httpx2.TransportError(type(e).__name__)
        WAYS.rest(host, proxy, how)
        logger.info(f'[Update] {host} is not reached through the proxy of the system, {address}: '
                    f'{type(error).__name__ if error else "nothing answers there"}')
        return None, how, address, error


def open_url(url, timeout):
    """
    For a thread

    Args:
        url (str):
        timeout (float):

    Returns:
        http.client.HTTPResponse: The direct way, else through the proxy of the system

    Raises:
        OSError:
    """
    def through(proxies):
        return urllib.request.build_opener(urllib.request.ProxyHandler(proxies)).open(url, timeout=timeout)
    try:
        return through({})
    except urllib.error.HTTPError:
        raise
    except OSError:
        proxy = system_proxy(httpx2.URL(url))
        if proxy in ('', 'socks'):
            raise
    return through({'http': proxy, 'https': proxy})


def install():
    """Give the updater of Alasio this way, before its first request"""
    from alasio.backend.app.restart.update_check import UpdateCheck

    if hasattr(UpdateCheck.client, 'apc_network'):
        # Maybe the one of mirror_source.py, that is built on this one
        return

    def client(self):
        if self._client is None:
            self._client = httpx2.AsyncClient(trust_env=False, transport=Network())
        return self._client
    client.apc_network = True
    UpdateCheck.client = client
