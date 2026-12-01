"use strict";

const $ = (id) => document.getElementById(id);
const names = {
  all: "全部例行", daily: "日常", weekly: "周常", schedule: "持续调度 · 24/7", unattended24h: "限时调度 · 24h",
  DailyRoutine: "日常", WeeklyRoutine: "周常", MapRoundTrip: "地图往返",
  daily_activity: "日活跃度", weekly_activity: "周活跃度", mail_rewards: "邮件奖励",
  sign_in: "每日签到", battle_pass: "战令", home_collection: "家园采集", home_maintenance: "家园维护",
  home_orders: "家园订单", home_trade: "家园交易", crisis: "危机作战",
  observe: "观测", observe_claim: "观测 / 领取", claim: "领取", collect: "采集", trade: "交易", combat: "战斗",
  starting: "正在启动", running: "运行中", stopping: "正在停止", stopped: "已停止", exited: "已退出",
  failed: "启动失败", pending: "待完成", retry: "等待重试", deferred: "延后执行", blocked: "本次中止",
  interrupted: "已中断", uncertain: "待人工确认", completed: "已验证完成",
  worker_exited: "正常退出", worker_failed: "执行失败", worker_started: "Worker 已启动",
  start_requested: "启动请求已接收", stop_requested: "停止请求已接收", ttl_expired: "已到运行时限",
  supervisor_lost: "监控进程丢失", process_disappeared: "进程已不存在", stopped_before_start: "启动前已停止",
  supervisor_error: "监控进程异常", worker_busy: "实例正被其他任务占用",
  no_owned_worker: "没有可停止的本机 Worker", controls_disabled: "当前为只读模式",
  origin_rejected: "请求校验失败，请刷新页面", invalid_body: "请求格式错误",
  worker_environment_missing: "Worker 运行环境缺失", supervisor_launch_failed: "监控进程启动失败",
  verified: "已验证", pending_requirements: "仍有待完成事项", ledger_unavailable: "台账暂不可读",
  queue_unavailable: "调度队列暂不可读", run: "运行记录", ledger: "持久台账", metrics: "遥测观测"
};
Object.assign(names, {
  start: "启动 / 返回主界面", "restart-game": "重启游戏", "stop-game": "关闭游戏",
  "map-round-trip": "地图往返", activity: "活跃度领取", mail: "邮件领取", home: "家园维护",
  "battle-pass": "战令领取", queue: "调度队列", Scheduler: "调度", RoutineSettings: "共享例行参数",
  routine: "例行任务", lifecycle: "生命周期", navigation: "导航", collect_trade: "采集 / 交易", unknown: "类型未知",
  MapSettings: "地图参数", Enable: "启用任务", NextRun: "下次执行时间", MailRewards: "领取邮件",
  SignIn: "每日签到", MonthlyCard: "月卡领取", BattlePass: "战令领取",
  monthly_card: "月卡领取", battle_pass_collect: "战令领取",
  HomeMaintenance: "家园采集", HomeTrade: "家园交易", CrisisEnabled: "危机活跃补齐（兼容）",
  HomeFood: "家园投喂", HomeProduction: "家园生产", home_food: "家园投喂", home_production: "家园生产",
  HomeFarm: "家园耕作", home_farm: "家园耕作", seed: "存入种子", TargetSeeds: "每批种子数量",
  MaxPerPeriod: "每日种子数量上限", MaterialReserve: "每种材料保留数量",
  waiting_next_run: "本轮已完成，待下次检查", waiting_material: "等待材料",
  material_budget_exhausted: "已达材料上限", output_budget_exhausted: "已达产出上限",
  insufficient_owned_materials: "自有材料不足", material_reserve: "材料保留量限制",
  no_eligible_whole_stack: "无符合限制的整组食物",
  product_target_reached: "已达成品库存目标",
  wheat: "金麦", biscuits: "波波饼", wheat_seeds: "金麦种子", weekly_claims: "本周领奖次数",
  feed: "投喂", produce: "生产", TargetSatiety: "饱食度目标", FoodReserve: "每种食物保留数量",
  MaxUnits: "每轮投喂数量上限", Recipe: "配方", small_biscuit: "普通小份波波饼",
  TargetCycles: "目标生产批次", TargetStock: "成品库存目标", MaxMaterial: "材料消耗上限", MaxOutput: "产出数量上限",
  CrisisDifficulty: "补齐危机难度", CrisisMaxRuns: "补齐危机次数上限", ActivityTarget: "活跃度目标",
  MaxOrders: "订单次数上限", NativeAutoBattle: "原生自动战斗", IdleAction: "空闲动作",
  RetryMinutes: "重试间隔（分钟）", MaxAttempts: "连续尝试上限", RetryCooldownMinutes: "冷却间隔（分钟）",
  IntervalMinutes: "地图间隔（分钟）", stay_there: "停留原处", goto_main: "返回主界面", stop_game: "关闭游戏",
  config_unavailable: "框架配置暂不可用", config_rejected: "框架拒绝了配置修改",
  RestartDevice: "重启设备", StopDevice: "关闭设备", device_restart_unsupported: "不支持设备重启",
  device_stop_unsupported: "不支持关闭设备"
});
Object.assign(names, {
  Enabled: "启用", Schedule: "执行周期", Priority: "执行顺序（小值优先）",
  Difficulty: "难度", MaxRuns: "周期次数上限", ResourceCap: "周期资源上限",
  Reserve: "资源保留量", Multiplier: "奖励倍率", stage_unavailable: "关卡尚不可用",
  capture_calibration_required: "缺少实测标定", calibrated: "已实测标定",
  crisis_gold_ticket: "危机金券", crisis_blue_ticket: "危机蓝券", stamina: "体力",
  battle: "战斗画面", victory: "结算画面", native_auto_verification: "原生自动战斗验证",
  approach_verification: "进场验证", navigation_verification: "导航验证"
});
const label = (value) => names[value] || value || "待观测";
const numeric = (value) => typeof value === "number" && Number.isFinite(value);
const fmt = (value) => numeric(value) ? new Intl.NumberFormat("zh-CN", {maximumFractionDigits: 2}).format(value) : "待观测";
const date = (value) => {
  if (!value) return "待观测";
  const instant = new Date(value);
  return Number.isNaN(instant.getTime()) ? "待观测" : new Intl.DateTimeFormat("zh-CN", {
    year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false
  }).format(instant);
};
const node = (tag, text, className) => {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
};
let snapshot = null;
let submitting = false;
let loading = false;
let online = false;
let configData = null;
let configDirty = false;
let savingConfig = false;
let loadingConfig = false;

