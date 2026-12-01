"""
Check that the installed alasio is the build deploy/build_alasio.py makes today.

    python deploy/check_alasio.py

build_alasio.py writes alasio/apc_build.json into the wheel: the pinned commit and the sha256 of
every applied deploy/patches/*.patch. A wheel built before a patch was added or changed generates
other config files than CI does, without any error; this check names the difference instead.
Exit code 1 and a one-line message when the installed build is not the expected one.
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MARKER = 'apc_build.json'


def patch_sha256(path):
    # line endings normalized, a checkout with autocrlf must give the same hash
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read().replace(b'\r\n', b'\n')).hexdigest()


def expected_build():
    """
    Returns:
        dict: {'commit': str, 'patches': {name: sha256}} of deploy/alasio.lock and deploy/patches
    """
    commit = ''
    with open(os.path.join(HERE, 'alasio.lock'), encoding='utf-8') as f:
        for line in f:
            key, sep, value = line.split('#', 1)[0].partition('=')
            if sep and key.strip() == 'commit':
                commit = value.strip()
    folder = os.path.join(HERE, 'patches')
    patches = {name: patch_sha256(os.path.join(folder, name))
               for name in sorted(os.listdir(folder)) if name.endswith('.patch')}
    return {'commit': commit, 'patches': patches}


def installed_build():
    """
    Returns:
        dict | None: content of the marker in the installed alasio, None if it has none
    """
    import importlib.util
    spec = importlib.util.find_spec('alasio')
    if spec is None or not spec.submodule_search_locations:
        return None
    for folder in spec.submodule_search_locations:
        path = os.path.join(folder, MARKER)
        if os.path.isfile(path):
            with open(path, encoding='utf-8') as f:
                return json.load(f)
    return None


def check_alasio():
    """
    Returns:
        str: '' if the installed alasio is the expected build, otherwise what differs
    """
    expected = expected_build()
    installed = installed_build()
    if installed is None:
        return 'the installed alasio was not built by deploy/build_alasio.py (no alasio/apc_build.json)'
    if installed.get('commit') != expected['commit']:
        return (f'the installed alasio is built on {installed.get("commit")}, '
                f'deploy/alasio.lock pins {expected["commit"]}')
    have = installed.get('patches', {})
    missing = [name for name in expected['patches'] if name not in have]
    if missing:
        return f'the installed alasio lacks patch {", ".join(missing)}'
    changed = [name for name, sha in expected['patches'].items() if have[name] != sha]
    if changed:
        return f'the installed alasio has an older version of patch {", ".join(changed)}'
    extra = [name for name in have if name not in expected['patches']]
    if extra:
        return f'the installed alasio has patch {", ".join(extra)} that deploy/patches no longer has'
    return ''


def main():
    problem = check_alasio()
    if problem:
        print(f'Stale alasio: {problem}; rebuild it with python deploy/build_alasio.py and reinstall the wheel',
              file=sys.stderr)
        raise SystemExit(1)
    build = expected_build()
    print(f'alasio is the expected build: {build["commit"][:7]} + {len(build["patches"])} patches')


if __name__ == '__main__':
    main()
