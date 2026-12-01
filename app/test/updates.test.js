"use strict";

const assert = require("node:assert/strict");
const { test } = require("node:test");
const { selectRelease, checkRelease, RELEASES } = require("../updates");

function release(version, extra = {}) {
  return { tag_name: `v${version}`, html_url: `${RELEASES}/tag/v${version}`,
    prerelease: version.includes("-"), draft: false, assets: [{ name: "app.zip" }], ...extra };
}
test("update selection uses SemVer and stays within the requested release channel", () => {
  const rows = [release("0.2.0-beta.2"), release("0.2.0-beta.10"), release("0.1.0")];
  assert.equal(selectRelease(rows, "0.2.0-beta.1").version, "0.2.0-beta.10");
  assert.equal(selectRelease(rows, "0.1.0").newer, false);
  assert.equal(selectRelease([release("0.2.0")], "0.2.0-beta.10").newer, true);
});
test("drafts, empty artifacts, invalid versions and foreign download pages are ignored", () => {
  for (const row of [release("1.0.0", { draft: true }), release("1.0.0", { assets: [] }),
    release("1.0.0", { html_url: "https://other.example/install" }), release("not-a-version")]) {
    assert.equal(selectRelease([row], "0.1.0"), null);
  }
});
test("release lookup is explicit and never includes credentials", async () => {
  const result = await checkRelease("0.1.0", async (url, options) => {
    assert.match(url, /^https:\/\/api\.github\.com\/repos\/X-Zero-L\/AzurPromiliaCopilot\/releases\?/);
    assert.equal(options.redirect, "error");
    assert.equal(options.headers.Authorization, undefined);
    return { ok: true, text: async () => JSON.stringify([release("0.2.0")]) };
  });
  assert.equal(result.version, "0.2.0");
  await assert.rejects(checkRelease("0.1.0", async () => ({ ok: false, status: 404 })), /404/);
});
