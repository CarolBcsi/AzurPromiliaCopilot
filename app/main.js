"use strict";

const path = require("node:path");
const fs = require("node:fs");
const { app, BrowserWindow, dialog, ipcMain, Menu, session, shell } = require("electron");
const { loadOptions, sameOrigin, launchBackend, connectDevice } = require("./runtime");
const { supportsBundledBackend, prepareBundledBackend } = require("./backend");
const { setupWindow, saveSettings } = require("./setup");
const { showUpdate, RELEASES } = require("./updates");

let backend;
let window;
let quitting = false;
let stopped = false;
let failureShown = false;
let setup;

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
  app.on("window-all-closed", () => { if (!setup) app.quit(); });
  for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => app.quit());
  app.whenReady().then(async () => {
    const argv = process.argv.slice(process.defaultApp ? 2 : 1);
    const userData = app.getPath("userData");
    const configPath = path.join(userData, "config.json");
    const localAvailable = supportsBundledBackend(process.platform, process.arch);
    const explicit = argv.includes("--config") || argv.some(value => value.startsWith("--config=")) ||
      process.env.APC_APP_CONFIG || process.env.APC_DASHBOARD_URL || process.env.APC_BACKEND_DIR ||
      argv.some(value => value === "--url" || value.startsWith("--url=") ||
        value === "--backend-dir" || value.startsWith("--backend-dir="));
    if (app.isPackaged && !explicit && !fs.existsSync(configPath)) {
      setup = setupWindow({ BrowserWindow, ipcMain, version: app.getVersion(), localAvailable });
      const settings = await setup.choice;
      saveSettings(configPath, settings);
    }
    let preference = {};
    if (!explicit && fs.existsSync(configPath)) preference = JSON.parse(fs.readFileSync(configPath, "utf8"));
    let installed;
    if (app.isPackaged && !explicit && preference.mode === "bundled") {
      if (!setup) setup = setupWindow({ BrowserWindow, ipcMain, version: app.getVersion(), localAvailable, busy: true });
      installed = await prepareBundledBackend({ resourcesPath: process.resourcesPath, userData,
        version: app.getVersion(), onProgress: value => setup?.progress(value) });
    }
    const options = loadOptions(argv, process.env, configPath,
      installed?.backendDir || (app.isPackaged ? undefined : path.resolve(__dirname, "..")));
    if (installed) options.backendEnv = installed.env;
    if (options.backendDir) {
      if (installed) {
        setup?.progress({ phase: "starting", message: "连接 Android" });
        try { await connectDevice(options); }
        catch (error) {
          const answer = await dialog.showMessageBox(setup?.window, { type: "warning", title: "AzurPromiliaCopilot",
            message: "Android 暂未连接", detail: error.message, buttons: ["继续打开控制台", "退出"], cancelId: 1 });
          if (answer.response === 1) { app.quit(); return; }
        }
      }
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
      { label: "Help", submenu: [
        { label: "检查更新", click: () => showUpdate({ app, dialog, shell, window }) },
        { label: "下载与版本", click: () => shell.openExternal(RELEASES) },
        { label: "连接设置", click: async () => {
          const next = setupWindow({ BrowserWindow, ipcMain, version: app.getVersion(), localAvailable });
          try { saveSettings(configPath, await next.choice); app.relaunch(); app.quit(); }
          catch { /* Closing settings keeps the current connection. */ }
          finally { next.close(); }
        } },
      ] },
    ]));
    await window.loadURL(options.url);
    if (setup) { setup.close(); setup = undefined; }
  }).catch(fail);
}