function notice(text) {
  $("notice").textContent = text || "";
  $("notice").hidden = !text;
}

function controls() {
  const process = snapshot?.supervisor;
  $("start").disabled = !online || submitting || !process?.control_enabled || process.owned || process.external_busy;
  $("stop").disabled = !online || submitting || !process?.control_enabled || !process.owned || process.status === "stopping";
  $("refresh").disabled = loading;
  document.querySelectorAll("[data-action]").forEach(button => { button.disabled = $("start").disabled; });
  document.querySelectorAll("[data-config-index]").forEach(input => {
    input.disabled = !online || !process?.control_enabled || savingConfig || input.dataset.unavailable === "true";
  });
  $("save-config").disabled = !online || !process?.control_enabled || !configDirty || savingConfig;
  $("reload-config").disabled = savingConfig || loadingConfig;
}

function routine(kind, data) {
  const article = node("article", undefined, "routine");
  const header = node("header");
  header.append(node("h3", label(kind)));
  const state = data.historical && data.period ? "历史观测" : data.completed ? "已验证完成" : label(data.status);
  header.append(node("span", state, `badge ${data.completed && !data.historical ? "good" : ""}`));
  article.append(header);
  const score = node("p", fmt(data.points), "score");
  if (numeric(data.target)) score.append(node("small", ` / ${fmt(data.target)} 活跃度`));
  article.append(score);
  if (numeric(data.points) && numeric(data.target) && data.target > 0) {
    const bar = node("progress");
    bar.max = data.target;
    bar.value = data.points;
    bar.setAttribute("aria-label", `${label(kind)}活跃度`);
    article.append(bar);
  }
  const facts = node("div", undefined, "routine-facts");
  facts.append(node("span", `已领奖励 ${fmt(data.claimed)}${numeric(data.claim_total) ? ` / ${fmt(data.claim_total)}` : ""}`));
  facts.append(node("span", `已验证操作 ${fmt(data.verified_actions)}${numeric(data.required_actions) ? ` / ${fmt(data.required_actions)}` : ""}`));
  article.append(facts);
  article.append(node("p", `周期 ${data.period || "待观测"} · ${label(data.source)}${data.time ? ` · ${date(data.time)}` : ""}`, "muted small"));
  if (data.reason) article.append(node("p", label(data.reason), "muted small"));
  if (data.operations?.length) {
    const list = node("ul", undefined, "operations");
    for (const item of data.operations) {
      const li = node("li");
      li.append(node("span", `${label(item.task)} · ${label(item.type)}`));
      const state = node("span", item.completed && item.verified ? "已验证完成" : label(item.status || "pending"), "result");
      if (item.reason || item.next_run) state.title = [item.reason && label(item.reason), item.next_run && date(item.next_run)].filter(Boolean).join(" · ");
      li.append(state);
      list.append(li);
    }
    article.append(list);
  }
  return article;
}

