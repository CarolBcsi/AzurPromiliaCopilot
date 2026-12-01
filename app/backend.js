"use strict";

const fs = require("node:fs/promises");
const { createReadStream, constants } = require("node:fs");
const path = require("node:path");
const { createHash, randomUUID } = require("node:crypto");

const STATE = ["config", "log", "runs", "state"];
const pending = new Map();

function supportsBundledBackend(platform = process.platform, arch = process.arch) {
  return platform === "linux" && arch === "arm64";
}

function relativePath(value) {
  return typeof value === "string" && value.length > 0 && !value.includes("\\") &&
    !value.includes("\0") && !path.posix.isAbsolute(value) &&
    value.split("/").every(part => part && part !== "." && part !== "..");
}

function validateManifest(manifest, version) {
  if (!manifest || manifest.schemaVersion !== 1 || manifest.target !== "linux-arm64" ||
      typeof manifest.version !== "string" || !/^[0-9][A-Za-z0-9.+_-]{0,79}$/.test(manifest.version) ||
      (version !== undefined && manifest.version !== version) || manifest.source !== "source" ||
      manifest.runtime !== "runtime" || manifest.python !== "runtime/bin/python3" ||
      manifest.adb !== "runtime/bin/adb" || !relativePath(manifest.scrcpyServer) ||
      !manifest.scrcpyServer.startsWith("source/vendor/") ||
      !manifest.files || typeof manifest.files !== "object" || Array.isArray(manifest.files) ||
      JSON.stringify(manifest.stateDirectories) !== JSON.stringify(STATE)) {
    throw new Error("Invalid or incompatible bundled backend manifest.");
  }
  for (const [name, entry] of Object.entries(manifest.files)) {
    if (!relativePath(name) || !/^(source|runtime|notices)\//.test(name) ||
        !entry || !/^[a-f0-9]{64}$/.test(entry.sha256) ||
        !Number.isSafeInteger(entry.size) || entry.size < 0 || typeof entry.executable !== "boolean" ||
        name === "source/.venv" || name.startsWith("source/.venv/") ||
        (name.startsWith("source/config/") && name !== "source/config/deploy.template.yaml") ||
        STATE.slice(1).some(state => name.startsWith(`source/${state}/`))) {
      throw new Error(`Invalid backend manifest file: ${name}`);
    }
  }
  for (const required of [manifest.python, "runtime/bin/python", manifest.adb, manifest.scrcpyServer,
    "source/dashboard.py", "source/apc.py", "source/run", "source/config/deploy.template.yaml"]) {
    if (!Object.hasOwn(manifest.files, required)) throw new Error(`Backend bundle is incomplete: ${required}`);
  }
  return manifest;
}

async function exists(file) {
  try { return await fs.lstat(file); } catch (error) { if (error.code === "ENOENT") return null; throw error; }
}

async function digest(file) {
  const hash = createHash("sha256");
  for await (const chunk of createReadStream(file)) hash.update(chunk);
  return hash.digest("hex");
}

async function regularFile(root, name) {
  let current = root;
  for (const part of name.split("/")) {
    current = path.join(current, part);
    const info = await fs.lstat(current);
    if (info.isSymbolicLink()) throw new Error(`Backend bundle contains a symlink: ${name}`);
  }
  const info = await fs.stat(current);
  if (!info.isFile()) throw new Error(`Backend bundle is not a regular file: ${name}`);
  return info;
}

async function materialize(bundle, stage, manifest, report) {
  let index = 0;
  const entries = Object.entries(manifest.files);
  for (const [name, entry] of entries) {
    const from = path.join(bundle, name);
    const to = path.join(stage, name);
    const info = await regularFile(bundle, name);
    if (info.size !== entry.size) throw new Error(`Backend bundle size mismatch: ${name}`);
    await fs.mkdir(path.dirname(to), { recursive: true });
    await fs.copyFile(from, to, constants.COPYFILE_EXCL);
    if (await digest(to) !== entry.sha256) throw new Error(`Backend bundle checksum mismatch: ${name}`);
    await fs.chmod(to, entry.executable ? 0o755 : 0o644);
    index++;
    if (index % 250 === 0 || index === entries.length) {
      report({ phase: "installing", message: "Installing bundled backend", completed: index, total: entries.length });
    }
  }
}

async function directory(file) {
  await fs.mkdir(file, { recursive: true, mode: 0o700 });
  const info = await fs.lstat(file);
  if (info.isSymbolicLink() || !info.isDirectory()) throw new Error(`Backend directory is not a real directory: ${file}`);
}

async function linkState(install, stateRoot, { seed = false } = {}) {
  for (const name of STATE) {
    const destination = path.join(stateRoot, name);
    await directory(destination);
    const link = path.join(install, "source", name);
    const current = await exists(link);
    if (current?.isSymbolicLink()) {
      if (await fs.realpath(link) !== await fs.realpath(destination)) throw new Error(`Unexpected backend state link: ${link}`);
      continue;
    }
    if (current) {
      if (!seed || name !== "config" || !current.isDirectory()) throw new Error(`Refusing to overwrite backend state: ${link}`);
      // Seed defaults only; never overwrite a user's deployment or task settings.
      const template = path.join(link, "deploy.template.yaml");
      try { await fs.copyFile(template, path.join(destination, "deploy.template.yaml"), constants.COPYFILE_EXCL); }
      catch (error) { if (error.code !== "EEXIST") throw error; }
      await fs.rm(link, { recursive: true });
    }
    await fs.symlink(path.relative(path.dirname(link), destination), link, "dir");
  }
}

