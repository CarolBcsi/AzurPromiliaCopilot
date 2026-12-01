"""Stage the pinned Linux ARM64 desktop backend; never contacts an Android device.

Run with the bootstrapped .venv/bin/python. Build-time downloads are SHA-256
pinned official Ubuntu/scrcpy artifacts. The resulting application installs
offline and does not depend on this checkout, uv, pip, or a host Python.
"""

import argparse
import ast
import base64
import hashlib
import json
import platform
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.request
from importlib import metadata
from pathlib import Path

ALASIO_REVISION = "591a8ac2173bcb83f101aba7e837ed39a79ca4d5"
ALASIO_TREE = "6f44aab6f6bcdae916a0d965899b90efab79597b75a3e230a5c9c5a0cbbe07c5"
PYTHON_VERSION = "3.13.3"
SCRCPY_VERSION = "3.3.4"
SCRCPY_SHA256 = "8588238c9a5a00aa542906b6ec7e6d5541d9ffb9b5d0f6e1bc0e365e2303079e"
UBUNTU = "https://ports.ubuntu.com/ubuntu-ports/pool/"
# Published Ubuntu Jammy ARM64 package hashes, not hashes of arbitrary host files.
DEBS = {
    "adb": ("universe/a/android-platform-system-core/adb_10.0.0+r36-9_arm64.deb", "bc1ea824462fb720ce17042126427ed70ab574686c1e1defca89c7100ae720fd"),
    "android-libadb": ("universe/a/android-platform-system-core/android-libadb_10.0.0+r36-9_arm64.deb", "11dae32aafa2a104d39efc3ee372b1d7da8dffb8832c30d749eec0d1054b4423"),
    "android-libbase": ("universe/a/android-platform-system-core/android-libbase_10.0.0+r36-9_arm64.deb", "5910ad87f61c6f83c541b44b4a1a1f06ddc9538414863dacd6912dad1d411324"),
    "android-libboringssl": ("universe/a/android-platform-external-boringssl/android-libboringssl_10.0.0+r36-1_arm64.deb", "7b84971ed8659c5d40c8ffb401db72c5820352f2a61017c3a8fa342593766cc0"),
    "android-libcrypto-utils": ("universe/a/android-platform-system-core/android-libcrypto-utils_10.0.0+r36-9_arm64.deb", "1d04dcc3b3b01e3484e19c4fdd3443993e3baf4d15e3a0b056358b3813d3b699"),
    "android-libcutils": ("universe/a/android-platform-system-core/android-libcutils_10.0.0+r36-9_arm64.deb", "02d1e266c3b3405f782a3bf1e198233d9f3a6db3455e55761229c9c766c093b6"),
    "android-liblog": ("universe/a/android-platform-system-core/android-liblog_10.0.0+r36-9_arm64.deb", "e22238d9e6a62f2cb9f8307ab6bc9d4782c7b6374e9d5fc374dd9206c643b826"),
    "libusb-1.0-0": ("main/libu/libusb-1.0/libusb-1.0-0_1.0.25-1ubuntu2_arm64.deb", "bb0303850b6a03173ff0a4dbda011b52dbdd55a0b29958e981ae568398bb1ba1"),
    "libudev1": ("main/s/systemd/libudev1_249.11-0ubuntu3.23_arm64.deb", "23f6d546ce43012ddc5b24bf9428fd74be20e161f90058287af612f590e82731"),
    "libstdc++6": ("main/g/gcc-12/libstdc++6_12.3.0-1ubuntu1~22.04.3_arm64.deb", "59d244119e6129c7e9c0897491c0e210e925d15881b2dedcf8965ceb4fbf1aa3"),
    "libgcc-s1": ("main/g/gcc-12/libgcc-s1_12.3.0-1ubuntu1~22.04.3_arm64.deb", "46626e1af6b159061e055f843654ee1f0f1e65fa280331ed47ee76ba1b1f6045"),
    "gcc-12-base": ("main/g/gcc-12/gcc-12-base_12.3.0-1ubuntu1~22.04.3_arm64.deb", "b2bc566681989941dd059d6391b01c41854857f26d83c53358287d620dfb0fd4"),
    "zlib1g": ("main/z/zlib/zlib1g_1.2.11.dfsg-2ubuntu9.2_arm64.deb", "cfd99d1ca41e710fdd3f68bfdc4d36dd24e14377656764f00b215b89cf6976e8"),
}
# Corresponding source and Debian build instructions for the LGPL native libs.
NATIVE_SOURCES = [
    ("main/s/systemd/systemd_249.11.orig.tar.gz", "305ba81cc33593bc2e8e9d6dc7f964b1c0a9303155fced5e6b1d236577441bf2"),
    ("main/s/systemd/systemd_249.11-0ubuntu3.23.debian.tar.xz", "149803061ffbd7b5deb82747a58fe482d9ff23849bfbed40aac19ccae1462c81"),
    ("main/libu/libusb-1.0/libusb-1.0_1.0.25.orig.tar.bz2", "8a28ef197a797ebac2702f095e81975e2b02b2eeff2774fa909c78a74ef50849"),
    ("main/libu/libusb-1.0/libusb-1.0_1.0.25-1ubuntu2.debian.tar.xz", "d74ef813effd4678beb52893b592724c531262c78514e7748d669d37d650b7a9"),
]


