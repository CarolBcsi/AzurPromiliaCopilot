"""
The update ZIP of Mirror酱: the update packs of a release (deploy/build_packs.py) cut into small files. Written by
deploy/build_mirror_zip.py, read by module/gui/mirror_source.py.

    packrepo/latest.pack            as the update server has it: commit and index checksum of the release
    packrepo/index.pack             front part of packrepo/<commit>/full.pack
    packrepo/data/<sha1>            the bytes full.pack stores for a file, sha1 of its path in the release
    packdep/<name>/index.pack       the same for the components
    packdep/<name>/data/<sha1>

Mirror酱 compares two uploads file by file and hands out the difference. A pack is one file and always changes, 45 MB;
cut like this the difference is as small as the one of the program files. Named by path and not by content: a file that
was moved is new at its place, the updater needs it there. The changes.json of Mirror酱 says what was removed, the index
knows that as well.

Nothing in here is unpacked to the disk. The updater of Alasio asks for ranges of full.pack, MirrorZip answers them.
"""
import hashlib
import json
import re
import zipfile

from alasio.deploy.pack.decode_base import PackDecodeBase, PackDecodeError
from alasio.deploy.pack.server_file import LatestInfo

CHANGES = 'changes.json'
_CHANNEL = r'(packrepo|packdep/[a-z0-9]+(?:-[a-z0-9]+)*)'
_FILE = re.compile(rf'{_CHANNEL}/(latest\.pack|index\.pack|data/[0-9a-f]{{40}})')
_FOLDER = re.compile(rf'packdep|{_CHANNEL}(/data)?')
_PACK = re.compile(rf'{_CHANNEL}/([A-Za-z0-9._+!-]+)/(full|update_[A-Za-z0-9._+!-]+)\.pack')
_RANGE = re.compile(r'bytes=(\d+)-(\d+)')
# Far above what a release needs (0.4.38: 3,500 files, 47 MB, the largest has 5 MB)
MAX_FILES = 50000
MAX_FILE = 64 * 1024 * 1024
MAX_TOTAL = 512 * 1024 * 1024


class MirrorZipError(ValueError):
    """The ZIP is none of ours. The text names what is wrong, never a path out of the ZIP"""


def data_name(channel, path):
    """
    Args:
        channel (str): 'packrepo'
        path (str): Of a file in the release

    Returns:
        str: Its name in the ZIP
    """
    return f'{channel}/data/{hashlib.sha1(path.encode()).hexdigest()}'


