"use strict";

const fs = require("node:fs");
const path = require("node:path");
const http = require("node:http");
const { spawn } = require("node:child_process");
const { parseArgs } = require("node:util");
const yaml = require("js-yaml");

function deploymentPort(backendDir) {
  for (const name of ["deploy.yaml", "deploy.template.yaml"]) {
    const file = path.join(backendDir, "config", name);
    if (!fs.existsSync(file)) continue;
    if (fs.statSync(file).size > 65536) throw new Error("Deployment config is too large.");
    const config = yaml.load(fs.readFileSync(file, "utf8"), { schema: yaml.JSON_SCHEMA });
    if (!config || typeof config !== "object" || Array.isArray(config) ||
        !config.Webui || typeof config.Webui !== "object" || Array.isArray(config.Webui)) {
      throw new Error("Deployment config must contain a Webui mapping.");
    }
    return config.Webui.WebuiPort ?? 22467;
  }
  return 22467;
}

function dashboardURL(value) {
  const url = new URL(value);
  const loopback = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  if ((url.protocol !== "https:" && !(url.protocol === "http:" && loopback)) ||
      url.username || url.password || url.search || url.hash || url.pathname !== "/") {
    throw new Error("Dashboard URL must be a root HTTPS URL or loopback HTTP URL, without credentials, query or fragment.");
  }
  return url.href;
}

function loadOptions(argv, env, defaultConfig, defaultBackendDir) {
  const { values } = parseArgs({ args: argv, options: {
    config: { type: "string" }, url: { type: "string" },
    "backend-dir": { type: "string" }, serial: { type: "string" },
    port: { type: "string" }, "allow-control": { type: "boolean" },
  } });
  const configPath = values.config || env.APC_APP_CONFIG || defaultConfig;
  let config = {};
  if (configPath && fs.existsSync(configPath)) {
    config = JSON.parse(fs.readFileSync(configPath, "utf8"));
    if (!config || Array.isArray(config) || typeof config !== "object" ||
        Object.keys(config).some(key => !["mode", "url", "backendDir", "serial", "port", "allowControl"].includes(key)) ||
        (config.mode !== undefined && config.mode !== "bundled")) {
      throw new Error("Invalid desktop configuration fields.");
    }
  } else if (values.config || env.APC_APP_CONFIG) {
    throw new Error("Desktop configuration file does not exist.");
  }
  const url = values.url ?? env.APC_DASHBOARD_URL ?? config.url;
  if (url !== undefined) return { url: dashboardURL(url) };
  const backendDir = values["backend-dir"] ?? env.APC_BACKEND_DIR ?? config.backendDir ?? defaultBackendDir;
  if (typeof backendDir !== "string" || !path.isAbsolute(backendDir)) {
    throw new Error("Set an absolute APC_BACKEND_DIR or configure APC_DASHBOARD_URL.");
  }
  const serial = values.serial ?? env.APC_SERIAL ?? config.serial ?? "127.0.0.1:15562";
  if (typeof serial !== "string" || !/^127\.0\.0\.1:[1-9][0-9]{0,4}$/.test(serial) || Number(serial.split(":")[1]) > 65535) {
    throw new Error("Serial must be an explicit 127.0.0.1 port.");
  }
  const rawPort = values.port ?? env.APC_APP_PORT ?? config.port ?? deploymentPort(backendDir);
  const port = Number(rawPort);
  if (!["number", "string"].includes(typeof rawPort) || !/^\d+$/.test(String(rawPort)) ||
      !Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error("Desktop backend port must be between 1 and 65535.");
  }
  let allowControl = values["allow-control"] ?? config.allowControl ?? false;
  if (typeof allowControl !== "boolean") throw new Error("allowControl must be a boolean.");
  return { backendDir, serial, port, allowControl, url: `http://127.0.0.1:${port}/` };
}

function sameOrigin(target, base) {
  try { return new URL(target).origin === new URL(base).origin; } catch { return false; }
}