function table(id, entries, render) {
  const body = $(id);
  body.replaceChildren();
  if (!entries.length) {
    const tr = node("tr");
    const td = node("td", "暂无记录", "empty-row");
    td.colSpan = 4;
    tr.append(td);
    body.append(tr);
  } else {
    for (const entry of entries) body.append(render(entry));
  }
}

function render(data) {
  $("serial").textContent = data.serial;
  $("connection").textContent = "已连接";
  $("connection").className = "badge good";
  $("updated").textContent = `刷新 ${date(data.server_time)}`;
  const process = data.supervisor;
  $("process-state").textContent = process.external_busy ? "外部任务占用" : label(process.status);
  $("process-state").className = `badge ${process.status}`;
  $("process").textContent = process.pid ? `${label(process.mode)} · PID ${process.pid}` : process.supervisor_pid ? `监控 PID ${process.supervisor_pid}` : "无自有进程";
  $("process-reason").textContent = !process.control_enabled ? "只读模式" : process.reason ? label(process.reason) : "";
  $("next-task").textContent = data.next_task ? `${label(data.next_task.task)} · ${label(data.next_task.source)}` : "待观测";
  $("next-time").textContent = date(data.next_run);
  $("expires").textContent = process.owned && process.expires_at ? date(process.expires_at) : "无运行时限";
  const optionalResources = ["wheat", "biscuits", "wheat_seeds", "weekly_claims"];
  for (const key of ["stamina", "gold_tickets", "coins", "food", ...optionalResources]) {
    const resource = data.resources[key] || {value: null};
    $(key).textContent = fmt(resource.value);
    $(key).className = `metric ${numeric(resource.value) ? "" : "pending"}`;
    $(`${key}-time`).textContent = resource.time ? `观测 ${date(resource.time)}` : resource.source ? `${label(resource.source)} · 时间未知` : "尚无记录";
    if (optionalResources.includes(key)) $(key).closest("article").hidden = !numeric(resource.value);
  }
  $("optional-resources").hidden = !optionalResources.some(key => numeric(data.resources[key]?.value));
  $("routines").replaceChildren(routine("daily", data.routines.daily), routine("weekly", data.routines.weekly));
  const bp = data.battlepass;
  $("bp-level").textContent = fmt(bp.level.value);
  $("bp-exp").textContent = `${fmt(bp.exp.value)} / ${fmt(bp.exp_total.value)}`;
  $("bp-missing-tasks").textContent = fmt(bp.missing_tasks.value);
  $("bp-missing-rewards").textContent = fmt(bp.missing_rewards.value);
  const observed = Object.values(bp).filter(item => numeric(item.value));
  $("battlepass-state").textContent = observed.length === Object.keys(bp).length ? "已观测" : observed.length ? "部分待观测" : "待观测";
  const latest = observed.map(item => item.time).filter(Boolean).sort((a,b) => new Date(b)-new Date(a))[0];
  $("bp-time").textContent = latest ? `最近观测 ${date(latest)}` : "尚无记录";
  table("runs", data.recent_runs, (entry) => {
    const tr = node("tr");
    const task = node("td", `${label(entry.command)} · ${label(entry.type)}`);
    const ops = [...new Set((entry.operations || []).map(item => `${label(item.task)} · ${label(item.type)}`))];
    if (ops.length) task.append(node("span", ops.join("；"), "muted"));
    tr.append(node("td", date(entry.time)), task, node("td", entry.ok ? "执行成功" : "执行未成功"), node("td", label(entry.reason)));
    return tr;
  });
  table("history", data.history, (entry) => {
    const tr = node("tr");
    tr.append(node("td", date(entry.started_at)), node("td", label(entry.mode)), node("td", label(entry.status)), node("td", `${label(entry.reason)}${entry.exit_code !== null ? ` / ${entry.exit_code}` : ""}`));
    return tr;
  });
  const logs = $("logs");
  const atBottom = logs.scrollHeight - logs.scrollTop - logs.clientHeight < 25;
  logs.textContent = data.logs.length ? data.logs.map(line => line.text).join("\n") : "暂无日志";
  if (atBottom) logs.scrollTop = logs.scrollHeight;
  $("last-run").textContent = `最近运行：${data.last_run ? date(data.last_run) : "尚无记录"}`;
  drawChart();
  controls();
}

