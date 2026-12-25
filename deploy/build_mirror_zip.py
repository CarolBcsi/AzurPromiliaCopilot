"""
Build the update ZIP for Mirror酱 (mirrorchyan.com) from the update channel of a release.

    python deploy/build_mirror_zip.py [--site deploy/.build/packs/site] [--out deploy/.build/mirror]
                                      [--channel deploy/.build/packs/channel.json]

Input is site/ of deploy/build_packs.py, or a checkout of the `packs` branch. Output is one ZIP for all systems,
AzurPromiliaCopilot-update-<label>.zip, see module/gui/mirror_zip.py for what is in it and why. The same release
always gives the same ZIP.

It also prints how much of the ZIP is new for an install of each earlier release that has an update pack: about the size
of the incremental ZIP Mirror酱 will hand out. Not in it: the components, 2 MB in a release that changes Alasio, and the
changes.json of a few kB. --channel names those releases, else their commits are printed.

Requirements: a python with the wheel of deploy/build_alasio.py.
"""
import argparse
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, REPO_ROOT]
from assemble import PRODUCT  # noqa: E402

from alasio.deploy.pack.decode_base import PackDecodeBase  # noqa: E402
from module.gui.mirror_zip import MirrorZip  # noqa: E402


def log(msg):
    print(f'[build_mirror_zip] {msg}', flush=True)


def read(*path):
    with open(os.path.join(*path), 'rb') as f:
        return f.read()


def full_packs(site):
    """
    Returns:
        dict[str, bytes]: {'packrepo': , 'packdep/<name>': } full pack of each channel
    """
    with open(os.path.join(site, 'manifest.json'), encoding='utf-8') as f:
        version = json.load(f)['version']
    packs = {'packrepo': read(site, 'packrepo', version, 'full.pack')}
    folder = os.path.join(site, 'packdep')
    for name in sorted(os.listdir(folder)):
        versions = os.listdir(os.path.join(folder, name))
        if len(versions) != 1:
            raise SystemExit(f'Expected one version of {name}, found {sorted(versions)}')
        packs[f'packdep/{name}'] = read(folder, name, versions[0], 'full.pack')
    return packs


def cut(packs, latest_pack):
    """
    Returns:
        dict[str, bytes]: The files of the ZIP
    """
    files = {'packrepo/latest.pack': latest_pack}
    for channel, data in packs.items():
        pack = PackDecodeBase(data)
        pack.validate()
        files[f'{channel}/index.pack'] = bytes(pack.extract_index_pack())
        for info in pack.fileinfo.values():
            if not info.data_size:
                continue
            name, stored = f'{channel}/data/{info.sha1.hex()}', bytes(pack.catdata(info))
            if files.setdefault(name, stored) != stored:
                raise SystemExit(f'Two different files are both called {name}')
    return files


def write_zip(file, files):
    os.makedirs(os.path.dirname(os.path.abspath(file)), exist_ok=True)
    # Not compressed: the data of a pack is
    with zipfile.ZipFile(file, 'w', zipfile.ZIP_STORED) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(name)
            info.external_attr = 0o100644 << 16
            z.writestr(info, files[name])


def check(file, packs):
    """What the client gets for each request of the updater must be what the update server would have sent"""
    mirror = MirrorZip(file)
    count = 0
    for channel, data in packs.items():
        pack = PackDecodeBase(data)
        path = f'{channel}/{pack.current_version}/full.pack'
        size = len(pack.extract_index_pack())
        spans = [(0, 64), (0, size)]
        spans += [(info.data_start, info.data_size) for info in pack.fileinfo.values() if info.data_size]
        for start, size in spans:
            if mirror.reply(path, f'bytes={start}-{start + size - 1}') != (206, data[start:start + size]):
                raise SystemExit(f'The ZIP does not hold {path} {start}+{size}')
        count += len(spans)
    mirror.close()
    log(f'{count} requests answered as by the update server')


def read_site(site):
    packs = full_packs(site)
    return packs, cut(packs, read(site, 'packrepo', 'latest.pack'))


def new_since(site, packs, files):
    """
    Yields:
        tuple[str, int, int]: Commit of an earlier release, number and bytes of the files its ZIP does not have
    """
    full = PackDecodeBase(packs['packrepo'])
    folder = os.path.join(site, 'packrepo', full.current_version)
    for name in sorted(os.listdir(folder)):
        if not name.startswith('update_'):
            continue
        pack = PackDecodeBase(read(folder, name))
        # The update pack has data for what the old release lacks. Its index is in the ZIP under a name of its own
        new = {f'packrepo/data/{full.fileinfo[info.path].sha1.hex()}' for info in pack.fileinfo.values()
               if info.data_size and info.path in full.fileinfo}
        new |= {'packrepo/index.pack', 'packrepo/latest.pack'}
        yield pack.old_version, len(new), sum(len(files[path]) for path in new)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--site', default=os.path.join(HERE, '.build', 'packs', 'site'),
                        help='site/ of deploy/build_packs.py')
    parser.add_argument('--channel', default='', help='channel.json of deploy/build_packs.py')
    parser.add_argument('--out', default=os.path.join(HERE, '.build', 'mirror'), help='output directory')
    args = parser.parse_args()

    with open(os.path.join(args.site, 'manifest.json'), encoding='utf-8') as f:
        label = json.load(f)['label']
    packs, files = read_site(args.site)
    file = os.path.join(args.out, f'{PRODUCT}-update-{label}.zip')
    write_zip(file, files)
    check(file, packs)
    log(f'{file}: {len(files)} files, {os.path.getsize(file) / 1e6:.1f} MB')

    labels = {}
    if args.channel:
        with open(args.channel, encoding='utf-8') as f:
            labels = {release['version']: release['label'] for release in json.load(f)['line']}
    for commit, count, size in sorted(new_since(args.site, packs, files), key=lambda row: row[2]):
        log(f'new since {labels.get(commit, commit[:10])}: {count} files, {size / 1e6:.1f} MB')


if __name__ == '__main__':
    main()