function backendCommand(options, env = process.env, platform = process.platform) {
  if (platform !== "linux") {
    throw new Error("The backend requires Linux. Configure APC_DASHBOARD_URL to connect from Windows or macOS.");
  }
  const python = path.join(options.backendDir, ".venv", "bin", "python");
  const dashboard = path.join(options.backendDir, "dashboard.py");
  if (!fs.existsSync(python) || !fs.existsSync(dashboard)) {
    throw new Error("Backend not installed: run bootstrap.sh in APC_BACKEND_DIR first.");
  }
  // Keep the existing virtualenv; ignore user Python packages and inherited Python/proxy configuration.
  const cleanEnv = {};
  for (const key of ["HOME", "PATH", "LANG", "LC_ALL", "TMPDIR", "TZ"]) {
    if (env[key] !== undefined) cleanEnv[key] = env[key];
  }
  cleanEnv.PYTHONUNBUFFERED = "1";
  if (options.backendEnv) {
    for (const key of ["PATH", "LD_LIBRARY_PATH", "APC_ADB", "APC_SCRCPY_SERVER", "PYTHONNOUSERSITE"]) {
      if (typeof options.backendEnv[key] === "string") cleanEnv[key] = options.backendEnv[key];
    }
  }
  const args = ["-E", "-s", "-B", "-u", dashboard, "--host", "127.0.0.1",
    "--port", String(options.port), "--serial", options.serial];
  if (options.allowControl) args.push("--allow-control");
  return { python, args, options: { cwd: options.backendDir, env: cleanEnv,
    shell: false, detached: false, stdio: ["ignore", "pipe", "pipe"] } };
}

function readStatus(url, timeoutMs = 3000) {
  return new Promise((resolve, reject) => {
    const req = http.get(new URL("/api/status", url), { timeout: timeoutMs }, response => {
      let data = "";
      response.setEncoding("utf8");
      response.on("data", chunk => {
        data += chunk;
        if (data.length > 2_000_000) req.destroy(new Error("Dashboard status is too large."));
      });
      response.on("error", reject);
      response.on("end", () => {
        try {
          if (response.statusCode !== 200) throw new Error(`Dashboard API returned ${response.statusCode}.`);
          resolve(JSON.parse(data));
        } catch (error) { reject(error); }
      });
    });
    req.on("timeout", () => req.destroy(new Error("Dashboard API timed out.")));
    req.on("error", reject);
  });
}

function connectDevice(options, { spawnProcess = spawn, env = process.env } = {}) {
  const command = backendCommand(options, env);
  const adb = options.backendEnv?.APC_ADB || "adb";
  return new Promise((resolve, reject) => {
    const child = spawnProcess(adb, ["connect", options.serial], { ...command.options, stdio: ["ignore", "pipe", "pipe"] });
    let output = "";
    const timer = setTimeout(() => child.kill("SIGTERM"), 12000);
    child.stdout.on("data", chunk => { output = (output + chunk.toString()).slice(-8192); });
    child.stderr.on("data", () => {});
    child.once("error", error => { clearTimeout(timer); reject(error); });
    child.once("exit", code => {
      clearTimeout(timer);
      const verified = output.split(/\r?\n/).some(line =>
        line === `connected to ${options.serial}` || line === `already connected to ${options.serial}`);
      if (code === 0 && verified) resolve();
      else reject(new Error(`Unable to connect Android at ${options.serial}. Check the emulator and ADB address.`));
    });
  });
}

function launchBackend(options, { spawnProcess = spawn, timeoutMs = 20000, env = process.env } = {}) {
  const command = backendCommand(options, env);
  const child = spawnProcess(command.python, command.args, command.options);
  let exited = false;
  let stopPromise;
  const closed = new Promise(resolve => {
    child.once("exit", () => { exited = true; resolve(); });
    child.once("error", () => { exited = true; resolve(); });
  });
  const stop = () => {
    if (stopPromise) return stopPromise;
    stopPromise = (async () => {
      if (exited) return;
      // Only signal the ChildProcess we spawned, never a PID found at a port or process group.
      child.kill("SIGTERM");
      const timer = setTimeout(() => { if (!exited) child.kill("SIGKILL"); }, 3000);
      try { await closed; } finally { clearTimeout(timer); }
    })();
    return stopPromise;
  };
  const ready = new Promise((resolve, reject) => {
    let output = "";
    let checking = false;
    const timer = setTimeout(() => reject(new Error("Dashboard startup timed out.")), timeoutMs);
    const finish = (error) => {
      clearTimeout(timer);
      if (error) reject(error); else resolve();
    };
    child.once("error", error => finish(error));
    child.once("exit", code => finish(new Error(`Dashboard exited (${code}). Check the backend installation and whether port ${options.port} is occupied.`)));
    child.stdout.on("data", chunk => {
      output = (output + chunk.toString()).slice(-8192);
      // This marker is emitted by our server only after its successful bind.
      if (!checking && output.includes(`APC dashboard: http://127.0.0.1:${options.port} `)) {
        checking = true;
        readStatus(options.url).then(status => {
          if (status.serial !== options.serial || typeof status.csrf !== "string") {
            throw new Error("Dashboard API identity mismatch.");
          }
          finish();
        }).catch(finish);
      }
    });
    child.stderr.on("data", () => {});
  }).catch(async error => { await stop(); throw error; });
  return { child, ready, stop };
}

module.exports = { dashboardURL, loadOptions, sameOrigin, backendCommand, launchBackend, readStatus, connectDevice };