def sha256(file):
    with Path(file).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def copy(file, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(file, destination)


def download(url, digest, cache):
    cache.mkdir(parents=True, exist_ok=True)
    destination = cache / digest
    if destination.is_file() and sha256(destination) == digest:
        return destination
    print(f"Downloading {url}", flush=True)
    import certifi
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as stream:
            temporary = Path(stream.name)
            with urllib.request.urlopen(url, context=ssl.create_default_context(cafile=certifi.where()), timeout=90) as response:
                shutil.copyfileobj(response, stream)
        if sha256(temporary) != digest:
            raise ValueError(f"SHA-256 mismatch: {url}")
        temporary.replace(destination)
        return destination
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def fingerprint(root):
    files = [root / "README.md", root / "pyproject.toml"]
    files += [file for file in (root / "alasio").rglob("*") if file.is_file()
              and "__pycache__" not in file.parts and file.suffix != ".pyc"]
    records = "".join(f"{sha256(file)}  {file.relative_to(root).as_posix()}\n"
                      for file in sorted(files, key=lambda p: p.relative_to(root).as_posix()))
    return hashlib.sha256(records.encode()).hexdigest()


def copy_tree(source, destination, *, exclude=()):
    for file in source.rglob("*"):
        relative = file.relative_to(source)
        if any(part in {"__pycache__", ".git", *exclude} for part in relative.parts) or file.suffix == ".pyc":
            continue
        if file.is_file():
            if not file.resolve().is_relative_to(source.resolve()):
                raise ValueError(f"External source symlink: {file}")
            copy(file, destination / relative)


def stage_python(project, runtime):
    if platform.python_version() != PYTHON_VERSION or sys.prefix == sys.base_prefix:
        raise ValueError(f"Build with the pinned .venv CPython {PYTHON_VERSION}")
    if Path(sys.prefix).resolve() != (project / ".venv").resolve():
        raise ValueError("Build interpreter must be PROJECT/.venv/bin/python")
    base = Path(sys.base_prefix)
    copy_tree(base / "lib", runtime / "lib", exclude=("site-packages",))
    # uv rewrites these build variables to the host install path. Keep sysconfig
    # usable after every relocation, including virtualenv creation by an updater.
    for file in (runtime / "lib/python3.13").glob("_sysconfigdata_*.py"):
        tree = ast.parse(file.read_text())
        assignment = next(node for node in tree.body if isinstance(node, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == "build_time_vars" for target in node.targets))
        variables = ast.literal_eval(assignment.value)
        variables = {key: value.replace(str(base), "@APC_PREFIX@") if isinstance(value, str) else value
                     for key, value in variables.items()}
        file.write_text("import sys as _sys\nbuild_time_vars = " + repr(variables) + "\n"
                        "build_time_vars = {key: value.replace('@APC_PREFIX@', _sys.base_prefix) "
                        "if isinstance(value, str) else value for key, value in build_time_vars.items()}\n")
    for name in ("python", "python3", "python3.13"):
        copy(base / "bin/python3.13", runtime / "bin" / name)
    site = runtime / "lib/python3.13/site-packages"
    from packaging.requirements import Requirement
    locked = {}
    for name in ("requirements-arm64.lock", "requirements-ocr.lock"):
        for line in (project / name).read_text().splitlines():
            if not line or line[0].isspace() or line.startswith("#"):
                continue
            req = Requirement(line.rstrip().removesuffix("\\").strip())
            if req.marker and not req.marker.evaluate():
                continue
            dist = metadata.distribution(req.name)
            if not req.specifier.contains(dist.version):
                raise ValueError(f"Installed {req.name}=={dist.version} differs from {req}")
            locked[req.name] = dist
    locked["alasio"] = metadata.distribution("alasio")
    for name, dist in sorted(locked.items()):
        for entry in dist.files or []:
            relative = Path(str(entry))
            if (relative.is_absolute() or ".." in relative.parts or "__pycache__" in relative.parts
                    or relative.suffix == ".pyc" or relative.name.startswith("__editable__")
                    or relative.name in {"direct_url.json", "uv_cache.json", "RECORD"}):
                continue
            file = Path(dist.locate_file(entry))
            # RECORD verifies the actual installed wheel payload, not just versions.
            if entry.hash:
                actual = base64.urlsafe_b64encode(hashlib.new(entry.hash.mode, file.read_bytes()).digest()).decode().rstrip("=")
                if actual != entry.hash.value:
                    raise ValueError(f"Installed wheel file changed: {name}/{relative}")
            copy(file, site / relative)
    alasio = Path(sys.prefix) / "src" / f"Alasio-{ALASIO_REVISION}"
    if fingerprint(alasio) != ALASIO_TREE:
        raise ValueError("Installed Alasio source differs from the bootstrap pin")
    copy_tree(alasio / "alasio", site / "alasio")
    for name in ("README.md", "pyproject.toml"):
        copy(alasio / name, runtime.parent / "notices/Alasio" / name)
    (runtime.parent / "notices/Alasio/PROVENANCE.txt").write_text(
        f"Alasio by LmeSzinc\nhttps://github.com/LmeSzinc/Alasio/tree/{ALASIO_REVISION}\n"
        f"Pinned tree SHA-256: {ALASIO_TREE}\n"
        "Upstream does not declare a license at this revision. Bundled at the project owner's direction.\n"
        "This notice does not grant a license or relicense upstream source.\n")
    return {name: dist.version for name, dist in sorted(locked.items())}


def stage_native(bundle, cache):
    runtime = bundle / "runtime"
    native = runtime / "lib/native"
    native.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="apc-native-") as temporary:
        extracted = Path(temporary)
        for relative, digest in DEBS.values():
            archive = download(UBUNTU + relative, digest, cache)
            subprocess.run(["dpkg-deb", "--extract", str(archive), str(extracted)], check=True)
        copy(extracted / "usr/lib/android-sdk/platform-tools/adb", runtime / "bin/adb")
        for file in extracted.rglob("*"):
            if ".so" in file.name and file.is_file():
                copy(file, native / file.name)
            elif file.is_file() and "doc" in file.parts and file.name in {"copyright", "NOTICE.gz"}:
                copy(file, bundle / "notices/native" / file.parent.name / file.name)
    for relative, digest in NATIVE_SOURCES:
        copy(download(UBUNTU + relative, digest, cache), bundle / "notices/native/sources" / Path(relative).name)
    (bundle / "notices/native/README.txt").write_text(
        "Native binaries are unmodified official Ubuntu Jammy ARM64 packages.\n"
        "Package URLs and SHA-256 hashes are recorded in manifest.json. Copyright/NOTICE files are retained.\n"
        "LGPL libusb/libudev corresponding source and Debian build instructions are in sources/.\n"
        "These shared libraries may be replaced in runtime/lib/native; no signature check prevents relinking.\n")
    url = f"https://github.com/Genymobile/scrcpy/releases/download/v{SCRCPY_VERSION}/scrcpy-server-v{SCRCPY_VERSION}"
    copy(download(url, SCRCPY_SHA256, cache), bundle / f"source/vendor/scrcpy/scrcpy-server-v{SCRCPY_VERSION}")
    license_url = f"https://raw.githubusercontent.com/Genymobile/scrcpy/v{SCRCPY_VERSION}/LICENSE"
    copy(download(license_url, "5e6597827749877cca06765747bf29ed9205ed5021c6aec1ad42373711bcda05", cache),
         bundle / "notices/scrcpy/LICENSE")


