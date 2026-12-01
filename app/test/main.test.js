"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { EventEmitter } = require("node:events");
const { test } = require("node:test");
const runtime = require("../runtime");

async function desktop(platform, options, { firstRun = false, bundled = false } = {}) {
  const app = new EventEmitter();
  app.requestSingleInstanceLock = () => true;
  app.whenReady = () => Promise.resolve();
  app.getPath = () => "/unused";
  app.getVersion = () => "0.2.0-beta.1";
  app.isPackaged = true;
  let quitCount = 0;
  app.quit = () => { quitCount++; };
  const isolated = new EventEmitter();
  isolated.setPermissionRequestHandler = handler => { isolated.permissionRequest = handler; };
  isolated.setPermissionCheckHandler = handler => { isolated.permissionCheck = handler; };
  isolated.webRequest = { onBeforeRequest: handler => { isolated.request = handler; } };
  const windows = [];
  class BrowserWindow extends EventEmitter {
    constructor(settings) {
      super();
      this.settings = settings;
      this.webContents = new EventEmitter();
      this.webContents.setWindowOpenHandler = handler => { this.popup = handler; };
      windows.push(this);
    }
    async loadURL(url) { this.url = url; }
    show() {}
  }
  const errors = [];
  let launches = 0;
  let stops = 0;
  let installs = 0;
  let connections = 0;
  let savedSettings;
  let setupClosed = 0;
  const child = new EventEmitter();
  child.exitCode = null;
  child.signalCode = null;
  const electron = { app, BrowserWindow, dialog: { showErrorBox: (...args) => errors.push(args) },
    Menu: { buildFromTemplate: value => value, setApplicationMenu: () => {} },
    session: { fromPartition: name => { assert.equal(name, "apc-dashboard"); return isolated; } } };
  const process = new EventEmitter();
  Object.assign(process, { argv: ["desktop"], resourcesPath: "/resources", env: firstRun ? {} : options.backendDir ?
    { APC_BACKEND_DIR: options.backendDir } : { APC_DASHBOARD_URL: options.url }, platform, arch: "arm64" });
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../main.js"), "utf8"), {
    __dirname: path.resolve(__dirname, ".."), process,
    require: name => {
      if (name === "electron") return electron;
      if (name === "node:path") return path;
      if (name === "node:fs") return firstRun ? { ...fs, existsSync: () => Boolean(savedSettings),
        readFileSync: () => JSON.stringify(savedSettings) } : fs;
      if (name === "./backend") return { supportsBundledBackend: () => bundled,
        prepareBundledBackend: async value => {
          assert(firstRun && bundled);
          assert.equal(value.version, "0.2.0-beta.1");
          installs++;
          return { backendDir: "/installed/source", env: { PATH: "/installed/runtime/bin:/usr/bin", LD_LIBRARY_PATH: "/installed/runtime/lib/native" } };
        } };
      if (name === "./setup") return { saveSettings: (_file, value) => { savedSettings = value; },
        setupWindow: () => {
          assert(firstRun);
          return { choice: Promise.resolve(bundled ? { mode: "bundled", serial: "127.0.0.1:15562", port: 22467, allowControl: true } : options),
            progress: () => {}, close: () => { setupClosed++; } };
        } };
      if (name === "./updates") return { showUpdate: () => {}, RELEASES: "https://github.com/X-Zero-L/AzurPromiliaCopilot/releases" };
      assert.equal(name, "./runtime");
      return { ...runtime, loadOptions: () => ({ ...options }), connectDevice: async () => { connections++; }, launchBackend: value => {
        if (bundled) assert.equal(value.backendEnv.LD_LIBRARY_PATH, "/installed/runtime/lib/native");
        launches++;
        return { child, ready: Promise.resolve(), stop: async () => { stops++; } };
      } };
    },
  });
  await new Promise(resolve => setImmediate(resolve));
  return { app, isolated, windows, errors, child, launches, installs, connections, savedSettings, setupClosed,
    stopped: () => stops, quits: () => quitCount };
}

test("Windows/macOS/Linux URL clients use a sandboxed renderer without starting Python", async () => {
  for (const platform of ["win32", "darwin", "linux"]) {
    const client = await desktop(platform, { url: "http://127.0.0.1:22467/" });
    assert.equal(client.launches, 0);
    assert.equal(client.errors.length, 0);
    const window = client.windows[0];
    assert.equal(window.url, "http://127.0.0.1:22467/");
    const prefs = window.settings.webPreferences;
    assert.equal(prefs.nodeIntegration, false);
    assert.equal(prefs.contextIsolation, true);
    assert.equal(prefs.sandbox, true);
    assert.equal(prefs.webSecurity, true);
    assert.equal(prefs.webviewTag, false);
    assert.equal(prefs.preload, undefined);
    assert.equal(window.popup().action, "deny");
    assert.equal(client.isolated.permissionCheck(), false);
    client.isolated.permissionRequest(null, "camera", answer => assert.equal(answer, false));
    for (const [url, allowed] of [[window.url + "api/status", true], ["https://outside.example/", false], ["file:///tmp/x", false]]) {
      client.isolated.request({ url }, result => assert.equal(result.cancel, !allowed));
    }
    let blocked = false;
    window.webContents.emit("will-navigate", { preventDefault: () => { blocked = true; } }, "https://outside.example/");
    assert(blocked);
    client.app.emit("window-all-closed");
    assert.equal(client.quits(), 1);
    assert.equal(client.stopped(), 0);
  }
});

test("local desktop shutdown waits for its own backend handle", async () => {
  const client = await desktop("linux", { backendDir: "/project", url: "http://127.0.0.1:22467/" });
  assert.equal(client.launches, 1);
  let prevented = false;
  client.app.emit("before-quit", { preventDefault: () => { prevented = true; } });
  assert(prevented);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(client.stopped(), 1);
  assert.equal(client.quits(), 1);
  client.app.emit("before-quit", { preventDefault: () => assert.fail("already stopped") });
});

test("packaged first run installs the bundled backend and connects only the selected device", async () => {
  const client = await desktop("linux", { backendDir: "/installed/source", url: "http://127.0.0.1:22467/" },
    { firstRun: true, bundled: true });
  assert.equal(client.errors.length, 0);
  assert.equal(client.installs, 1);
  assert.equal(client.connections, 1);
  assert.equal(client.launches, 1);
  assert.equal(client.savedSettings.mode, "bundled");
  assert.equal(client.setupClosed, 1);
});

test("packaged remote first run saves its URL and never installs a backend or contacts ADB", async () => {
  const client = await desktop("win32", { url: "http://127.0.0.1:22467/" }, { firstRun: true });
  assert.equal(client.errors.length, 0);
  assert.equal(client.installs, 0);
  assert.equal(client.connections, 0);
  assert.equal(client.launches, 0);
  assert.equal(client.setupClosed, 1);
});
