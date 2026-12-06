"""
JS injection and runtime helpers for running official 《云·蓝色星原》 Web Cloud Game
in native Android touch UI mode at exact 1280x720 with zero safe-area inset.
"""
import re

CLOUDGAME_URL = 'https://azurpromilia.manjuu.com/cloudgame'
CLOUDGAME_INDEX_JS_PATTERN = '*cloudgame/assets/index-*.js*'

# Matches Android Cloud App's ToolUtils.getBootStrapData() flags, but with zero horizontal inset
# so every edge HUD button aligns (dx=0, dy=0) with APC's 1280x720 Android templates.
DEFAULT_CMDLINE_SUFFIX = ' -clientPlatform=android -inputMode=touch -safeArea=0.000,0.000,1.000,1.000'


def mask_uid(uid: str) -> str:
    """Mask user/cloud UID before logging or storing summary metadata."""
    s = str(uid or '').strip()
    if not s:
        return ''
    if len(s) <= 6:
        return s[:2] + '***'
    return s[:4] + '***' + s[-3:]


def patch_cloudgame_js(text: str, cmdline_suffix: str = DEFAULT_CMDLINE_SUFFIX) -> tuple[str, dict[str, bool]]:
    """
    Patch Manjuu's cloudgame `index-*.js` bundle before its MD5 request signer runs:

    1. Append Android touch + zero safeArea flags to the `--mj-cloud-bootstrap-v1` cmdLine.
    2. Switch Welink Web SDK init from PC pointer-lock (`lockPoint:!0`) to mobile touch (`envType:'mobile'`).
    3. Expose `window.__apcWlcg` (WelinkCloudGame instance) and `window.__apcCleanExit` (graceful
       `playing/exit` + SDK exit), plus Zustand store hooks (`__apcPlayStore`, `__apcTermStore`,
       `__apcAssetStore`, `__apcSessionStore`) via unminified structural anchors.

    Returns:
        tuple[str, dict[str, bool]]: Patched JS text and patch result flags.
    """
    status = {
        'cmdline': False,
        'mobile': False,
        'wlcg': False,
        'clean_exit': False,
        'play_store': False,
        'term_store': False,
        'asset_store': False,
        'session_store': False,
    }

    # 1. Bootstrap cmdLine injection (resilient to minified symbol renames)
    cmd_re = re.compile(
        r'(--mj-cloud-bootstrap-v1\s*[\'"`][\s\S]{0,1600}?return\s+[\w$]+\+[\w$]+\.encode\(JSON\.stringify\([\w$]+\),!0\)\.trim\(\))'
    )
    m = cmd_re.search(text)
    if m:
        text = text[:m.end(1)] + f'+"{cmdline_suffix}"' + text[m.end(1):]
        status['cmdline'] = True

    # 2. Welink Web SDK mobile touch input mode
    mobile_anchor = 'lockPoint:!0,mouseShortcut:null'
    if mobile_anchor in text:
        text = text.replace(mobile_anchor, 'lockPoint:!1,envType:`mobile`,mouseShortcut:null', 1)
        status['mobile'] = True

    # 3. WelinkCloudGame instance hook
    wlcg_re = re.compile(r'let\s+([\w$]+)=new\s+window\.WelinkCloudGame\(')
    m = wlcg_re.search(text)
    if m:
        var = m.group(1)
        text = text[:m.start()] + f'let {var}=window.__apcWlcg=new window.WelinkCloudGame(' + text[m.end():]
        status['wlcg'] = True

    # 4. Graceful session exit hook (`playing/exit` + SDK exitGame)
    exit_re = re.compile(
        r'(async\s+function\s+([\w$]+)\(\)\{await\s+[\w$]+\(\),[\w$]+\(\)\})'
    )
    # Narrow around `exitGame()}catch{}` so we hook the exact session exit function
    exit_pos = text.find('exitGame()}catch{}')
    if exit_pos >= 0:
        m = exit_re.search(text, exit_pos, exit_pos + 320)
        if m:
            fn = m.group(2)
            text = text[:m.end(1)] + f'window.__apcCleanExit={fn};' + text[m.end(1):]
            status['clean_exit'] = True

    # 5. Play state store (`remoteImeOpen`, `connectionState`, `fatalError`, `videoReady`, `isReconnecting`)
    play_re = re.compile(r'(remoteImeOpen:!1[\s\S]{0,600}?,)([\w$]+)(=[\w$]+\(\()')
    m = play_re.search(text)
    if m:
        var = m.group(2)
        text = text[:m.start(2)] + f'{var}=window.__apcPlayStore' + text[m.end(2):]
        status['play_store'] = True

    # 6. Session termination store (`sessionTerminated`, `sessionTerminateCode`, `sessionTerminateMsg`)
    term_re = re.compile(r'(sessionTerminated:!1[\s\S]{0,200}?,)([\w$]+)(=[\w$]+\()')
    m = term_re.search(text)
    if m:
        var = m.group(2)
        text = text[:m.start(2)] + f'{var}=window.__apcTermStore' + text[m.end(2):]
        status['term_store'] = True

    # 7. User asset store (`unlimitedCard`, `time`, `assets`, `profile`)
    asset_re = re.compile(r'(unlimitedCard:null[\s\S]{0,200}?,)([\w$]+)(=[\w$]+\()')
    m = asset_re.search(text)
    if m:
        var = m.group(2)
        text = text[:m.start(2)] + f'{var}=window.__apcAssetStore' + text[m.end(2):]
        status['asset_store'] = True

    # 8. Queue / session dispatch store (`status`, `sessionId`, `isPlaying`, `isReady`, `queueMinutes`)
    sess_re = re.compile(
        r'(?:,|;|\bvar\s+|\blet\s+|\bconst\s+)([\w$]+)'
        r'(=[\w$]+\([^;{}]{0,40}\{[^;]{0,120}setStatus:[^;]{0,350}setDispatchParams:)'
    )
    m = sess_re.search(text)
    if m:
        var = m.group(1)
        text = text[:m.start(1)] + f'{var}=window.__apcSessionStore' + text[m.end(1):]
        status['session_store'] = True

    return text, status


