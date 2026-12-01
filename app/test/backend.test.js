"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { createHash } = require("node:crypto");
const { prepareBundledBackend, supportsBundledBackend, validateManifest } = require("../backend");

async function fixture(t) {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "apc backend test "));
  t.after(() => fs.rm(root, { force: true, recursive: true }));
  const resourcesPath = path.join(root, "read only resources");
  const userData = path.join(root, "user data");
  const bundle = path.join(resourcesPath, "backend");
  const contents = {
    "runtime/bin/python3": "python-test-double\n", "runtime/bin/python": "python-test-double\n",
    "runtime/bin/adb": "adb-must-not-run\n", "source/vendor/scrcpy/server": "scrcpy-test-double\n",
    "source/dashboard.py": "original dashboard\n", "source/apc.py": "original apc\n",
    "source/run": "original run\n", "source/config/deploy.template.yaml": "Webui:\n  WebuiPort: 22467\n",
  };
  const manifest = { schemaVersion: 1, version: "0.1.0", target: "linux-arm64", source: "source", runtime: "runtime",
    python: "runtime/bin/python3", adb: "runtime/bin/adb", scrcpyServer: "source/vendor/scrcpy/server",
    stateDirectories: ["config", "log", "runs", "state"], files: {} };
  for (const [name, content] of Object.entries(contents)) {
    const file = path.join(bundle, name);
    await fs.mkdir(path.dirname(file), { recursive: true });
    await fs.writeFile(file, content);
    manifest.files[name] = { sha256: createHash("sha256").update(content).digest("hex"),
      size: Buffer.byteLength(content), executable: name.startsWith("runtime/bin/") || name === "source/run" };
  }
  const save = () => fs.writeFile(path.join(bundle, "manifest.json"), JSON.stringify(manifest));
  await save();
  return { root, resourcesPath, userData, bundle, manifest, save };
}

const linuxARM64 = { skip: !supportsBundledBackend() };

test("support is explicitly Linux ARM64 only", () => {
  assert.equal(supportsBundledBackend("linux", "arm64"), true);
  for (const [platform, arch] of [["linux", "x64"], ["win32", "arm64"], ["darwin", "arm64"]]) {
    assert.equal(supportsBundledBackend(platform, arch), false);
  }
});

test("manifest rejects unsafe paths, wrong target, version mismatch and incomplete bundles", async t => {
  const { manifest } = await fixture(t);
  assert.equal(validateManifest(manifest, "0.1.0"), manifest);
  for (const patch of [{ version: "../escape" }, { target: "darwin-arm64" }, { source: "/tmp" },
    { scrcpyServer: "source/../outside" }, { files: {} }, { stateDirectories: ["config"] }]) {
    assert.throws(() => validateManifest({ ...manifest, ...patch }));
  }
  assert.throws(() => validateManifest(manifest, "2.0.0"));
  for (const name of ["../escape", "/absolute", "runtime/../escape", "source/.venv/bin/python", "source/runs/private", "source/config/user.json"]) {
    assert.throws(() => validateManifest({ ...manifest,
      files: { ...manifest.files, [name]: manifest.files["source/apc.py"] } }));
  }
});

test("first launch relocates offline, restores modes and persists state outside version", linuxARM64, async t => {
  const fixtureData = await fixture(t);
  const progress = [];
  const result = await prepareBundledBackend({ ...fixtureData, version: "0.1.0", onProgress: item => progress.push(item.phase) });
  assert.equal(result.backendDir, path.join(fixtureData.userData, "backends/0.1.0/source"));
  assert.equal(result.pythonPath, path.join(fixtureData.userData, "backends/0.1.0/runtime/bin/python3"));
  assert.equal(await fs.realpath(path.join(result.backendDir, ".venv")), path.dirname(path.dirname(result.pythonPath)));
  for (const name of fixtureData.manifest.stateDirectories) {
    assert.equal(await fs.realpath(path.join(result.backendDir, name)), path.join(fixtureData.userData, "backend-state", name));
  }
  assert.ok((await fs.stat(result.pythonPath)).mode & 0o111);
  assert.equal(result.env.PATH.split(":")[0], path.dirname(result.pythonPath));
  assert.equal(result.env.APC_ADB, path.join(path.dirname(result.pythonPath), "adb"));
  assert.ok(result.env.LD_LIBRARY_PATH.endsWith("runtime/lib/native"));
  assert.deepEqual([progress[0], progress.at(-1)], ["checking", "ready"]);
  assert.equal(await fs.readFile(path.join(fixtureData.bundle, "source/dashboard.py"), "utf8"), "original dashboard\n");
});

