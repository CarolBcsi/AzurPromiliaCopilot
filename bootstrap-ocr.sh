#!/usr/bin/env bash
# Optional OCR only. Never sync/remove base dependencies or contact a device.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
venv=$PWD/.venv
python=$venv/bin/python
[[ $(uname -sm) == 'Linux aarch64' ]] || { printf 'Linux aarch64 required\n' >&2; exit 1; }
[[ -x $python ]] || { printf 'Run bootstrap.sh first\n' >&2; exit 1; }
command -v uv >/dev/null
exec 9<"$venv"
flock -x 9
"$python" -I - "$venv" <<'PY'
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from packaging.requirements import Requirement
assert Path(sys.prefix) == Path(sys.argv[1]) and sys.prefix != sys.base_prefix
assert sys.version_info[:2] == (3, 13)
assert "include-system-site-packages = false" in (Path(sys.prefix) / "pyvenv.cfg").read_text().lower()
# Refuse to replace anything already installed in the shared virtualenv.
for raw in Path("requirements-ocr.lock").read_text().splitlines():
    if not raw or raw[0].isspace() or raw.startswith("#"):
        continue
    req = Requirement(raw.rstrip().removesuffix("\\").strip())
    if req.marker and not req.marker.evaluate():
        continue
    try:
        installed = version(req.name)
    except PackageNotFoundError:
        continue
    if not req.specifier.contains(installed, prereleases=True):
        raise SystemExit(f"Refusing to replace installed {req.name}=={installed} with {req}")
PY
use_uv() {
    env -i HOME="$HOME" PATH="$PATH" LANG=C.UTF-8 \
        UV_CACHE_DIR="$venv/.cache/uv" uv --no-config "$@"
}
use_uv pip install --python "$python" --default-index https://pypi.org/simple \
    --only-binary :all: --require-hashes -r requirements-ocr.lock
use_uv --offline pip check --python "$python"
"$python" -c 'from module.ocr import verify_models; print(verify_models())'