function environment(install, manifest) {
  return {
    PATH: `${path.join(install, "runtime/bin")}:/usr/bin:/bin`,
    LD_LIBRARY_PATH: path.join(install, "runtime/lib/native"),
    APC_ADB: path.join(install, manifest.adb),
    APC_SCRCPY_SERVER: path.join(install, manifest.scrcpyServer),
    PYTHONNOUSERSITE: "1", PYTHONUNBUFFERED: "1",
  };
}

async function prepare(options) {
  const { resourcesPath, userData, version, onProgress = () => {} } = options;
  if (!supportsBundledBackend()) throw new Error("Bundled backend is supported only on Linux ARM64.");
  if (!path.isAbsolute(resourcesPath || "") || !path.isAbsolute(userData || "")) {
    throw new Error("Backend resourcesPath and userData must be absolute paths.");
  }
  const bundle = path.join(resourcesPath, "backend");
  onProgress({ phase: "checking", message: "Checking bundled backend" });
  const manifestFile = path.join(bundle, "manifest.json");
  const info = await fs.lstat(manifestFile);
  if (!info.isFile() || info.size > 16 * 1024 * 1024) throw new Error("Invalid backend manifest file.");
  const raw = await fs.readFile(manifestFile, "utf8");
  const manifest = validateManifest(JSON.parse(raw), version);
  if (manifest.minimumGlibc) {
    const actual = process.report.getReport().header.glibcVersionRuntime;
    const parts = value => String(value).split(".").map(Number);
    const [major, minor] = parts(actual);
    const [minimumMajor, minimumMinor] = parts(manifest.minimumGlibc);
    if (!actual || !Number.isInteger(minimumMajor) || !Number.isInteger(minimumMinor) ||
        major < minimumMajor || (major === minimumMajor && minor < minimumMinor)) {
      throw new Error(`Bundled backend requires glibc ${manifest.minimumGlibc} or newer (Ubuntu 22.04+).`);
    }
  }
  const manifestHash = createHash("sha256").update(raw).digest("hex");
  const backends = path.join(userData, "backends");
  const stateRoot = path.join(userData, "backend-state");
  await directory(backends);
  await directory(stateRoot);
  const install = path.join(backends, manifest.version);
  const marker = path.join(install, ".complete.json");
  const result = () => ({ backendDir: path.join(install, manifest.source), pythonPath: path.join(install, manifest.python),
    env: environment(install, manifest), manifest });
  if (await exists(install)) {
    const info = await fs.lstat(install);
    if (!info.isDirectory() || info.isSymbolicLink()) throw new Error("Invalid existing backend installation.");
    let completed;
    try { completed = JSON.parse(await fs.readFile(marker, "utf8")); } catch {
      throw new Error("Backend installation is incomplete. Keep user data and reinstall the application.");
    }
    if (completed.manifestHash !== manifestHash) throw new Error("Backend version already installed with a different manifest. Use a new release version.");
    // Keep writable source changes made by the script updater on subsequent starts.
    for (const name of [manifest.python, manifest.adb, "source/dashboard.py", "source/run"]) {
      if (!(await exists(path.join(install, name)))?.isFile()) throw new Error(`Installed backend is incomplete: ${name}`);
    }
    if (await fs.realpath(path.join(install, "source/.venv")) !== path.join(install, "runtime")) {
      throw new Error("Installed backend Python link is invalid.");
    }
    await linkState(install, stateRoot);
    onProgress({ phase: "ready", message: "Backend ready" });
    return result();
  }
  // Unique staging + atomic publication needs no lock that can survive a crash.
  const stage = path.join(backends, `.${manifest.version}-${randomUUID()}.tmp`);
  try {
    await directory(stage);
    await materialize(bundle, stage, manifest, onProgress);
    await linkState(stage, stateRoot, { seed: true });
    await fs.symlink("../runtime", path.join(stage, "source/.venv"), "dir");
    await fs.writeFile(path.join(stage, "manifest.json"), raw);
    await fs.writeFile(path.join(stage, ".complete.json"), JSON.stringify({ manifestHash }) + "\n", { mode: 0o600 });
    try { await fs.rename(stage, install); }
    catch (error) {
      if (!["EEXIST", "ENOTEMPTY"].includes(error.code)) throw error;
      const completed = JSON.parse(await fs.readFile(marker, "utf8"));
      if (completed.manifestHash !== manifestHash) throw new Error("Conflicting backend installation.");
    }
    onProgress({ phase: "ready", message: "Backend ready" });
    return result();
  } finally {
    await fs.rm(stage, { recursive: true, force: true });
  }
}

function prepareBundledBackend(options) {
  // Electron may request readiness from more than one window at once.
  const key = JSON.stringify([options.resourcesPath, options.userData, options.version]);
  if (!pending.has(key)) {
    const promise = prepare(options).finally(() => pending.delete(key));
    pending.set(key, promise);
  }
  return pending.get(key);
}

module.exports = { prepareBundledBackend, supportsBundledBackend, validateManifest };
