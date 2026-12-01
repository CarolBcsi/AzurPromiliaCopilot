"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { test } = require("node:test");
const { validateSetup, saveSettings } = require("../setup");
const { loadOptions } = require("../runtime");

test("first-run selections use the same validated backend and URL settings", () => {
  assert.deepEqual(validateSetup({ mode: "remote", url: "http://127.0.0.1:22467" }, false),
    { url: "http://127.0.0.1:22467/" });
  assert.deepEqual(validateSetup({ mode: "bundled", serial: "127.0.0.1:15562", port: "22467", allowControl: true }, true),
    { mode: "bundled", serial: "127.0.0.1:15562", port: 22467, allowControl: true });
  assert.throws(() => validateSetup({ mode: "bundled" }, false), /no local backend/);
  for (const url of ["http://outside.test/", "https://u:pass@example.com/", "file:///etc/passwd"]) {
    assert.throws(() => validateSetup({ mode: "remote", url }, true));
  }
  for (const overrides of [{ serial: "device" }, { port: 0 }, { port: "12x" }, { allowControl: "yes" }]) {
    assert.throws(() => validateSetup({ mode: "bundled", serial: "127.0.0.1:15562", port: 22467,
      allowControl: true, ...overrides }, true));
  }
});

test("bundled mode preferences persist without embedding an installation-specific path", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "apc-setup-"));
  try {
    const file = path.join(root, "user", "config.json");
    const settings = { mode: "bundled", serial: "127.0.0.1:15562", port: 22467, allowControl: true };
    saveSettings(file, settings);
    assert.deepEqual(JSON.parse(fs.readFileSync(file, "utf8")), settings);
    const value = loadOptions([], {}, file, root);
    assert.equal(value.backendDir, root);
    assert.equal(value.allowControl, true);
    saveSettings(file, { url: "http://127.0.0.1:22467/" });
    assert.deepEqual(loadOptions([], {}, file, undefined), { url: "http://127.0.0.1:22467/" });
    assert.deepEqual(fs.readdirSync(path.dirname(file)), ["config.json"]);
  } finally { fs.rmSync(root, { recursive: true, force: true }); }
});