def stage_source(project, source):
    for name in ("apc.py", "dashboard.py", "run"):
        copy(project / name, source / name)
    for name in ("module", "web"):
        copy_tree(project / name, source / name)
    for file in (project / "assets").rglob("*"):
        if file.is_file() and file.suffix in {".png", ".json"}:
            copy(file, source / file.relative_to(project))
    for name in ("script_assets.py", "import_metadata.py", "soak.py"):
        if (project / "tools" / name).is_file():
            copy(project / "tools" / name, source / "tools" / name)
    copy(project / "config/deploy.template.yaml", source / "config/deploy.template.yaml")
    for name in ("requirements-arm64.lock", "requirements-ocr.lock"):
        copy(project / name, source.parent / "notices" / name)


SMOKE = r'''
import importlib, json, os, pathlib, sys
root = pathlib.Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root / "source"))
def audit(event, args):
    if event in {"subprocess.Popen", "os.system", "socket.connect", "socket.bind", "socket.getaddrinfo"}:
        raise RuntimeError("Offline smoke forbids device/network/process actions: " + event)
sys.addaudithook(audit)
import ssl, sqlite3, ctypes, bz2, lzma, sysconfig
import numpy as np
import cv2, alasio, onnxruntime, rapidocr
from PIL import Image
from alasio.base.scheduler.scheduler import AlasioScheduler
from alasio.device.base import DeviceBase
from alasio.device.config import DeviceConfig
from module.ocr import verify_models, recognize
from module.scrcpy import _verified_server
for name in ("dashboard", "apc", "module.main", "module.config.config", "module.home_farm", "module.soak"):
    importlib.import_module(name)
assert pathlib.Path(sys.prefix).resolve() == root / "runtime", sys.prefix
assert sysconfig.get_config_var("prefix") == str(root / "runtime")
assert sysconfig.get_config_var("LIBDIR") == str(root / "runtime/lib")
for mod in (np, cv2, alasio, onnxruntime, rapidocr):
    assert pathlib.Path(mod.__file__).resolve().is_relative_to(root), mod.__file__
assert all(not entry or pathlib.Path(entry).resolve().is_relative_to(root) for entry in sys.path), sys.path
device = DeviceBase(DeviceConfig())
device.set_image(np.asarray(Image.new("RGB", (3, 2), (255, 0, 0))))
assert cv2.cvtColor(device.image, cv2.COLOR_RGB2BGR)[0, 0].tolist() == [0, 0, 255]
assert len(verify_models()) == 2
assert recognize(np.full((64, 256, 3), 255, dtype=np.uint8)) == []
assert _verified_server().is_file()
assert (root / "source/.venv/bin/python").is_file()
print(json.dumps({"ok": True, "python": sys.version.split()[0], "alasio": alasio.__version__, "ocr": "offline inference passed", "root": str(root)}))
'''