function drawChart() {
  const canvas = $("chart");
  const bounds = canvas.getBoundingClientRect();
  const scale = window.devicePixelRatio || 1;
  canvas.width = Math.round(bounds.width * scale);
  canvas.height = Math.round(bounds.height * scale);
  const ctx = canvas.getContext("2d");
  ctx.scale(scale, scale);
  const w = bounds.width, h = bounds.height;
  const key = $("metric-select").value;
  const points = (snapshot?.metrics || []).filter(e => numeric(e.values[key])).map(e => [new Date(e.time).getTime(), e.values[key]]);
  $("chart-empty").hidden = points.length > 0;
  ctx.font = "11px system-ui";
  ctx.fillStyle = "#68736d";
  ctx.strokeStyle = "#e1e7e3";
  const left = 65, right = w-16, top = 15, bottom = h-28;
  const min = points.length ? Math.min(...points.map(p => p[1])) : 0;
  const max = points.length ? Math.max(...points.map(p => p[1])) : 1;
  const span = max-min || Math.max(1, max*.1);
  const lower = Math.max(0, min-span*.1), upper = max+span*.1;
  for (let i=0; i<4; i++) {
    const y = top+(bottom-top)*i/3;
    ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(right, y); ctx.stroke();
    if (points.length) { ctx.textAlign = "right"; ctx.fillText(fmt(upper-(upper-lower)*i/3), left-10, y+4, left-12); }
  }
  if (!points.length) { $("chart-caption").textContent = "尚无记录"; canvas.setAttribute("aria-label", "暂无观测记录"); return; }
  const first = points[0][0], last = points[points.length-1][0];
  const x = time => last === first ? (left+right)/2 : left+(time-first)/(last-first)*(right-left);
  const y = value => bottom-(value-lower)/(upper-lower)*(bottom-top);
  ctx.strokeStyle = "#188363"; ctx.lineWidth = 2; ctx.beginPath();
  points.forEach((point, i) => i === 0 ? ctx.moveTo(x(point[0]), y(point[1])) : ctx.lineTo(x(point[0]), y(point[1])));
  ctx.stroke(); ctx.fillStyle = "#188363";
  for (const point of points) { ctx.beginPath(); ctx.arc(x(point[0]), y(point[1]), 2.8, 0, Math.PI*2); ctx.fill(); }
  ctx.fillStyle = "#68736d"; ctx.textAlign = "left"; ctx.fillText(date(first), left, h-5);
  if (last !== first && w > 420) { ctx.textAlign = "right"; ctx.fillText(date(last), right, h-5); }
  const caption = `${points.length} 次观测 · ${date(first)} 至 ${date(last)} · 最新 ${fmt(points[points.length-1][1])}`;
  $("chart-caption").textContent = caption;
  canvas.setAttribute("aria-label", `${$("metric-select").selectedOptions[0].textContent}：${caption}`);
}

