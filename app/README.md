# APC Desktop

Electron opens the existing APC dashboard and its real `/api/status`,
`/api/config`, and `/api/control` endpoints. It does not duplicate the web UI,
bundle a Python runtime, install a backend, or run game commands on launch.

## Local backend (Linux ARM64)

Requires a graphical Linux desktop, Node.js 22+ and the existing bootstrapped
`AzurPromiliaCopilot/.venv`. Run as a regular desktop user, not root. Do not
disable Chromium's sandbox.

```sh
cd /path/to/redroid-phone/AzurPromiliaCopilot/app
npm ci
npm start
```

This starts `.venv/bin/python -E -s -B -u dashboard.py` on
`http://127.0.0.1:22467/` by default. Local mode reads `Webui.WebuiPort` from
the backend's `config/deploy.yaml` (falling back to `config/deploy.template.yaml`
and then 22467), matching the ALAS/SRC deployment convention. It always binds
to loopback. It waits for the child's successful bind and actual
API response before opening the window. An occupied port is an error; no
existing process is adopted, replaced, or stopped. Closing the app terminates
only its own dashboard child, never a process group, game, or external server.
Already-started automation remains under the dashboard supervisor's own
stop/TTL policy; use the dashboard Stop command before closing to stop a task.

Local startup is read-only. Controls require an explicit opt-in:

```sh
npm start -- --allow-control --serial 127.0.0.1:15562 --port 22468
```

No input is sent until the user actually invokes a control in the dashboard.
The Python backend is Linux-only; its wheel locks are Linux ARM64-only.

## Client mode (Linux, Windows, macOS)

```sh
npm ci
npm start -- --url http://127.0.0.1:22467
```

This opens an already-running dashboard and never launches or stops a backend.
For a remote Linux host, an SSH forward preserves the backend's loopback and
origin protections without exposing its unauthenticated control API:

```sh
ssh -N -L 22467:127.0.0.1:22467 user@backend-host
```

`https://your-dashboard.example/` is also accepted, but deployment must provide
authentication and a correctly configured reverse proxy. The current backend
deliberately rejects non-loopback Host and Origin headers; merely placing a
public HTTPS URL in this config does not deploy or authorize a remote server.
Never expose the raw dashboard publicly. Non-loopback HTTP, URL credentials,
query tokens, fragments, and subpaths are rejected. Certificates are verified.

Config precedence is CLI, environment, then JSON config. Environment variables:
`APC_DASHBOARD_URL`, `APC_BACKEND_DIR` (absolute project path), `APC_SERIAL`,
`APC_APP_PORT`, and `APC_APP_CONFIG` (JSON file). Pass `--config /path/config.json`
or place `config.json` in Electron's user-data directory:

- Linux: `${XDG_CONFIG_HOME:-~/.config}/azur-promilia-copilot/config.json`
- Windows: `%APPDATA%/azur-promilia-copilot/config.json`
- macOS: `~/Library/Application Support/azur-promilia-copilot/config.json`

```json
{"url": "http://127.0.0.1:22467/"}
```

For local mode the JSON fields are `backendDir`, `serial`, `port`, and
`allowControl` (boolean). Packaged clients need either `url` or `backendDir`;
source launches default to the parent project directory. For example:

```sh
./AzurPromiliaCopilot-0.1.0-linux-arm64.AppImage --backend-dir /absolute/path/AzurPromiliaCopilot
```

The renderer is sandboxed with no Node integration or preload bridge. Network
requests and navigation are restricted to the configured origin. Popups,
downloads, webviews, and permission requests are denied.

## Tests and packages

Policy/lifecycle tests use Node and the small npm dependencies, not Electron.
On Linux with `.venv` present they
also launch a real dashboard in a disposable directory, call its API, and
verify read-only behavior, port conflicts, and process ownership. No ADB,
game, private screenshots, or Electron SDK is needed for these tests:

```sh
ELECTRON_SKIP_BINARY_DOWNLOAD=1 npm ci --ignore-scripts --no-audit --no-fund
npm test
```

On each corresponding native build host, install normally with `npm ci`, then:

```sh
npm run dist -- --linux --arm64
npm run dist -- --linux --x64
npm run dist -- --win --x64
npm run dist -- --mac --arm64
npm run dist -- --mac --x64
```

The commands create AppImage/ZIP (Linux), portable EXE/ZIP (Windows), and ZIP
(macOS) in `dist/`. Packages contain the client only, not `.venv`, captured
images, credentials, or runtime data. They are unsigned; platform trust
warnings are expected. Signing/notarization and store distribution are not set up.

`.github/workflows/apc.yml` tests on native `ubuntu-24.04-arm` using the pinned
public Alasio commit, base hashed lock, and hashed OCR lock. Private replay tests
skip on public checkouts. Pushes and manual dispatch build native artifacts;
pull requests run tests only. Artifacts expire after 14 days. The workflow has
only `contents: read` permission and does not create releases or publish to stores.
