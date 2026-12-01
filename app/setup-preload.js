"use strict";

const { contextBridge, ipcRenderer } = require("electron");
contextBridge.exposeInMainWorld("apcSetup", {
  read: () => ipcRenderer.invoke("apc-setup:read"),
  submit: value => ipcRenderer.invoke("apc-setup:submit", value),
  onProgress: callback => {
    const handler = (_event, value) => callback(value);
    ipcRenderer.on("apc-setup:progress", handler);
    return () => ipcRenderer.removeListener("apc-setup:progress", handler);
  },
});
