# APC 24/7 Local Daemon

These units use the existing Linux ARM64 backend and its existing Supervisor.
They do not install Python, Alasio, OCR, ADB, a game, or an emulator. Provision
the backend with `bootstrap.sh` and `bootstrap-ocr.sh` before deployment.
No unit is installed, enabled, or started by checking out these files.

## Services

| Unit | Behavior |
| --- | --- |
| `apc-dashboard.service` | Permanent loopback dashboard, port 22467. No game command on startup. UI controls are enabled. |
| `apc-scheduler.service` | Optional continuous `schedule --forever`, started through the dashboard's CSRF-protected API only when idle. |

`schedule` has `expires_at: null`; this is the continuous scheduler, not
`unattended24h`. The scheduler retains the same per-device CLI and routine
flocks as UI/CLI tasks. The keeper never starts a second CLI worker itself.
An active supervisor or an external device lock makes it exit successfully
without adoption, waiting, or automatic takeover. To run it after that owner
finishes, explicitly restart the scheduler unit.

The dashboard uses `Type=notify`: readiness is reported only after a successful
loopback bind. A private readiness record identifies that process and its CSRF
token. The keeper checks this record and the real `/api/status` before sending
`POST /api/control` with `action: schedule`. It will not control another server
which happens to occupy the same port.

## Stage and Inspect

From the APC project directory, stage configuration without touching systemd:

```sh
.venv/bin/python deploy/systemd/install.py \
  --destdir /tmp/apc-systemd-stage \
  --root /root/redroid-phone/AzurPromiliaCopilot --user root
systemd-analyze verify /tmp/apc-systemd-stage/etc/systemd/system/apc-dashboard.service \
  /tmp/apc-systemd-stage/etc/systemd/system/apc-scheduler.service
```

Use the existing backend owner as `--user`. A regular service account is
preferred when the project is outside `/root`; it must have access to the
project, `.venv`, local device endpoint, and writable `config`, `runs`, and
`log` directories. This installer does not create accounts or change project
ownership. Both units must run under the same backend owner.

The generated `/etc/apc/apc.env` is mode 0600:

```sh
APC_ROOT="/root/redroid-phone/AzurPromiliaCopilot"
APC_SERIAL=127.0.0.1:15562
APC_PORT=22467
```

`--serial` and `--port` customize those values at install time. `APC_PORT` is
the daemon's explicit override; keep Web/App `config/deploy.yaml` aligned
when changing it. The default 22467 follows ALAS 22267 and SRC 22367, while
22268 remains the OCR port. The bind address is always `127.0.0.1` and cannot
be changed by an environment variable. Do not expose this unauthenticated
dashboard publicly. Use an SSH forward for remote access.

## Install and Enable

These are administrator actions, not commands run by the installer. Coordinate
with the current dashboard/supervisor owner first; do not stop, replace, or
adopt existing live work just to install the units. There must not already be
another dashboard on 22467. A port conflict fails startup instead of taking it
over. Installation is idempotent and refuses to overwrite different existing
unit/environment files; review and edit those files deliberately for upgrades.

```sh
sudo /root/redroid-phone/AzurPromiliaCopilot/.venv/bin/python \
  /root/redroid-phone/AzurPromiliaCopilot/deploy/systemd/install.py \
  --destdir / --root /root/redroid-phone/AzurPromiliaCopilot --user root
sudo systemctl daemon-reload
sudo systemctl enable --now apc-dashboard.service
```

Dashboard: `http://127.0.0.1:22467/`. Install both unit files, but enable the
scheduler only when autonomous game work on the configured device is wanted:

```sh
sudo systemctl enable --now apc-scheduler.service
```

Both enabled units start on boot without a desktop login. Enabling the
scheduler is the explicit authorization to start configured tasks at boot.
The scheduler connects its explicit loopback ADB endpoint and waits up to 45
seconds for that device before starting the keeper; failure uses systemd's
bounded restart policy and sends no game input.
No game/emulator startup service is installed here; those must be available
separately. Task cadence and next-run times remain in the existing scheduler
configuration, not in a second systemd timer or cron loop.

## Ownership and Recovery

- The keeper stores a private run-token receipt, not a PID to kill. A keeper
  process restart resumes monitoring only that exact recorded schedule. An
  unrecorded active worker is left alone, even if its mode is also `schedule`.
- On SIGTERM, it compares token, serial, mode, and start time under the same
  supervisor control lock, then writes the existing token-specific stop
  request. It uses the existing reaper if that run's monitor died. It never
  sends generic HTTP `stop`, which cannot express an expected token and could
  race with a replacement UI task. It never adopts or signals a foreign PID.
- UI Stop is honored: the keeper exits successfully and does not immediately
  relaunch the schedule. To remain stopped across reboot, also disable the
  scheduler unit. `systemctl restart apc-scheduler` deliberately starts again.
- Unexpected worker exit makes the keeper fail; systemd retries after 15
  seconds. Dashboard process failures retry after 10 seconds. Each unit is
  limited to five starts per five minutes; persistent faults stay failed for
  operator attention instead of launching unlimited loops. After fixing the
  fault, use `systemctl reset-failed` followed by `systemctl start`.
- Dashboard restarts rotate CSRF without creating another schedule. The
  keeper allows 60 seconds of HTTP unavailability before stopping only its
  own schedule and failing. Manual dashboard stop/restart propagates to an
  active scheduler keeper via `PartOf`; the dependency order lets it stop
  its owned schedule first.
- The dashboard deliberately uses `KillMode=process`, preserving independent
  supervisors possibly started by UI users. systemd may warn about this
  non-default mode. `KillMode=control-group` would kill those unrelated runs
  on an HTTP restart. The optional scheduler unit uses normal cgroup cleanup;
  actual workers are created by the dashboard's existing Supervisor.

An OS reboot clears all processes; the enabled scheduler then starts a fresh
continuous schedule through the same idle/lock checks. If a helper crashes
between the accepted HTTP start and writing its ownership receipt, recovery
fails closed: it leaves that unrecorded run alone and will not create a
duplicate. Use the dashboard to inspect/stop it before restarting the keeper.

## Operations

```sh
systemctl status apc-dashboard apc-scheduler
journalctl -u apc-dashboard -u apc-scheduler -n 100 --no-pager
sudo systemctl stop apc-scheduler
sudo systemctl disable apc-scheduler
```

Stopping the scheduler requests graceful termination of only its recorded
schedule. Existing bounded supervisor shutdown escalates within its own
process-identity checks. The unit allows 40 seconds for cleanup. Neither stop
nor disable issues a stop-game or ADB command. UI-owned runs remain managed
by the dashboard and must be stopped there when intended. The dashboard can
remain enabled while the scheduler is disabled.

Worker logs keep the supervisor's existing redaction/rotation. Service
lifecycle messages go to journald; apply the host's normal journal retention
policy. Do not distribute files under `runs/dashboard`, which contain private
ownership and CSRF records.

## Offline Verification

```sh
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -E -s -B -m pytest \
  -q -c /dev/null -p no:cacheprovider tests/test_daemon.py
```

Tests use temporary roots, ephemeral loopback ports, and inert sleep workers.
They exercise the actual HTTP and Supervisor APIs, not a game or ADB. No
systemctl operation, service installation, or access to live run state is
needed. Host boot integration must still be checked after an administrator
chooses to install and enable the units.
