"use strict";

const semver = require("semver");
const RELEASES = "https://github.com/X-Zero-L/AzurPromiliaCopilot/releases";
const API = "https://api.github.com/repos/X-Zero-L/AzurPromiliaCopilot/releases?per_page=20";

function selectRelease(rows, current) {
  if (!semver.valid(current) || !Array.isArray(rows)) throw new Error("Invalid release response.");
  const preview = semver.prerelease(current) !== null;
  const releases = rows.filter(row => row && !row.draft && typeof row.tag_name === "string")
    .map(row => ({ row, version: semver.valid(row.tag_name.replace(/^v/, "")) }))
    .filter(({ row, version }) => version && (preview || (!row.prerelease && !semver.prerelease(version))) &&
      row.html_url === `${RELEASES}/tag/v${version}` && Array.isArray(row.assets) && row.assets.length > 0)
    .sort((a, b) => semver.rcompare(a.version, b.version));
  const latest = releases[0];
  return latest ? { version: latest.version, url: latest.row.html_url,
    newer: semver.gt(latest.version, current), prerelease: Boolean(latest.row.prerelease) } : null;
}

async function checkRelease(current, fetchImpl = fetch) {
  const response = await fetchImpl(API, { headers: { Accept: "application/vnd.github+json" },
    signal: AbortSignal.timeout(10000), redirect: "error" });
  if (!response.ok) throw new Error(`Release lookup failed (${response.status}).`);
  const body = await response.text();
  if (body.length > 2_000_000) throw new Error("Release response is too large.");
  return selectRelease(JSON.parse(body), current);
}

async function showUpdate({ app, dialog, shell, window }) {
  try {
    const release = await checkRelease(app.getVersion());
    const newer = release?.newer;
    const answer = await dialog.showMessageBox(window, { type: "info", title: "AzurPromiliaCopilot",
      message: newer ? `新版本 ${release.version}` : "当前没有更新版本",
      detail: `当前版本 ${app.getVersion()}`, buttons: ["打开下载页", "关闭"], defaultId: newer ? 0 : 1,
      cancelId: 1 });
    if (answer.response === 0) await shell.openExternal(release?.url || RELEASES);
  } catch {
    const answer = await dialog.showMessageBox(window, { type: "warning", title: "AzurPromiliaCopilot",
      message: "暂时无法读取版本信息", buttons: ["打开发布页", "关闭"], cancelId: 1, defaultId: 1 });
    if (answer.response === 0) await shell.openExternal(RELEASES);
  }
}

module.exports = { RELEASES, selectRelease, checkRelease, showUpdate };