class MirrorZip:
    def __init__(self, file):
        """
        Args:
            file (str): Path of the ZIP

        Raises:
            MirrorZipError:
        """
        try:
            self._zip = zipfile.ZipFile(file)
        except (OSError, zipfile.BadZipFile) as e:
            raise MirrorZipError(f'no zip: {type(e).__name__}') from None
        try:
            self._files = self._list()
            self._check_changes()
            self.latest_pack = self._read('packrepo/latest.pack')
            self._index = {}
            for name in self._files:
                channel, _, file = name.rpartition('/')
                if file == 'index.pack':
                    self._index[channel] = self._read_index(channel)
            self._check_latest()
        except BaseException:
            self.close()
            raise

    def close(self):
        self._zip.close()

    def _list(self):
        """
        Returns:
            dict[str, zipfile.ZipInfo]: Every file. One foreign name and the whole ZIP is refused
        """
        infos = self._zip.infolist()
        if len(infos) > MAX_FILES:
            raise MirrorZipError('too many files')
        files = {}
        for info in infos:
            # orig_filename: what the ZIP says, before Python changes separators or cuts it at a NUL
            name = info.orig_filename
            if info.is_dir():
                if not _FOLDER.fullmatch(name[:-1]):
                    raise MirrorZipError('foreign folder')
                continue
            if name != CHANGES and not _FILE.fullmatch(name):
                raise MirrorZipError('foreign file')
            if name in files:
                raise MirrorZipError('a file twice')
            if info.flag_bits & 0x1 or info.file_size > MAX_FILE:
                raise MirrorZipError('unreadable file')
            files[name] = info
        if sum(info.file_size for info in files.values()) > MAX_TOTAL:
            raise MirrorZipError('too large')
        return files

    def _read(self, name):
        info = self._files.get(name)
        if info is None:
            raise MirrorZipError('a file is missing')
        try:
            return self._zip.read(info)
        except (OSError, zipfile.BadZipFile, NotImplementedError, EOFError, ValueError) as e:
            raise MirrorZipError(f'damaged: {type(e).__name__}') from None
        except Exception as e:
            # zlib.error and what other compressions raise have no common class
            raise MirrorZipError(f'damaged: {type(e).__name__}') from None

    def _check_changes(self):
        """The list of an incremental ZIP. Nothing is done with it, but one with foreign paths is not ours"""
        if CHANGES not in self._files:
            return
        try:
            changes = json.loads(self._read(CHANGES))
            files = [path for key in ('added', 'modified', 'deleted') for path in changes.get(key) or []]
            folders = [path for key in ('added_dir', 'deleted_dir') for path in changes.get(key) or []]
            ours = all(path == CHANGES or _FILE.fullmatch(path) for path in files) and \
                all(_FOLDER.fullmatch(path.rstrip('/')) for path in folders)
        except (ValueError, TypeError, AttributeError, RecursionError):
            raise MirrorZipError('unreadable changes.json') from None
        if not ours:
            raise MirrorZipError('foreign path in changes.json')

    def _read_index(self, channel):
        """
        Returns:
            tuple[PackDecodeBase, dict[tuple[int, int], str]]: And the file the ZIP has for a range of full.pack,
                offset and size. Files of the same content share a range
        """
        try:
            index = PackDecodeBase(self._read(f'{channel}/index.pack'))
            index.validate_index()
            ranges = {}
            for path, info in index.fileinfo.items():
                name = data_name(channel, path)
                if info.data_size and name in self._files:
                    ranges[(info.data_start, info.data_size)] = name
        except PackDecodeError:
            raise MirrorZipError('unreadable index') from None
        return index, ranges

    def _check_latest(self):
        if 'packrepo' not in self._index:
            raise MirrorZipError('a file is missing')
        index = self._index['packrepo'][0]
        try:
            latest = LatestInfo.parse(self.latest_pack)
        except PackDecodeError:
            raise MirrorZipError('unreadable latest.pack') from None
        if (latest.version, latest.checksum) != (index.current_version, index.index_checksum):
            raise MirrorZipError('index of another release')

    @property
    def commit(self):
        """
        Returns:
            str: Version of the release as the updater knows it
        """
        return self._index['packrepo'][0].current_version

    @property
    def release(self):
        """
        Returns:
            str: '0.4.40', deploy/VERSION of the release. It is in every incremental ZIP, no two releases share it
        """
        info = self._index['packrepo'][0].fileinfo.get('deploy/VERSION')
        if info is None:
            raise MirrorZipError('no version')
        try:
            data = PackDecodeBase.decode_content(info, self._read(data_name('packrepo', 'deploy/VERSION')))
            return bytes(data).decode('ascii').strip()
        except (PackDecodeError, UnicodeDecodeError):
            raise MirrorZipError('unreadable version') from None

    def check_data(self):
        """
        Unpack every file once. One that is not what the index says would stop each update that uses this ZIP

        Raises:
            MirrorZipError:
        """
        for channel, (index, _) in self._index.items():
            for path, info in index.fileinfo.items():
                name = data_name(channel, path)
                if not info.data_size or name not in self._files:
                    continue
                data = self._read(name)
                try:
                    PackDecodeBase.decode_content(info, data)
                except PackDecodeError:
                    data = b''
                if len(data) != info.data_size:
                    raise MirrorZipError('a file is not what the index says')

    def holds(self, index, start, size):
        """
        Args:
            index (PackDecodeBase): Of a release of APC or of a component
            start (int): Offset in its full.pack
            size (int):

        Returns:
            bool: If the ZIP has these bytes. Another thread may ask while the ZIP is closed
        """
        return any((start, size) in ranges for own, ranges in self._index.values()
                   if (own.current_version, own.index_checksum) == (index.current_version, index.index_checksum))

    def reply(self, path, header=None):
        """
        Args:
            path (str): Of the update server, 'packrepo/<commit>/full.pack'
            header (str): Range header of the request

        Returns:
            tuple[int, bytes]: HTTP status and body. None if only the server can answer: an incremental ZIP has no file
                that did not change, a player who edited one needs it all the same
        """
        match = _PACK.fullmatch(path)
        if match is None:
            return None
        channel, version, kind = match.groups()
        index, ranges = self._index.get(channel, (None, None))
        if index is None or index.current_version != version:
            return None
        if kind != 'full':
            # The updater compares all files with the index then, and takes those that differ
            return 404, b''
        match = _RANGE.fullmatch(header or '')
        if match is None:
            return None
        start, end = int(match.group(1)), int(match.group(2)) + 1
        if start == 0 and end <= len(index.data):
            return 206, bytes(index.data[:end])
        name = ranges.get((start, end - start))
        return None if name is None else (206, self._read(name))
