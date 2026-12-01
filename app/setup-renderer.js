"use strict";

const $ = id => document.getElementById(id);
function modeChanged() {
  const local = $("local-mode").checked;
  $("local-fields").hidden = !local;
  $("remote-fields").hidden = local;
  $("url").required = !local;
  $("error").textContent = "";
}
for (const input of document.querySelectorAll("input[name=mode]")) input.addEventListener("change", modeChanged);
function progress(value) {
  $("settings").hidden = true;
  $("progress").hidden = false;
  $("phase").textContent = ({copying:"正在安装",installing:"正在安装",verifying:"正在校验",verify:"正在校验",ready:"准备就绪",starting:"正在启动",downloading:"正在下载"})[value.phase] || "正在准备";
  $("message").textContent = value.message || "";
}
$("settings").addEventListener("submit", async event => {
  event.preventDefault();
  $("start").disabled = true;
  try {
    const result = await window.apcSetup.submit({mode:$("local-mode").checked ? "bundled" : "remote",
      url:$("url").value.trim(),serial:$("serial").value.trim(),port:$("port").value,allowControl:$("control").checked});
    if (!result.ok) throw new Error(result.error);
    progress({phase:"starting",message:""});
  } catch (error) { $("error").textContent = error.message; $("start").disabled = false; }
});
window.apcSetup.onProgress(progress);
window.apcSetup.read().then(info => {
  $("version").textContent = `v${info.version}`;
  $("local-mode").disabled = !info.localAvailable;
  $("local-mode").checked = info.localAvailable;
  $("remote-mode").checked = !info.localAvailable;
  modeChanged();
  if (info.busy) progress({phase:"preparing",message:""});
}).catch(error => { $("error").textContent = error.message; });