# Injected into the cloudgame page to drive multi-touch PointerEvents, fast video frame grab,
# virtual IME / keyboard input, and clean hiding of web overlays that would intercept edge clicks.
APC_RUNTIME_JS = r"""
(() => {
  if (window.__apcBridge) return 'exists';

  const activeContacts = new Map();
  let canvas = null;
  let ctx = null;

  function touchTarget() {
    return document.getElementById('gamePlayLayer') || document.getElementById('WelinkGameVideo');
  }

  function ensureStyle() {
    if (document.getElementById('apc-cloud-overlay-hide')) return;
    const style = document.createElement('style');
    style.id = 'apc-cloud-overlay-hide';
    // Hide the cloud floating toolbar / latency badge when streaming so edge taps hit the game directly.
    style.textContent = `
      [class*="floating"], [class*="Floating"], [class*="toolbar"], [class*="Toolbar"],
      [class*="network-overlay"], [class*="NetworkOverlay"], [class*="latency"] {
        pointer-events: none !important;
      }
    `;
    document.head && document.head.appendChild(style);
  }

  function dispatchPointer(type, contact, x, y) {
    const target = touchTarget();
    const video = document.getElementById('WelinkGameVideo') || target;
    if (!target || !video) return false;
    const rect = video.getBoundingClientRect();
    if (!rect.width || !rect.height) return false;
    // APC always speaks in 1280x720 logical coordinates regardless of video stream resolution (720p/1080p)
    const logicalW = 1280;
    const logicalH = 720;
    const clampedX = Math.max(0, Math.min(logicalW - 1, Number(x) || 0));
    const clampedY = Math.max(0, Math.min(logicalH - 1, Number(y) || 0));
    const cx = rect.left + clampedX * (rect.width / logicalW);
    const cy = rect.top + clampedY * (rect.height / logicalH);
    const pointerId = (contact | 0) + 1;
    const buttons = type === 'pointerup' || type === 'pointercancel' ? 0 : 1;
    const evt = new PointerEvent(type, {
      bubbles: true,
      cancelable: true,
      composed: true,
      pointerId,
      pointerType: 'touch',
      isPrimary: contact === 0,
      clientX: cx,
      clientY: cy,
      screenX: cx,
      screenY: cy,
      width: 1,
      height: 1,
      pressure: buttons ? 0.5 : 0,
      button: type === 'pointermove' ? -1 : 0,
      buttons,
    });
    target.dispatchEvent(evt);
    if (type === 'pointerdown' || type === 'pointermove') {
      activeContacts.set(contact, [clampedX, clampedY]);
    } else {
      activeContacts.delete(contact);
    }
    return true;
  }

  function dispatchBatch(ops) {
    let ok = true;
    for (const op of ops) {
      const kind = op[0];
      const contact = op[1];
      if (kind === 'd') {
        ok = dispatchPointer('pointerdown', contact, op[2], op[3]) && ok;
      } else if (kind === 'm') {
        ok = dispatchPointer('pointermove', contact, op[2], op[3]) && ok;
      } else if (kind === 'u') {
        const prev = activeContacts.get(contact) || [0, 0];
        ok = dispatchPointer('pointerup', contact, prev[0], prev[1]) && ok;
      }
    }
    return ok;
  }

  function releaseAll() {
    for (const [contact, pos] of Array.from(activeContacts.entries())) {
      dispatchPointer('pointerup', contact, pos[0], pos[1]);
    }
    activeContacts.clear();
  }

  const MIN_VIDEO_W = 320;
  const MIN_VIDEO_H = 180;

  function grabFrame(mime = 'image/webp', quality = 0.98) {
    const v = document.getElementById('WelinkGameVideo');
    if (!v || v.videoWidth < MIN_VIDEO_W || v.videoHeight < MIN_VIDEO_H || v.readyState < 2) return null;
    if (!canvas || canvas.width !== v.videoWidth || canvas.height !== v.videoHeight) {
      canvas = document.createElement('canvas');
      canvas.width = v.videoWidth;
      canvas.height = v.videoHeight;
      ctx = canvas.getContext('2d');
    }
    ctx.drawImage(v, 0, 0, canvas.width, canvas.height);
    const dataUrl = mime === 'image/png' ? canvas.toDataURL('image/png') : canvas.toDataURL(mime, quality);
    const idx = dataUrl.indexOf(',');
    return {
      w: v.videoWidth,
      h: v.videoHeight,
      b64: idx >= 0 ? dataUrl.slice(idx + 1) : dataUrl,
    };
  }

  function sendKey(code, down) {
    const w = window.__apcWlcg;
    if (!w || typeof w.onKeyBoardEvent !== 'function') return false;
    w.onKeyBoardEvent(code, down ? w.KEY_DOWN : w.KEY_UP);
    return true;
  }

  function tapKey(code) {
    if (!sendKey(code, true)) return false;
    sendKey(code, false);
    return true;
  }

  function imeOpen() {
    try {
      const ps = window.__apcPlayStore && window.__apcPlayStore.getState();
      if (ps && ps.remoteImeOpen) return true;
    } catch {}
    const el = document.querySelector('#wl_virtual_input');
    if (el && document.activeElement === el) return true;
    return false;
  }

  function closeImeLocal() {
    try {
      const ae = document.activeElement;
      if (ae && ae.tagName === 'INPUT') ae.blur();
    } catch {}
    try {
      window.__apcPlayStore?.getState?.()?.setRemoteImeOpen?.(false, true);
    } catch {}
  }

  async function inputText(text, clear = true) {
    const w = window.__apcWlcg;
    if (!w) return false;
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    if (clear) {
      // Ctrl+A then Backspace clears any focused Windows/Unity text field
      sendKey(162, true);
      tapKey(65);
      sendKey(162, false);
      tapKey(8);
      await sleep(40);
    }
    if (text && typeof w.sendMSGToGame === 'function') {
      w.sendMSGToGame(String(text));
      await sleep(80);
    }
    tapKey(13);
    await sleep(60);
    closeImeLocal();
    return true;
  }

  function keyBack() {
    // 27 = KEYCODE_ESCAPE / KEYCODE_BACK in Welink Web SDK
    const ok = tapKey(27);
    closeImeLocal();
    return ok;
  }

  function status() {
    const v = document.getElementById('WelinkGameVideo');
    if (v && v.paused && v.srcObject) {
      try { v.play().catch(() => {}); } catch {}
    }
    const ps = window.__apcPlayStore?.getState?.() || null;
    const ts = window.__apcTermStore?.getState?.() || null;
    const as = window.__apcAssetStore?.getState?.() || null;
    const ss = window.__apcSessionStore?.getState?.() || null;
    const uid = localStorage.getItem('mj_uid') || '';
    const hasToken = !!localStorage.getItem('mj_utoken');
    return {
      url: location.href,
      uid,
      hasToken,
      hasVideo: !!(v && v.videoWidth >= MIN_VIDEO_W && v.videoHeight >= MIN_VIDEO_H && v.readyState >= 2),
      videoWidth: v ? v.videoWidth : 0,
      videoHeight: v ? v.videoHeight : 0,
      readyState: v ? v.readyState : 0,
      connectionState: ps ? ps.connectionState : null,
      videoReady: ps ? !!ps.videoReady : false,
      remoteImeOpen: ps ? !!ps.remoteImeOpen : false,
      fatalError: ps ? ps.fatalError : null,
      connectionFailMessage: ps ? ps.connectionFailMessage : null,
      isReconnecting: ps ? !!ps.isReconnecting : false,
      isExiting: ps ? !!ps.isExiting : false,
      sessionTerminated: ts ? !!ts.sessionTerminated : false,
      sessionTerminateCode: ts ? ts.sessionTerminateCode : null,
      sessionTerminateMsg: ts ? ts.sessionTerminateMsg : '',
      queueStatus: ss ? ss.status : null,
      queueMinutes: ss ? ss.queueMinutes : null,
      sessionId: ss ? ss.sessionId : null,
      isPlaying: ss ? !!ss.isPlaying : false,
      unlimitedCard: as ? as.unlimitedCard : null,
      time: as ? as.time : null,
      bodyText: document.body ? document.body.innerText.slice(0, 400) : '',
    };
  }

  window.__apcBridge = {
    ensureStyle,
    dispatchPointer,
    dispatchBatch,
    releaseAll,
    grabFrame,
    sendKey,
    tapKey,
    imeOpen,
    inputText,
    keyBack,
    status,
  };
  ensureStyle();
  return 'installed';
})();
"""
