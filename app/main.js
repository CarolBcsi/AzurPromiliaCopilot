"use strict";

const path = require("node:path");
const { app, BrowserWindow, dialog, Menu, session } = require("electron");
const { loadOptions, sameOrigin, launchBackend } = require("./runtime");

let backend;
let window;
let quitting = false;
let stopped = false;
let failureShown = false;

function fail(error) {
  if (!failureShown && !quitting) {
    failureShown = true;
    dialog.showErrorBox("AzurPromiliaCopilot", error.message);
  }
  app.quit();
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (window) {
      if (window.isMinimized()) window.restore();
      window.show();
      window.focus();
    }
  });
  app.on("before-quit", event => {
    quitting = true;
    if (backend && !stopped) {
      event.preventDefault();
      backend.stop().finally(() => { stopped = true; app.quit(); });
    }
  });
  app.on("window-all-closed", () => app.quit());
  for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => app.quit());
  app.whenReady().then(async () => {
    const options = loadOptions(process.argv.slice(process.defaultApp ? 2 : 1), process.env,
      path.join(app.getPath("userData"), "config.json"), app.isPackaged ? undefined : path.resolve(__dirname, ".."));
    if (options.backendDir) {
      backend = launchBackend(options);
      await backend.ready;
      backend.child.once("exit", () => { if (!quitting) fail(new Error("The local dashboard stopped. Restart the desktop app.")); });
      if (backend.child.exitCode !== null || backend.child.signalCode !== null) {
        throw new Error("The local dashboard stopped during startup.");
      }
    }
    if (quitting) return;
    const isolated = session.fromPartition("apc-dashboard");
    isolated.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
    isolated.setPermissionCheckHandler(() => false);
    isolated.on("will-download", event => event.preventDefault());
    isolated.webRequest.onBeforeRequest((details, callback) => {
      callback({ cancel: !sameOrigin(details.url, options.url) });
    });
    window = new BrowserWindow({ width: 1280, height: 820, minWidth: 760, minHeight: 540,
      title: "AzurPromiliaCopilot", show: false, backgroundColor: "#f6f7f9",
      webPreferences: { session: isolated, nodeIntegration: false, contextIsolation: true,
        sandbox: true, webSecurity: true, allowRunningInsecureContent: false, webviewTag: false } });
    window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
    for (const event of ["will-navigate", "will-redirect"]) {
      window.webContents.on(event, (e, url) => { if (!sameOrigin(url, options.url)) e.preventDefault(); });
    }
    window.webContents.on("will-attach-webview", event => event.preventDefault());
    window.webContents.on("render-process-gone", () => fail(new Error("Dashboard renderer stopped. Restart the desktop app.")));
    window.once("ready-to-show", () => window.show());
    window.on("closed", () => { window = null; });
    Menu.setApplicationMenu(Menu.buildFromTemplate([
      ...(process.platform === "darwin" ? [{ role: "appMenu" }] : []),
      { label: "File", submenu: [{ role: "quit" }] },
      { label: "Edit", submenu: [{ role: "copy" }, { role: "paste" }, { role: "selectAll" }] },
      { label: "View", submenu: [{ role: "reload" }, { role: "resetZoom" }, { role: "zoomIn" },
        { role: "zoomOut" }, { role: "togglefullscreen" }] },
    ]));
    await window.loadURL(options.url);
  }).catch(fail);
}
