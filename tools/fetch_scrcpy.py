"""Explicitly install the SHA-256-pinned official scrcpy 3.3.4 server."""

import argparse
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import urllib.request


def fetch_server(destination=None):
    from module import scrcpy

    destination = Path(destination) if destination is not None else scrcpy.server_path()
    url = (
        f"https://github.com/Genymobile/scrcpy/releases/download/v{scrcpy.VERSION}/"
        f"scrcpy-server-v{scrcpy.VERSION}"
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        # Use the destination filesystem so replacement is atomic.
        with tempfile.NamedTemporaryFile(
            dir=destination.parent, prefix=f".{destination.name}.", suffix=".tmp", delete=False,
        ) as output:
            temporary = Path(output.name)
            digest = hashlib.sha256()
            with urllib.request.urlopen(url, timeout=60) as response:
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
                    digest.update(chunk)
            if digest.hexdigest() != scrcpy.DIGEST:
                raise ValueError(f"scrcpy {scrcpy.VERSION} server SHA-256 mismatch")
            output.flush()
            os.fsync(output.fileno())
        temporary.replace(destination)
        return destination
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path,
        help="destination (default: APC_SCRCPY_SERVER or PROJECT/state/tools/scrcpy-server)",
    )
    args = parser.parse_args(argv)
    try:
        destination = fetch_server(args.output)
    except (OSError, ValueError) as exc:
        print(f"scrcpy installation failed: {exc}", file=sys.stderr)
        return 1
    print(f"Installed verified scrcpy server: {destination}")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.exit(main())
