"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const net = require("node:net");
const { EventEmitter } = require("node:events");
const { PassThrough } = require("node:stream");
const { test } = require("node:test");
const { dashboardURL, loadOptions, sameOrigin, backendCommand, launchBackend, readStatus, connectDevice } = require("../runtime");

const source = path.resolve(__dirname, "../..");

function temporary(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "apc-app-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  return dir;
}

function backendFixture(t) {
  const dir = temporary(t);
  fs.mkdirSync(path.join(dir, ".venv", "bin"), { recursive: true });
  fs.writeFileSync(path.join(dir, ".venv", "bin", "python"), "");
  fs.writeFileSync(path.join(dir, "dashboard.py"), "");
  return loadOptions([], {}, undefined, dir);
}

test("bundled environment retains native runtime paths without injecting Python overrides", t => {
  const options = backendFixture(t);
  options.backendEnv = { PATH: "/bundle/bin:/usr/bin", LD_LIBRARY_PATH: "/bundle/lib/native",
    APC_ADB: "/bundle/bin/adb", APC_SCRCPY_SERVER: "/bundle/server", PYTHONPATH: "/unsafe" };
  const env = backendCommand(options, {}).options.env;
  assert.equal(env.LD_LIBRARY_PATH, options.backendEnv.LD_LIBRARY_PATH);
  assert.equal(env.PATH, options.backendEnv.PATH);
  assert.equal(env.APC_SCRCPY_SERVER, options.backendEnv.APC_SCRCPY_SERVER);
  assert.equal(env.PYTHONPATH, undefined);
});

test("bundled ADB connection verifies the selected transport without game commands", async t => {
  const options = backendFixture(t);
  options.backendEnv = { APC_ADB: "/bundle/bin/adb", PATH: "/bundle/bin:/usr/bin" };
  for (const [response, accepted] of [[`connected to ${options.serial}`, true],
    [`already connected to ${options.serial}`, true], ["failed to connect", false]]) {
    const request = connectDevice(options, { spawnProcess: (file, args, settings) => {
      assert.equal(file, "/bundle/bin/adb");
      assert.deepEqual(args, ["connect", options.serial]);
      assert.equal(settings.shell, false);
      const child = new EventEmitter();
      child.stdout = new PassThrough(); child.stderr = new PassThrough();
      child.kill = () => {};
      setImmediate(() => { child.stdout.write(response+"\n"); child.emit("exit", 0); });
      return child;
    } });
    if (accepted) await request;
    else await assert.rejects(request, /Unable to connect Android/);
  }
});

test("URL policy allows HTTPS and explicit loopback HTTP only", () => {
  for (const url of ["http://127.0.0.1:22467", "http://localhost:22467/", "http://[::1]:22467", "https://apc.example.org"]) {
    assert.equal(new URL(dashboardURL(url)).pathname, "/");
  }
  for (const url of ["http://192.168.1.20:22467", "http://localhost.evil/", "file:///tmp/x", "javascript:alert(1)",
    "ftp://localhost/", "https://user:pass@example.org/", "https://example.org/apc", "https://example.org/?token=x",
    "https://example.org/#x", "not a URL"]) assert.throws(() => dashboardURL(url));
  assert(sameOrigin("http://127.0.0.1:22467/api/status", "http://127.0.0.1:22467/"));
  assert(!sameOrigin("http://127.0.0.1:22468/", "http://127.0.0.1:22467/"));
  assert(!sameOrigin("https://other.example/", "https://apc.example/"));
  assert(!sameOrigin("javascript:alert(1)", "http://127.0.0.1:22467/"));
});

test("options have safe defaults and deterministic CLI > environment > file precedence", t => {
  const dir = temporary(t);
  const config = path.join(dir, "config.json");
  fs.writeFileSync(config, JSON.stringify({ backendDir: dir, port: 22468, allowControl: true }));
  assert.deepEqual(loadOptions([], {}, undefined, dir), {
    backendDir: dir, port: 22467, serial: "127.0.0.1:15562", allowControl: false, url: "http://127.0.0.1:22467/",
  });
  assert.equal(loadOptions([], { APC_APP_PORT: "22469" }, config).port, 22469);
  assert.equal(loadOptions(["--port", "22470"], { APC_APP_PORT: "22469" }, config).port, 22470);
  assert.equal(loadOptions([], {}, config).allowControl, true);
  assert.deepEqual(loadOptions(["--url", "https://client.example"], { APC_DASHBOARD_URL: "https://env.example" }, config),
    { url: "https://client.example/" });
  assert.deepEqual(loadOptions([], { APC_DASHBOARD_URL: "http://localhost:22467" }), { url: "http://localhost:22467/" });
  assert.throws(() => loadOptions(["--config", path.join(dir, "missing.json")], {}), /does not exist/);
  assert.throws(() => loadOptions([], {}), /APC_BACKEND_DIR/);
  assert.throws(() => loadOptions(["--unknown"], {}));
  for (const port of ["0", "65536", "1.5", "", " 22467", "1e3"]) {
    assert.throws(() => loadOptions(["--port", port], {}, undefined, dir), /port/);
  }
  assert.throws(() => loadOptions(["--serial", "192.168.1.1:5555"], {}, undefined, dir), /Serial/);
  fs.writeFileSync(config, JSON.stringify({ backendDir: dir, allowControl: "false" }));
  assert.throws(() => loadOptions([], {}, config), /boolean/);
  fs.writeFileSync(config, JSON.stringify({ executable: "/bin/sh" }));
  assert.throws(() => loadOptions([], {}, config), /configuration fields/);
});