def smoke_test(bundle, project):
    with tempfile.TemporaryDirectory(prefix="apc-relocated-") as temporary:
        root = Path(temporary)
        resources = root / "read only resources"
        shutil.copytree(bundle, resources / "backend")
        # Exercise the actual Electron first-launch module from an unrelated path.
        script = """
const {prepareBundledBackend} = require(process.argv[1]);
prepareBundledBackend({resourcesPath:process.argv[2],userData:process.argv[3]})
  .then(result=>console.log(JSON.stringify(result))).catch(error=>{console.error(error);process.exit(1)});
"""
        result = subprocess.run(["node", "-e", script, str(project / "app/backend.js"),
                                 str(resources), str(root / "user data")], check=True, capture_output=True, text=True)
        installed = json.loads(result.stdout)
        env = {"HOME": str(root), "LANG": "C.UTF-8", **installed["env"]}
        subprocess.run([installed["pythonPath"], "-E", "-s", "-B", "-c", SMOKE,
                        str(Path(installed["backendDir"]).parent)], cwd=root, env=env, check=True, timeout=120)
        # Use the loader's listing mode only: this does not execute ADB main().
        adb = Path(installed["env"]["APC_ADB"])
        listing = subprocess.run(["/lib/ld-linux-aarch64.so.1", "--list", str(adb)],
                                 check=True, capture_output=True, text=True, env=env)
        if "not found" in listing.stdout:
            raise ValueError(listing.stdout)
        for line in listing.stdout.splitlines():
            if "=> /" in line and "libc.so" not in line and "libm.so" not in line and "libpthread.so" not in line:
                resolved = line.split("=> ", 1)[1].split(" (", 1)[0]
                if not Path(resolved).is_relative_to(Path(installed["backendDir"]).parent):
                    raise ValueError(f"Unbundled native dependency: {line}")
        print("Relocated backend + native dependency smoke passed (no ADB invocation).", flush=True)


