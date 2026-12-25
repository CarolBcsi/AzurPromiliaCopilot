"""
Build the pinned, APC-branded Alasio wheel.

    python deploy/build_alasio.py [--repo URL] [--commit SHA] [--work DIR] [--out DIR]

Steps:
    1. clone / fetch the Alasio repo at the pinned commit (deploy/alasio.lock) into --work
       and reset it to a clean tree (node_modules folders are kept as a cache)
    2. apply deploy/patches/*.patch (python fixes, committed locally so the wheel builder,
       which reads git objects, picks them up) and the APC branding
       (deploy/branding/apply_branding.py, frontend / webapp working tree only); the
       marker alasio/apc_build.json records the commit and the patches for
       deploy/check_alasio.py
    3. build the frontend (frontend/build) and the webapp (webapp/dist, webapp/release/app.asar)
       with pnpm --frozen-lockfile
    4. build the wheel with `python -m alasio.deploy_dev.wheel build --require-static`, so the
       branded app.asar is carried inside the wheel at alasio/deploy_data/webapp/app.asar.
       The shell self-update compares the installed resources/app.asar with that file: an
       app.asar that is not the one in the wheel is reverted to the wheel's on first start.
    5. verify the wheel, copy it to --out together with the extracted app.asar and a
       build-info.json (commit, sha256 of both files)

Requirements: git, node >= 22.22 with pnpm 10 (corepack), python >= 3.9 with uv or venv+pip.
The python package of the wheel is read from the git objects of HEAD by the upstream
builder: patches are committed, the branding (frontend / webapp only) is not.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile

from check_alasio import MARKER, expected_build

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
ASAR_IN_WHEEL = 'alasio/deploy_data/webapp/app.asar'


def read_lock():
    out = {}
    with open(os.path.join(HERE, 'alasio.lock'), encoding='utf-8') as f:
        for line in f:
            line = line.split('#', 1)[0].strip()
            if '=' in line:
                k, v = line.split('=', 1)
                out[k.strip()] = v.strip()
    return out


def run(cmd, cwd=None, env=None, check=True):
    print(f'+ {" ".join(cmd)}' + (f'   (cwd={cwd})' if cwd else ''), flush=True)
    return subprocess.run(cmd, cwd=cwd, env=env, check=check)


def git(args, cwd, check=True, capture=False):
    if capture:
        return subprocess.run(['git', *args], cwd=cwd, check=check, capture_output=True, text=True).stdout.strip()
    return run(['git', *args], cwd=cwd, check=check)


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def checkout(repo, commit, work):
    if not os.path.isdir(os.path.join(work, '.git')):
        os.makedirs(work, exist_ok=True)
        git(['init', '-q'], work)
        git(['remote', 'add', 'origin', repo], work)
    else:
        git(['remote', 'set-url', 'origin', repo], work)
    have = subprocess.run(['git', 'cat-file', '-e', f'{commit}^{{commit}}'], cwd=work, capture_output=True)
    if have.returncode != 0:
        # GitHub serves a commit by sha; fall back to a full fetch for servers that do not
        if git(['fetch', '--depth', '1', 'origin', commit], work, check=False).returncode != 0:
            git(['fetch', 'origin'], work)
    git(['checkout', '-q', '-f', '--detach', commit], work)
    # clean every untracked / ignored file, keep the dependency caches
    git(['clean', '-ffdxq', '-e', 'node_modules'], work)
    head = git(['rev-parse', 'HEAD'], work, capture=True)
    if head != commit:
        raise SystemExit(f'Checked out {head}, expected {commit}')


def apply_patches(work, commit):
    """
    Apply deploy/patches/*.patch to the python package and commit them on a detached HEAD,
    together with the marker alasio/apc_build.json (base commit, sha256 of every patch) that
    deploy/check_alasio.py reads from an installed wheel.

    The upstream wheel builder reads the python files from the git objects of HEAD, not from
    the working tree, so a patch of alasio/*.py only reaches the wheel as a commit. Author,
    committer and dates are fixed to the base commit, so the patched commit (and the wheel)
    are reproducible.
    """
    build = dict(expected_build(), commit=commit)
    patches = list(build['patches'])
    for name in patches:
        git(['apply', '--index', '--whitespace=nowarn', os.path.join(HERE, 'patches', name)], work)
    # The marker deploy/check_alasio.py compares an installed alasio with
    with open(os.path.join(work, 'alasio', MARKER), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(build, f, indent=2)
        f.write('\n')
    git(['add', f'alasio/{MARKER}'], work)
    date = git(['show', '-s', '--format=%cI', commit], work, capture=True)
    env = dict(os.environ, GIT_AUTHOR_NAME='APC build', GIT_AUTHOR_EMAIL='apc-build@localhost',
               GIT_COMMITTER_NAME='APC build', GIT_COMMITTER_EMAIL='apc-build@localhost',
               GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    message = 'APC patches on top of ' + commit + '\n\n' + '\n'.join(patches)
    run(['git', '-c', 'commit.gpgsign=false', 'commit', '-q', '--no-verify', '-m', message], cwd=work, env=env)
    patched = git(['rev-parse', 'HEAD'], work, capture=True)
    print(f'[build_alasio] patched commit {patched}: {patches}')
    return patched, patches


def pnpm_cmd():
    for name in ('pnpm', 'pnpm.cmd'):
        path = shutil.which(name)
        if path:
            return [path]
    corepack = shutil.which('corepack') or shutil.which('corepack.cmd')
    if corepack:
        return [corepack, 'pnpm']
    raise SystemExit('pnpm not found, install pnpm 10 or enable corepack')


def build_js(work):
    pnpm = pnpm_cmd()
    env = dict(os.environ)
    # The electron binary is not needed to build app.asar, the shell is packaged separately
    env['ELECTRON_SKIP_BINARY_DOWNLOAD'] = '1'
    env.setdefault('CI', 'true')
    for sub in ('frontend', 'webapp'):
        cwd = os.path.join(work, sub)
        run([*pnpm, 'install', '--frozen-lockfile'], cwd=cwd, env=env)
        run([*pnpm, 'run', 'build'], cwd=cwd, env=env)


def build_python(work, require_static=True):
    # Always an environment of its own: the install below puts a bare alasio into it. Pointed at the environment of an
    # installed APC it took the real one away (12-25)
    venv = os.path.join(work, '.venv-build')
    python = os.path.join(venv, 'Scripts', 'python.exe') if os.name == 'nt' else os.path.join(venv, 'bin', 'python')
    if not os.path.isfile(python):
        if shutil.which('uv'):
            run(['uv', 'venv', '-q', '--python', f'{sys.version_info[0]}.{sys.version_info[1]}', venv])
        else:
            run([sys.executable, '-m', 'venv', venv])
    # install the dependencies of the builder; the package itself is imported from the checkout (cwd)
    if shutil.which('uv'):
        run(['uv', 'pip', 'install', '-q', '--python', python, f'{work}[pack]'])
    else:
        run([python, '-m', 'pip', 'install', '-q', f'{work}[pack]'])
    env = dict(os.environ)
    env.pop('PYTHONPATH', None)
    dist = os.path.join(work, 'dist')
    shutil.rmtree(dist, ignore_errors=True)
    cmd = [python, '-m', 'alasio.deploy_dev.wheel', 'build', '--root', '.', '--folder', 'alasio']
    if require_static:
        cmd.append('--require-static')
    run(cmd, cwd=work, env=env)
    if require_static:
        # verify requires the frontend and the webapp members
        run([python, '-m', 'alasio.deploy_dev.wheel', 'verify', 'dist'], cwd=work, env=env)
    wheels = [f for f in os.listdir(dist) if f.endswith('.whl')]
    if len(wheels) != 1:
        raise SystemExit(f'Expected one wheel in {dist}, found {wheels}')
    return os.path.join(dist, wheels[0])


def main():
    lock = read_lock()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--repo', default=lock['repo'], help='Alasio git URL, default from deploy/alasio.lock')
    parser.add_argument('--commit', default=lock['commit'], help='full commit sha, default from deploy/alasio.lock')
    parser.add_argument('--work', default=os.path.join(REPO_ROOT, 'deploy', '.build', 'alasio'),
                        help='checkout / build directory')
    parser.add_argument('--out', default=os.path.join(REPO_ROOT, 'deploy', '.build', 'wheelhouse'),
                        help='output directory for the wheel, app.asar and build-info.json')
    parser.add_argument('--skip-js', action='store_true', help='reuse frontend/build and webapp/dist (dev only)')
    parser.add_argument('--no-static', action='store_true',
                        help='python-only wheel without frontend / webapp (CI lint and tests), not for packaging')
    parser.add_argument('--source', action='store_true',
                        help='only the patched and branded source in --work, nothing is built (CI frontend tests)')
    args = parser.parse_args()

    work = os.path.abspath(args.work)
    out = os.path.abspath(args.out)
    if args.source:
        checkout(args.repo, args.commit, work)
        apply_patches(work, args.commit)
        run([sys.executable, os.path.join(HERE, 'branding', 'apply_branding.py'), work])
        print(f'[build_alasio] source: {work}')
        return
    if args.no_static:
        checkout(args.repo, args.commit, work)
        apply_patches(work, args.commit)
        wheel = build_python(work, require_static=False)
        os.makedirs(out, exist_ok=True)
        shutil.copyfile(wheel, os.path.join(out, os.path.basename(wheel)))
        print(f'[build_alasio] python-only wheel: {os.path.join(out, os.path.basename(wheel))}')
        return
    if args.skip_js:
        print('[build_alasio] --skip-js: reusing the existing JS build output, no checkout reset')
    else:
        checkout(args.repo, args.commit, work)
        apply_patches(work, args.commit)
        run([sys.executable, os.path.join(HERE, 'branding', 'apply_branding.py'), work])
        build_js(work)
    wheel = build_python(work)

    # The asar the wheel carries is the one the shell must ship
    os.makedirs(out, exist_ok=True)
    for f in os.listdir(out):
        if f.endswith('.whl'):
            os.remove(os.path.join(out, f))
    wheel_out = os.path.join(out, os.path.basename(wheel))
    shutil.copyfile(wheel, wheel_out)
    asar_out = os.path.join(out, 'app.asar')
    with zipfile.ZipFile(wheel_out) as z:
        names = set(z.namelist())
        for required in (ASAR_IN_WHEEL, 'alasio/deploy_data/frontend/index.html'):
            if required not in names:
                raise SystemExit(f'{required} is missing from the wheel')
        with z.open(ASAR_IN_WHEEL) as src, open(asar_out, 'wb') as dst:
            shutil.copyfileobj(src, dst)
        index = z.read('alasio/deploy_data/frontend/index.html').decode('utf-8')
        if '<title>AzurPromiliaCopilot</title>' not in index:
            raise SystemExit('The frontend in the wheel is not branded')
    with open(asar_out, 'rb') as f:
        if b'AzurPromiliaCopilot' not in f.read():
            raise SystemExit('The app.asar in the wheel is not branded')
    patches = sorted(f for f in os.listdir(os.path.join(HERE, 'patches')) if f.endswith('.patch'))
    info = {
        'repo': args.repo,
        'commit': args.commit,
        'patches': patches,
        'patched_commit': git(['rev-parse', 'HEAD'], work, capture=True),
        'wheel': os.path.basename(wheel_out),
        'wheel_sha256': sha256(wheel_out),
        'app_asar_sha256': sha256(asar_out),
    }
    with open(os.path.join(out, 'build-info.json'), 'w', encoding='utf-8') as f:
        json.dump(info, f, indent=2)
    print(json.dumps(info, indent=2))


if __name__ == '__main__':
    main()