async function refresh() {
  if (loading) return;
  loading = true; controls();
  try {
    const response = await fetch("/api/status", {cache: "no-store", signal: AbortSignal.timeout(6000)});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const recovering = !online;
    snapshot = await response.json();
    online = true;
    if (recovering) notice("");
    render(snapshot);
    if (snapshot.warnings.length) notice(snapshot.warnings.map(label).join("；"));
  } catch (_) {
    online = false;
    $("connection").textContent = "连接中断";
    $("connection").className = "badge bad";
    notice("无法连接本机服务，当前保留上次观测。");
  } finally {
    loading = false; controls();
  }
}

async function command(action) {
  if (submitting || !snapshot) return;
  submitting = true; controls(); notice("");
  try {
    const response = await fetch("/api/control", {method: "POST", headers: {
      "Content-Type": "application/json", "X-CSRF-Token": snapshot.csrf
    }, body: JSON.stringify({action}), signal: AbortSignal.timeout(8000)});
    const result = await response.json();
    if (!response.ok) throw new Error(label(result.error));
    notice(action === "stop" ? "停止请求已接收。" : "启动请求已接收。");
    await refresh();
  } catch (error) { notice(error.name === "TimeoutError" ? "请求超时，请刷新进程状态。" : error.message); }
  finally { submitting = false; controls(); }
}

