"""
Apply the APC branding to a clean Alasio checkout, before the frontend and the
webapp are built.

    python deploy/branding/apply_branding.py <alasio checkout>

Every change is an exact string replacement that must match the expected
number of times, so an upstream change of one of the files fails the build
loudly instead of shipping a half-branded app. The script is idempotent only on
a clean checkout: build_alasio.py resets the checkout before calling it.

What changes (and why), all of it outside the python package `alasio/`:

webapp (the Electron shell, ends up in app.asar inside the alasio wheel):
    package.json            productName / description: Electron reads productName for
                            app.getName(), the userData folder and the single
                            instance lock, so APC never collides with a plain Alasio
    main/window.ts          native window title
    main/tray.ts            tray tooltip
    renderer/app.html       document title
    TitleBar.svelte         title bar text
    loading / setup pages   startup card title
    app page                iframe title (accessibility only)
    CloseDialog.json        "close Alasio?" -> "close AzurPromiliaCopilot?"
    StartupCard.svelte      adds the attribution line "Built on Alasio by LmeSzinc"
    resources/icon.*        app icon (electron-builder input, not in the asar)
    resources/tray/*        tray icons (copied next to the main bundle, in the asar)

frontend (the web UI served by the backend, embedded in the window):
    src/app.html            <title>AzurPromiliaCopilot</title> (upstream has no title,
                            a browser tab showed the URL)
    static/favicon.png      APC icon
    static/static/icon/apc.svg  sidebar mod icon, served at /static/icon/apc.svg
Everything else of the frontend is left as upstream on purpose: the framework
pages ("Login to Alasio", "Alasio Tools", "Alasio Settings") describe the Alasio
framework APC runs on, and they double as the upstream attribution.
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ICONS = os.path.join(HERE, 'icons')

PRODUCT = 'AzurPromiliaCopilot'
ATTRIBUTION = 'Built on Alasio by LmeSzinc'

# (file, old, new, expected count)
REPLACEMENTS = [
    (
        'webapp/package.json',
        '"description": "Alasio Electron Application",',
        f'"productName": "{PRODUCT}",\n  "description": "{PRODUCT} desktop app, built on Alasio",',
        1,
    ),
    ('webapp/main/window.ts', 'title: "Alasio",', f'title: "{PRODUCT}",', 1),
    ('webapp/main/tray.ts', 'tray.setToolTip("Alasio");', f'tray.setToolTip("{PRODUCT}");', 1),
    ('webapp/renderer/app.html', '<title>Alasio</title>', f'<title>{PRODUCT}</title>', 1),
    (
        'webapp/renderer/lib/components/TitleBar.svelte',
        '<span class="text-sm font-semibold">Alasio</span>',
        f'<span class="text-sm font-semibold">{PRODUCT}</span>',
        1,
    ),
    ('webapp/renderer/routes/loading/+page.svelte', '<StartupCard title="Alasio"',
     f'<StartupCard title="{PRODUCT}"', 1),
    ('webapp/renderer/routes/setup/+page.svelte', '<StartupCard title="Alasio"',
     f'<StartupCard title="{PRODUCT}"', 1),
    ('webapp/renderer/routes/app/+page.svelte', 'title="Alasio App"', f'title="{PRODUCT}"', 1),
    ('webapp/renderer/i18n/CloseDialog.json', 'close Alasio?', f'close {PRODUCT}?', 1),
    ('webapp/renderer/i18n/CloseDialog.json', '关闭 Alasio 吗', f'关闭 {PRODUCT} 吗', 1),
    ('webapp/renderer/i18n/CloseDialog.json', '關閉 Alasio 嗎', f'關閉 {PRODUCT} 嗎', 1),
    ('webapp/renderer/i18n/CloseDialog.json', 'Alasio を終了', f'{PRODUCT} を終了', 1),
    ('webapp/renderer/i18n/CloseDialog.json', 'cerrar Alasio?', f'cerrar {PRODUCT}?', 1),
    (
        'webapp/renderer/lib/components/StartupCard.svelte',
        '<p class="mt-2 text-xl text-muted-foreground">{desc}</p>',
        '<p class="mt-2 text-xl text-muted-foreground">{desc}</p>\n'
        f'        <p class="mt-1 text-xs text-muted-foreground/70">{ATTRIBUTION}</p>',
        1,
    ),
    (
        'frontend/src/app.html',
        '<meta name="viewport" content="width=device-width, initial-scale=1" />',
        '<meta name="viewport" content="width=device-width, initial-scale=1" />\n'
        f'    <title>{PRODUCT}</title>',
        1,
    ),
]

# (source in deploy/branding/icons, destination in the checkout)
ICON_FILES = [
    ('icon.png', 'webapp/resources/icon.png'),
    ('icon.ico', 'webapp/resources/icon.ico'),
    ('tray/icon.png', 'webapp/resources/tray/icon.png'),
    ('tray/icon@2x.png', 'webapp/resources/tray/icon@2x.png'),
    ('tray/icon.ico', 'webapp/resources/tray/icon.ico'),
    ('tray/icon-mac.png', 'webapp/resources/tray/icon-mac.png'),
    ('tray/icon-mac@2x.png', 'webapp/resources/tray/icon-mac@2x.png'),
    ('favicon.png', 'frontend/static/favicon.png'),
]

# files upstream does not have
# The sidebar loads /static/icon/{mod name}.svg (frontend ModIcon.svelte); the backend
# mounts no mod static files, so the icon ships inside the frontend build:
# frontend/static/static/icon/apc.svg -> build/static/icon/apc.svg -> /static/icon/apc.svg
NEW_FILES = [
    ('apc.svg', 'frontend/static/static/icon/apc.svg'),
]


def apply(root):
    errors = []
    for rel, old, new, expected in REPLACEMENTS:
        path = os.path.join(root, rel)
        with open(path, encoding='utf-8', newline='') as f:
            text = f.read()
        count = text.count(old)
        if count != expected:
            errors.append(f'{rel}: expected {expected} x {old!r}, found {count}')
            continue
        text = text.replace(old, new)
        with open(path, 'w', encoding='utf-8', newline='') as f:
            f.write(text)
        print(f'[branding] {rel}: {old!r} -> {new!r}')
    for src, dst in ICON_FILES:
        dst_path = os.path.join(root, dst)
        if not os.path.isfile(dst_path):
            errors.append(f'{dst}: upstream file missing, layout changed?')
            continue
        shutil.copyfile(os.path.join(ICONS, src), dst_path)
        print(f'[branding] {dst} <- icons/{src}')
    for src, dst in NEW_FILES:
        dst_path = os.path.join(root, dst)
        os.makedirs(os.path.dirname(dst_path), exist_ok=True)
        shutil.copyfile(os.path.join(ICONS, src), dst_path)
        print(f'[branding] {dst} <- icons/{src} (new)')
    if errors:
        for e in errors:
            print(f'[branding] ERROR {e}', file=sys.stderr)
        raise SystemExit(1)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(2)
    apply(sys.argv[1])