test("repeat launch preserves updater edits and version upgrades share user state", linuxARM64, async t => {
  const data = await fixture(t);
  const first = await prepareBundledBackend(data);
  await fs.writeFile(path.join(first.backendDir, "dashboard.py"), "updated dashboard\n");
  await fs.writeFile(path.join(first.backendDir, "config/user.json"), '{"user":true}');
  await fs.writeFile(path.join(first.backendDir, "runs/history.txt"), "history");
  await fs.writeFile(path.join(first.backendDir, "config/deploy.template.yaml"), "user-config");
  const again = await prepareBundledBackend(data);
  assert.equal(await fs.readFile(path.join(again.backendDir, "dashboard.py"), "utf8"), "updated dashboard\n");
  data.manifest.version = "0.2.0";
  await data.save();
  const next = await prepareBundledBackend(data);
  assert.notEqual(first.backendDir, next.backendDir);
  assert.equal(await fs.readFile(path.join(next.backendDir, "config/user.json"), "utf8"), '{"user":true}');
  assert.equal(await fs.readFile(path.join(next.backendDir, "runs/history.txt"), "utf8"), "history");
  assert.equal(await fs.readFile(path.join(next.backendDir, "config/deploy.template.yaml"), "utf8"), "user-config");
  assert.equal(await fs.readFile(path.join(first.backendDir, "dashboard.py"), "utf8"), "updated dashboard\n");
});

test("corruption aborts atomically and retry succeeds without touching state", linuxARM64, async t => {
  const data = await fixture(t);
  const file = path.join(data.bundle, "source/dashboard.py");
  const original = await fs.readFile(file);
  await fs.writeFile(file, "corrupt dashboard!\n");
  await assert.rejects(prepareBundledBackend(data), /mismatch/);
  assert.deepEqual(await fs.readdir(path.join(data.userData, "backends")), []);
  await fs.writeFile(file, original);
  await prepareBundledBackend(data);
});

test("bundle symlinks and state redirection are rejected", linuxARM64, async t => {
  const data = await fixture(t);
  const file = path.join(data.bundle, "source/apc.py");
  const original = await fs.readFile(file);
  const external = path.join(data.root, "external.py");
  await fs.writeFile(external, original);
  await fs.unlink(file);
  await fs.symlink(external, file);
  await assert.rejects(prepareBundledBackend(data), /symlink/);
  await fs.unlink(file);
  await fs.writeFile(file, original);
  const result = await prepareBundledBackend(data);
  await fs.unlink(path.join(result.backendDir, "config"));
  await fs.symlink(data.root, path.join(result.backendDir, "config"));
  await assert.rejects(prepareBundledBackend(data), /state link/);
});

test("concurrent callers share one install, changed same-version payload cannot replace it", linuxARM64, async t => {
  const data = await fixture(t);
  const first = prepareBundledBackend(data);
  const second = prepareBundledBackend(data);
  assert.equal(first, second);
  assert.deepEqual(await first, await second);
  data.manifest.extra = true;
  await data.save();
  await assert.rejects(prepareBundledBackend(data), /different manifest/);
});

test("interrupted staging cannot block retry or become an installed backend", linuxARM64, async t => {
  const data = await fixture(t);
  const abandoned = path.join(data.userData, "backends/.0.1.0-interrupted.tmp");
  await fs.mkdir(abandoned, { recursive: true });
  await fs.writeFile(path.join(abandoned, "unfinished"), "not installed");
  const result = await prepareBundledBackend(data);
  assert.equal(await fs.readFile(path.join(result.backendDir, "dashboard.py"), "utf8"), "original dashboard\n");
  assert.equal(await fs.readFile(path.join(abandoned, "unfinished"), "utf8"), "not installed");
});

test("a mismatched application version fails before installing", linuxARM64, async t => {
  const data = await fixture(t);
  await assert.rejects(prepareBundledBackend({ ...data, version: "0.2.0-beta.1" }), /manifest/);
  await assert.rejects(fs.stat(data.userData), { code: "ENOENT" });
});
