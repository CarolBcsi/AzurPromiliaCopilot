#!/usr/bin/env bash
set -euo pipefail

APP_ROOT="/app"
DEFAULTS_DIR="/opt/apc-defaults"
CONFIG_DIR="${APP_ROOT}/config"
LOG_DIR="${APP_ROOT}/log"

mkdir -p "${CONFIG_DIR}" "${LOG_DIR}"

# Restore deploy.template.yaml when ./config is bind-mounted as an empty host directory
if [ ! -f "${CONFIG_DIR}/deploy.template.yaml" ] && [ -f "${DEFAULTS_DIR}/deploy.template.yaml" ]; then
    cp "${DEFAULTS_DIR}/deploy.template.yaml" "${CONFIG_DIR}/deploy.template.yaml"
fi

# Initialize or synchronize config/deploy.yaml with container paths & environment variables
/opt/venv/bin/python - <<'PY'
import os
import re
import secrets

config_dir = '/app/config'
tpl_path = os.path.join(config_dir, 'deploy.template.yaml')
cfg_path = os.path.join(config_dir, 'deploy.yaml')

created = False
if not os.path.isfile(cfg_path):
    with open(tpl_path, encoding='utf-8') as f:
        text = f.read()
    created = True
else:
    with open(cfg_path, encoding='utf-8') as f:
        text = f.read()

host = os.environ.get('APC_HOST', '0.0.0.0').strip() or '0.0.0.0'
port = os.environ.get('APC_PORT', '22467').strip() or '22467'
auto_update = os.environ.get('APC_AUTO_UPDATE', '').strip().lower()
env_pwd = os.environ.get('APC_PASSWORD', '')
ssl_key = os.environ.get('APC_SSL_KEY', '').strip()
ssl_cert = os.environ.get('APC_SSL_CERT', '').strip()

def sub_line(src: str, pattern: str, repl: str) -> str:
    out, _ = re.subn(pattern, repl, src, count=1)
    return out

if created:
    text = sub_line(text, r'(?m)^(  GitExecutable:).*$', r'\1 /usr/bin/git')
    text = sub_line(text, r'(?m)^(  PythonExecutable:).*$', r'\1 /opt/venv/bin/python')
    text = sub_line(text, r'(?m)^(  AdbExecutable:).*$', r'\1 /usr/bin/adb')
    text = sub_line(text, r'(?m)^(  ReplaceAdb:).*$', r'\1 false')
    text = sub_line(text, r'(?m)^(  AutoConnect:).*$', r'\1 false')
    text = sub_line(text, r'(?m)^(  InstallUiautomator2:).*$', r'\1 false')
    text = sub_line(text, r'(?m)^(  AutoUpdate:).*$', r'\1 false')

text = sub_line(text, r'(?m)^(Backend:\n(?:  #.*\n)*  Host:).*$', rf'\1 {host}')
text = sub_line(text, r'(?m)^(  Port:)\s*\d+\s*$', rf'\1 {port}')

if auto_update in ('true', '1', 'yes'):
    text = sub_line(text, r'(?m)^(  AutoUpdate:).*$', r'\1 true')
elif auto_update in ('false', '0', 'no'):
    text = sub_line(text, r'(?m)^(  AutoUpdate:).*$', r'\1 false')

if ssl_key:
    text = sub_line(text, r'(?m)^(  WebuiSSLKey:).*$', rf'\1 {ssl_key}')
if ssl_cert:
    text = sub_line(text, r'(?m)^(  WebuiSSLCert:).*$', rf'\1 {ssl_cert}')

# Alasio DeploymentGateMiddleware requires Backend.Password >= 8 chars for browser access
m = re.search(r'(?m)^  Password:\s*(.*?)\s*$', text)
cur_pwd = (m.group(1).strip() if m else '')
if cur_pwd in ('', 'null', '~', "''", '""'):
    cur_pwd = ''
elif (cur_pwd.startswith("'") and cur_pwd.endswith("'")) or (cur_pwd.startswith('"') and cur_pwd.endswith('"')):
    cur_pwd = cur_pwd[1:-1]

generated_pwd = ''
if env_pwd:
    if len(env_pwd) < 8:
        print(
            '[APC Docker] WARNING: APC_PASSWORD is shorter than 8 characters! '
            'WebUI login requires at least 8 characters.',
            flush=True,
        )
    safe_pwd = "'" + env_pwd.replace("'", "''") + "'"
    text = sub_line(text, r'(?m)^(  Password:).*$', lambda _: f'  Password: {safe_pwd}')
elif len(cur_pwd) < 8:
    alphabet = 'abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    generated_pwd = ''.join(secrets.choice(alphabet) for _ in range(16))
    text = sub_line(text, r'(?m)^(  Password:).*$', f"  Password: '{generated_pwd}'")

with open(cfg_path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(text)

if generated_pwd:
    print('=' * 64, flush=True)
    print('[APC Docker] Generated initial WebUI password (saved in config/deploy.yaml):', flush=True)
    print(f'  Password : {generated_pwd}', flush=True)
    print(f'  Listen   : http://{host}:{port}', flush=True)
    print('  Tip      : Set APC_PASSWORD (>= 8 chars) in docker-compose.yml / .env to customize.', flush=True)
    print('=' * 64, flush=True)
PY

# Optional ADB pre-connect (comma-separated host:port list, e.g. ADB_CONNECT=redroid:5555)
if [ -n "${ADB_CONNECT:-}" ]; then
    IFS=',' read -ra ADB_TARGETS <<< "${ADB_CONNECT}"
    for target in "${ADB_TARGETS[@]}"; do
        target="$(echo "${target}" | xargs)"
        if [ -n "${target}" ]; then
            echo "[APC Docker] Connecting ADB -> ${target}"
            adb connect "${target}" || true
        fi
    done
fi

ARGS=()
if [ -n "${APC_AUTORUN:-}" ]; then
    ARGS+=("--run" "${APC_AUTORUN}")
fi

cd "${APP_ROOT}"
exec /opt/venv/bin/python -s gui.py "${ARGS[@]}" "$@"
