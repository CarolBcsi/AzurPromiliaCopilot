#!/usr/bin/env bash
# Linux ARM64; requires uv and the pinned local Alasio checkout. Never contacts ADB.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
project=$PWD
venv=$project/.venv
checkout=${ALASIO_SOURCE:-/root/game-script-refs/Alasio}
revision=591a8ac2173bcb83f101aba7e837ed39a79ca4d5
digest=6f44aab6f6bcdae916a0d965899b90efab79597b75a3e230a5c9c5a0cbbe07c5
source_dir=$venv/src/Alasio-$revision
version=3.13.3
python=$venv/bin/python
die() { printf '%s\n' "$*" >&2; exit 1; }
[[ $(uname -sm) == 'Linux aarch64' ]] || die 'This wheel lock is for Linux ARM64.'
command -v uv >/dev/null || die 'uv is required (tested with 0.7.2).'

# Check the installed payload, not just a branch pointer. Ignore interpreter caches.
fingerprint() (
    cd "$1"
    find alasio pyproject.toml README.md -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 |
        LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1
)
[[ $(fingerprint "$checkout") == "$digest" ]] || die "Alasio sources do not match $revision."

mkdir -p "$venv"
exec 9<"$venv"
flock -x 9
mkdir -p "$venv/tmp" "$venv/src"
# No inherited proxies, alternate indexes or user uv configuration.
use_uv() {
    env -i HOME="$HOME" PATH="$PATH" LANG=C.UTF-8 TMPDIR="$venv/tmp" \
        UV_CACHE_DIR="$venv/.cache/uv" UV_PYTHON_BIN_DIR="$venv/.python-bin" \
        uv --no-config "$@"
}
if [[ ! -x $python ]]; then
    [[ ! -e $venv/pyvenv.cfg ]] || die "Existing virtualenv is broken: $venv"
    if ! base=$(use_uv --offline python find --system --no-project "cpython@$version" 2>/dev/null); then
        use_uv python install --install-dir "$venv/.cpython" "cpython@$version"
        base=$venv/.cpython/cpython-$version-linux-aarch64-gnu/bin/python3.13
    fi
    "$base" -I -m venv "$venv"
fi
"$python" -I -c '
import platform, sys
from pathlib import Path
assert Path(sys.prefix) == Path(sys.argv[1]) and sys.prefix != sys.base_prefix
assert "include-system-site-packages = false" in (Path(sys.prefix) / "pyvenv.cfg").read_text().lower()
assert sys.implementation.name == "cpython" and platform.python_version() == sys.argv[2]
' "$venv" "$version" || die "Refusing to replace an incompatible shared virtualenv: $venv"

use_uv pip install --python "$python" --default-index https://pypi.org/simple \
    --only-binary :all: --require-hashes -r requirements-arm64.lock

# The stock setuptools wheel only lists the top-level package. Install the complete
# source tree as a local editable; its package data and bytecode stay inside .venv.
if [[ ! -d $source_dir ]]; then
    stage=$(mktemp -d "$venv/tmp/alasio.XXXXXXXX")
    tar -C "$checkout" --exclude='__pycache__' --exclude='*.pyc' -cf - alasio pyproject.toml README.md |
        tar -C "$stage" -xf -
    [[ $(fingerprint "$stage") == "$digest" ]] || die 'Alasio changed while copying.'
    mv -T "$stage" "$source_dir"
else
    [[ $(fingerprint "$source_dir") == "$digest" ]] || die "Installed Alasio source changed: $source_dir"
fi
# uv reinstalls explicit editables even when unchanged. Leave live users alone.
if ! "$python" -I - "$source_dir" <<'PY'
import json
import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
try:
    dist = distribution("alasio")
except PackageNotFoundError:
    sys.exit(1)
origin = json.loads(dist.read_text("direct_url.json") or "{}")
sys.exit(not (origin.get("url") == Path(sys.argv[1]).as_uri()
              and origin.get("dir_info", {}).get("editable") is True))
PY
then
    use_uv --offline pip install --python "$python" --no-deps --no-build-isolation -e "$source_dir"
fi
use_uv --offline pip check --python "$python"

cd "$venv"
"$python" -I - "$source_dir" <<'PY'
import sys
from pathlib import Path
import alasio
import cv2
import numpy as np
from PIL import Image
from alasio.base.scheduler.scheduler import AlasioScheduler
from alasio.base.scheduler.scheduler_task import SchedulerTask
from alasio.base.scheduler.task_entry import alasio_task
from alasio.device.base import DeviceBase
from alasio.device.config import DeviceConfig

assert Path(alasio.__file__).resolve().parent == Path(sys.argv[1]) / "alasio"
assert issubclass(AlasioScheduler, SchedulerTask)
assert alasio_task("Probe")(lambda: 42)() == 42
frame = np.asarray(Image.new("RGB", (3, 2), (255, 0, 0)))
device = DeviceBase(DeviceConfig())
device.set_image(frame)
assert cv2.cvtColor(device.image, cv2.COLOR_RGB2BGR)[0, 0].tolist() == [0, 0, 255]
PY
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 "$python" -IB -m pytest -q -c /dev/null \
    --import-mode=importlib -p no:cacheprovider -o 'markers=parallel: upstream scheduling marker' \
    "$checkout/tests/base/scheduler/test_scheduler_task.py" \
    "$checkout/tests/base/scheduler/test_task_record.py" "$checkout/tests/device/test_device_cache.py"
printf 'Ready: %s (Alasio %s)\n' "$python" "$revision"
