"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { dashboardURL } = require("./runtime");

function validateSetup(value, localAvailable) {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("Invalid settings.");
  if (value.mode === "remote") return { url: dashboardURL(value.url) };
  if (value.mode !== "bundled" || !localAvailable) throw new Error("This package has no local backend.");
  if (typeof value.serial !== "string" || !/^127\.0\.0\.1:[1-9][0-9]{0,4}$/.test(value.serial) ||
      Number(value.serial.split(":")[1]) > 65535) throw new Error("ADB serial must be 127.0.0.1:PORT.");
  const port = Number(value.port);
  if (!/^\d+$/.test(String(value.port)) || !Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error("Port must be 1..65535.");
  }
  if (typeof value.allowControl !== "boolean") throw new Error("Invalid control setting.");
  return { mode: "bundled", serial: value.serial, port, allowControl: value.allowControl };
}

function saveSettings(file, value) {
  fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
  const temp = `${file}.${process.pid}.tmp`;
  try {
    fs.writeFileSync(temp, JSON.stringify(value, null, 2) + "\n", { mode: 0o600, flag: "wx" });
    fs.renameSync(temp, file);
  } finally {
    if (fs.existsSync(temp)) fs.unlinkSync(temp);
  }
}

function setupWindow({ BrowserWindow, ipcMain, version, localAvailable, busy = false }) {
  const target = pathToFileURL(path.join(__dirname, "setup.html")).href;
  const window = new BrowserWindow({ width: 580, height: 610, minWidth: 390, minHeight: 520,
    title: "AzurPromiliaCopilot", show: false, backgroundColor: "#f6f7f9",
    webPreferences: { preload: path.join(__dirname, "setup-preload.js"), nodeIntegration: false,
      contextIsolation: true, sandbox: true, webSecurity: true, webviewTag: false } });
  const channel = "apc-setup";
  let resolve;
  let reject;
  let settled = false;
  const choice = new Promise((yes, no) => { resolve = yes; reject = no; });
  const trusted = event => event.sender === window.webContents && event.senderFrame?.url === target;
  ipcMain.handle(`${channel}:read`, event => {
    if (!trusted(event)) throw new Error("Invalid setup sender.");
    return { version, localAvailable, busy };
  });
  ipcMain.handle(`${channel}:submit`, (event, value) => {
    if (!trusted(event) || busy || settled) throw new Error("Setup is not accepting changes.");
    try {
      const settings = validateSetup(value, localAvailable);
      settled = true;
      resolve(settings);
      return { ok: true };
    } catch (error) { return { ok: false, error: error.message }; }
  });
  window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  for (const event of ["will-navigate", "will-redirect"]) {
    window.webContents.on(event, e => e.preventDefault());
  }
  window.webContents.on("will-attach-webview", event => event.preventDefault());
  window.once("ready-to-show", () => window.show());
  window.once("closed", () => {
    ipcMain.removeHandler(`${channel}:read`);
    ipcMain.removeHandler(`${channel}:submit`);
    if (!settled) { settled = true; reject(new Error("Setup cancelled.")); }
  });
  window.loadURL(target).catch(error => { if (!settled) { settled = true; reject(error); } });
  // Busy windows have no interactive result consumer.
  if (busy) choice.catch(() => {});
  return { window, choice,
    progress: value => { if (!window.isDestroyed()) window.webContents.send(`${channel}:progress`, value); },
    close: () => { if (!window.isDestroyed()) window.close(); } };
}

module.exports = { validateSetup, saveSettings, setupWindow };