def build(args):
    if platform.system() != "Linux" or platform.machine() not in {"aarch64", "arm64"}:
        raise ValueError("Only Linux ARM64 backend builds are supported")
    if not re.fullmatch(r"[0-9][A-Za-z0-9.+_-]{0,79}", args.version):
        raise ValueError("Invalid backend version")
    project = args.project.resolve()
    output = args.output.resolve()
    if output.exists():
        raise ValueError(f"Output already exists; choose a fresh output directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".backend-build-", dir=output.parent) as temporary:
        bundle = Path(temporary) / "backend"
        bundle.mkdir()
        print("Staging pinned CPython and wheel payloads...", flush=True)
        packages = stage_python(project, bundle / "runtime")
        stage_source(project, bundle / "source")
        stage_native(bundle, args.cache_dir)
        files = {}
        for file in sorted(bundle.rglob("*")):
            if file.is_symlink():
                raise ValueError(f"Bundle must not contain symlinks: {file}")
            if file.is_file():
                files[file.relative_to(bundle).as_posix()] = {"sha256": sha256(file), "size": file.stat().st_size,
                                                            "executable": bool(file.stat().st_mode & 0o111)}
        manifest = {
            "schemaVersion": 1, "version": args.version, "target": "linux-arm64",
            "source": "source", "runtime": "runtime", "python": "runtime/bin/python3",
            "adb": "runtime/bin/adb", "scrcpyServer": f"source/vendor/scrcpy/scrcpy-server-v{SCRCPY_VERSION}",
            "minimumGlibc": "2.35", "offline": True, "pythonVersion": PYTHON_VERSION,
            "stateDirectories": ["config", "log", "runs", "state"], "packages": packages,
            "alasio": {"revision": ALASIO_REVISION, "treeSha256": ALASIO_TREE,
                       "source": "https://github.com/LmeSzinc/Alasio", "license": "not declared by upstream"},
            "nativePackages": {name: {"url": UBUNTU + item[0], "sha256": item[1]} for name, item in DEBS.items()},
            "files": files,
        }
        (bundle / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        if args.smoke_test:
            smoke_test(bundle, project)
        bundle.rename(output)
    print(json.dumps({"output": str(output), "files": len(files), "bytes": sum(row["size"] for row in files.values()),
                      "target": "linux-arm64", "offline": True}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    project = Path(__file__).resolve().parents[1]
    parser.add_argument("--project", type=Path, default=project)
    parser.add_argument("--output", type=Path, default=project / "app/build/backend")
    parser.add_argument("--version", required=True)
    parser.add_argument("--cache-dir", type=Path, default=Path.home() / ".cache/apc-desktop-build")
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()
    try:
        build(args)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Backend build failed: {exc}\n")


if __name__ == "__main__":
    main()