test("local launch uses only the existing virtualenv with isolated Python configuration", t => {
  const options = backendFixture(t);
  const cmd = backendCommand(options, { PATH: "/usr/bin", PYTHONPATH: "/evil", PYTHONHOME: "/evil",
    HTTPS_PROXY: "http://evil", APC_SERIAL: "bad" }, "linux");
  assert.equal(cmd.python, path.join(options.backendDir, ".venv", "bin", "python"));
  assert(cmd.args.includes("-E"));
  assert(cmd.args.includes("-s"));
  assert(!cmd.args.includes("--allow-control"));
  assert.equal(cmd.options.shell, false);
  assert.equal(cmd.options.detached, false);
  assert.deepEqual(Object.keys(cmd.options.env).sort(), ["PATH", "PYTHONUNBUFFERED"]);
  assert(backendCommand({ ...options, allowControl: true }, {}, "linux").args.includes("--allow-control"));
  assert.throws(() => backendCommand(options, {}, "win32"), /requires Linux/);
  assert.throws(() => backendCommand(options, {}, "darwin"), /requires Linux/);
});

test("local desktop reads the conventional WebuiPort and desktop overrides win", t => {
  const dir = temporary(t);
  fs.mkdirSync(path.join(dir, "config"));
  const template = path.join(dir, "config", "deploy.template.yaml");
  const config = path.join(dir, "config", "deploy.yaml");
  fs.writeFileSync(template, "Webui:\n  WebuiHost: 127.0.0.1\n  WebuiPort: 22467\n");
  assert.equal(loadOptions([], {}, undefined, dir).port, 22467);
  fs.writeFileSync(config, "Webui:\n  WebuiPort: 22468\n");
  assert.equal(loadOptions([], {}, undefined, dir).port, 22468);
  assert.equal(loadOptions(["--port", "22469"], {}, undefined, dir).port, 22469);
  fs.writeFileSync(config, "Webui:\n  WebuiPort: false\n");
  assert.throws(() => loadOptions([], {}, undefined, dir), /port/);
  fs.writeFileSync(config, "[]");
  assert.throws(() => loadOptions([], {}, undefined, dir), /Webui mapping/);
  assert.deepEqual(loadOptions(["--url", "https://client.example"], {}, undefined, dir), { url: "https://client.example/" });
});

test("startup timeout stops only its child and stop is idempotent", { skip: process.platform !== "linux" }, async t => {
  const options = backendFixture(t);
  const child = new EventEmitter();
  child.stdout = new PassThrough();
  child.stderr = new PassThrough();
  const signals = [];
  child.kill = signal => { signals.push(signal); setImmediate(() => child.emit("exit", null)); };
  const backend = launchBackend(options, { spawnProcess: () => child, timeoutMs: 20 });
  await assert.rejects(backend.ready, /timed out/);
  await backend.stop();
  await backend.stop();
  assert.deepEqual(signals, ["SIGTERM"]);
});

test("spawn failure reports promptly without signaling a nonexistent process", { skip: process.platform !== "linux" }, async t => {
  const options = backendFixture(t);
  const child = new EventEmitter();
  child.stdout = new PassThrough();
  child.stderr = new PassThrough();
  child.kill = () => assert.fail("must not kill a failed spawn");
  const backend = launchBackend(options, { spawnProcess: () => {
    setImmediate(() => child.emit("error", new Error("ENOENT")));
    return child;
  } });
  await assert.rejects(backend.ready, /ENOENT/);
  await backend.stop();
});

async function unusedPort() {
  const server = net.createServer();
  await new Promise((resolve, reject) => { server.once("error", reject); server.listen(0, "127.0.0.1", resolve); });
  const port = server.address().port;
  await new Promise(resolve => server.close(resolve));
  return port;
}

test("real dashboard API starts read-only, rejects occupied port, and only its owner stops it", {
  skip: process.platform !== "linux" || !fs.existsSync(path.join(source, ".venv/bin/python")),
}, async t => {
  const dir = temporary(t);
  fs.symlinkSync(path.join(source, ".venv"), path.join(dir, ".venv"));
  fs.copyFileSync(path.join(source, "dashboard.py"), path.join(dir, "dashboard.py"));
  fs.cpSync(path.join(source, "web"), path.join(dir, "web"), { recursive: true });
  const options = loadOptions(["--port", String(await unusedPort())], {}, undefined, dir);
  const first = launchBackend(options);
  t.after(() => first.stop());
  await first.ready;
  const before = await readStatus(options.url);
  assert.equal(before.serial, options.serial);
  assert.equal((await fetch(options.url)).status, 200);
  const rejected = await fetch(new URL("/api/control", options.url), { method: "POST",
    headers: { "Content-Type": "application/json", Origin: new URL(options.url).origin, "X-CSRF-Token": before.csrf },
    body: JSON.stringify({ action: "daily" }) });
  assert.equal(rejected.status, 403);
  const second = launchBackend(options);
  t.after(() => second.stop());
  await assert.rejects(second.ready, /exited/);
  await second.stop();
  assert.equal((await readStatus(options.url)).csrf, before.csrf);
  await first.stop();
  await first.stop();
  await assert.rejects(readStatus(options.url));
});