$("start").addEventListener("click", () => command(document.querySelector('input[name="mode"]:checked').value));
$("stop").addEventListener("click", () => command("stop"));
document.querySelectorAll("[data-action]").forEach(button => button.addEventListener("click", () => command(button.dataset.action)));
$("refresh").addEventListener("click", () => { notice(""); refresh(); });
$("metric-select").addEventListener("change", drawChart);
const tabs = [...document.querySelectorAll("[data-view]")];
for (const tab of tabs) {
  tab.addEventListener("click", () => {
    for (const item of tabs) {
      item.setAttribute("aria-selected", String(item === tab));
      item.tabIndex = item === tab ? 0 : -1;
      $(`${item.dataset.view}-panel`).hidden = item !== tab;
    }
  });
  tab.addEventListener("keydown", event => {
    if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      const target = event.key === "Home" ? tabs[0] : event.key === "End" ? tabs[tabs.length-1] : tabs.find(item => item !== tab);
      target.click(); target.focus();
    }
  });
}
if (window.lucide) window.lucide.createIcons();
function navigate() {
  const page = ["actions", "settings", "records"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "overview";
  document.querySelectorAll("[data-page]").forEach(section => { section.hidden = section.dataset.page !== page; });
  document.querySelectorAll(".app-nav a").forEach(link => {
    if (link.hash === `#${page}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", navigate);
navigate();
new ResizeObserver(drawChart).observe($("chart").parentElement);

function localDate(value) {
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "";
  return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0, 19);
}

function renderConfig(data) {
  configData = data;
  configDirty = false;
  const target = $("config-fields");
  target.replaceChildren();
  const groups = new Map();
  for (const [index, field] of data.fields.entries()) {
    const key = `${field.task}.${field.group}`;
    if (!groups.has(key)) {
      const fieldset = node("fieldset", undefined, "config-group");
      const stage = data.stages?.[field.stage_id];
      fieldset.append(node("legend", stage ? `${stage.stage} · ${stage.difficulty}` : `${label(field.task)} · ${label(field.group)}`));
      if (stage) {
        fieldset.dataset.stageId = field.stage_id;
        const status = node("p", undefined, "stage-status");
        status.append(node("span", stage.supported ? "可用" : "不可用", `badge ${stage.supported ? "good" : "bad"}`));
        status.append(node("span", `${label(stage.resource)} · 单倍消耗 ${fmt(stage.cost)} · ${label(stage.reason)}`));
        if (stage.missing?.length) status.append(node("span", stage.missing.map(label).join("、")));
        fieldset.append(status);
      }
      const grid = node("div", undefined, "config-grid");
      fieldset.append(grid); target.append(fieldset); groups.set(key, grid);
    }
    const boolean = ["enable", "checkbox"].includes(field.dt);
    const wrapper = node("label", undefined, `config-field ${boolean ? "boolean" : ""}`);
    wrapper.append(node("span", label(field.arg)));
    const input = node(field.dt === "select" ? "select" : "input");
    input.dataset.configIndex = index;
    const stage = data.stages?.[field.stage_id];
    input.setAttribute("aria-label", `${stage ? stage.stage : label(field.task)} ${label(field.arg)}`);
    if (stage && !stage.supported && field.arg === "Enabled" && field.value !== true) {
      input.dataset.unavailable = "true";
      input.title = label(stage.reason);
    }
    if (boolean) { input.type = "checkbox"; input.checked = field.value === true; }
    else if (field.dt === "select") {
      for (const value of field.option) {
        const option = node("option", label(value)); option.value = value; input.append(option);
      }
      input.value = field.value;
    } else if (field.dt === "datetime") {
      input.type = "datetime-local"; input.step = "1"; input.value = localDate(field.value);
    } else {
      input.type = "number"; input.step = "1"; input.value = field.value;
      if (field.ge !== undefined) input.min = field.ge;
      if (field.le !== undefined) input.max = field.le;
    }
    input.required = !boolean;
    input.addEventListener("input", () => { configDirty = true; $("config-status").textContent = "有未保存的修改"; controls(); });
    wrapper.append(input); groups.get(key).append(wrapper);
  }
  $("config-status").textContent = `已读取 · apc_${data.serial.split(":").pop()}`;
  controls();
}

async function loadConfig() {
  if (loadingConfig || savingConfig) return;
  loadingConfig = true; controls();
  try {
    const response = await fetch("/api/config", {cache: "no-store", signal: AbortSignal.timeout(18000)});
    const result = await response.json();
    if (!response.ok) throw new Error(label(result.error));
    renderConfig(result);
  } catch (error) { $("config-status").textContent = `配置读取失败：${error.message}`; }
  finally { loadingConfig = false; controls(); }
}

async function saveConfig() {
  if (!configData || savingConfig || !$("config-form").reportValidity()) return;
  const changes = [];
  for (const input of document.querySelectorAll("[data-config-index]")) {
    const field = configData.fields[Number(input.dataset.configIndex)];
    const value = field.dt === "select" ? field.option[input.selectedIndex] : input.type === "checkbox" ? input.checked : input.type === "number" ? Number(input.value) : input.type === "datetime-local" ? new Date(input.value).toISOString() : input.value;
    const equal = field.dt === "datetime" ? new Date(value).getTime() === new Date(field.value).getTime() : value === field.value;
    if (!equal) changes.push({task: field.task, group: field.group, arg: field.arg, value});
  }
  if (!changes.length) { configDirty = false; controls(); return; }
  savingConfig = true; controls();
  try {
    const response = await fetch("/api/config", {method: "POST", headers: {
      "Content-Type": "application/json", "X-CSRF-Token": snapshot.csrf
    }, body: JSON.stringify({changes}), signal: AbortSignal.timeout(18000)});
    const result = await response.json();
    if (!response.ok) throw new Error(label(result.error));
    renderConfig(result);
    $("config-status").textContent = "已保存至 Alasio 配置";
    await refresh();
  } catch (error) { $("config-status").textContent = `保存未确认：${error.message}`; }
  finally { savingConfig = false; controls(); }
}

$("save-config").addEventListener("click", saveConfig);
$("reload-config").addEventListener("click", loadConfig);
$("config-form").addEventListener("submit", event => { event.preventDefault(); saveConfig(); });
window.addEventListener("beforeunload", event => { if (configDirty) { event.preventDefault(); event.returnValue = ""; } });

let installPrompt = null;
window.addEventListener("beforeinstallprompt", event => {
  event.preventDefault(); installPrompt = event; $("install").hidden = false;
});
$("install").addEventListener("click", async () => {
  if (!installPrompt) return;
  await installPrompt.prompt(); await installPrompt.userChoice;
  installPrompt = null; $("install").hidden = true;
});
window.addEventListener("appinstalled", () => { installPrompt = null; $("install").hidden = true; });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
window.addEventListener("offline", () => { online = false; controls(); notice("当前离线，操作已暂停。"); });
window.addEventListener("online", () => { refresh(); loadConfig(); });
refresh().then(loadConfig);
setInterval(refresh, 5000);
setInterval(() => { if (!configDirty && !document.querySelector("#config-form :focus")) loadConfig(); }, 30000);
