"""Render/install APC unit files only; never invoke systemctl or start processes."""
import argparse
import json
import os
import pwd
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent


def install(destdir, root, user, serial="127.0.0.1:15562", port=22467):
    if not root.is_absolute() or not destdir.is_absolute():
        raise ValueError("--root and --destdir must be absolute paths")
    if any(c in str(root) for c in "\r\n\0"):
        raise ValueError("Invalid root path")
    root = root.resolve()
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]*\$?", user):
        raise ValueError("Invalid service user")
    pwd.getpwnam(user)
    if not re.fullmatch(r"127\.0\.0\.1:[1-9][0-9]{0,4}", serial) or int(serial.split(":")[1]) > 65535:
        raise ValueError("Serial must be an explicit loopback port")
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Port must be 1..65535")
    for file in ("dashboard.py", "run", ".venv/bin/python", "deploy/systemd/daemon.py"):
        if not (root / file).is_file():
            raise ValueError(f"Missing installed backend file: {file}")
    files = {}
    for name in ("apc-dashboard.service", "apc-scheduler.service"):
        files[Path("etc/systemd/system") / name] = ((HERE / (name + ".in")).read_text().replace("@USER@", user), 0o644)
    # EnvironmentFile does not expand shell variables; JSON quoting handles spaces/backslashes.
    values = {"ROOT": json.dumps(str(root), ensure_ascii=False), "SERIAL": serial, "PORT": str(port)}
    env = re.sub(r"@(ROOT|SERIAL|PORT)@", lambda match: values[match[1]], (HERE / "apc.env.in").read_text())
    files[Path("etc/apc/apc.env")] = (env, 0o600)
    for relative, (content, _mode) in files.items():
        target = destdir / relative
        if target.is_symlink() or (target.exists() and target.read_text() != content):
            raise ValueError(f"Refusing to overwrite existing configuration: {target}")
    for relative, (content, mode) in files.items():
        target = destdir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
            with os.fdopen(fd, "w") as out:
                out.write(content)
        print(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destdir", type=Path, required=True, help="Staging directory, or / to install files only")
    parser.add_argument("--root", type=Path, default=HERE.parents[1])
    parser.add_argument("--user", required=True, help="Existing backend owner; must be able to read/write APC_ROOT")
    parser.add_argument("--serial", default="127.0.0.1:15562")
    parser.add_argument("--port", type=int, default=22467)
    args = parser.parse_args()
    try:
        install(args.destdir, args.root, args.user, args.serial, args.port)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")
    print("Files written only. No daemon reload, enable, start, or live changes performed.")


if __name__ == "__main__":
    main()
