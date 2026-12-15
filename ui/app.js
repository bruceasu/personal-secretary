"use strict";

// Bind before the rest of the workspace UI; only the original asset routes are needed.
(() => {
  const element = id => document.getElementById(id);
  const generate = element("create-desktop-pairing");
  if (!generate || generate.dataset.pairingBound === "true") return;
  generate.dataset.pairingBound = "true";
  let expires = 0;
  let timer;
  const input = element("desktop-pairing-code");
  const show = element("show-desktop-pairing");
  const feedback = (message, tone = "ok") => {
    const status = element("desktop-pairing-status");
    status.textContent = message;
    status.dataset.tone = tone;
    status.hidden = !message;
  };
  const clear = () => {
    clearTimeout(timer);
    expires = 0;
    input.value = "";
    input.type = "password";
    show.textContent = "显示配对码";
    element("desktop-pairing-result").hidden = true;
  };
  const check = response => {
    if (response.ok) return;
    if ([401, 403].includes(response.status)) throw new Error("请先登录个人服务并刷新状态，再生成配对码。");
    if (response.status === 404) throw new Error("当前运行的秘书服务尚不支持再次配对。请更新并重启个人服务，再重新登录后生成配对码。");
    throw new Error(`配对请求未确认（${response.status}），请核对个人服务状态。`);
  };
  element("desktop-service-origin").textContent = location.origin;
  generate.addEventListener("click", async () => {
    generate.disabled = true;
    clear();
    feedback("正在请求新配对码，请稍候……");
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const stateResponse = await fetch("/api/state", { credentials: "same-origin", cache: "no-store", signal: controller.signal });
      check(stateResponse);
      const state = await stateResponse.json();
      if (typeof state.csrf !== "string" || !state.csrf) throw new Error("当前会话校验信息不完整，请重新读取私人状态。");
      const response = await fetch("/api/pairing", {
        method: "POST", credentials: "same-origin", cache: "no-store", signal: controller.signal,
        headers: { "Content-Type": "application/json", "X-CSRF-Token": state.csrf }, body: "{}"
      });
      check(response);
      const result = await response.json();
      if (typeof result.code !== "string" || !result.code || !Number.isInteger(result.expiresIn) || result.expiresIn < 1 || result.expiresIn > 300) {
        throw new Error("服务返回的配对信息不完整，请核对服务版本后重新生成。");
      }
      expires = Date.now() + result.expiresIn * 1000;
      input.value = result.code;
      element("desktop-pairing-result").hidden = false;
      timer = setTimeout(() => { clear(); feedback("配对码已过期，请生成新码。", "warn"); }, result.expiresIn * 1000);
      feedback("临时配对码已生成，请复制到桌面界面。现有会话继续有效。");
    } catch (error) {
      const message = error.name === "AbortError" ? "等待配对响应超时，结果尚未确认。请检查秘书服务；本次不会自动重试。" :
        error instanceof TypeError || error instanceof SyntaxError ? "配对请求结果未确认，请检查个人服务。不会自动重复请求。" : error.message;
      feedback(message, "error");
    } finally { clearTimeout(timeout); generate.disabled = false; }
  });
  show.addEventListener("click", () => {
    if (Date.now() >= expires) { clear(); feedback("配对码已过期，请生成新码。", "warn"); return; }
    input.type = input.type === "password" ? "text" : "password";
    show.textContent = input.type === "password" ? "显示配对码" : "隐藏配对码";
  });
  element("copy-desktop-pairing").addEventListener("click", async () => {
    if (Date.now() >= expires) { clear(); feedback("配对码已过期，请生成新码。", "warn"); return; }
    try { await navigator.clipboard.writeText(input.value); feedback("配对码已复制。"); }
    catch (_) { feedback("浏览器无法复制，请显示配对码后手动复制。", "warn"); }
  });
  window.addEventListener("pagehide", clear);
  feedback("");
})();

let csrf = "";
let snapshot = null;
let stateRequestVersion = 0;
const byId = id => document.getElementById(id);
const formFor = route => document.querySelector(`form[data-route="${route}"]`);
const rows = key => Array.isArray(snapshot?.[key]) ? snapshot[key].filter(row => key !== "work" || row.state !== "TRASHED" && !row.conversationOnly) : [];
let settingsLoaded = false;
let knowledgeSettingsDirty = false;
let platformSetupLoaded = false;
let platformWindow = null;
let platformSender = null;
let platformInitialChecked = false;
let platformNeedsRepair = false;
const viewInfo = {
  setup: ["设置", "首次连接模型，之后直接使用"],
  confirmations: ["待你确认", "处理恢复待确认、已错过的工作，以及需要你允许的具体操作"],
  overview: ["工作总览", "查看你的工作、安排与待处理请求"],
  inbox: ["待办收件箱", "查看愿望、私人工作和待确认事项"],
  work: ["工作与安排", "记录私人工作，马上执行或按需定时"],
  chat: ["私人对话", "直接说出需要帮助的事，秘书会判断是否建立工作。"],
  bbs: ["平台讨论", "浏览你的讨论主题，处理委托给秘书的澄清。"],
  policies: ["代理策略", "管理已确认的私人策略及关联授权"],
  platform: ["平台协作", "预览并确认需要提交给平台的内容"],
  records: ["私人资料", "整理草稿、模板与待办"],
  state: ["状态与备份", "核对原请求回执，备份私人记录"]
};
const stateLabels = {
  DRAFT: ["草稿", "neutral"], SCHEDULED: ["已安排", "info"],
  DAILY_RUNNING: ["正在处理", "info"], WAITING_CONFIRMATION: ["待你确认", "warn"], TRASHED: ["已移除", "neutral"],
  START_PENDING: ["启动待确认", "warn"], ACTIVE: ["跟进中", "info"], DONE: ["已完成", "ok"],
  NEEDS_CONFIRMATION: ["需重新确认", "warn"], NEEDS_HUMAN: ["待人工处理", "warn"],
  CONFIRMED: ["已确认", "ok"], PAUSED: ["已暂停", "warn"],
  CANCELLED: ["已取消", "neutral"], REVOKED: ["已撤销", "neutral"],
  PENDING: ["待处理", "info"], SENDING: ["发送中，待核对", "warn"],
  RECONCILING: ["对账中", "warn"], ADMITTED: ["已受理", "info"],
  IN_PROGRESS: ["处理中", "info"], UNKNOWN: ["结果待核对", "warn"],
  SUCCEEDED: ["已成功", "ok"], REJECTED: ["已拒绝", "bad"],
  FAILED: ["已失败", "bad"]
};
const recordKeys = { draft: "drafts", template: "templates", todo: "todos" };
const previewVersions = { "question-preview": 0, "goal-preview": 0 };

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}
function feedback(message, tone = "ok", pairing = false) {
  const target = byId(pairing ? "pairing-status" : "status");
  target.textContent = message;
  target.dataset.tone = tone;
  target.hidden = !message;
}
function errorMessage(error) {
  if (error instanceof SyntaxError) return "服务返回的内容无法读取。请先刷新状态并核对原请求回执。";
  if (error instanceof TypeError) return "无法连接个人服务。请检查服务是否仍在运行；已提交的操作请先核对原回执。";
  return error.message || "操作未确认，请刷新状态并核对原请求回执。";
}
function apiError(response, result, route = "") {
  if (typeof result.message === "string" && result.code) return new Error(result.message.slice(0, 1000));
  if (route === "login" && [401, 403].includes(response.status)) return new Error("配对码无效、已使用或已过期。请核对本服务启动终端提供的配对码；失效时需重新启动个人服务。");
  if (response.status === 401) return new Error("个人会话已失效，请使用本服务启动终端提供的配对码登录。配对码失效时需重新启动个人服务。");
  if (response.status === 403) return new Error("当前个人会话或校验令牌无效，请先刷新状态；若会话已过期，需重新配对登录。");
  if (response.status === 422 && typeof result.code === "string" && result.code.startsWith("CHAT_") && typeof result.message === "string") return new Error(result.message.slice(0, 500));
  if (response.status === 422 && route === "chat") return new Error("对话失败。请检查个人服务是否已配置 AIW_PERSONAL_MODEL_COMMAND，以及模型程序能否正常运行；更新并重启服务后可显示具体原因。");
  if (response.status === 422) return new Error("这次操作没有完成，当前运行的服务可能仍是旧版本。请重启个人服务并刷新页面；新版本会说明具体原因和处理方法。");
  return new Error(result.error || `操作未确认（${response.status}），请刷新状态并核对原请求回执。`);
}
function showSession(authenticated) {
  if (!authenticated && byId("work-detail").open) byId("work-detail").close();
  if (!authenticated && byId("chat-wish").open) byId("chat-wish").close();
  if (!authenticated) document.querySelectorAll(".chat-tool-dialog[open]").forEach(dialog => dialog.close());
  byId("pairing-view").hidden = authenticated;
  byId("personal-app").hidden = !authenticated;
}
function switchView(name, focus = false) {
  if (!Object.hasOwn(viewInfo, name)) name = "overview";
  byId("personal-app").dataset.activeView = name;
  if (name !== "chat") document.querySelectorAll(".chat-tool-dialog[open]").forEach(dialog => dialog.close());
  document.querySelectorAll("[data-view]").forEach(panel => { panel.hidden = panel.dataset.view !== name; });
  document.querySelectorAll("[data-view-target]").forEach(tab => {
    const selected = tab.dataset.viewTarget === name;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
    if (selected && focus) tab.focus();
    else if (selected) requestAnimationFrame(() => revealNavTab(tab));
  });
  [byId("page-title").textContent, byId("page-description").textContent] = viewInfo[name];
  history.replaceState(null, "", "#" + name);
  if (name === "bbs" && csrf) loadBbs();
  if (name === "inbox" && snapshot) {
    renderSecretaryInbox();
    void refreshSecretaryInbox();
  }
}
function revealNavTab(tab) {
  if (!matchMedia("(max-width: 800px)").matches) return;
  const behavior = matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
  tab.scrollIntoView({ behavior, block: "nearest", inline: "nearest" });
  requestAnimationFrame(updateNavOverflow);
}
function badge(value) {
  const [label, tone] = stateLabels[value] || [value || "未记录", "neutral"];
  const element = node("span", "pill " + tone, label);
  element.title = value || "未记录状态";
  return element;
}
function button(label, action) {
  const element = node("button", "text-button", label);
  element.type = "button";
  element.addEventListener("click", action);
  return element;
}
function empty(target, title, description, action) {
  const element = node("div", "empty-state");
  element.append(node("strong", "", title), node("span", "", description));
  if (action) element.append(button(action[0], action[1]));
  target.append(element);
}
function detail(value, label = "查看记录详情") {
  const element = node("details", "raw-details");
  element.append(node("summary", "", label), node("pre", "", JSON.stringify(value, null, 2)));
  return element;
}
let displayedWork = null;
const detailLabels = {
  action: "操作", text: "内容", message: "说明", error: "失败原因", code: "原因代码", completed: "是否完成",
  path: "文件位置", outputPath: "结果位置", title: "标题", url: "来源地址", query: "查询内容",
  content: "内容", result: "处理结果", state: "状态", status: "状态", name: "名称", description: "说明",
  source: "来源", sources: "参考来源", written: "已写入文件", steps: "处理步骤", workId: "工作标识",
  planId: "平台计划", taskId: "平台任务", requestId: "原请求标识", revision: "版本", kind: "类型",
  createdAt: "创建时间", updatedAt: "更新时间", dueMs: "安排时间", timeZone: "时区",
  reason: "原因", summary: "摘要", output: "输出", files: "文件", size: "大小", bytes: "字节数",
  tool: "工具", arguments: "参数", success: "是否成功", excerpt: "摘录", exists: "是否存在", result: "处理结果"
};
const actionLabels = {
  finish: "生成回复", search: "搜索资料", web_search: "搜索公开资料", fetch: "读取网页", read_url: "读取网页",
  read_file: "读取文件", write_file: "写入文件", list_files: "列出文件", delete_file: "删除文件", pc_status: "读取电脑状态",
  delegate_task: "提交专业任务", read: "读取资料", write: "保存资料", mkdir: "创建目录"
};
function readableValue(value, key = "") {
  if (value === null || value === undefined || value === "") return node("span", "muted", "未记录");
  if (Array.isArray(value)) {
    if (!value.length) return node("span", "muted", "无");
    const list = node("ol", "detail-list");
    for (const entry of value) { const item = node("li"); item.append(readableValue(entry)); list.append(item); }
    return list;
  }
  if (typeof value === "object") {
    const list = node("dl", "detail-fields");
    for (const [field, entry] of Object.entries(value)) {
      const content = node("dd"); content.append(readableValue(entry, field));
      list.append(node("dt", "", detailLabels[field] || field), content);
    }
    return list;
  }
  if (["state", "status"].includes(key)) return badge(String(value));
  const text = typeof value === "boolean" ? (value ? "是" : "否") :
    ["createdAt", "updatedAt", "dueMs"].includes(key) ? dateLabel(value) :
    key === "action" ? actionLabels[value] || String(value) : String(value);
  return (typeof value === "boolean" || ["state", "status", "action"].includes(key) ? node : rawNode)("p", "detail-text", text);
}
function workDetailSection(title, value, className = "") {
  const section = node("section", "work-detail-section " + className);
  section.append(node("h3", "", title), readableValue(value));
  return section;
}
function showWorkDetails(id) {
  const work = rows("work").find(item => item.id === id);
  if (!work) { feedback("这项工作已不在当前列表，请刷新后核对。", "warn"); return; }
  const jobs = rows("decisions").filter(item => item.kind === "DAILY_PLAN" && item.workId === id);
  const failures = rows("messages").filter(item => item.workId === id && item.state === "FAILED");
  displayedWork = { id, signature: JSON.stringify({ work, jobs, failures }) };
  const content = byId("work-detail-content");
  content.replaceChildren();
  byId("work-detail-title").textContent = work.title || "工作记录详情";
  byId("work-detail-title").toggleAttribute("data-i18n-skip", Boolean(work.title));
  const summary = node("div", "record-meta");
  summary.append(badge(work.state), node("span", "", "版本 " + work.revision));
  content.append(summary);
  if (work.report) content.append(workDetailSection(work.state === "FAILED" ? "失败原因" : "最新处理结果",
    work.report, work.state === "FAILED" ? "detail-failure" : ""));
  content.append(workDetailSection("工作说明", work.body || null));
  showAttachedImages(content,work.imageManifest,work.imageKey);
  content.append(workDetailSection("安排与结果位置", { dueMs: work.dueMs, timeZone: work.timeZone, outputPath: work.outputPath }));
  if (failures.length) content.append(workDetailSection("失败的对话", failures.map(item => ({
    createdAt: item.createdAt, text: item.text, error: item.reply || "未记录具体原因"
  })), "detail-failure"));
  if (!jobs.length) content.append(workDetailSection("执行记录", "尚无本地日常处理步骤；平台工作请通过卡片中的平台入口查看。"));
  for (const [index, job] of [...jobs].reverse().entries()) {
    const section = workDetailSection("秘书处理记录 " + (jobs.length - index), {
      ...(job.state === "DONE" ? {} : { state: job.state }),
      ...(job.message ? { message: job.message } : {}), ...(job.result ? { result: job.result } : {})
    }, job.state === "FAILED" ? "detail-failure" : "");
    if (job.state === "DONE") section.append(node("p", "muted", "本轮回复已结束，不代表工作已完成。"));
    if (job.steps?.length) section.append(workDetailSection("处理步骤", job.steps));
    if (job.written?.length) section.append(workDetailSection("已保存文件", job.written));
    if (job.sources?.length) section.append(workDetailSection("参考来源", job.sources));
    content.append(section);
  }
  const raw = detail(work, "原始数据（排查时使用）");
  content.append(raw);
  byId("work-detail-note").textContent = "显示当前记录，阅读期间保持不变；可随时更新详情。";
  content.scrollTop = 0;
  if (!byId("work-detail").open) byId("work-detail").showModal();
}
function updateWorkDetailNotice() {
  if (!displayedWork || !byId("work-detail").open) return;
  const work = rows("work").find(item => item.id === displayedWork.id);
  const jobs = rows("decisions").filter(item => item.kind === "DAILY_PLAN" && item.workId === displayedWork.id);
  const failures = rows("messages").filter(item => item.workId === displayedWork.id && item.state === "FAILED");
  const text = !work ? "工作已移除，当前显示的是打开时的记录。" :
    displayedWork.signature !== JSON.stringify({ work, jobs, failures }) ? "有新记录，点击“更新详情”查看；当前内容保持不变。" :
    "显示当前记录，阅读期间保持不变；可随时更新详情。";
  if (byId("work-detail-note").textContent !== text) byId("work-detail-note").textContent = text;
}
function dateLabel(value) {
  if (!value) return "尚未安排";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "时间不可用" : date.toLocaleString(window.aiwI18n?.locale || "en", { hour12: false });
}
function rawNode(tag, className, text) {
  const result = node(tag, className, text); result.dataset.i18nSkip = ""; return result;
}
function localDate(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const part = number => String(number).padStart(2, "0");
  return `${date.getFullYear()}-${part(date.getMonth() + 1)}-${part(date.getDate())}T${part(date.getHours())}:${part(date.getMinutes())}`;
}
function selectOptions(select, records, label, placeholder) {
  const previous = select.value;
  const options = [{ value: "", text: window.aiwI18n?.t(placeholder) || placeholder },
    ...records.map(record => ({ value: record.id, text: label(record) }))];
  // Keep the native select and unchanged options alive during polling. Replacing
  // every option can leave an open WebEngine popup displaying the old list.
  options.forEach((entry, index) => {
    let option = select.options[index];
    if (!option) { option = new Option(); select.add(option); }
    option.dataset.i18nSkip = "";
    if (option.value !== entry.value) option.value = entry.value;
    if (option.textContent !== entry.text) option.textContent = entry.text;
  });
  while (select.options.length > options.length) select.remove(select.options.length - 1);
  const selected = records.some(record => record.id === previous) ? previous : "";
  if (select.value !== selected) select.value = selected;
}
function showSavedWork(work) {
  if (!snapshot || typeof work?.id !== "string" || !Number.isInteger(work.revision)) return;
  const existing = (snapshot.work || []).find(row => row.id === work.id);
  if (existing && existing.revision > work.revision) return;
  // The save receipt is authoritative. Invalidate reads started before it,
  // then show the saved item without waiting for another full-state request.
  stateRequestVersion += 1;
  snapshot.work = [...(snapshot.work || []).filter(row => row.id !== work.id), work];
  renderWorks();
  const select = formFor("schedule").elements.workId;
  select.value = work.id;
  updateSchedule();
  for (const count of document.querySelectorAll('[data-count="work"]')) {
    count.textContent = rows("work").length;
  }
}
function selectWork(workId, destination) {
  const form = formFor(destination === "chat" ? "chat" : "schedule");
  form.elements.workId.value = workId;
  if (destination === "chat") renderChat(); else updateSchedule();
  switchView(destination, true);
}
function workCard(work, compact = false) {
  const item = node("article", "record-item");
  const heading = node("div", "record-heading");
  heading.append(work.title ? rawNode("h3", "", work.title) : node("h3", "", "未命名工作"), badge(work.state));
  item.append(heading);
  if (work.body) item.append(rawNode("p", "record-excerpt", work.body.slice(0, compact ? 90 : 220)));
  if (work.report) {
    const report = node("div", work.state === "FAILED" ? "work-report detail-failure" : "work-report");
    if (work.state === "FAILED") report.append(node("strong", "", "失败原因"));
    report.append(node("p", "record-excerpt", work.report.message), node("p", "help", "报告更新于 " + dateLabel(work.report.updatedAt)));
    item.append(report);
  }
  const meta = node("div", "record-meta");
  meta.append(node("span", "", `版本 ${work.revision}`), node("span", "", dateLabel(work.dueMs)));
  const actions = node("div", "record-actions");
  actions.append(button("继续对话", () => selectWork(work.id, "chat")), button("安排执行", () => selectWork(work.id, "work")));
  if (!["DAILY_RUNNING", "CANCELLED"].includes(work.state)) actions.append(button(work.report?.code === "INTERRUPTED" ? "已核对结果，重新执行" : "现在处理", () => assistantOperation("run-work", { id: work.id, revision: work.revision }, "已交给秘书处理，结果会自动更新。")));
  actions.append(button("移除工作", () => assistantOperation("work-trash", { id: work.id, revision: work.revision }, "已移到设置中的“已删除工作”，可以恢复。")));
  const planId = work.professionalPlanId || work.professionalDraftPlanId || work.planId;
  if (planId && snapshot.platformOrigin) {
    const link = node("a", "text-button", work.professionalExecutionId ? "查看平台执行" : "查看平台 Plan");
    link.href = new URL(work.professionalExecutionId ? "/ui/tasks?execution=" + encodeURIComponent(work.professionalExecutionId) : "/ui/plans/" + encodeURIComponent(planId), snapshot.platformOrigin).href;
    link.target = "_blank"; link.rel = "noopener noreferrer";
    actions.append(link);
  }
  item.append(meta, actions);
  item.append(button("查看工作详情", () => showWorkDetails(work.id)));
  return item;
}
function updateSchedule() {
  const form = formFor("schedule");
  const work = rows("work").find(item => item.id === form.elements.workId.value);
  form.elements.revision.value = work?.revision ?? "";
}
function updateExecutionMode() {
  const form = formFor("schedule");
  const timed = form.elements.executionMode.value === "scheduled";
  byId("schedule-time-field").hidden = !timed;
  form.elements.dueMs.disabled = !timed;
  form.elements.dueMs.required = timed;
  form.querySelector('[type="submit"]').textContent = timed ? "安排定时执行" : "马上执行";
}
function renderWorks() {
  const work = [...rows("work")].sort((a, b) => (a.title || "").localeCompare(b.title || "", window.aiwI18n?.locale || "en"));
  for (const id of ["work-list", "overview-work"]) {
    const target = byId(id);
    target.replaceChildren();
    if (!work.length) empty(target, "还没有私人工作", "先记下工作标题和想法，再开始讨论、马上执行或安排定时。", ["新建私人工作", () => switchView("work", true)]);
    for (const item of id === "overview-work" ? work.slice(0, 5) : work) target.append(workCard(item, id === "overview-work"));
  }
  document.querySelectorAll("[data-work-select]").forEach(select => {
    const chatting = select === formFor("chat").elements.workId;
    const conversations = snapshot.conversations || work;
    const choices = chatting ? [...conversations, ...work.filter(item => !conversations.some(session => session.id === item.id))] : work;
    selectOptions(select, choices, item => item.title || "未命名工作", chatting ? "新对话" : work.length ? "请选择工作" : "请先创建工作");
    if (!chatting && !select.value && work.length === 1) select.value = work[0].id;
  });
  updateSchedule();
  byId("personal-plan-options").replaceChildren(...[...new Set(work.map(item => item.planId).filter(Boolean))].map(id => new Option(id, id)));
}
function markdownInline(target, text, depth = 0) {
  if (depth > 4) { target.append(document.createTextNode(text)); return; }
  const pattern = /`([^`\n]+)`|\*\*([^*\n]+)\*\*|__([^_\n]+)__|\*([^*\n]+)\*|\[([^\]\n]+)\]\(([^\s)]+)\)/g;
  let offset = 0;
  for (const match of text.matchAll(pattern)) {
    target.append(document.createTextNode(text.slice(offset, match.index)));
    if (match[1] !== undefined) target.append(node("code", "", match[1]));
    else if (match[5] !== undefined) {
      let url;
      try { url = new URL(match[6]); } catch (_) { /* Keep unsupported links as text. */ }
      if (url && ["https:", "http:"].includes(url.protocol) && !url.username && !url.password) {
        const link = node("a", "", match[5]);
        link.href = url.href; link.target = "_blank"; link.rel = "noopener noreferrer";
        target.append(link);
      } else target.append(document.createTextNode(match[0]));
    } else {
      const formatted = node(match[4] !== undefined ? "em" : "strong");
      markdownInline(formatted, match[2] ?? match[3] ?? match[4], depth + 1);
      target.append(formatted);
    }
    offset = match.index + match[0].length;
  }
  target.append(document.createTextNode(text.slice(offset)));
}
function markdownContent(text) {
  // Build DOM with text nodes only: raw HTML is never interpreted, images never fetched.
  const root = node("div", "markdown-content");
  const lines = String(text).replace(/\r\n?/g, "\n").split("\n");
  const cells = line => line.trim().replace(/^\||\|$/g, "").split("|").map(cell => cell.trim());
  const separator = line => line?.includes("|") && cells(line).every(cell => /^:?-{3,}:?$/.test(cell));
  const block = line => /^(?:\s*$|\s*`{3,}|\s*~{3,}|#{1,6}\s|\s*[-+*]\s|\s*\d+[.)]\s|>\s?)/.test(line);
  for (let i = 0; i < lines.length;) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    const fence = /^\s*(`{3,}|~{3,})([^\s]*)\s*$/.exec(line);
    if (fence) {
      const code = []; i++;
      const closing = new RegExp("^\\s*" + fence[1][0] + "{" + fence[1].length + ",}\\s*$");
      while (i < lines.length && !closing.test(lines[i])) code.push(lines[i++]);
      if (i < lines.length) i++;
      const pre = node("pre"); pre.append(node("code", "", code.join("\n"))); root.append(pre); continue;
    }
    const heading = /^(#{1,6})\s+(.+?)(?:\s+#+)?$/.exec(line);
    if (heading) { const title = node("h" + Math.min(heading[1].length + 1, 6)); markdownInline(title, heading[2]); root.append(title); i++; continue; }
    if (/^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/.test(line)) { root.append(node("hr")); i++; continue; }
    if (line.includes("|") && separator(lines[i + 1])) {
      const table = node("table"), head = node("thead"), header = node("tr"), body = node("tbody");
      const columns = cells(line);
      for (const value of columns) { const cell = node("th"); cell.scope = "col"; markdownInline(cell, value); header.append(cell); }
      head.append(header); i += 2;
      while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
        const row = node("tr"), values = cells(lines[i++]);
        for (let index = 0; index < columns.length; index++) { const cell = node("td"); markdownInline(cell, values[index] || ""); row.append(cell); }
        body.append(row);
      }
      table.append(head, body); const wrapper = node("div", "table-wrap"); wrapper.append(table); root.append(wrapper); continue;
    }
    const listItem = /^\s*([-+*]|\d+[.)])\s+(.+)$/.exec(line);
    if (listItem) {
      const ordered = /^\d/.test(listItem[1]), list = node(ordered ? "ol" : "ul");
      if (ordered) list.start = Number.parseInt(listItem[1], 10);
      while (i < lines.length) {
        const entry = /^\s*([-+*]|\d+[.)])\s+(.+)$/.exec(lines[i]);
        if (!entry || /^\d/.test(entry[1]) !== ordered) break;
        const item = node("li"); markdownInline(item, entry[2]); list.append(item); i++;
      }
      root.append(list); continue;
    }
    if (/^>\s?/.test(line)) {
      const quote = node("blockquote"), values = [];
      while (i < lines.length && /^>\s?/.test(lines[i])) values.push(lines[i++].replace(/^>\s?/, ""));
      markdownInline(quote, values.join("\n")); root.append(quote); continue;
    }
    const paragraph = node("p"), values = [line]; i++;
    while (i < lines.length && !block(lines[i]) && !separator(lines[i + 1])) values.push(lines[i++]);
    markdownInline(paragraph, values.join("\n")); root.append(paragraph);
  }
  return root;
}
let chatRenderKey = "";
let trashRenderKey = "";
let renderedChatWork = null;
const chatPages = new Map();
const chatVisible = new Map();
const chatDrafts = new Map();
let chatDraftWork = "";
let focusedMessageRuns = null;
let focusedMessageId = null;
const messageRuns = new Map();
let messageDelegations = [];
let messageRunRequest = 0;
let archivedRunRequest = 0;

async function archivedHistory(params) {
  const response = await fetch("/api/platform/archived-history?" + new URLSearchParams(params), {credentials:"same-origin"});
  const result = await response.json();
  if (!response.ok) throw apiError(response, result);
  return result;
}

function archiveDate(value) {
  return Number.isFinite(value) ? new Date(value).toLocaleString(window.aiwI18n?.locale || undefined) : "";
}

async function showArchivedRuns(messageId = null) {
  const request = ++archivedRunRequest;
  const panel = byId("archived-runs"), list = byId("archived-runs-list");
  panel.dataset.loaded = "true";
  panel.open = true;
  byId("archived-runs-all").hidden = !messageId;
  list.replaceChildren(node("p", "help", "正在读取封存记录…"));

  async function more(offset) {
    const params = messageId ? {messageId, offset} : {offset};
    const page = await archivedHistory(params);
    if (request !== archivedRunRequest) return;
    if (offset === 0) list.replaceChildren();
    if (!page.items.length && offset === 0) list.append(node("p", "help", "没有对应的封存运行记录。"));
    const states = {RUNNING:"当时正在运行", WAITING_USER:"当时等待确认", RECONCILING:"结果待核对",
      SUCCEEDED:"已完成", FAILED:"未完成", CANCELLED:"已取消", PAUSED:"已暂停"};
    for (const item of page.items) {
      const card = node("details", "record-card");
      const title = [item.title || "私人会话", archiveDate(item.createdAt), states[item.state] || item.state].filter(Boolean);
      card.append(node("summary", "", title.join(" · ")));
      if (item.note) card.append(node("p", "help", item.note));
      const timeline = node("ol", "record-list");
      card.append(timeline);
      const loadEvents = async (after = 0) => {
        const events = await archivedHistory({archiveId:item.archiveId, runId:item.id, offset:after});
        if (!events.items.length && after === 0) timeline.append(node("li", "", "没有保存的过程事件。"));
        for (const event of events.items) timeline.append(node("li", "",
          [archiveDate(event.createdAt), event.type, event.tool, event.state || event.status].filter(Boolean).join(" · ")));
        if (events.nextAfter !== null) appendArchivePageButton(card, events.nextAfter, loadEvents);
      };
      card.addEventListener("toggle", async () => {
        if (!card.open || card.dataset.loaded) return;
        card.dataset.loaded = "true";
        try { await loadEvents(); }
        catch (error) { delete card.dataset.loaded; feedback(errorMessage(error), "error"); }
      });
      list.append(card);
    }
    if (page.nextOffset !== null) appendArchivePageButton(list, page.nextOffset, more);
  }

  try { await more(0); }
  catch (error) {
    if (request === archivedRunRequest) {
      delete panel.dataset.loaded;
      list.replaceChildren(node("p", "help", errorMessage(error)));
    }
  }
}

function appendArchivePageButton(container, offset, load) {
  const more = button("查看更多", async () => {
    more.disabled = true;
    try { await load(offset); more.remove(); }
    catch (error) { feedback(errorMessage(error), "error"); more.disabled = false; }
  });
  container.append(more);
}

function renderConversationHistory() {
  const target = byId("chat-history-list");
  const query = byId("chat-history-search").value.trim().toLocaleLowerCase();
  target.replaceChildren();
  const conversations = (snapshot.conversations || []).filter(item =>
    !query || [item.title, item.summary].some(value => (value || "").toLocaleLowerCase().includes(query)));
  if (!conversations.length) empty(target, "没有匹配的会话", "可以换个关键词，或开始新对话。");
  for (const conversation of conversations) {
    const entry = button(conversation.title || "私人会话", () => {
      selectWork(conversation.id, "chat");
      byId("chat-history-panel").close();
      formFor("chat").elements.text.focus();
    });
    entry.dataset.i18nSkip = "";
    entry.setAttribute("aria-current", String(conversation.id === formFor("chat").elements.workId.value));
    target.append(entry);
  }
}

async function showMessageRuns(messageId, focus = true) {
  if (focus) focusedMessageId = messageId;
  const request = ++messageRunRequest;
  try {
    const { result } = await post("run/message", { messageId }, false);
    if (request !== messageRunRequest || focusedMessageId !== messageId) return;
    focusedMessageRuns = new Set(result.runs.map(run => run.id));
    messageRuns.clear();
    for (const run of result.runs) messageRuns.set(run.id, run);
    messageDelegations = result.delegations;
    renderSecretaryRuns();
    const panel = byId("secretary-runs");
    if (focus) {
      if (!panel.open) panel.showModal();
      panel.scrollTop = 0;
    }
  } catch (error) { feedback(errorMessage(error), "error"); }
}

function visibleSecretaryRuns() {
  const runs = new Map(messageRuns);
  for (const run of snapshot?.runs || []) runs.set(run.id, run);
  return [...runs.values()];
}
const compareMessages = (a, b) => (a.createdAt || 0) - (b.createdAt || 0) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
function mergeMessages(previous, incoming) {
  const items = new Map(previous.map(item => [item.id, item]));
  for (const item of incoming) items.set(item.id, item);
  return [...items.values()].sort(compareMessages);
}
async function loadChatPage(workId, older = false) {
  const page = chatPages.get(workId);
  if (!page || page.loading) return;
  const thread = byId("chat-messages");
  const height = thread.scrollHeight, top = thread.scrollTop;
  page.loading = true; page.error = false;
  renderChat();
  try {
    const response = await fetch("/api/conversation/page", {
      method: "POST", credentials: "same-origin", cache: "no-store",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify({ id: workId, before: older ? page.before : null })
    });
    const result = await response.json();
    if (!response.ok) throw apiError(response, result);
    if (chatPages.get(workId) !== page) return;
    page.messages = mergeMessages(page.messages, result.messages);
    page.before = result.before; page.hasMore = result.hasMore; page.loaded = true;
    if (older) chatVisible.set(workId, (chatVisible.get(workId) || 10) + 20);
  } catch (error) {
    page.error = true;
    feedback(errorMessage(error), "error");
  } finally {
    page.loading = false;
    if (chatPages.get(workId) === page && formFor("chat").elements.workId.value === workId) {
      renderChat();
      if (older) thread.scrollTop = top + thread.scrollHeight - height;
    }
  }
}
function renderChatContext(workId) {
  const conversation = (snapshot.conversations || []).find(item => item.id === workId);
  const summary = byId("chat-summary");
  summary.textContent = conversation?.summary || "";
  byId("chat-summary-state").textContent = conversation?.summaryState === "RUNNING" ? "正在生成摘要，原始消息仍然保留。"
    : conversation?.summaryError || (conversation?.summary ? "摘要已保存，可供后续对话参考。" : "还没有会话摘要。长对话会自动整理，也可手动更新。");
  byId("chat-summarize").disabled = !conversation || conversation.summaryState === "RUNNING";
  byId("chat-delete").disabled = !conversation;
  chatMemoryProject.hidden = !conversation;
  const projectKey = JSON.stringify([workId, conversation?.memoryProject]);
  if (chatMemoryProject.dataset.key !== projectKey) {
    chatMemoryProject.dataset.key = projectKey;
    chatProjectName.value = conversation?.memoryProject || "";
  }
  const panel = byId("chat-memory-panel");
  if (panel.open) renderMemories();
}
const chatMemoryProject = node("div", "record-actions");
const chatProjectLabel = node("label", "field", "会话项目");
const chatProjectName = node("input");
chatProjectName.maxLength = 100;
chatProjectLabel.append(chatProjectName);
chatMemoryProject.append(chatProjectLabel, button("保存会话项目", async () => {
  const id = formFor("chat").elements.workId.value;
  const conversation = (snapshot?.conversations || []).find(item => item.id === id);
  if (conversation) await assistantOperation("conversation/project",
    {id, revision: conversation.revision, name: chatProjectName.value}, "项目已更新。");
}));
chatMemoryProject.hidden = true;
byId("chat-summary-title").after(chatMemoryProject);
let memoryRenderKey = "";
function renderMemories() {
  const memories = rows("memories");
  const sourceProjects = new Map((snapshot?.work || []).filter(work => work.memoryProjectKey)
    .map(work => [work.id, {name: work.memoryProject, key: work.memoryProjectKey}]));
  const key = JSON.stringify({ memories, sourceProjects: [...sourceProjects], locale: window.aiwI18n?.locale });
  if (key === memoryRenderKey) return;
  memoryRenderKey = key;
  const target = byId("chat-memories"); target.replaceChildren();
  if (!memories.length) empty(target, "还没有长期记忆", "摘要只提取稳定偏好和已确认的长期事实。");
  for (const memory of memories) {
    const item = node("article", "record-item");
    const text = node("p", "", memory.text); text.dataset.i18nSkip = "";
    const actions = node("div", "record-actions");
    const change = (action, extra = {}) => assistantOperation("memory/change", { id: memory.id, revision: memory.revision, action, ...extra }, "记忆已更新。");
    if (memory.trashed) {
      item.append(node("small", "", "已移除，不参与后续对话"));
      actions.append(button("恢复记忆", () => change("restore")), button("永久删除记忆", async () => {
        if (await window.aiwConfirm("永久删除这条记忆及其历史？已有备份和来源对话会保留。", { danger: true, target: memory.text })) await change("purge", { confirmed: true });
      }));
    } else {
      const editor = node("div", "field"); editor.hidden = true;
      const input = node("textarea"); input.value = memory.text; input.maxLength = 2000; input.dataset.i18nSkip = ""; input.setAttribute("aria-label", "纠正记忆");
      editor.append(input, button("保存纠正", () => change("edit", { text: input.value })), button("取消编辑", () => { editor.hidden = true; }));
      actions.append(button("纠正记忆", () => { editor.hidden = false; input.focus(); }), button("移除记忆", () => assistantOperation("memory/delete", { id: memory.id, revision: memory.revision }, "记忆已移除，可以恢复。")));
      if (memory.sourceOnly || memory.memoryProject || memory.sourceWorkId) {
        const scope = node("small", "help", memory.sourceOnly ? "范围：仅来源会话" : memory.memoryProject ? "范围：指定项目" : "范围：所有会话");
        item.append(scope);
        if (memory.memoryProject) item.append(rawNode("p", "help", memory.memoryProject));
        if (memory.sourceOnly || memory.memoryProject) actions.append(button("允许在所有会话使用", async () => {
          if (await window.aiwConfirm("允许其他会话在相关时使用这条记忆？", { target: memory.text })) await change("scope-all");
        }));
        if (!memory.sourceOnly && memory.sourceWorkId) actions.append(button("仅用于来源会话", () => change("scope-source")));
        const project = sourceProjects.get(memory.sourceWorkId);
        if (project && project.key !== memory.memoryProjectKey) actions.append(button("仅用于来源项目", async () => {
          if (await window.aiwConfirm("将这条记忆限制在以下项目？", {target: project.name}))
            await change("scope-project", {projectKey: project.key});
        }));
      }
      item.append(editor);
    }
    const source = node("details"), content = node("div");
    source.append(node("summary", "", "查看记忆来源"), content);
    source.addEventListener("toggle", async () => {
      if (!source.open || content.dataset.loaded) return;
      content.dataset.loaded = "true";
      content.replaceChildren();
      try {
        const { result } = await post("memory/source", { id: memory.id }, false);
        content.append(rawNode("p", "help", result.title || ""));
        if (result.backupSource) content.append(node("p", "help", "来自私人备份；原始副本包含在下载的备份中。"));
        if (!result.messages.length) content.append(node("p", "help", "来源原文未记录或已删除。"));
        for (const message of result.messages) {
          content.append(rawNode("p", "", message.text), rawNode("p", "", message.reply));
        }
      } catch (error) { delete content.dataset.loaded; content.textContent = errorMessage(error); }
    });
    item.prepend(text); item.append(actions, source);
    target.append(item);
  }
}
const chatWishDialog = byId("chat-wish");
const chatWishList = node("div", "record-actions chat-wish-list");
byId("chat-toolbar").append(chatWishList);
const chatWishContent = byId("chat-wish-content");
const chatWishStatus = byId("chat-wish-status");
let chatWishBusy = false;
const reviewingWishes = new Set();
chatWishDialog.addEventListener("cancel", event => { if (chatWishBusy) event.preventDefault(); });
chatWishDialog.querySelector('form[method="dialog"]').addEventListener("submit", event => {
  if (chatWishBusy) event.preventDefault();
});

function wishButton(label, action) {
  const control = button(label, async () => {
    if (chatWishBusy) return;
    chatWishBusy = true;
    chatWishContent.inert = true;
    chatWishStatus.textContent = "正在处理…";
    try {
      await action();
      if (chatWishStatus.textContent === "正在处理…") chatWishStatus.textContent = "";
    } catch (error) {
      chatWishStatus.textContent = errorMessage(error);
    } finally {
      chatWishContent.inert = false;
      chatWishBusy = false;
    }
  });
  control.className = "btn primary";
  return control;
}

function wishField(form, name, label, value, limit) {
  const field = node("label", "field full", label);
  const input = node("textarea");
  input.name = name;
  input.value = value;
  input.maxLength = limit;
  input.rows = 3;
  field.append(input);
  form.append(field);
  return input;
}

function wishAttachmentData(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.addEventListener("load", () => resolve(reader.result.split(",", 2)[1]), {once: true});
    reader.addEventListener("error", () => reject(new Error("附件无法读取，请重新选择。")), {once: true});
    reader.readAsDataURL(file);
  });
}

const imageTypes = ["image/png","image/jpeg","image/gif","image/webp"];
function imageThumbnail(src, name) {
  const img=node("img","attachment-thumbnail");
  img.src=src; img.alt=name; img.loading="lazy";
  return img;
}
function showAttachedImages(target, images, key) {
  for (const image of images||[]) {
    if (!imageTypes.includes(image.mime)) continue;
    const src=key?"/api/private-image?"+new URLSearchParams({key,id:image.id}):
      "data:"+image.mime+";base64,"+image.base64;
    target.append(imageThumbnail(src,"附件图片"));
  }
}

// Keep files in this composer until its send succeeds. Pasting ordinary text follows the browser default.
const delegatedFiles = new WeakSet();
function attachFiles(area, field, options={}) {
  const input=options.input||options.imageInput||document.createElement("input");
  const mixed=Boolean(options.input);
  const files=[];
  const list=node("div","attachment-selection"), error=node("p","help");
  error.setAttribute("role","status");
  input.type="file"; input.multiple=true;
  if (options.imageInput) {
    options.previews.append(list,error);
  } else if (!mixed) {
    input.accept=imageTypes.join(",");
    const label=node("label","field full","粘贴图片或选择图片文件（最多 4 张，共 512 KiB）");
    label.append(input);
    (field.closest("label")||field).after(label);
    label.after(list,error);
  } else input.closest("label").after(list,error);
  const draw=()=>{
    list.replaceChildren();
    for (const file of files) {
      const row=node("span","attachment-choice");
      if(imageTypes.includes(file.type)) {
        const url=URL.createObjectURL(file), img=imageThumbnail(url,file.name);
        img.loading="eager";
        img.onload=img.onerror=()=>URL.revokeObjectURL(url);
        row.append(img);
      }
      row.append(document.createTextNode(file.name+" "),button("移除",()=>{
        if(input.disabled)return;
        files.splice(files.indexOf(file),1); draw(); area.dispatchEvent(new Event("input",{bubbles:true}));
      }));
      if (options.delegate) {
        const label=node("label","help","如需派工，允许把这张图片交给员工");
        const check=node("input");check.type="checkbox";check.checked=delegatedFiles.has(file);
        check.onchange=()=>check.checked ? delegatedFiles.add(file) : delegatedFiles.delete(file);
        label.prepend(check);row.append(label);
      }
      list.append(row);
    }
    if (!mixed&&field.dataset.requiredText) field.required=!files.length;
  };
  if(field.required&&!mixed)field.dataset.requiredText="1";
  function add(incoming) {
    if(input.disabled)return;
    const all=[...files,...incoming];
    if(all.length>(mixed?5:4)||all.some(f=>!f.size||!mixed&&!imageTypes.includes(f.type))||
       all.reduce((n,f)=>n+f.size,0)>(mixed?2*1024*1024:512*1024)) {
      error.textContent=mixed?"最多五个非空附件，合计 2 MiB。":"请选择 PNG、JPEG、GIF 或 WebP 图片，最多四张，合计 512 KiB。";
      return;
    }
    files.push(...incoming);error.textContent="";draw();area.dispatchEvent(new Event("input",{bubbles:true}));
  }
  area.addEventListener("paste", event => {
    const target = event.target;
    if (input.disabled || target.disabled || target.readOnly) return;
    const clipboard = event.clipboardData;
    const pasted = [...(clipboard?.files || [])];
    if (!pasted.length) {
      for (const item of clipboard?.items || []) {
        const file = item.kind === "file" && item.getAsFile();
        if (file) pasted.push(file);
      }
    }
    if (!pasted.length) return;
    add(pasted);
    // Let the browser insert accompanying text at the caret of the actual paste target.
    if (!clipboard.getData("text/plain")) event.preventDefault();
  });
  input.onchange=()=>{add([...input.files]);input.value="";};
  async function selection(selected = files) {
    const share = selected.map(file => delegatedFiles.has(file));
    const rows = await Promise.all(selected.map(async file => {
      const bytes = await file.arrayBuffer();
      const digest = await crypto.subtle.digest("SHA-256", bytes);
      const sha256 = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2,"0")).join("");
      return {id:sha256, mime:file.type, sha256, base64:await wishAttachmentData(file)};
    }));
    return {images:Array.from(new Map(rows.map(image => [image.id, image])).values()),
      delegateImageIds:[...new Set(rows.filter((_, index) => share[index]).map(image => image.id))]};
  }
  return {files, add, selection, async images() { return (await selection()).images; },
    set(values){files.splice(0,files.length,...values);error.textContent="";draw();}};
}

function openWishDraft(workId, source, originalMessage) {
  delete chatWishDialog.dataset.requestId;
  const form = node("form", "form-grid");
  const goal = wishField(form, "selectedGoal", "希望达到的结果", source, 8000);
  const context = wishField(form, "necessaryContext", "必要背景或重现步骤", "", 8000);
  const acceptance = wishField(form, "acceptance", "验收条件", "", 8000);
  goal.required = true;
  const hint = node("p", "help full", "提交后附件保存在愿望中。本次选中的图片会交给经理评估，并可随任务交给员工。");
  const attachmentField = node("label", "field full", "附件（最多五个，合计 2 MiB）");
  const attachmentInput = node("input");
  attachmentInput.type = "file";
  attachmentInput.multiple = true;
  attachmentField.append(attachmentInput);
  const manifest = node("ul", "full");
  manifest.hidden = true;
  form.append(attachmentField, manifest);
  const picker=attachFiles(form,goal,{input:attachmentInput});
  if(originalMessage?.imageManifest?.length) {
    const reuse=wishButton("选择这条消息的图片",async()=>{
      const files=await Promise.all(originalMessage.imageManifest.map(async image=>{
        const res=await fetch("/api/private-image?"+new URLSearchParams({key:originalMessage.imageKey,id:image.id}));
        if(!res.ok)throw new Error("无法读取原消息图片。");
        return new File([await res.blob()],image.sha256.slice(0,12)+"."+image.mime.split("/")[1],{type:image.mime});
      })); picker.add(files);
    });
    form.append(reuse);
  }
  const actions = node("div", "record-actions full");
  const preview = wishButton("预览要送出的愿望", async () => {
    if (!goal.value.trim() && picker.files.some(file => imageTypes.includes(file.type))) goal.value = "请根据所附图片整理目标。";
    if (!form.reportValidity() || !goal.value.trim()) return;
    const selected = [...picker.files];
    if (selected.length > 5 || selected.some(file => !file.size) || selected.reduce((total, file) => total + file.size, 0) > 2 * 1024 * 1024)
      throw new Error("请选择非空附件，最多五个，合计不超过 2 MiB。");
    const attachments = await Promise.all(selected.map(async file => ({
      filename: file.name, size: file.size,
      sha256: [...new Uint8Array(await crypto.subtle.digest("SHA-256", await file.arrayBuffer()))]
        .map(value => value.toString(16).padStart(2, "0")).join("")
    })));
    const { result } = await post("goal-preview", {
      workId, selectedGoal: goal.value, necessaryContext: context.value, acceptance: acceptance.value, attachments
    }, false);
    for (const input of [goal, context, acceptance]) input.readOnly = true;
    attachmentInput.disabled = true;
    manifest.replaceChildren(...attachments.map(file => rawNode("li", "inbox-record-id", `${file.filename} · ${file.size} B · SHA-256 ${file.sha256}`)));
    manifest.hidden = !attachments.length;
    actions.replaceChildren(wishButton("确认并交给经理", async () => {
      const files = await Promise.all(selected.map(wishAttachmentData));
      let submission;
      try {
        ({ result: submission } = await post("goal-submit", {...result, files}));
      } catch (error) {
        const refreshed = await refresh().catch(() => false);
        const saved = rows("decisions").find(row => row.kind === "SELECTED_GOAL" && row.requestId === result.requestId);
        if (!refreshed || saved?.state !== "PREVIEWED") {
          showWishReceipt(saved?.state === "RECORDED" ? saved : { requestId: result.requestId, state: "UNKNOWN" });
        }
        throw error;
      }
      showWishReceipt(submission);
      if (submission.state !== "RECORDED") return;
      const { result: progress } = await post("goal-progress", { requestId: submission.requestId }, false);
      showWishReceipt(submission, progress);
      const chosen=new Set(attachments.filter((a,n)=>imageTypes.includes(selected[n].type)).map(a=>a.sha256));
      const reviewFiles=selected.filter(f=>imageTypes.includes(f.type));
      if (!progress.deleted && !progress.advice && !progress.question) {
        if(reviewFiles.length>4||reviewFiles.reduce((n,f)=>n+f.size,0)>512*1024)
          chatWishStatus.textContent="附件已保存。请勾选本次交给经理的图片（最多 4 张，共 512 KiB）。";
        else void reviewWish(submission, progress, (progress.availableImages||[]).filter(i=>chosen.has(i.sha256)).map(i=>i.id));
      }
    }), button("返回编辑", () => {
      for (const input of [goal, context, acceptance]) input.readOnly = false;
      attachmentInput.disabled = false;
      manifest.hidden = true;
      actions.replaceChildren(preview);
      goal.focus();
    }));
    chatWishStatus.textContent = "请核对上面的内容，再确认提交。";
  });
  form.addEventListener("submit", event => event.preventDefault());
  actions.append(preview);
  form.prepend(hint);
  form.append(actions);
  chatWishContent.replaceChildren(form);
  chatWishStatus.textContent = "";
  chatWishDialog.showModal();
}

async function reviewWish(record, progress, imageIds=[]) {
  const id = record.requestId;
  if (reviewingWishes.has(id)) return;
  reviewingWishes.add(id);
  const visible = () => chatWishDialog.open && chatWishDialog.dataset.requestId === id;
  chatWishStatus.textContent = "愿望已保存。正在等经理评估…";
  try {
    const { result } = await post("goal-review", {
      requestId: id, revision: progress.revision, imageIds,
      language: window.aiwI18n?.locale?.startsWith("en") ? "en" : "zh"
    }, false);
    reviewingWishes.delete(id);
    if (visible()) {
      showWishReceipt(record, result);
      chatWishStatus.textContent = "";
    }
  } catch (_) {
    reviewingWishes.delete(id);
    if (visible()) chatWishStatus.textContent = "愿望已保存，经理评估结果暂未确认。请先刷新进度。";
  }
}

function showWishReceipt(record, progress, assignment) {
  chatWishDialog.dataset.requestId = record.requestId;
  const title = progress?.title || record.receipt?.goalId || "愿望提交";
  const refreshProgress = async () => {
    const payload = { requestId: record.requestId };
    const { result } = await post("goal-progress", payload, false);
    showWishReceipt(record, result);
    if (!result.deleted) {
      const { result: current } = await post("goal-assignment", payload, false);
      showWishReceipt(record, result, current);
    }
  };
  const actions = node("div", "record-actions");
  chatWishContent.replaceChildren(node("h3", "", title));
  if (record.state !== "RECORDED") {
    chatWishContent.append(node("p", "help", "提交结果未确认。请核对原请求。"));
    actions.append(wishButton("核对原请求", async () => {
      const { result } = await post("goal-receipt", { requestId: record.requestId });
      record = result;
      showWishReceipt(record);
      if (record.state === "RECORDED") await refreshProgress();
    }));
    chatWishContent.append(actions);
    return;
  }
  chatWishContent.append(node("p", "help", "愿望编号 " + record.receipt.goalId));
  if (record.receipt.attachments?.length) {
    const attachments = node("ul");
    for (const file of record.receipt.attachments) attachments.append(rawNode("li", "", file.filename));
    chatWishContent.append(node("h4", "", "已提交附件"), attachments);
  }
  actions.append(wishButton("刷新进度", refreshProgress));
  if (reviewingWishes.has(record.requestId)) {
    chatWishContent.append(node("p", "help", "愿望已保存。正在等经理评估…"));
  }
  if (!progress) {
    chatWishContent.append(actions);
    return;
  }
  if (progress.deleted) {
    chatWishContent.append(node("p", "", "愿望已删除"), actions);
    return;
  }
  const question = progress.question;
  if (question) {
    chatWishContent.append(node("h4", "", "经理的问题"), markdownContent(question.question));
    if (question.answer !== null) {
      chatWishContent.append(node("h4", "", "已回传的答复"), node("p", "", question.answer));
      showAttachedImages(chatWishContent,question.answerImages);
    } else {
      const fields = node("div", "form-grid");
      const answer = wishField(fields, "answer", "补充资料", "", 4000);
      const picker=attachFiles(fields,answer);
      let lastReply;
      fields.append(wishButton("确认并回传答复", async () => {
        const body = answer.value.trim();
        const images=await picker.images();
        if (!body&&!images.length) { chatWishStatus.textContent = "请填写答复或选择图片。"; return; }
        if (lastReply?.body !== body||JSON.stringify(lastReply.images)!==JSON.stringify(images)) lastReply = { body, images, replyId: crypto.randomUUID() };
        const { result } = await post("goal-answer", {
          requestId: record.requestId, revision: progress.revision, questionId: question.questionId, ...lastReply
        }, false);
        showWishReceipt(record, result);
        chatWishStatus.textContent = "答复已回传。";
      }));
      chatWishContent.append(fields);
    }
  }
  if (progress.advice && progress.advice.kind !== "NEEDS_CLARIFICATION") {
    chatWishContent.append(node("h4", "", "经理建议"), markdownContent(progress.advice.advice));
  }
  if (assignment?.execution?.executionId) {
    const execution = assignment.execution;
    chatWishContent.append(node("h4", "", "员工任务"), badge(execution.state),
      rawNode("p", "help", execution.executionId));
    if (execution.commandApprovalPending && snapshot?.platformOrigin) {
      const url = new URL("/ui/configurations", snapshot.platformOrigin);
      url.searchParams.set("view", "command-approval");
      url.searchParams.set("planId", execution.executionId);
      if (execution.commandApprovalId) url.searchParams.set("approvalId", execution.commandApprovalId);
      const approval = node("a", "btn primary", "打开命令审批");
      approval.href = url.href;
      approval.target = "_blank";
      approval.rel = "noopener";
      actions.append(approval);
    }
    if (execution.report) chatWishContent.append(markdownContent(execution.report));
    if (execution.files?.length) {
      const files = node("ul");
      for (const file of execution.files) files.append(rawNode("li", "", file));
      chatWishContent.append(node("h4", "", "变更文件"), files);
    }
    if (execution.checks?.length) {
      const checks = node("ul");
      for (const check of execution.checks) {
        checks.append(rawNode("li", "", [check.commandId, check.checkStatus, check.exitCode].filter(value => value != null).join(" · ")));
      }
      chatWishContent.append(node("h4", "", "执行检查"), checks);
    }
    if (execution.checksNotRun?.length) {
      const skipped = node("ul");
      for (const check of execution.checksNotRun) skipped.append(rawNode("li", "", check));
      chatWishContent.append(node("h4", "", "未运行的检查"), skipped);
    }
  } else if (progress.advice?.kind === "TASK") {
    if (!assignment) {
      actions.append(wishButton("查看可派工项目", refreshProgress));
    } else if (!assignment.project) {
      chatWishContent.append(node("p", "help", "当前账号没有可写项目授权。"));
    } else if (assignment.adviceId === progress.advice.id) {
      const project = assignment.project;
      chatWishContent.append(node("h4", "", "预先授权的项目"), rawNode("p", "", project.name));
      if (project.checkId) chatWishContent.append(rawNode("p", "help", project.checkId));
      actions.append(wishButton("确认派给员工", async () => {
        const { result } = await post("goal-assign", {
          requestId: record.requestId, revision: assignment.revision, adviceId: assignment.adviceId,
          projectId: project.id, confirmed: true
        }, false);
        showWishReceipt(record, progress, result);
      }));
    }
  }
  if (!progress.advice || progress.advice.kind === "NEEDS_CLARIFICATION") {
    if (!question || question.answer !== null) {
      const choices=[];
      for(const image of progress.availableImages||[]) {
        const label=node("label","check-field"), check=document.createElement("input");check.type="checkbox";check.value=image.id;
        label.append(check,document.createTextNode("本次交给经理和员工："+image.filename));chatWishContent.append(label);choices.push(check);
      }
      actions.append(wishButton("请经理评估", () => { void reviewWish(record, progress, choices.filter(c=>c.checked).map(c=>c.value)); }));
    }
  }
  chatWishContent.append(actions);
}

function renderChatWishes(workId) {
  chatWishList.replaceChildren();
  for (const row of rows("decisions").filter(item => item.kind === "SELECTED_GOAL"
      && item.workId === workId && item.state !== "PREVIEWED")) {
    chatWishList.append(wishReceiptButton(row));
  }
}

function wishReceiptButton(row) {
  const control = button("", () => openWishReceipt(row));
  control.append(node("span", "", "愿望"), document.createTextNode(" · " + (row.title || row.receipt?.goalId || row.requestId)));
  return control;
}

function openWishReceipt(row, cached) {
  chatWishStatus.textContent = "";
  showWishReceipt(row, cached?.progress, cached?.assignment);
  chatWishDialog.showModal();
}

const inboxStates = {
  attention: ["待我处理", "warn"], running: ["跟进中", "info"],
  unknown: ["待核对", "warn"], done: ["已结束", "ok"]
};
const inboxWishStatus = new Map();
let inboxPage = 0, inboxVisibleWishes = [], inboxKey = "";
let inboxSyncing = false, inboxSession = "", inboxMessage = "";
const wishNoticeLabels = {
  COMMAND_APPROVAL: "命令等待审批", DELIVERED: "员工已交付", BLOCKED: "员工任务需要核对",
  CLARIFICATION: "经理需要补充资料", READY_TO_ASSIGN: "愿望可确认派工"
};
let wishNoticeKey = "";

function renderWishNotices() {
  const wishes = new Map(rows("decisions").filter(row => row.kind === "SELECTED_GOAL").map(row => [row.requestId, row]));
  const notices = rows("decisions").filter(row => row.kind === "WISH_NOTICE" && row.unread && wishes.has(row.requestId))
    .sort((a, b) => b.createdAt - a.createdAt);
  const key = JSON.stringify([snapshot?.ownerId, window.aiwI18n?.locale, notices.map(row => [row.id, row.revision])]);
  if (key === wishNoticeKey) return;
  wishNoticeKey = key;
  const counter = byId("wish-unread-count");
  counter.hidden = !notices.length;
  counter.textContent = notices.length > 99 ? "99+" : String(notices.length);
  byId("wish-notices").hidden = !notices.length;
  const list = byId("wish-notice-list");
  list.replaceChildren();
  for (const notice of notices.slice(0, 10)) {
    const record = wishes.get(notice.requestId);
    const item = node("article", "record-item");
    item.append(rawNode("strong", "", record.title || record.receipt?.goalId || record.requestId),
      node("p", "", wishNoticeLabels[notice.event] || "查看愿望状态"),
      button("查看原愿望", async () => {
        openWishReceipt(record);
        const visible = () => chatWishDialog.open && chatWishDialog.dataset.requestId === notice.requestId;
        const payload = {requestId: notice.requestId};
        try {
          const {result: progress} = await post("goal-progress", payload, false);
          if (!visible()) return;
          const assignment = progress.deleted ? null : (await post("goal-assignment", payload, false)).result;
          if (!visible()) return;
          showWishReceipt(record, progress, assignment);
          await post("wish-notice/read", {...payload, revision: notice.revision});
        } catch (_) {
          if (visible()) chatWishStatus.textContent = "提醒保留为未读，请刷新后查看原愿望。";
        }
      }));
    list.append(item);
  }
}

function inboxWish(record, cached) {
  if (record.state !== "RECORDED") return ["unknown", "核对原提交"];
  if (!cached?.progress || cached.error) return ["unknown", "查看平台状态"];
  const { progress, assignment } = cached;
  const execution = assignment?.execution;
  if (execution?.commandApprovalPending) return ["attention", "打开命令审批"];
  if (execution?.state === "COMPLETED") return ["done", "查看员工交付"];
  if (["FAILED", "STOPPED", "PAUSED"].includes(execution?.state)) return ["attention", "查看执行状态"];
  if (execution?.executionId) return ["running", "查看员工进度"];
  if (progress.deleted) return ["done", "查看愿望回执"];
  if (progress.question && progress.question.answer == null) return ["attention", "回答经理的问题"];
  if (assignment?.project) return ["attention", "确认派工"];
  if (progress.advice && progress.advice.kind !== "NEEDS_CLARIFICATION") return ["attention", "查看经理建议"];
  if (reviewingWishes.has(record.requestId)) return ["running", "查看经理评估"];
  return ["attention", "请经理评估"];
}

function openInboxConfirmation(id) {
  switchView("confirmations", true);
  const entry = [...byId("confirmation-list").children].find(card => card.dataset.inboxConfirmation === id);
  entry?.scrollIntoView({block:"nearest"});
  entry?.querySelector("button, a")?.focus();
}

function renderSecretaryInbox() {
  if (!snapshot || byId("view-inbox").hidden) return;
  const session = JSON.stringify([csrf, snapshot.ownerId, snapshot.workerId, snapshot.platformOrigin]);
  if (session !== inboxSession) {
    inboxSession = session;
    inboxWishStatus.clear();
    inboxMessage = "";
  }
  const entries = [];
  const confirmations = [...byId("confirmation-list").children].filter(card => card.dataset.inboxConfirmation);
  const workInConfirmation = new Set(confirmations.map(card => card.dataset.inboxWork).filter(Boolean));
  for (const card of confirmations) {
    const id = card.dataset.inboxConfirmation;
    entries.push({ id, title: card.querySelector("h3").textContent, source: card.dataset.inboxSource || "私人确认",
      state: "attention", next: "查看确认事项", open: () => openInboxConfirmation(id) });
  }
  for (const work of rows("work")) {
    if (workInConfirmation.has(work.id) || ["DRAFT", "OPEN", "CANCELLED"].includes(work.state)) continue;
    const closed = ["DONE", "SUCCEEDED", "FAILED"].includes(work.state);
    const action = ["NEEDS_HUMAN", "NEEDS_CONFIRMATION", "WAITING_CONFIRMATION"].includes(work.state);
    entries.push({ id: work.id, title: work.title || "未命名工作", source: "私人工作",
      state: action || work.state === "FAILED" ? "attention" : closed ? "done" : "running",
      next: "查看工作记录", open: () => showWorkDetails(work.id) });
  }
  const wishes = rows("decisions").filter(row => row.kind === "SELECTED_GOAL" && row.state !== "PREVIEWED");
  const active = new Set(wishes.map(row => row.requestId));
  for (const key of inboxWishStatus.keys()) if (!active.has(key)) inboxWishStatus.delete(key);
  for (const row of wishes) {
    const cached = inboxWishStatus.get(row.requestId);
    const title = row.title || cached?.progress?.title || row.receipt?.goalId || "愿望";
    const unavailable = cached?.error || !snapshot.platformEnabled;
    const [state, next] = inboxWish(row, unavailable ? {...cached, error: true} : cached);
    const observed = unavailable && cached?.progress
      ? inboxStates[inboxWish(row, {...cached, error: false})[0]][0] : "";
    entries.push({ id: row.requestId, goalId: row.receipt?.goalId, title, source: "愿望", state, next, observed, unavailable, wish: row,
      open: () => {
        const latest = inboxWishStatus.get(row.requestId);
        openWishReceipt(row, latest?.error || !snapshot?.platformEnabled ? undefined : latest);
      } });
  }
  const filter = byId("secretary-inbox-filter").value;
  const query = byId("secretary-inbox-search").value.trim().toLowerCase();
  const priority = ["attention", "unknown", "running", "done"];
  const filtered = entries.filter(item => (filter === "all" || item.state === filter)
      && [item.title, item.id, item.goalId].some(value => value?.toLowerCase().includes(query)))
    .sort((a, b) => priority.indexOf(a.state) - priority.indexOf(b.state) || a.title.localeCompare(b.title) || a.id.localeCompare(b.id));
  const pages = Math.max(1, Math.ceil(filtered.length / 10));
  inboxPage = Math.min(inboxPage, pages - 1);
  const page = filtered.slice(inboxPage * 10, inboxPage * 10 + 10);
  inboxVisibleWishes = page.map(item => item.wish).filter(row => row?.state === "RECORDED");
  byId("secretary-inbox-prev").disabled = inboxPage === 0;
  byId("secretary-inbox-next").disabled = inboxPage === pages - 1;
  byId("secretary-inbox-page").textContent = `${inboxPage + 1} / ${pages}`;
  const notice = byId("secretary-inbox-notice");
  const message = inboxMessage || (!snapshot.platformEnabled && wishes.length ? "平台未启用，愿望状态需要重新核对。" : "");
  notice.hidden = !message;
  if (notice.textContent !== message) notice.textContent = message;
  const key = JSON.stringify([session, window.aiwI18n?.locale, page.map(item => [item.id, item.title, item.source, item.state, item.next, item.observed, item.unavailable, item.wish?.revision])]);
  if (inboxKey === key) return;
  inboxKey = key;
  const content = byId("secretary-inbox-rows");
  content.replaceChildren();
  if (!page.length) {
    const cell = node("td", "help", "没有符合条件的记录"); cell.colSpan = 4;
    const line = node("tr"); line.append(cell); content.append(line);
    return;
  }
  for (const item of page) {
    const line = node("tr"), name = node("th"), state = node("td"), next = node("td");
    name.scope = "row";
    const title = button(item.title, item.open);
    title.dataset.i18nSkip = "";
    name.append(title);
    if (item.goalId) name.append(rawNode("small", "inbox-record-id", item.goalId));
    const [label, tone] = inboxStates[item.state];
    state.append(node("span", "pill " + tone, label));
    if (item.observed) {
      const previous = node("small", "inbox-record-id");
      previous.append(node("span", "", "上次状态"), document.createTextNode(" · "), node("span", "", item.observed));
      state.append(previous);
    } else if (item.unavailable && item.wish?.state === "RECORDED") state.append(node("small", "inbox-record-id", "平台状态暂不可用"));
    next.textContent = item.next;
    line.append(name, node("td", "", item.source), state, next);
    content.append(line);
  }
}

async function refreshSecretaryInbox(all = false) {
  if (inboxSyncing || !snapshot?.platformEnabled || document.hidden || byId("view-inbox").hidden) return;
  const session = inboxSession;
  const token = csrf;
  const control = byId("secretary-inbox-refresh");
  const checked = row => inboxWishStatus.get(row.requestId)?.checked || 0;
  const current = inboxVisibleWishes.filter(row => all || Date.now() - checked(row) >= 30_000)
    .sort((a, b) => checked(a) - checked(b));
  if (!current.length) return;
  inboxSyncing = true; control.disabled = true;
  try {
    for (const row of all ? current : current.slice(0, 1)) {
      if (document.hidden || byId("view-inbox").hidden || session !== inboxSession || token !== csrf) break;
      if (!inboxVisibleWishes.some(visible => visible.requestId === row.requestId)) continue;
      const previous = inboxWishStatus.get(row.requestId);
      const payload = {requestId: row.requestId};
      let progress, assignment;
      try {
        ({result: progress} = await post("goal-progress", payload, false));
        if (document.hidden || byId("view-inbox").hidden || session !== inboxSession || token !== csrf) break;
        if (!progress.deleted) ({result: assignment} = await post("goal-assignment", payload, false));
      } catch (_) {
        if (session === inboxSession && token === csrf) inboxWishStatus.set(row.requestId, {...previous, error: true, checked: Date.now()});
        break;
      }
      if (session !== inboxSession || token !== csrf) break;
      const updated = {progress, assignment, checked: Date.now()};
      inboxWishStatus.set(row.requestId, updated);
      if (previous?.progress && inboxWish(row, {...previous, error: false})[1] !== inboxWish(row, updated)[1]) {
        const next = inboxWish(row, updated)[1];
        const label = window.aiwI18n?.t(next) || next;
        inboxMessage = (row.title || progress.title) + " · " + label;
      }
    }
  } finally {
    inboxSyncing = false; control.disabled = false;
    renderSecretaryInbox();
  }
}

for (const [id, event] of [["secretary-inbox-filter", "change"], ["secretary-inbox-search", "input"]]) {
  byId(id).addEventListener(event, () => { inboxPage = 0; renderSecretaryInbox(); });
}
for (const [id, delta] of [["secretary-inbox-prev", -1], ["secretary-inbox-next", 1]]) {
  byId(id).addEventListener("click", () => { inboxPage += delta; renderSecretaryInbox(); void refreshSecretaryInbox(); });
}
byId("secretary-inbox-refresh").addEventListener("click", async () => {
  try { await refresh(); await refreshSecretaryInbox(true); }
  catch (error) { feedback(errorMessage(error), "warn"); }
});

function renderChat() {
  const target = byId("chat-messages");
  const workId = formFor("chat").elements.workId.value;
  renderChatWishes(workId);
  const exportButton = byId("chat-export");
  exportButton.disabled = !workId || exportButton.dataset.busy === "true";
  if (chatDraftWork !== workId) {
    const composer = formFor("chat").elements.text;
    chatDrafts.set(chatDraftWork, composer.value);
    chatFileDrafts.set(chatDraftWork,[...chatImages.files]);
    chatImages.set(chatFileDrafts.get(workId)||[]);
    composer.value = chatDrafts.get(workId) || "";
    chatDraftWork = workId;
  }
  renderConversationHistory();
  renderChatContext(workId);
  if (workId && !chatPages.has(workId)) chatPages.set(workId, { messages: [], hasMore: false, loaded: false, loading: false, error: false, before: null });
  const page = chatPages.get(workId);
  if (page) page.messages = mergeMessages(page.messages, rows("messages").filter(item => item.workId === workId).slice(-10));
  const visible = chatVisible.get(workId) || 10;
  if (page && page.messages.length > visible + 20) {
    page.messages = page.messages.slice(-(visible + 20));
    page.before = [page.messages[0].createdAt || 0, page.messages[0].id];
    page.hasMore = true;
  }
  const messages = page ? page.messages.slice(-visible) : [];
  const waitingConfirmations = rows("decisions").filter(item => item.kind === "DAILY_CONFIRMATION" && item.state === "WAITING" && item.workId === workId);
  const key = JSON.stringify({ workId, messages, waitingConfirmations: waitingConfirmations.map(item => [item.id, item.revision]), visible, more: page?.hasMore, loaded: page?.loaded, loading: page?.loading, error: page?.error, locale: window.aiwI18n?.locale });
  if (key === chatRenderKey) return;
  const follow = renderedChatWork !== workId || target.scrollHeight - target.scrollTop - target.clientHeight < 48;
  const previousScroll = target.scrollTop;
  chatRenderKey = key; renderedChatWork = workId;
  target.replaceChildren();
  if (!workId) empty(target, "直接开始对话", "输入需要帮助的事，无需先创建工作。");
  else if (!messages.length) empty(target, "从一个问题开始", "写下问题或想法，秘书会在日常范围内直接处理。");
  if (page && (page.hasMore || page.messages.length > visible || page.error)) {
    const history = node("div", "chat-history-controls");
    history.append(node("span", "help", "早期消息已收起，原文仍然保留。"));
    const show = button(page.loading ? "正在加载早期消息…" : page.error ? "重试加载消息" : "显示更早消息", () => {
      if (page.error || !page.loaded) { loadChatPage(workId, page.loaded); return; }
      if (page.messages.length >= visible + 20 || !page.hasMore) {
        const height = target.scrollHeight, top = target.scrollTop;
        chatVisible.set(workId, visible + 20); renderChat();
        target.scrollTop = top + target.scrollHeight - height;
      } else loadChatPage(workId, true);
    });
    show.disabled = page.loading;
    history.append(show);
    if (visible > 10) history.append(button("收起早期消息", () => { chatVisible.set(workId, 10); renderedChatWork = null; renderChat(); }));
    target.append(history);
  } else if (page && visible > 10) target.append(button("收起早期消息", () => { chatVisible.set(workId, 10); renderedChatWork = null; renderChat(); }));
  for (const message of messages) {
    for (const [kind, label, text] of [["user", "你", message.text], ["assistant", "秘书", message.reply]]) {
      if (text === undefined || text === null || text === "") continue;
      const item = node("article", "chat-message " + kind);
      if (kind === "assistant") {
        const avatar = node("img", "secretary-avatar chat-secretary-avatar");
        avatar.dataset.secretaryAvatar = ""; avatar.alt = "秘书头像";
        item.append(avatar);
      }
      const bubble = node("div", "chat-bubble");
      bubble.dataset.i18nSkip = "";
      if (kind === "assistant") bubble.append(markdownContent(text)); else bubble.textContent = text;
      item.append(node("small", "", label + (message.createdAt ? " · " + dateLabel(message.createdAt) : "")), bubble);
      if(kind==="user")showAttachedImages(bubble,message.imageManifest,message.imageKey);
      item.append(button("整理成愿望", () => openWishDraft(workId, text, kind==="user"?message:null)));
      if (kind === "assistant") {
        item.append(button("查看这条回复的过程", () => showMessageRuns(message.id)));
        const draftId = "requirement-" + message.id;
        const save = button("保存这条回复为私人草稿", async () => {
          save.disabled = true;
          try {
            const { refreshed } = await post("record", { kind: "draft", id: draftId, revision: 0, data: {
              title: (message.text || "").trim().split("\n")[0].slice(0, 80) || "需求草稿",
              text, sourceMessageId: message.id
            } });
            save.textContent = "已保存到私人草稿";
            feedback(refreshed ? "已保存到私人草稿。" : "草稿已保存，请刷新查看。", "ok");
          } catch (error) {
            feedback(errorMessage(error), "error");
            save.disabled = false;
          }
        });
        if (rows("drafts").some(draft => draft.id === draftId)) {
          save.textContent = "已保存到私人草稿";
          save.disabled = true;
        }
        item.append(save);
      }
      if (kind === "assistant" && waitingConfirmations.some(decision => decision.messageId === message.id)) {
        item.append(button("查看待确认的文件操作", () => switchView("confirmations", true)));
      }
      target.append(item);
    }
  }
  target.scrollTop = follow ? target.scrollHeight : previousScroll;
  if (page && !page.loaded && !page.loading && !page.error) loadChatPage(workId);
}
function renderPolicies() {
  const target = byId("policy-list");
  target.replaceChildren();
  if (!rows("policies").length) empty(target, "还没有代理策略", "保存已确认的策略，并关联平台已授予的精确能力。");
  for (const policy of rows("policies")) {
    const item = node("article", "record-item");
    const heading = node("div", "record-heading");
    heading.append(node("h3", "", policy.id), badge(policy.state));
    const meta = node("div", "record-meta", `版本 ${policy.revision}`);
    if (policy.expiresAt) meta.append(node("span", "", "到期 " + dateLabel(policy.expiresAt)));
    const actions = node("div", "record-actions");
    actions.append(button("编辑策略", () => {
      const form = formFor("policy");
      form.reset();
      for (const key of ["id", "revision", "grantId", "originalText"]) form.elements[key].value = policy[key] ?? "";
      form.elements.id.readOnly = true;
      form.elements.expiresAt.value = localDate(policy.expiresAt);
      form.elements.confirmed.checked = false;
      form.elements.id.focus();
    }));
    item.append(heading, node("p", "record-excerpt", (policy.originalText || "").slice(0, 240)), meta, actions, detail(policy));
    target.append(item);
  }
}
function renderRecords() {
  const target = byId("record-list");
  const kind = byId("record-kind").value;
  const records = rows(recordKeys[kind]);
  target.replaceChildren();
  if (!records.length) empty(target, "还没有这类资料", "在下方保存一条私人记录，之后可从这里选择编辑。");
  for (const record of records) {
    const data = Object.fromEntries(Object.entries(record).filter(([key]) => !["id", "revision"].includes(key)));
    const item = node("article", "record-item");
    item.append(node("h3", "", String(data.title || record.id)), node("p", "record-excerpt", String(data.text ?? data.body ?? JSON.stringify(data)).slice(0, 220)), node("div", "record-meta", `版本 ${record.revision}`));
    const actions = node("div", "record-actions");
    actions.append(button("编辑资料", () => {
      const form = formFor("record");
      form.elements.kind.value = kind;
      form.elements.id.value = record.id;
      form.elements.id.readOnly = true;
      form.elements.revision.value = record.revision;
      form.elements.data.value = JSON.stringify(data, null, 2);
      form.elements.data.focus();
    }));
    if (kind === "draft") {
      const remove = button("删除草稿", async () => {
        if (formFor("record").getAttribute("aria-busy") === "true") {
          feedback("资料正在保存，请等待完成后再删除。", "warn");
          return;
        }
        remove.disabled = true;
        try {
          const { refreshed } = await post("delete-draft", { id: record.id, revision: record.revision });
          const form = formFor("record");
          if (form.elements.kind.value === "draft" && form.elements.id.value === record.id) {
            form.reset();
            form.elements.kind.value = "draft";
            form.elements.id.readOnly = false;
          }
          feedback(refreshed ? "草稿已移除，可在资料列表中恢复。" : "删除已返回成功，但状态读取失败，请刷新核对。", refreshed ? "ok" : "warn");
        } catch (error) { feedback(errorMessage(error), "error"); }
        finally { remove.disabled = false; }
      });
      remove.className = "btn danger small";
      actions.append(remove);
    }
    item.append(actions, detail(record));
    target.append(item);
  }
  if (kind === "draft") for (const record of rows("deletedDrafts")) {
    const item = node("article", "record-item"), actions = node("div", "record-actions");
    const change = action => assistantOperation("draft/change", { id: record.id, revision: record.revision, action, confirmed: action === "purge" }, "草稿已更新。");
    item.append(rawNode("h3", "", record.title), node("small", "", "已移除的草稿"));
    actions.append(button("恢复草稿", () => change("restore")), button("永久删除草稿", async () => {
      if (await window.aiwConfirm("永久删除草稿内容和历史？已有备份会保留。", { danger: true, target: record.title })) await change("purge");
    }));
    item.append(actions); target.append(item);
  }
}
function renderReceipts() {
  const detached = byId("detached-wish-receipts");
  detached.replaceChildren();
  for (const wish of rows("decisions").filter(item => item.kind === "SELECTED_GOAL"
      && item.state !== "PREVIEWED" && !item.workId && !item.projectionJson)) {
    detached.append(wishReceiptButton(wish));
  }
  detached.parentElement.hidden = !detached.childElementCount;
  const receipts = rows("receipts");
  const overview = byId("overview-receipts");
  overview.replaceChildren();
  if (!receipts.length) empty(overview, "暂无待处理请求", "当前私人状态中没有尚未终结的请求。");
  for (const receipt of receipts.slice(0, 5)) {
    const item = node("article", "record-item");
    item.append(badge(receipt.state), node("p", "record-excerpt", receipt.request_id));
    overview.append(item);
  }
  const target = byId("receipt-list");
  target.replaceChildren();
  if (!receipts.length) { empty(target, "暂无待处理请求", "已终结的历史记录可在私人备份中核对。"); return; }
  const wrap = node("div", "table-wrap");
  const table = node("table");
  table.append(node("caption", "sr-only", "私人服务记录的待处理请求"));
  const head = node("thead");
  const header = node("tr");
  for (const title of ["原请求 ID", "实际状态", "回执详情"]) {
    const cell = node("th", "", title); cell.scope = "col"; header.append(cell);
  }
  head.append(header);
  const body = node("tbody");
  for (const receipt of receipts) {
    const row = node("tr");
    const stateCell = node("td"); stateCell.append(badge(receipt.state));
    const receiptCell = node("td"); receiptCell.append(detail(receipt.receipt, "查看原回执"));
    row.append(node("td", "request-id", receipt.request_id), stateCell, receiptCell);
    body.append(row);
  }
  table.append(head, body); wrap.append(table); target.append(wrap);
}
function updateCancelRecords() {
  const form = formFor("cancel");
  const records = rows(form.elements.kind.value === "work" ? "work" : "policies");
  selectOptions(form.elements.id, records, item => item.title || item.id, "请选择记录");
  updateCancelRevision();
}
function updateCancelRevision() {
  const form = formFor("cancel");
  const record = rows(form.elements.kind.value === "work" ? "work" : "policies").find(item => item.id === form.elements.id.value);
  form.elements.revision.value = record?.revision ?? "";
}
function render() {
  renderAssistant();
  renderSecretaryModels();
  renderSecretaryRuns();
  if (snapshot.conversations) for (const id of chatPages.keys()) {
    if (!snapshot.conversations.some(item => item.id === id)) chatPages.delete(id);
  }
  for (const element of document.querySelectorAll("[data-count]")) element.textContent = element.dataset.count === "messages" ? snapshot.messageCount ?? rows("messages").length : rows(element.dataset.count).length;
  byId("worker-label").textContent = snapshot.workerId || "个人秘书";
  byId("worker-label").title = snapshot.workerId || "";
  const enabled = snapshot.enabled === true;
  byId("runtime-state").textContent = snapshot.modelConfigured === false ? "先连接模型" : enabled ? "秘书可用" : "自动处理已暂停，仍可对话";
  byId("runtime-state").className = "pill " + (enabled ? "ok" : "neutral");
  byId("enable").hidden = enabled;
  byId("pause").hidden = !enabled;
  byId("state").textContent = JSON.stringify(snapshot, null, 2);
  byId("last-updated").textContent = "状态读取于 " + new Date().toLocaleTimeString(window.aiwI18n?.locale || "en", { hour12: false });
  window.AiwAppearance?.setSummary({
    status: snapshot.modelConfigured === false ? "先连接模型" : enabled ? "秘书可用" : "自动处理已暂停，仍可对话",
    state: snapshot.modelConfigured === false ? "unknown" : enabled ? "ready" : "paused",
    running: rows("work").filter(work => ["DAILY_RUNNING", "ACTIVE", "START_PENDING"].includes(work.state)).length,
    waiting: rows("decisions").filter(item => ["DAILY_CONFIRMATION", "PLATFORM_AUTHORIZATION", "PLATFORM_QUESTION"].includes(item.kind) && ["WAITING", "INTERRUPTED"].includes(item.state)).length
      + rows("work").filter(work => ["NEEDS_CONFIRMATION", "NEEDS_HUMAN"].includes(work.state)
        && ["RECOVERY_CONFIRMATION", "LEGACY_SCHEDULE_CONFIRMATION", "MISSED_TIME", "INTERRUPTED"].includes(work.report?.code)).length,
    done: rows("work").filter(work => work.state === "DONE").length,
  });
  renderWorks(); renderChat(); renderPolicies(); renderRecords(); renderReceipts(); updateCancelRecords(); renderWishNotices(); renderSecretaryInbox();
}
async function refresh() {
  const version = ++stateRequestVersion;
  const response = await fetch("/api/state", { credentials: "same-origin", cache: "no-store" });
  if (version !== stateRequestVersion) return false;
  if (!response.ok) {
    if (response.status === 401) { csrf = ""; snapshot = null; showSession(false); }
    throw apiError(response, {});
  }
  const state = await response.json();
  if (version !== stateRequestVersion) return false;
  csrf = state.csrf;
  delete state.csrf;
  snapshot = state;
  if (focusedMessageId && byId("secretary-runs")?.open) await showMessageRuns(focusedMessageId, false);
  if (version !== stateRequestVersion) return false;
  if (byId("work-detail").open) updateWorkDetailNotice(); else render();
  showSession(true);
  byId("pairing-status").hidden = true;
  if (!byId("view-bbs").hidden && bbsPage === null) loadBbs();
  return true;
}
async function post(route, data, refreshState = true) {
  const response = await fetch("/api/" + route, {
    method: "POST", credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify(data)
  });
  const result = await response.json();
  if (!response.ok) { const error = apiError(response, result, route); error.httpStatus = response.status; throw error; }
  if (route === "work") showSavedWork(result);
  let refreshed = true;
  if (refreshState) try { refreshed = await refresh() !== false; } catch (_) { refreshed = false; }
  return { result, refreshed };
}

async function assistantOperation(route, data, message) {
  try {
    const { result, refreshed } = await post(route, data);
    feedback(refreshed ? result.note || result.report?.message || message : "操作已返回结果，请刷新列表查看最新状态。", refreshed ? "ok" : "warn");
  } catch (error) { feedback(errorMessage(error), "error"); }
}

let bbsPage = null, bbsSelected = null, bbsReceipt = null, bbsBusy = false;
const bbsSearch = byId("bbs-search"), bbsAnswer = byId("bbs-answer");
const bbsFacts=attachFiles(bbsAnswer.elements.notes,bbsAnswer.elements.notes);
const bbsImages=attachFiles(bbsAnswer.elements.body,bbsAnswer.elements.body);
function bbsStatus(message) { byId("bbs-status").textContent = message; }
async function bbsAction(action) {
  if (bbsBusy) return;
  bbsBusy = true;
  bbsStatus("");
  try { await action(); }
  catch (error) { bbsStatus(errorMessage(error)); }
  finally { bbsBusy = false; }
}
async function renderBbs(page) {
  const {result} = await post("bbs-list", {q:bbsSearch.elements.q.value.trim(),page}, false);
  bbsPage = page;
  for (const [target, rows, emptyText] of [
    ["bbs-assignments", result.assignments, "目前没有委托给秘书的澄清。"],
    ["bbs-topics", result.items, "没有匹配的讨论主题。"]
  ]) {
    const entries = rows.map(row => {
      const item = button(row.title, () => bbsAction(() => openBbs(row.threadId || row.id)));
      item.dataset.i18nSkip = "";
      return item;
    });
    byId(target).replaceChildren(...(entries.length ? entries : [node("p", "help", emptyText)]));
  }
  byId("bbs-previous").disabled = page === 0;
  byId("bbs-next").disabled = !result.hasMore;
}
function loadBbs(page = 0) { return bbsAction(() => renderBbs(page)); }
async function openBbs(threadId) {
  const {result} = await post("bbs-detail", {threadId}, false);
  const item = result.clarification;
  const delegationId = result.topic.closed || item?.answerId ? null : item?.delegationId;
  if (bbsSelected?.threadId !== threadId || bbsSelected?.delegationId !== delegationId) {
    bbsAnswer.reset();
    bbsFacts.set([]);bbsImages.set([]);
    bbsReceipt = null;
  }
  bbsSelected = {threadId, delegationId};
  byId("bbs-title").textContent = result.topic.title;
  byId("bbs-title").dataset.i18nSkip = "";
  const roles = {USER:"用户",MANAGER:"经理",EMPLOYEE:"员工",SECRETARY:"秘书"};
  byId("bbs-posts").replaceChildren(...result.posts.map(message => {
    const entry = node("article", "card");
    const body = node("pre", "help", message.body);
    body.style.whiteSpace = "pre-wrap";
    body.dataset.i18nSkip = "";
    entry.append(node("h3", "", roles[message.role] || message.role),body);
    if(message.imageCount) {
      const open=button("查看图片（"+message.imageCount+"）",()=>bbsAction(async()=>{
        const {result:attached}=await post("bbs-detail",{threadId,postImages:message.id},false);
        showAttachedImages(entry,attached.images);open.remove();
      }));
      entry.append(open);
    }
    return entry;
  }));
  byId("bbs-detail").hidden = false;
  bbsAnswer.hidden = !delegationId;
}
bbsSearch.onsubmit = event => {event.preventDefault();loadBbs();};
byId("bbs-previous").onclick = () => loadBbs(bbsPage - 1);
byId("bbs-next").onclick = () => loadBbs(bbsPage + 1);
byId("bbs-draft").onclick = () => bbsAction(async () => {
  if (!bbsSelected?.delegationId) return;
  bbsStatus("秘书正在起草答复…");
  const existing = bbsAnswer.elements.body.value;
  const {result} = await post("bbs-draft", {...bbsSelected,notes:bbsAnswer.elements.notes.value,images:await bbsFacts.images()}, false);
  if (bbsAnswer.elements.body.value === existing) {
    bbsAnswer.elements.body.value = result.draft;
    bbsStatus("请核对答复，确认后回传。");
  } else bbsStatus("你的答复已编辑，请核对后回传。");
});
bbsAnswer.onsubmit = event => {
  event.preventDefault();
  bbsAction(async () => {
    if (!bbsSelected?.delegationId) return;
    const body = bbsAnswer.elements.body.value.trim();
    const images=await bbsImages.images();
    if (!body&&!images.length) throw new Error("请填写澄清答复或选择图片。");
    if (bbsReceipt && (bbsReceipt.body !== body||JSON.stringify(images)!==JSON.stringify(bbsReceipt.images))) throw new Error("原答复结果待核对，请重新打开主题刷新状态。");
    bbsReceipt ||= {requestId:crypto.randomUUID(),body,images};
    await post("bbs-answer", {...bbsSelected,...bbsReceipt}, false);
    await openBbs(bbsSelected.threadId);
    await renderBbs(bbsPage || 0);
    bbsStatus("澄清答复已回传到平台讨论。");
  });
};

let modelLoginBusy = false;
let modelAuthorizationUrl = "";
const secretaryRunDrafts = new Map();
const secretaryRunImages = new Map();
const secretaryRunDetails = new Map();
const secretaryRestoreRequests = new Map();
const secretaryControlRequests = new Map();
let modelCatalogGeneration = 0;
let secretaryModelEfforts = {};
let modelCatalogTimer = null;

function scheduleModelCatalog() {
  secretaryModelEfforts = {};
  renderSecretaryEfforts();
  const generation = ++modelCatalogGeneration;
  clearTimeout(modelCatalogTimer);
  byId("available-models").replaceChildren();
  const choice = byId("model-catalog-choice");
  choice.replaceChildren(new Option("获取列表后选择，也可直接输入", ""));
  choice.disabled = true;
  const service = byId("model-service").value;
  if (!["openai", "deepseek", "responses", "chatgpt"].includes(service)) {
    byId("model-catalog-status").textContent = "当前方式请手动填写模型。";
    return;
  }
  const form = formFor("settings");
  const source = form.elements.credentialSource.value;
  const key = source === "environment" ? "" : form.elements.key.value.trim();
  const connectionId = key || source === "environment" ? "" : form.elements.connectionId.value;
  const base = form.elements.endpoint.value.trim();
  const savedKeyMatches = snapshot?.assistant?.hasKey && snapshot.assistant.credentialSource !== "environment"
    && (snapshot.assistant.endpoint || "").replace(/\/$/, "") === base.replace(/\/$/, "");
  if (service === "chatgpt" && !connectionId || service === "responses" && !base
      || ["openai", "deepseek"].includes(service) && source !== "environment" && !key && !connectionId && !savedKeyMatches) {
    byId("model-catalog-status").textContent = "选择连接或填写所需信息后自动获取；也可手动填写。";
    return;
  }
  byId("model-catalog-status").textContent = "正在获取模型列表……";
  modelCatalogTimer = setTimeout(async () => {
    try {
      const { result } = await post("model/catalog", { service, endpoint: base, connectionId, key, credentialSource: source }, false);
      if (generation !== modelCatalogGeneration) return;
      secretaryModelEfforts = result.efforts || {};
      renderSecretaryEfforts();
      const list = byId("available-models");
      list.replaceChildren(...result.models.map(value => new Option(value, value)));
      choice.replaceChildren(new Option("请选择模型，或直接输入模型名称", ""), ...result.models.map(value => new Option(value, value)));
      choice.disabled = !result.models.length;
      choice.value = result.models.includes(form.elements.model.value) ? form.elements.model.value : "";
      byId("model-catalog-status").textContent = result.models.length
        ? result.truncated ? "模型列表已获取部分结果；可选择或手动填写。" : "模型列表已获取；可选择或手动填写。目录不保证模型支持工具调用。"
        : "模型目录为空；可手动填写模型。";
    } catch (error) {
      if (generation !== modelCatalogGeneration) return;
      byId("model-catalog-status").textContent = errorMessage(error) || "无法获取模型列表；可手动填写模型。";
    }
  }, 250);
}

function renderSecretaryEfforts() {
  const form = formFor("settings"), service = byId("model-service").value;
  const levels = secretaryModelEfforts[form.elements.model.value];
  const supported = service === "deepseek" || levels ? ["", "none", ...(levels || ["low", "high", "max"])]
    : ["", "none", "minimal", "low", "medium", "high", "xhigh", "max"];
  for (const option of form.elements.effort.options) {
    option.hidden = !supported.includes(option.value) && option.value !== form.elements.effort.value;
    option.disabled = !supported.includes(option.value) && option.value !== form.elements.effort.value;
  }
  byId("model-effort-help").textContent = levels
    ? supported.includes(form.elements.effort.value) ? "强度来自所选模型的目录；none 表示关闭思考，默认值不发送强度参数。" : "当前强度未被目录确认，请选择默认值或目录支持的强度。"
    : "目录未提供此模型的强度能力。默认值不发送参数；其他选项是手动覆盖，不保证所选模型支持。";
}
function renderSecretaryModels() {
  const form = formFor("settings");
  if (!form || !snapshot?.assistant) return;
  byId("model-engine").hidden = snapshot.assistant.engine !== "corps-v1";
  const service = byId("model-service").value;
  const sdk = form.elements.provider.value === "openai-agents" && !!service;
  const mode = form.elements.authMode.value;
  const environmentKey = sdk && mode === "api-key" && form.elements.credentialSource.value === "environment";
  const models = snapshot.assistant.models || {};
  const select = form.elements.connectionId;
  const selected = select.value || select.dataset.savedId || "";
  const signature = JSON.stringify([mode, service, models.connections]);
  if (select.dataset.signature !== signature) {
    select.replaceChildren(new Option("请选择连接，或创建新连接", ""));
    for (const connection of models.connections || []) {
      if (connection.kind !== mode) continue;
      if (mode === "api-key" && service === "deepseek" && !/^https:\/\/api\.deepseek\.com(?:\/v1)?\/?$/i.test(connection.baseUrl || "")) continue;
      if (mode === "api-key" && service === "openai" && !/^https:\/\/api\.openai\.com\/v1\/?$/i.test(connection.baseUrl || "")) continue;
      const status = connection.status === "READY" ? connection.kind === "api-key" ? "密钥已保存，模型待检查" : "已授权，模型待检查"
        : ({ REAUTH_REQUIRED: "需要重新登录", REFRESHING: "刷新结果待确认", DISCONNECTED: "本机已停用" })[connection.status] || connection.status;
      const option = new Option(`${connection.label || connection.kind} · ${connection.account || connection.id} · ${status}`, connection.id);
      select.add(option);
    }
    select.value = selected;
    select.dataset.signature = signature;
  }
  for (const element of document.querySelectorAll("[data-sdk-auth]")) element.hidden = !sdk;
  document.querySelector("[data-api-key-source]").hidden = !sdk || mode !== "api-key";
  form.elements.credentialSource.disabled = !sdk || mode !== "api-key";
  document.querySelector("[data-connection-field]").hidden = !sdk || environmentKey;
  select.disabled = !sdk || environmentKey;
  const showKey = service === "openai" || service === "responses" || service === "deepseek";
  const showEndpoint = showKey;
  const showModel = !!service && service !== "command";
  const showEffort = sdk || service === "codex";
  renderSecretaryEfforts();
  document.querySelector("[data-api-protocol]").hidden = !sdk || mode !== "api-key";
  form.elements.apiProtocol.disabled = !sdk || mode !== "api-key";
  if (mode === "chatgpt") form.elements.apiProtocol.value = "responses";
  for (const element of document.querySelectorAll("[data-chatgpt-only]")) element.hidden = service !== "chatgpt";
  for (const element of document.querySelectorAll("[data-codex-only]")) element.hidden = service !== "codex";
  for (const element of document.querySelectorAll("[data-command-only]")) element.hidden = service !== "command";
  document.querySelector("[data-key-field]").hidden = !showKey || environmentKey;
  document.querySelector("[data-endpoint-field]").hidden = !showEndpoint;
  for (const element of document.querySelectorAll("[data-model-field]")) element.hidden = !showModel;
  document.querySelector("[data-effort-field]").hidden = !showEffort;
  form.elements.key.disabled = !showKey || environmentKey;
  form.elements.endpoint.disabled = !showEndpoint;
  byId("model-login").hidden = service !== "chatgpt";
  byId("model-login-cancel").hidden = service !== "chatgpt";
  const descriptions = {
    chatgpt: "使用秘书本机的 ChatGPT 登录和 Responses 接口；首次登录需要在秘书主机打开浏览器。",
    openai: "使用 OpenAI API Key 和所选 API 协议，按 API 用量计费。",
    deepseek: "使用 DeepSeek API Key 和所选 API 协议。",
    responses: "使用兼容服务的 API Key。服务须支持所选协议、模型和工具调用。",
    codex: "使用本机已登录的 Codex，作为备用方式。",
    command: "使用已配置的自定义程序处理模型请求。"
  };
  byId("model-service-help").textContent = descriptions[service] || "请选择服务，再填写所需的登录和模型信息。";
  const loginActive = ["WAITING", "EXCHANGING"].includes(models.login?.state);
  byId("model-login").disabled = modelLoginBusy || !sdk || mode !== "chatgpt" || !models.persistentOAuth || !snapshot.localOAuth || loginActive;
  byId("model-login-cancel").disabled = !loginActive || modelLoginBusy;
  byId("model-disconnect").hidden = environmentKey;
  byId("model-disconnect").disabled = !select.value || modelLoginBusy || environmentKey;
  let message = "秘书使用本机独立连接，Control Plane 不需要在线。";
  if (models.error) message = models.error;
  else if (sdk && !mode) message = "请明确选择使用 ChatGPT 套餐登录或 API Key，再选择连接和模型。";
  else if (sdk && mode === "chatgpt" && !models.persistentOAuth) message = "此系统暂不支持受保护的 OAuth 保存，请使用 API Key 或本机 Codex 备用方式。";
  else if (sdk && mode === "chatgpt" && !snapshot.localOAuth) message = "请在秘书主机打开本机界面登录；当前远程浏览器不能接收秘书的回环回调。";
  else if (models.login?.message && mode === "chatgpt") message = models.login.message;
  else if (sdk && mode === "chatgpt" && !select.value) message = "还没有选择 ChatGPT 连接。先登录，再选择返回的本机连接；登录不代表已选择模型。";
  else if (sdk && mode === "api-key" && !select.value) message = snapshot.assistant.hasKey ? "当前沿用此前保存的本机密钥；可重新填写密钥后保存，迁入本机连接管理。" : "选择已保存的 API Key 连接，或填写 API Key 后保存以创建连接。";
  else if (service === "chat") message = "填写服务地址、模型和 API Key 后保存。该路径使用秘书原有的文本处理方式。";
  else if (!sdk && form.elements.provider.value === "codex-app-server") message = "明确使用本机 Codex 备用通道；沿用本机登录，不自动切换到其它账户或付费方式。";
  const saved = snapshot.assistant.provider;
  const selectedProvider = form.elements.provider.value;
  byId("model-connection-status").textContent = saved && selectedProvider !== saved
    ? "当前仍使用已保存的模型。点击「保存并开始使用」后，新选择才会用于对话和连接检查。"
    : message;
  if (environmentKey) {
    let name = "OPENAI_API_KEY";
    try { if (new URL(form.elements.endpoint.value).hostname.toLowerCase() === "api.deepseek.com") name = "DEEPSEEK_API_KEY"; } catch (_) { /* Server validates the address. */ }
    const available = snapshot.assistant.environmentKeyAvailable?.[name];
    byId("model-connection-status").textContent = available === false
      ? name === "DEEPSEEK_API_KEY" ? "秘书进程未读取到 DEEPSEEK_API_KEY；请设置后重启秘书，或选择本机保存的连接。" : "秘书进程未读取到 OPENAI_API_KEY；请设置后重启秘书，或选择本机保存的连接。"
      : name === "DEEPSEEK_API_KEY" ? "使用秘书进程的 DEEPSEEK_API_KEY 环境变量。" : "使用秘书进程的 OPENAI_API_KEY 环境变量。";
  }
  if (loginActive && modelAuthorizationUrl) {
    const link = node("a", "", "打开 ChatGPT 登录页"); link.href = modelAuthorizationUrl; link.target = "_blank"; link.rel = "noopener noreferrer";
    byId("model-connection-status").append(document.createTextNode(" "), link);
  }
}

function renderSecretaryRuns() {
  const panel = byId("secretary-run-content");
  if (document.activeElement?.tagName === "TEXTAREA" && panel.contains(document.activeElement)) return;
  panel.replaceChildren();
  byId("chat-runs-title").textContent = focusedMessageRuns ? "这条回复的处理过程" : "运行记录";
  const runs = focusedMessageRuns ? visibleSecretaryRuns().filter(run => focusedMessageRuns.has(run.id)) : snapshot?.runs || [];
  if (focusedMessageRuns) {
    panel.append(button("查看最近的全部运行", () => {
      messageRunRequest += 1; focusedMessageRuns = null; focusedMessageId = null; messageRuns.clear(); messageDelegations = [];
      renderSecretaryRuns();
    }));
    panel.append(button("查看这条消息的封存记录", () => {
      switchView("state", true);
      void showArchivedRuns(focusedMessageId);
    }));
    if (snapshot.platformOrigin) for (const delegation of messageDelegations) {
      const link = node("a", "text-button", "查看平台执行");
      link.href = new URL("/ui/tasks?execution=" + encodeURIComponent(delegation.executionId), snapshot.platformOrigin).href;
      link.target = "_blank"; link.rel = "noopener noreferrer";
      panel.append(link);
    }
  }
  if (!runs.length) { panel.append(node("p", "help", focusedMessageRuns ? "这条回复没有当前运行记录。" : "开始处理请求后，这里显示真实运行与工具记录。")); return; }
  const labels = { QUEUED: "等待处理", RUNNING: "正在处理", PAUSE_REQUESTED: "暂停待生效", PAUSED: "已暂停", WAITING_USER: "等待确认或专业任务结果", WAITING_AUTH: "等待登录", RECONCILING: "结果待核对", SUCCEEDED: "已完成", FAILED: "未完成", CANCELLED: "已取消" };
  for (const run of runs.slice(0, focusedMessageRuns ? 30 : 12)) {
    const section = node("section", "record-card");
    const work = (snapshot.work || []).find(row => row.id === run.workId);
    section.append(node("h3", "", work?.title || "私人会话"), node("p", "help", `${labels[run.state] || run.state} · 模型 ${run.modelCalls || 0} 次 · 工具 ${run.toolCalls || 0} 次`));
    const phases = { PLANNING: "Corps · 规划", EXECUTE: "Corps · 执行", VERIFY: "Corps · 核对" };
    const engine = run.engine === "corps-v1" ? phases[run.phase] || "Corps v1" : run.engine;
    section.append(node("p", "help", !engine || engine === "legacy" ? "旧版执行方式" : engine));
    if (run.engine === "corps-v1") {
      const job = (snapshot.decisions || []).find(item => item.kind === "DAILY_PLAN" && "secretary-run:" + item.id === run.id);
      const plan = job?.steps?.slice().reverse().find(item => item.action?.action === "corps_plan")?.action;
      if (plan && Array.isArray(plan.steps)) {
        const summary = node("details", "raw-details");
        const items = node("ol");
        for (const step of plan.steps) items.append(node("li", "", step));
        summary.append(node("summary", "", "工作步骤与完成条件"), items, node("p", "help", plan.success));
        section.append(summary);
      }
    }
    section.append(node("p", "help", run.usageKnown ? `执行回合用量：输入 ${run.inputTokens}，输出 ${run.outputTokens} tokens（不含单独的会话摘要）` : "执行回合用量尚未完整获知；不按零费用计算。"));
    if (run.note) section.append(node("p", "help", run.note));
    if (run.hasUnknownEffect) section.append(node("p", "help", "仍有未知副作用；取消后续操作不表示原操作未执行，原始记录继续保留。"));
    for (const pending of run.queuedControls || []) section.append(node("p", "help", `${pending.control === "follow-up" ? "稍后处理" : "待应用控制"} · ${pending.state} · ${pending.text || pending.control} ${pending.note || ""}`));
    const fileOperations = (snapshot.decisions || []).filter(item => item.kind === "FILE_OPERATION" && item.runId === run.id);
    const copiedReceipts = new Set(fileOperations.map(operation => operation.copyReceipt).filter(Boolean));
    for (const operation of fileOperations.filter(item => !copiedReceipts.has(item.id))) {
      const fileStatuses = { DRAFT_READY: "修订副本（原文件保留）", EDITED: "直接编辑", RESTORED: "还原原件", RESTORE_COPY: "还原副本" };
      section.append(node("p", "help", `${fileStatuses[operation.resultStatus] || "新文件"} · ${operation.state} · ${operation.path}`));
      if (operation.state === "SUCCEEDED" && operation.resultStatus === "EDITED") {
        const controls = node("div", "record-actions");
        controls.append(button("还原原件…", () => {
          const accept = button("确认还原", async () => {
            accept.disabled = true;
            const requestId = secretaryRestoreRequests.get(operation.id) || crypto.randomUUID();
            secretaryRestoreRequests.set(operation.id, requestId);
            try {
              const { result } = await post("file/restore", { id: operation.id, requestId });
              secretaryRestoreRequests.delete(operation.id);
              feedback(result.path ? `${result.note} ${result.path}` : result.note);
              renderSecretaryRuns();
            } catch (error) {
              feedback(errorMessage(error), "error");
              accept.disabled = false;
            }
          });
          controls.replaceChildren(node("p", "help", "仅在文件仍为该次编辑版本并能独占写入时还原原件，否则保存还原副本。"),
            accept, button("取消", () => renderSecretaryRuns()));
        }));
        section.append(controls);
      }
      if (operation.state === "SUCCEEDED" && operation.resultStatus === "DRAFT_READY" && operation.backup) section.append(button("查看修订差异", async () => {
        try {
          const { result } = await post("file/diff", { id: operation.id }, false);
          secretaryRunDetails.set(run.id, result.diff + (result.truncated ? "\n（差异显示已截断）" : ""));
          renderSecretaryRuns();
        } catch (error) { feedback(errorMessage(error), "error"); }
      }));
    }
    const actions = node("div", "record-actions");
    const send = async (control, text = "", picker=null) => {
      const current = visibleSecretaryRuns().find(item => item.id === run.id);
      if (!current) return;
      const sent = picker ? [...picker.files] : [];
      let key;
      try {
        const {images, delegateImageIds} = picker ? await picker.selection(sent) : {images:[], delegateImageIds:[]};
        key = JSON.stringify([run.id, control, text, images.map(i => i.sha256), delegateImageIds]);
        let requestId = secretaryControlRequests.get(key);
        if (!requestId) { requestId = crypto.randomUUID(); secretaryControlRequests.set(key, requestId); }
        const { result } = await post("run/control", { runId: run.id, revision: current.revision, control, text, requestId, images, delegateImageIds });
        secretaryControlRequests.delete(key);
        if (picker) {
          if (secretaryRunDrafts.get(run.id) === text) secretaryRunDrafts.delete(run.id);
          const remaining = (secretaryRunImages.get(run.id) || []).filter(file => !sent.includes(file));
          if (remaining.length) secretaryRunImages.set(run.id, remaining);
          else secretaryRunImages.delete(run.id);
          renderSecretaryRuns();
        }
        feedback(result.note || "控制已记录，将在安全边界处理。");
      } catch (error) {
        if (error.httpStatus >= 400 && error.httpStatus < 500) secretaryControlRequests.delete(key);
        feedback(errorMessage(error), "error");
      }
    };
    if (run.state === "RUNNING") actions.append(button("暂停", () => send("pause")));
    if (run.state === "PAUSED") actions.append(button("继续原运行", () => send("resume")));
    if (["RUNNING", "PAUSED", "PAUSE_REQUESTED", "WAITING_USER", "WAITING_AUTH", "RECONCILING"].includes(run.state)) actions.append(button("取消后续操作", () => send("cancel")));
    if (run.state === "RECONCILING" || run.state === "CANCELLED" && run.hasUnknownEffect) actions.append(button("核对原操作结果", async () => {
      const current = visibleSecretaryRuns().find(item => item.id === run.id);
      try { const { result } = await post("run/reconcile", { runId: run.id, revision: current.revision }); feedback(result.note); }
      catch (error) { feedback(errorMessage(error), "error"); }
    }));
    if (run.hasUnknownEffect || run.state === "RECONCILING") actions.append(button("查看拟创建的文件", async () => {
      try {
        const { result } = await post("run/file-intents", { runId: run.id }, false);
        const details = result.files.length ? result.files.map(file =>
          `拟创建位置：${file.path}\n工具回执：${file.state || "未知"}\n文件操作记录：${file.operationState || "无记录"}\n\n拟写入内容：\n${file.text}${file.truncated ? "\n（内容已截断）" : ""}`).join("\n\n---\n\n")
          : "此运行没有可显示的文件创建请求。";
        secretaryRunDetails.set(run.id, details);
        renderSecretaryRuns();
      } catch (error) { feedback(errorMessage(error), "error"); }
    }));
    actions.append(button("查看执行事件", async () => {
      try {
        const { result } = await post("run/events", { runId: run.id }, false);
        secretaryRunDetails.set(run.id, result.map(event => `${event.sequence}. ${event.type} ${event.tool || event.control || ""} ${event.status || event.state || ""}`).join("\n"));
        renderSecretaryRuns();
      } catch (error) { feedback(errorMessage(error), "error"); }
    }));
    actions.append(button("查看模型交互", async () => {
      try {
        const { result } = await post("run/interactions", { runId: run.id }, false);
        secretaryRunDetails.set(run.id, { kind: "interactions", ...result });
        renderSecretaryRuns();
      } catch (error) { feedback(errorMessage(error), "error"); }
    }));
    section.append(actions);
    if (["RUNNING", "PAUSED", "PAUSE_REQUESTED", "WAITING_USER"].includes(run.state)) {
      const text = node("textarea", ""); text.rows = 2; text.maxLength = 4000;
      text.placeholder = "补充当前工作的要求，或安排完成后再做的事";
      text.value = secretaryRunDrafts.get(run.id) || "";
      text.addEventListener("input", () => secretaryRunDrafts.set(run.id, text.value));
      section.append(text);
      const picker=attachFiles(text,text,{delegate:true});picker.set(secretaryRunImages.get(run.id)||[]);
      text.addEventListener("input",()=>secretaryRunImages.set(run.id,[...picker.files]));
      const commands = node("div", "record-actions");
      if (run.state !== "WAITING_USER") commands.append(button("调整当前工作", () => send("steer", text.value,picker)));
      commands.append(button("完成后再处理", () => send("follow-up", text.value,picker)));
      section.append(commands, node("p", "help", "调整在安全边界生效。暂停或取消不会撤销已完成或已受理的操作。"));
    }
    if (secretaryRunDetails.has(run.id)) {
      const detail = secretaryRunDetails.get(run.id);
      if (detail?.kind === "interactions") {
        const viewer = node("div", "record-list");
        viewer.append(node("p", "help", "以下是本地保存的交互记录，不是每次 API 请求的完整原文；工具结果可能包含中断后的占位信息。内容可能包含私人资料。"));
        if (!detail.items.length) viewer.append(node("p", "help", "这次运行没有保存可显示的模型交互。"));
        detail.items.forEach((item, index) => {
          const label = item.kind === "function_call" ? "工具请求" : item.kind === "function_call_output" ? "工具结果"
            : item.kind === "reasoning" ? "模型返回的推理内容" : item.role === "user" ? "发送给模型的内容"
            : item.role === "assistant" ? "模型回复" : "其他记录";
          const block = node("details", "record-item");
          const summary = node("summary");
          summary.append(document.createTextNode(`${index + 1}. `), node("span", "", label));
          if (item.name || item.receiptState) summary.append(document.createTextNode(` · ${[item.name, item.receiptState].filter(Boolean).join(" · ")}`));
          if (item.text) summary.append(node("span", "interaction-preview", item.text.replace(/\s+/g, " ").slice(0, 180)));
          block.append(summary, node("pre", "", item.text + (item.truncated ? "\n（内容已截断）" : "")));
          viewer.append(block);
        });
        if (detail.truncated) viewer.append(node("p", "help", "部分历史或内容已截断；原始记录仍保存在本机。"));
        section.append(viewer);
      } else section.append(node("pre", "", detail));
    }
    panel.append(section);
  }
}

function renderAssistant() {
  const settings = snapshot.assistant;
  if (!settings) {
    feedback("页面已更新，但运行中的个人服务仍是旧版本。请重启个人服务并刷新页面，新版本会显示具体错误原因。", "warn");
    return;
  }
  if (!settingsLoaded) {
    const form = formFor("settings");
    form.elements.provider.value = settings.provider;
    form.elements.authMode.value = settings.authMode || "";
    form.elements.credentialSource.value = settings.credentialSource || "";
    const endpoint = (settings.endpoint || "").replace(/\/$/, "");
    byId("model-service").value = settings.provider === "codex-app-server" ? "codex"
      : settings.provider === "command" ? "command"
      : settings.authMode === "chatgpt" ? "chatgpt"
      : settings.authMode === "api-key" ? (!endpoint || endpoint === "https://api.openai.com/v1" ? "openai"
        : endpoint === "https://api.deepseek.com" || endpoint === "https://api.deepseek.com/v1" ? "deepseek" : "responses") : "";
    form.elements.connectionId.dataset.savedId = settings.connectionId || "";
    form.elements.endpoint.value = settings.endpoint;
    form.elements.apiProtocol.value = settings.apiProtocol || "responses";
    form.elements.model.value = settings.model;
    form.elements.executable.value = settings.executable || "";
    form.elements.effort.value = settings.effort || "";
    form.elements.roots.value = settings.roots.join("\n");
    if (form.elements.knowledgeBaseUrl) {
      form.elements.knowledgeBaseUrl.value = settings.knowledge?.baseUrl || "";
      form.elements.knowledgeEnabled.checked = !!settings.knowledge?.enabled;
      form.elements.knowledgeToken.placeholder = settings.knowledge?.hasCredential ? "凭证已保存；留空保持原值" : "粘贴独立知识库 Bearer token";
      const knowledgeAvailable = settings.knowledge?.available !== false;
      for (const name of ["knowledgeBaseUrl", "knowledgeToken", "knowledgeEnabled"]) form.elements[name].disabled = !knowledgeAvailable;
      const knowledgeStatus = byId("knowledge-availability");
      if (knowledgeStatus) {
        knowledgeStatus.hidden = knowledgeAvailable;
        knowledgeStatus.textContent = knowledgeAvailable ? "" : "知识库功能包未安装；秘书其余功能可正常使用。";
      }
      knowledgeSettingsDirty = false;
      for (const name of ["knowledgeBaseUrl", "knowledgeToken", "knowledgeEnabled"]) {
        if (name === "knowledgeEnabled") form.elements[name].onchange = () => { knowledgeSettingsDirty = true; };
        else form.elements[name].oninput = () => { knowledgeSettingsDirty = true; };
      }
    }
    form.elements.key.placeholder = settings.hasKey ? "密钥已保存；留空保持原值" : "本机无认证模型可留空";
    settingsLoaded = true;
    setTimeout(scheduleModelCatalog, 0);
    if (!settings.configured) {
      feedback("首次使用请打开“设置”连接模型。保存后可直接聊天、查询和安排工作。", "warn");
      switchView("setup");
    }
  }
  const target = byId("confirmation-list");
  const connection = snapshot.platformConnection;
  if (connection) {
    if (!platformSetupLoaded) { byId("platform-origin").value = connection.platform; platformSetupLoaded = true; }
    updatePlatformSetupMode();
    byId("platform-connection-status").textContent = connection.connectionError || (!connection.connected
      ? connection.profile === "LOCAL" ? "本机 Plane 尚未连接；确认 Plane 正在此设备运行后可自动连接。" : "尚未连接 Control Plane"
      : connection.profile === "LOCAL" && connection.enabled ? "本机 Plane 已自动登记并授权计划与任务管理。"
      : connection.approvalState === "PENDING" ? "Agent 已配对，等待在 Control Plane 一次确认身份、初始授权并启用当前进程"
      : connection.approvalState === "APPROVED" && connection.enabled ? "Control Plane 已批准 Agent 并启用当前进程"
      : connection.approvalState === "APPROVED" ? "Agent 已批准；当前进程尚未启用，请在 Control Plane 启用"
      : "已连接 Control Plane，请在 Agent 页面检查配对状态");
    if (!connection.connectionError && snapshot.backgroundError) byId("platform-connection-status").textContent = window.aiwI18n?.t("后台处理发生异常，已停止本地平台操作；这不表示平台撤销了进程授权。") || "后台处理发生异常，已停止本地平台操作；这不表示平台撤销了进程授权。";
    byId("platform-next").hidden = !connection.connected;
    if (connection.connected) byId("platform-next").href = connection.setupUrl;
    if (connection.profile === "LOCAL") byId("platform-next").hidden = true;
    byId("platform-rebind").hidden = !connection.rebindAgent;
    byId("platform-rebind").textContent = connection.rebindPending ? "继续重新配对本机 Plane" : "重新配对本机 Plane";
    byId("platform-rotate-certificate").hidden = !connection.connected || connection.profile !== "REMOTE";
    if (connection.connected && !platformInitialChecked) {
      platformInitialChecked = true;
      byId("platform-wizard").disabled = true;
      post("platform/check", {}).catch(() => { platformNeedsRepair = true; }).finally(() => { byId("platform-wizard").disabled = false; });
    }
  }
  target.replaceChildren();
  const pending = rows("decisions").filter(row => row.kind === "DAILY_CONFIRMATION" && row.state === "WAITING");
  const recovery = rows("work").filter(work => ["NEEDS_CONFIRMATION", "NEEDS_HUMAN"].includes(work.state)
    && ["RECOVERY_CONFIRMATION", "LEGACY_SCHEDULE_CONFIRMATION", "MISSED_TIME", "INTERRUPTED"].includes(work.report?.code));
  const authorizations = rows("decisions").filter(row => row.kind === "PLATFORM_AUTHORIZATION" && ["WAITING", "INTERRUPTED"].includes(row.state));
  const platformQuestions = rows("decisions").filter(row => row.kind === "PLATFORM_QUESTION" && row.state === "WAITING" && (snapshot.work || []).some(work => work.id === row.workId && !["TRASHED", "CANCELLED"].includes(work.state)));
  const count = pending.length + recovery.length + authorizations.length + platformQuestions.length;
  byId("tab-confirmations").textContent = count ? `待你确认（${count}）` : "待你确认";
  if (!count) empty(target, "没有需要确认的操作", "正常在线排队无需反复确认；跨停机恢复或错过时间的工作会在这里提示。");
  for (const question of platformQuestions) {
    const item = node("article", "record-item"); item.append(node("h3", "", "工作需要你补充信息"), rawNode("p", "", question.message));
    item.dataset.inboxConfirmation = question.id;
    item.dataset.inboxWork = question.workId;
    item.dataset.inboxSource = "平台问题";
    if (connection?.connected) {
      const link = node("a", "btn primary", "查看并回答工作问题");
      const url = new URL("/ui/questions", connection.platform); url.searchParams.set("planId", question.planId);
      link.href = url.href; link.target = "_blank"; link.rel = "noopener";
      const scope = node("a", "btn ghost", "调整秘书的答复代理范围");
      const setup = new URL(connection.setupUrl); setup.searchParams.set("planId", question.planId);
      scope.href = setup.href; scope.target = "_blank"; scope.rel = "noopener"; item.append(link, scope);
    }
    target.append(item);
  }
  for (const request of authorizations) {
    const work = (snapshot.work || []).find(item => item.id === request.workId);
    const item = node("article", "record-item");
    item.dataset.inboxConfirmation = request.id;
    item.dataset.inboxWork = request.workId;
    item.dataset.inboxSource = "平台授权";
    item.append(node("h3", "", request.state === "INTERRUPTED" ? "原任务需要核对" : "秘书申请确认或授权"), rawNode("p", "", work?.title || ""), node("p", "", request.message));
    if (request.state === "WAITING") item.append(node("p", "help", "原任务和上下文已保留，完成授权后会自动继续，不会重复提交已受理的任务。"));
    const controls = node("div", "record-actions");
    if (request.reason === "PROFESSIONAL_MODEL_REQUIRED" && connection?.connected) {
      const factory = node("a", "btn primary", "Agent 工厂设置");
      const url = new URL("/ui/agent-factory", connection.platform);
      for (const key of ["model", "effort"]) if (snapshot.assistant?.[key]) url.searchParams.set(key, snapshot.assistant[key]);
      if (["codex-app-server", "openai-agents"].includes(snapshot.assistant?.provider)) url.searchParams.set("runtime", snapshot.assistant.provider);
      factory.href = url.href; factory.target = "_blank"; factory.rel = "noopener"; controls.append(factory);
    }
    if (request.state === "INTERRUPTED") controls.append(button("查看工作记录", () => showWorkDetails(request.workId)));
    else if (connection?.connected) {
      const link = node("a", "btn primary", request.planId ? "配置计划与文件范围" : "确认代理范围");
      const url = new URL(connection.setupUrl); if (request.planId) url.searchParams.set("planId", request.planId);
      link.href = url.href; link.target = "_blank"; link.rel = "noopener"; controls.append(link);
    } else controls.append(button("连接专业平台", () => { switchView("setup", true); byId("platform-setup-card").scrollIntoView({ block: "start" }); }));
    if (request.state === "WAITING") controls.append(button("重新检查授权", () => assistantOperation("authorization/decide", { id: request.id, revision: request.revision, accepted: true }, "已确认，正在继续原任务。")));
    controls.append(button(request.state === "INTERRUPTED" ? "关闭核对提示" : "拒绝这项申请", () => assistantOperation("authorization/decide", { id: request.id, revision: request.revision, accepted: false }, request.state === "INTERRUPTED" ? "核对提示已关闭。" : "已拒绝，原任务不会继续。")));
    item.append(controls); target.append(item);
  }
  for (const work of recovery) {
    const item = node("article", "record-item");
    item.dataset.inboxConfirmation = work.id;
    item.dataset.inboxWork = work.id;
    item.append(rawNode("h3", "", work.title), node("p", "", work.report.message));
    const controls = node("div", "record-actions");
    controls.append(button(work.report.code === "INTERRUPTED" ? "已核对结果，重新执行" : "现在执行",
      () => assistantOperation("run-work", { id: work.id, revision: work.revision }, "已重新提交执行。")),
      button("重新定时", () => {
        formFor("schedule").elements.executionMode.value = "scheduled";
        updateExecutionMode(); selectWork(work.id, "work");
      }), button("取消这项工作", () => assistantOperation("cancel", { kind: "work", id: work.id, revision: work.revision }, "已取消这项工作。")));
    item.append(controls); target.append(item);
  }
  for (const decision of pending) {
    const item = node("article", "record-item");
    item.dataset.inboxConfirmation = decision.id;
    item.dataset.inboxWork = decision.workId;
    item.append(node("h3", "", decision.message));
    const action = decision.action;
    const names = { read_file: "读取文件", create_file: "创建文件", write_file: "写入文件", prepare_edit: "准备文件修订副本", apply_edit: "修改文件", restore_file: "恢复文件副本", delete_file: "不可恢复删除", pc_status: "读取电脑状态" };
    if (["corps_execute", "application_execute", "search"].includes(action.action) && action.step) {
      const step = action.step;
      const owner = action.action === "application_execute" ? "秘书应用" : "Corps";
      const name = action.name || action.engine || step.name;
      const display = { source: step.source, cwd: step.cwd, program: step.program, arguments: step.arguments, argv: step.argv };
      // Show the original command and inputs without translation or hidden direction changes.
      const visible = text => text.replace(/[\u061c\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]/g,
        ch => "\\u" + ch.charCodeAt(0).toString(16).padStart(4, "0"));
      item.append(rawNode("p", "", visible(`${owner} · ${name} · #${step.ordinal} · ${step.kind} / ${step.name}`)),
        rawNode("pre", "", visible(JSON.stringify(display, null, 2))));
    } else {
      item.append(node("p", "", (names[action.action] || action.action) + (action.path ? "：" + action.path : "")));
    }
    if (typeof action.text === "string") {
      const preview = node("details", "raw-details");
      preview.append(node("summary", "", "查看将写入的完整内容"), node("pre", "", action.text));
      item.append(preview);
    }
    if (Array.isArray(action.edits)) {
      const preview = node("details", "raw-details");
      preview.append(node("summary", "", "查看拟修改的内容"), node("pre", "", JSON.stringify(action.edits, null, 2)));
      item.append(preview);
    }
    const controls = node("div", "record-actions");
    controls.append(button("允许这一次", () => assistantOperation("assistant/confirm", { id: decision.id, revision: decision.revision, accepted: true }, "已允许这一次操作。")),
      button("拒绝", () => assistantOperation("assistant/confirm", { id: decision.id, revision: decision.revision, accepted: false }, "已拒绝。")));
    item.append(controls); target.append(item);
  }
  const trash = byId("trashed-work");
  const deleted = (snapshot.work || []).filter(work => work.state === "TRASHED");
  const key = JSON.stringify({ deleted, memories: rows("memories").map(row => [row.id, row.sourceWorkId]), locale: window.aiwI18n?.locale });
  if (key === trashRenderKey) return;
  trashRenderKey = key;
  const modes = new Map([...trash.querySelectorAll("[data-trash-memory]")].map(select => [select.dataset.trashMemory, select.value]));
  trash.replaceChildren();
  if (!deleted.length) empty(trash, "没有已移除的工作", "移除后的工作可恢复，也可永久删除。");
  for (const work of deleted) {
    const item = node("article", "record-item");
    const controls = node("div", "record-actions");
    const memoryField = node("label", "field"), mode = node("select");
    mode.dataset.trashMemory = work.id;
    mode.add(new Option("保留已保存的记忆", "keep"));
    mode.add(new Option("同时删除派生记忆", "all"));
    mode.value = modes.get(work.id) || "keep";
    memoryField.append(node("span", "", "记忆处理"), mode);
    const remove = button("永久删除工作", async () => {
      const deleteMemories = mode.value === "all";
      const question = deleteMemories ? "永久删除这项工作、对话及其派生记忆？结果文件、已有备份和平台回执会保留。"
        : "永久删除这项工作及其对话，但保留已保存的记忆？结果文件、已有备份和平台回执会保留。";
      if (!await window.aiwConfirm(question, { danger: true, target: work.title })) return;
      remove.disabled = true;
      try {
        const { refreshed } = await post("work-delete", { id: work.id, revision: work.revision, deleteMemories });
        chatPages.delete(work.id); chatVisible.delete(work.id);
        feedback(refreshed ? "工作已永久删除。" : "删除已完成，状态读取失败，请刷新已删除列表核对。", refreshed ? "ok" : "warn");
      } catch (error) { feedback(errorMessage(error), "error"); }
      finally { remove.disabled = false; }
    });
    controls.append(button("恢复工作", () => assistantOperation("work-restore", { id: work.id, revision: work.revision }, "工作已恢复。")), memoryField, remove);
    const count = rows("memories").filter(memory => memory.sourceWorkId === work.id).length;
    const memoryCount = node("p", "help"); memoryCount.append(node("span", "", "已保存记忆"), document.createTextNode(": " + count));
    item.append(rawNode("h3", "", work.title), memoryCount, node("p", "help", "保留记忆只保留已有条目，删除时不会自动生成新记忆。"), controls);
    trash.append(item);
  }
}
function invalidatePreview(route) {
  previewVersions[route] += 1;
  const question = route === "question-preview";
  const target = formFor(question ? "question-reply" : "goal-submit");
  for (const key of question ? ["projectionJson", "digest"] : ["requestId", "projectionJson", "digest"]) target.elements[key].value = "";
  target.querySelector("[data-projection-submit]").disabled = true;
  byId(question ? "question-projection" : "goal-projection").textContent = "内容已变化，请重新生成本地预览。";
}
function applyResult(route, result, version) {
  if (route === "goal-submit" || route === "goal-receipt") {
    const target = byId("goal-wish-link"); target.replaceChildren();
    if (result.receipt?.goalId && snapshot.platformOrigin) {
      const link = node("a", "text-button", "打开许愿池中的需求");
      link.href = new URL("/ui/goals?goal=" + encodeURIComponent(result.receipt.goalId), snapshot.platformOrigin).href;
      link.target = "_blank"; link.rel = "noopener noreferrer";
      target.append(link);
    }
  }
  if (route === "questions") {
    const output=byId("questions"), planId=formFor("questions").elements.planId.value;
    output.textContent=JSON.stringify(result,null,2);
    for (const q of Array.isArray(result) ? result : []) {
      if (!q.answer?.images?.length) continue;
      const action=button("查看回答图片 · "+q.questionId,async()=>{
        try {
          const {result: attached}=await post("questions",{planId,answerImages:q.questionId},false);
          showAttachedImages(output,attached.images);action.remove();
        } catch (error) { feedback(errorMessage(error),"error"); }
      });
      output.append(action);
    }
  }
  if (route === "question-preview" || route === "goal-preview") {
    if (version !== previewVersions[route]) return false;
    const question = route === "question-preview";
    const target = formFor(question ? "question-reply" : "goal-submit");
    const preview=byId(question ? "question-projection" : "goal-projection");
    const projection=JSON.parse(result.projectionJson);
    if(question&&projection.reply?.images?.length){
      preview.textContent=JSON.stringify(projection,(k,v)=>k==="base64"?undefined:v,2);
      showAttachedImages(preview,projection.reply.images);
    } else preview.textContent=result.projectionJson;
    for (const key of question ? ["projectionJson", "digest"] : ["requestId", "projectionJson", "digest"]) target.elements[key].value = result[key];
    target.querySelector("[data-projection-submit]").disabled = false;
    if (!question) formFor("goal-receipt").elements.requestId.value = result.requestId;
  }
  return true;
}
function parseInput(value, label) {
  try { return JSON.parse(value); }
  catch (_) { throw new Error(label + "的 JSON 格式有误，请检查引号、逗号和括号。"); }
}
function updateSavedEditor(route, data, refreshed) {
  if (!refreshed || !["policy", "record"].includes(route)) return;
  const form = formFor(route);
  if (form.elements.id.value !== data.id || Number(form.elements.revision.value) !== data.revision) return;
  if (route === "record" && form.elements.kind.value !== data.kind) return;
  const saved = rows(route === "policy" ? "policies" : recordKeys[data.kind]).find(item => item.id === data.id);
  if (saved) {
    form.elements.revision.value = saved.revision;
    form.elements.id.readOnly = true;
    if (route === "policy") form.elements.confirmed.checked = false;
  }
}

document.querySelectorAll("[data-view-target]").forEach(tab => tab.addEventListener("click", () => switchView(tab.dataset.viewTarget)));
document.querySelector(".sidebar-nav").addEventListener("keydown", event => {
  if (!event.target.matches("[data-view-target]")) return;
  const tabs = [...document.querySelectorAll("[data-view-target]")];
  const horizontal = matchMedia("(max-width: 800px)").matches;
  const nextKey = horizontal ? "ArrowRight" : "ArrowDown";
  const previousKey = horizontal ? "ArrowLeft" : "ArrowUp";
  if (![nextKey, previousKey, "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const index = tabs.indexOf(event.target);
  const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : (index + (event.key === nextKey ? 1 : -1) + tabs.length) % tabs.length;
  switchView(tabs[next].dataset.viewTarget, true);
});
const navMedia = matchMedia("(max-width: 800px)");
const sidebarNav = document.querySelector(".sidebar-nav");
const navRegion = document.querySelector(".nav-scroll-region");
const updateNavOrientation = () => sidebarNav.setAttribute("aria-orientation", navMedia.matches ? "horizontal" : "vertical");
const updateNavOverflow = () => {
  const scrollable = navMedia.matches && sidebarNav.scrollWidth > sidebarNav.clientWidth + 1;
  navRegion.classList.toggle("has-overflow-start", scrollable && sidebarNav.scrollLeft > 1);
  navRegion.classList.toggle("has-overflow-end", scrollable && sidebarNav.scrollLeft + sidebarNav.clientWidth < sidebarNav.scrollWidth - 1);
};
sidebarNav.addEventListener("scroll", updateNavOverflow, { passive: true });
sidebarNav.addEventListener("focusin", event => {
  const tab = event.target.closest("[data-view-target]");
  if (tab) revealNavTab(tab);
});
sidebarNav.addEventListener("click", () => {
  const selected = sidebarNav.querySelector('[aria-selected="true"]');
  if (selected) revealNavTab(selected);
});
new MutationObserver(updateNavOverflow).observe(sidebarNav, {
  attributes: true, attributeFilter: ["hidden"], childList: true, characterData: true, subtree: true
});
window.addEventListener("resize", updateNavOverflow, { passive: true });
navMedia.addEventListener("change", () => {
  updateNavOrientation();
  updateNavOverflow();
  const selected = sidebarNav.querySelector('[aria-selected="true"]');
  if (selected) revealNavTab(selected);
});
updateNavOrientation();
requestAnimationFrame(updateNavOverflow);
document.querySelectorAll("[data-go-view]").forEach(control => control.addEventListener("click", () => switchView(control.dataset.goView, true)));
formFor("schedule").elements.workId.addEventListener("change", updateSchedule);
formFor("schedule").elements.executionMode.addEventListener("change", updateExecutionMode);
updateExecutionMode();
formFor("chat").elements.workId.addEventListener("change", renderChat);
formFor("chat").elements.text.addEventListener("input", () => chatDrafts.set(chatDraftWork, formFor("chat").elements.text.value));
byId("chat-history-search").addEventListener("input", renderConversationHistory);
byId("chat-history-open").addEventListener("click", () => {
  byId("chat-history-panel").showModal();
});
byId("chat-context-open").addEventListener("click", () => {
  byId("chat-context-panel").showModal();
});
byId("chat-runs-open").addEventListener("click", () => {
  messageRunRequest += 1; focusedMessageRuns = null; focusedMessageId = null; messageRuns.clear(); messageDelegations = [];
  byId("chat-context-panel").close();
  renderSecretaryRuns();
  byId("secretary-runs").showModal();
});
byId("chat-export").addEventListener("click", async () => {
  const button = byId("chat-export");
  const workId = formFor("chat").elements.workId.value;
  if (!workId || button.dataset.busy === "true") return;
  button.dataset.busy = "true";
  button.disabled = true;
  try {
    const { result } = await post("conversation/export", { id: workId }, false);
    const blob = new Blob([JSON.stringify(result, null, 2)], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "secretary-conversation-" + workId.replace(/[^a-zA-Z0-9_-]/g, "_") + ".json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    feedback("会话交互记录已下载。");
  } catch (error) {
    feedback(errorMessage(error), "error");
  } finally {
    button.dataset.busy = "false";
    button.disabled = !formFor("chat").elements.workId.value;
  }
});
for (const [label, prompt] of [
  ["一起理清想法", "请和我一起理清这个想法："],
  ["看看当前工作", "请查看当前正在执行和等待处理的工作。"],
  ["整理这段对话", "请总结本段对话的已确认决定和待解决问题。"]
]) byId("chat-quick-actions").append(button(label, () => {
  const composer = formFor("chat").elements.text;
  const value = window.aiwI18n?.t?.(prompt) || prompt;
  composer.value = composer.value ? composer.value + "\n" + value : value;
  chatDrafts.set(chatDraftWork, composer.value);
  byId("chat-context-panel").close();
  composer.focus();
}));
byId("chat-new").addEventListener("click", () => {
  formFor("chat").elements.workId.value = "";
  renderedChatWork = null; renderChat(); formFor("chat").elements.text.focus();
});
function isLocalPlatformOrigin(value) {
  try {
    const origin = new URL(value);
    return origin.protocol === "http:" && !origin.username && !origin.password && !origin.search && !origin.hash
      && origin.pathname === "/" && ["127.0.0.1", "localhost", "[::1]"].includes(origin.hostname);
  } catch (_) { return false; }
}
function updatePlatformSetupMode() {
  const local = isLocalPlatformOrigin(byId("platform-origin").value);
  byId("platform-code-field").hidden = local;
  byId("platform-code").required = !local;
  if (local) byId("platform-code").value = "";
  byId("platform-wizard").hidden = local;
  byId("platform-connect-submit").textContent = local ? "自动连接本机 Plane" : "连接远程 Plane";
  byId("platform-connect-proposal").textContent = local
    ? "Plane 需配置管理员账号与管理员角色；秘书无需再次登录。登记仅发送到明确的本机 loopback 地址。"
    : "远程连接需要 HTTPS、mTLS 客户端证书和一次性配对邀请。";
}
byId("platform-origin").addEventListener("input", updatePlatformSetupMode);
updatePlatformSetupMode();
byId("platform-wizard").addEventListener("click", () => {
  try {
    const origin = new URL(byId("platform-origin").value);
    if (origin.username || origin.password || origin.search || origin.hash || origin.pathname !== "/" || !["http:", "https:"].includes(origin.protocol)) throw new Error("请输入完整的平台地址。");
    if (origin.protocol === "http:" && !["127.0.0.1", "localhost", "[::1]"].includes(origin.hostname)) throw new Error("远程平台请使用 HTTPS，HTTP 仅支持本机地址。");
    if (origin.protocol !== "https:") throw new Error("远程配对页面需要 HTTPS。");
    const url = new URL("/ui/agents", origin.origin);
    platformWindow = window.open(url.href, "_blank");
    if (!platformWindow) feedback("浏览器拦截了向导窗口，请允许打开后再试。", "warn");
  } catch (error) { feedback(errorMessage(error), "error"); }
});
byId("platform-check").addEventListener("click", () => assistantOperation("platform/check", {}, "已检查连接状态。"));
byId("platform-rebind").addEventListener("click", async event => {
  const control = event.currentTarget, connection = snapshot?.platformConnection;
  if (control.disabled || !connection?.rebindAgent) return;
  control.disabled = true;
  try {
    if (!connection.rebindPending && !await window.aiwConfirm(
      "重新配对这个本机 Plane？对话和模型设置会保留。旧授权和待发请求会封存，原排程需要重新确认。已交给原 Plane 的任务仍需到原 Plane 核对。",
      {title:"重新配对本机 Plane",target:connection.platform})) return;
    await post("platform/rebind-local", {confirmed:true, expectedAgentId:connection.rebindAgent});
    platformNeedsRepair = false;
    const archive = byId("archived-runs");
    if (archive.open) void showArchivedRuns();
    else delete archive.dataset.loaded;
    feedback("已重新配对本机 Plane。原安排已暂停，私人对话和模型设置已保留。", "ok");
  } catch (error) {
    feedback(errorMessage(error), "error");
    await refresh().catch(() => {});
  } finally { control.disabled = false; }
});
window.addEventListener("message", event => {
  if (event.source !== platformWindow && event.source !== window.opener) return;
  if (!event.source) return;
  if (event.data?.type === "aiw:agent:connect") {
    const code = event.data.code;
    try {
      if (typeof code !== "string" || code.length > 4096 || !code.startsWith("aiw-agent-v1.")) return;
      const raw = code.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
      const value = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(raw), char => char.charCodeAt(0))));
      if (new URL(value.platform).origin !== event.origin) return;
      platformSender = { source: event.source, origin: event.origin };
      byId("platform-code").value = code; byId("platform-origin").value = event.origin; platformSetupLoaded = true;
      byId("platform-connect-proposal").textContent = event.origin;
      switchView("setup", true); byId("platform-setup-card").scrollIntoView({ block: "start" });
      feedback("已收到平台连接请求，请核对平台地址，再点击确认连接。", "ok");
    } catch (_) { feedback("平台连接信息无法读取，请在向导重新发送。", "error"); }
  } else if (event.data?.type === "aiw:agent:authorized" && event.origin === snapshot?.platformConnection?.platform) {
    assistantOperation("platform/check", {}, "代理设置已确认，等待中的任务将继续。");
  }
});
if (window.opener) window.opener.postMessage({ type: "aiw:agent:ready" }, "*");
byId("platform-connect-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget, control = form.querySelector('[type="submit"]');
  if (control.disabled) return;
  control.disabled = true;
  try {
    const origin = new URL(byId("platform-origin").value);
    if (origin.username || origin.password || origin.search || origin.hash || origin.pathname !== "/") throw new Error("请输入完整的 Control Plane 地址。");
    const local = isLocalPlatformOrigin(origin.href);
    if (!local && origin.protocol !== "https:") throw new Error("远程 Control Plane 必须使用 HTTPS。");
    const { result } = await post(local ? "platform/connect-local" : "platform/connect", local
      ? { platform: origin.origin } : { code: byId("platform-code").value });
    platformNeedsRepair = false;
    byId("platform-code").value = "";
    if (platformSender) platformSender.source.postMessage({ type: "aiw:agent:connected", ownerId: result.ownerId, agentId: result.agentId }, platformSender.origin);
    byId("platform-next").href = result.nextUrl;
    byId("platform-next").hidden = local;
    const message = local ? "本机秘书已自动登记到默认管理员，并获得计划与任务管理权限。"
      : result.approvalState === "PENDING"
        ? "Agent 已配对但仍处于禁用状态。请在 Control Plane 确认身份、选择是否设置初始授权，并启用当前进程。"
        : result.approvalState === "APPROVED"
          ? "Agent 已连接。若当前进程尚未启用，请在 Control Plane 明确启用。"
          : "Agent 已连接，请在 Control Plane 的 Agent 页面检查配对状态。";
    feedback(message, local || result.approvalState === "APPROVED" ? "ok" : "warn");
  } catch (error) { feedback(errorMessage(error), "error"); }
  finally { control.disabled = false; }
});
byId("chat-memory-panel").addEventListener("toggle", event => { if (event.currentTarget.open) renderMemories(); });
byId("chat-summarize").addEventListener("click", async event => {
  const id = formFor("chat").elements.workId.value;
  const session = (snapshot.conversations || []).find(item => item.id === id);
  if (!session) return;
  event.currentTarget.disabled = true;
  await assistantOperation("conversation/summary", { id, revision: session.revision }, "摘要已开始生成，完成后会自动显示。");
  renderChatContext(formFor("chat").elements.workId.value);
});
byId("chat-delete").addEventListener("click", async event => {
  const control = event.currentTarget;
  const id = formFor("chat").elements.workId.value;
  const session = (snapshot.conversations || []).find(item => item.id === id);
  if (!session) return;
  control.disabled = true;
  try {
    await post("conversation/delete", { id, revision: session.revision, deleteMemories: false });
    chatPages.delete(id); chatVisible.delete(id);
    formFor("chat").elements.workId.value = "";
    renderedChatWork = null; renderChat();
    feedback("对话已移除，可在设置中的已删除工作恢复。", "ok");
  } catch (error) { feedback(errorMessage(error), "error"); }
  finally { renderChatContext(formFor("chat").elements.workId.value); }
});
byId("archived-runs").addEventListener("toggle", event => {
  if (event.currentTarget.open && !event.currentTarget.dataset.loaded) void showArchivedRuns();
});
byId("archived-runs-all").addEventListener("click", () => { void showArchivedRuns(); });
byId("private-backup-restore").addEventListener("click", async event => {
  const control = event.currentTarget, file = byId("private-backup-file").files[0];
  if (!file || file.size > 15 * 1024 * 1024) { feedback("请选择不超过 15 MiB 的私人备份 JSON 文件。", "error"); return; }
  control.disabled = true;
  try {
    const backup = JSON.parse(await file.text());
    if (backup?.schema !== "aiw.personal.backup.v1") throw new Error("请选择秘书导出的私人备份 JSON 文件。");
    if (!await window.aiwConfirm("恢复此私人备份？将新增对话和记忆，不覆盖当前资料；工作先移入已删除列表，旧安排、授权和请求不会启用。", { target: file.name })) return;
    const { result, refreshed } = await post("backup/restore", { backup, confirmed: true });
    feedback(refreshed ? result.duplicate ? "这份备份已经恢复过，不会重复导入。" : "私人备份已恢复。可在设置中恢复工作，在对话中查看长期记忆。" : "操作已返回结果，请刷新列表查看最新状态。", refreshed ? "ok" : "warn");
    byId("private-backup-file").value = "";
  } catch (error) { feedback(error instanceof SyntaxError ? "备份不是有效的 JSON 文件。" : errorMessage(error), "error"); }
  finally { control.disabled = false; }
});
formFor("cancel").elements.kind.addEventListener("change", updateCancelRecords);
formFor("cancel").elements.id.addEventListener("change", updateCancelRevision);
byId("record-kind").addEventListener("change", renderRecords);
document.querySelectorAll("[data-reset-editor]").forEach(control => control.addEventListener("click", () => {
  const form = formFor(control.dataset.resetEditor);
  form.reset(); form.elements.id.readOnly = false;
  if (control.dataset.resetEditor === "record") form.elements.kind.value = byId("record-kind").value;
  form.elements.id.focus();
}));
for (const route of Object.keys(previewVersions)) formFor(route).addEventListener("input", () => invalidatePreview(route));

// Keep only IDs and request digests across reloads, never private chat text.
async function chatSubmission(data) {
  const bytes = new TextEncoder().encode(JSON.stringify({ workId: data.workId || "", text: data.text,
    ...(data.delegateImageIds?.length?{delegateImageIds:data.delegateImageIds}:{}),
    ...(data.images?.length?{images:data.images.map(i=>i.sha256)}:{}) }));
  const digest = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), b => b.toString(16).padStart(2, "0")).join("");
  const key = "secretary-chat-submit:" + digest;
  const id = sessionStorage.getItem(key) || crypto.randomUUID();
  sessionStorage.setItem(key, id);
  data.requestId = id;
  return key;
}

const chatComposerForm = formFor("chat");
const chatComposer = chatComposerForm.elements.text;
const chatFileDrafts=new Map(), chatImages=attachFiles(chatComposerForm,chatComposer,{
  delegate:true, imageInput:byId("chat-image-input"), previews:byId("chat-attachments")
});
const workImages=attachFiles(formFor("work"),formFor("work").elements.body,{delegate:true});
const questionImages=attachFiles(formFor("question-preview"),formFor("question-preview").elements.rawAnswer);
const goalImages=attachFiles(formFor("goal-preview"),formFor("goal-preview").elements.selectedGoal);
const chatShortcutHint = node("span", "help", "Ctrl+Enter / ⌘+Enter 发送，Enter 换行");
chatShortcutHint.id = "chat-shortcut-hint";
chatComposer.insertAdjacentElement("afterend", chatShortcutHint);
chatComposer.setAttribute("aria-describedby", chatShortcutHint.id);
chatComposerForm.querySelector('[type="submit"]').setAttribute("aria-keyshortcuts", "Control+Enter Meta+Enter");
chatComposer.addEventListener("keydown", event => {
  if (event.key !== "Enter" || !(event.ctrlKey || event.metaKey) || event.altKey || event.isComposing || event.keyCode === 229 || event.repeat) return;
  event.preventDefault();
  if (chatComposerForm.getAttribute("aria-busy") !== "true" && !chatComposerForm.querySelector('[type="submit"]').disabled) chatComposerForm.requestSubmit();
});

document.querySelectorAll("form[data-route]").forEach(form => form.addEventListener("submit", async event => {
  event.preventDefault();
  if (form.getAttribute("aria-busy") === "true") return;
  const route = form.dataset.route;
  const data = Object.fromEntries(new FormData(form));
  const immediate = route === "schedule" && data.executionMode === "now";
  const submit = form.querySelector('[type="submit"]');
  if (submit.disabled) return;
  form.setAttribute("aria-busy", "true"); submit.disabled = true;
  const version = previewVersions[route];
  let chatSubmissionKey;
  const imagePicker = {chat:chatImages, work:workImages, "question-preview":questionImages}[route];
  const sentFiles = imagePicker ? [...imagePicker.files] : [];
  try {
    if (sentFiles.length) {
      const selection = await imagePicker.selection(sentFiles);
      data.images = selection.images;
      if (route === "work" || route === "chat") data.delegateImageIds = selection.delegateImageIds;
    }
    if(route==="goal-preview"&&goalImages.files.length){
      if(!data.selectedGoal.trim())data.selectedGoal="请根据所附图片整理目标。";
      const images=await goalImages.images();
      data.attachments=goalImages.files.map((f,n)=>({filename:f.name,size:f.size,
        sha256:images[n]?.sha256}));
      if(images.length!==data.attachments.length)throw new Error("同一张图片只需选择一次。");
    }
    if(route==="goal-submit"&&goalImages.files.length)data.files=await Promise.all(goalImages.files.map(wishAttachmentData));
    if (route === "chat") chatSubmissionKey = await chatSubmission(data);
    let requestRoute = route;
    if (route === "schedule") {
      if (immediate) {
        requestRoute = "run-work";
        data.id = data.workId;
        delete data.workId;
        delete data.dueMs;
      }
      delete data.executionMode;
    }
    if ("revision" in data) data.revision = Number(data.revision);
    if ("requestVersion" in data) data.requestVersion = Number(data.requestVersion);
    if ("expiresAt" in data) { if (data.expiresAt) data.expiresAt = new Date(data.expiresAt).getTime(); else delete data.expiresAt; }
    if ("dueMs" in data) { data.dueMs = new Date(data.dueMs).getTime(); data.timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone; }
    if (route === "policy") { data.confirmed = data.confirmed === "on"; if (data.deny.trim()) data.deny = parseInput(data.deny, "禁止范围"); else delete data.deny; }
    if (route === "record") data.data = parseInput(data.data, "私人内容");
    if (route === "settings") {
      const levels = secretaryModelEfforts[data.model];
      if (levels && data.effort && !["none", ...levels].includes(data.effort)) throw new Error("当前强度未被目录确认，请选择默认值或目录支持的强度。");
      if (data.authMode === "chatgpt") data.apiProtocol = "responses";
      data.roots = data.roots.split(/\r?\n/).map(value => value.trim()).filter(Boolean);
      if (knowledgeSettingsDirty) data.knowledgeEnabled = !!form.elements.knowledgeEnabled?.checked;
      else { delete data.knowledgeEnabled; delete data.knowledgeBaseUrl; delete data.knowledgeToken; }
      if (data.command.trim()) data.command = parseInput(data.command, "模型程序参数"); else delete data.command;
    }
    const { result, refreshed } = await post(requestRoute, data);
    if (chatSubmissionKey && result.state !== "UNKNOWN") sessionStorage.removeItem(chatSubmissionKey);
    if (route === "settings") {
      settingsLoaded = false;
      knowledgeSettingsDirty = false;
      form.elements.key.value = "";
      if (form.elements.knowledgeToken) form.elements.knowledgeToken.value = "";
      renderAssistant();
    }
    const current = applyResult(route, result, version);
    updateSavedEditor(route, data, refreshed);
    if (route === "login") form.reset();
    if (route === "work") workImages.set(workImages.files.filter(file => !sentFiles.includes(file)));
    if (route === "chat" && result.state !== "UNKNOWN") {
      if (chatDrafts.get(data.workId || "") === data.text) chatDrafts.delete(data.workId || "");
      const source = data.workId || "";
      if (form.elements.workId.value === source) {
        chatImages.set(chatImages.files.filter(file => !sentFiles.includes(file)));
        chatFileDrafts.delete(source);
        if (form.elements.text.value === data.text) form.elements.text.value = "";
        if (result.workId) {
          chatDrafts.set(result.workId, form.elements.text.value);
          chatDraftWork = result.workId;
          form.elements.workId.value = result.workId;
        }
        renderChat();
      } else if (chatFileDrafts.has(source)) {
        chatFileDrafts.set(source, chatFileDrafts.get(source).filter(file => !sentFiles.includes(file)));
      }
    }
    let message = route === "login" ? "个人服务已接受配对。" : (refreshed ? "操作已记录，状态已更新。" : "操作已返回结果。");
    if (route === "schedule" && result.report) message = result.report.message;
    if (immediate && result.state === "SCHEDULED") message = "已提交马上执行；自动处理暂停时，请先恢复自动处理。当前对话仍可使用。";
    if (route === "chat") message = ["UNKNOWN", "FAILED"].includes(result.state) ? result.reply : "请求已记录，回复会自动显示；重发的原请求未重复排队。";
    if (route === "work") message = "工作已保存，并已选入安排列表。";
    if (route === "settings") message = "设置已保存，可以直接聊天或安排工作。";
    if (route === "question-preview" || route === "goal-preview") message = current ? "本地预览已生成，请核对精确内容后确认提交。" : "内容已变化，请重新生成本地预览。";
    if (route === "goal-submit" || route === "goal-receipt") message = "目标提案：" + (stateLabels[result.state]?.[0] || result.state || "待核对") + "。" + (result.note || "保存到许愿池，不会启动任务。");
    if (!refreshed) message += " 服务已返回结果，但状态读取失败。请先刷新状态、核对原回执，避免重复提交。";
    feedback(message, !refreshed || !current || route === "schedule" && result.state !== "SCHEDULED" ? "warn" : "ok", byId("personal-app").hidden);
  } catch (error) {
    if (chatSubmissionKey && error.httpStatus >= 400 && error.httpStatus < 500) sessionStorage.removeItem(chatSubmissionKey);
    if (chatSubmissionKey && !error.httpStatus) {
      feedback("消息提交结果尚未确认。可在此页面重发相同内容，系统将使用原提交标识核对，避免重复执行。" + errorMessage(error), "warn");
      return;
    }
    feedback(errorMessage(error), "error", route === "login" || byId("personal-app").hidden);
  } finally {
    form.removeAttribute("aria-busy");
    submit.disabled = submit.hasAttribute("data-projection-submit") && !form.elements.projectionJson.value;
  }
}));

for (const [id, enabled] of [["enable", true], ["pause", false]]) byId(id).addEventListener("click", async () => {
  byId("enable").disabled = true; byId("pause").disabled = true;
  try {
    const { refreshed } = await post("assistant/control", { paused: !enabled });
    feedback(refreshed ? (enabled ? "已恢复自动处理，安排会按原规则处理。" : "已暂停后续自动启动；当前处理、对话和已委派任务的状态查看继续。") : "状态读取失败，请刷新查看秘书状态。", refreshed ? "ok" : "warn", byId("personal-app").hidden);
  } catch (error) { feedback(errorMessage(error), "error"); }
  finally { byId("enable").disabled = false; byId("pause").disabled = false; }
});
byId("show-advanced").addEventListener("click", event => {
  const show = event.currentTarget.getAttribute("aria-expanded") !== "true";
  event.currentTarget.setAttribute("aria-expanded", String(show));
  for (const element of document.querySelectorAll("[data-advanced]")) element.hidden = !show;
  event.currentTarget.textContent = show ? "隐藏高级功能" : "显示高级功能";
});
byId("check-model").addEventListener("click", async event => {
  const button = event.currentTarget;
  button.disabled = true;
  feedback("正在检查模型连接，请稍候……");
  try {
    await post("settings/check", {});
    feedback("已保存的模型配置连接正常；表单中尚未保存的修改没有参与检查。", "ok");
  } catch (error) { feedback(errorMessage(error), "error"); }
  finally { button.disabled = false; }
});
byId("check-model").textContent = "检查已保存的模型配置";
byId("model-service").addEventListener("change", event => {
  const form = formFor("settings");
  const service = event.target.value;
  form.elements.provider.value = service === "codex" ? "codex-app-server" : service === "command" ? "command"
    : "openai-agents";
  form.elements.authMode.value = service === "chatgpt" ? "chatgpt" : ["openai", "deepseek", "responses"].includes(service) ? "api-key" : "";
  form.elements.apiProtocol.value = "responses";
  form.elements.credentialSource.value = "";
  form.elements.endpoint.value = service === "deepseek" ? "https://api.deepseek.com" : service === "openai" ? "https://api.openai.com/v1" : "";
  form.elements.model.value = "";
  form.elements.key.value = "";
  form.elements.effort.value = "";
  const select = form.elements.connectionId;
  select.value = ""; select.dataset.savedId = ""; delete select.dataset.signature;
  renderSecretaryModels();
  scheduleModelCatalog();
});
formFor("settings").elements.connectionId.addEventListener("change", event => {
  event.target.dataset.savedId = event.target.value;
  const connection = (snapshot.assistant.models.connections || []).find(item => item.id === event.target.value);
  if (connection?.kind === "api-key" && connection.baseUrl) formFor("settings").elements.endpoint.value = connection.baseUrl;
  renderSecretaryModels();
  scheduleModelCatalog();
});
for (const name of ["endpoint", "key"]) {
  formFor("settings").elements[name].addEventListener("input", () => {
    ++modelCatalogGeneration;
    clearTimeout(modelCatalogTimer);
    byId("available-models").replaceChildren();
    byId("model-catalog-choice").replaceChildren(new Option("获取列表后选择，也可直接输入", ""));
    byId("model-catalog-choice").disabled = true;
    secretaryModelEfforts = {};
    renderSecretaryEfforts();
    if (name === "endpoint") renderSecretaryModels();
  });
  formFor("settings").elements[name].addEventListener("change", scheduleModelCatalog);
}
byId("model-catalog-refresh").addEventListener("click", scheduleModelCatalog);
byId("model-catalog-choice").addEventListener("change", event => {
  if (event.target.value) formFor("settings").elements.model.value = event.target.value;
  renderSecretaryEfforts();
});
formFor("settings").elements.model.addEventListener("input", renderSecretaryEfforts);
formFor("settings").elements.effort.addEventListener("change", renderSecretaryEfforts);
formFor("settings").elements.credentialSource.addEventListener("change", () => {
  const form = formFor("settings");
  form.elements.connectionId.value = "";
  form.elements.connectionId.dataset.savedId = "";
  form.elements.key.value = "";
  renderSecretaryModels();
  scheduleModelCatalog();
});
byId("model-login").addEventListener("click", async () => {
  if (modelLoginBusy) return;
  modelLoginBusy = true;
  const popup = window.open("about:blank", "_blank");
  if (popup) popup.opener = null;
  renderSecretaryModels();
  try {
    const { result } = await post("model/login", {});
    const url = new URL(result.authorizationUrl);
    if (url.origin !== "https://auth.openai.com" || url.pathname !== "/api/accounts/authorize") throw new Error("登录地址来源无效。");
    modelAuthorizationUrl = url.href;
    if (popup) popup.location.replace(url.href);
    else {
      const link = node("a", "", "打开 ChatGPT 登录页"); link.href = url.href; link.target = "_blank"; link.rel = "noopener noreferrer";
      byId("model-connection-status").append(document.createTextNode(" 浏览器拦截了窗口，请点击："), link);
    }
    feedback(result.note);
  } catch (error) { if (popup) popup.close(); feedback(errorMessage(error), "error"); }
  finally { modelLoginBusy = false; renderSecretaryModels(); }
});
byId("model-login-cancel").addEventListener("click", () => assistantOperation("model/cancel", {}, "原登录已取消。"));
byId("model-disconnect").addEventListener("click", async () => {
  const identity = formFor("settings").elements.connectionId.value;
  const connection = snapshot.assistant.models.connections.find(item => item.id === identity);
  if (!connection) return;
  await assistantOperation("model/disconnect", { id: identity, version: connection.version }, "本机连接已停用；需要时请重新登录。远端授权撤销尚未确认。");
});
byId("model-import").addEventListener("click", async () => {
  try {
    const registration = JSON.parse(byId("model-import-metadata").value);
    const { result } = await post("model/import", { registration });
    byId("model-import-metadata").value = "";
    feedback(result.note);
  } catch (error) { feedback(errorMessage(error), "error"); }
});
byId("enable-platform").addEventListener("click", () => assistantOperation("enable", { enabled: true }, "已连接当前已授权的专业平台；日常助理设置不受影响。"));
byId("refresh").addEventListener("click", async () => {
  byId("refresh").disabled = true;
  try { await refresh(); feedback("已读取最新私人状态。"); }
  catch (error) { feedback(errorMessage(error), "error", byId("personal-app").hidden); }
  finally { byId("refresh").disabled = false; }
});
byId("close-work-detail").addEventListener("click", () => byId("work-detail").close());
byId("work-detail").addEventListener("close", () => {
  displayedWork = null;
  byId("work-detail-content").replaceChildren();
  if (snapshot) render();
});
byId("update-work-detail").addEventListener("click", async () => {
  const id = displayedWork?.id;
  if (!id) return;
  byId("update-work-detail").disabled = true;
  try { await refresh(); if (byId("work-detail").open && displayedWork?.id === id) showWorkDetails(id); }
  catch (error) { byId("work-detail-note").textContent = "更新失败，保留当前详情。" + errorMessage(error); }
  finally { byId("update-work-detail").disabled = false; }
});
window.addEventListener("hashchange", () => switchView(location.hash.slice(1)));
let pollingState = false;
setInterval(async () => {
  if (!csrf || document.hidden || pollingState) return;
  pollingState = true;
  try { await refresh(); void refreshSecretaryInbox(); }
  catch (error) { feedback(errorMessage(error), "warn", byId("personal-app").hidden); }
  finally { pollingState = false; }
}, 5000);
switchView(location.hash.slice(1));
refresh().catch(error => {
  if (!error.message.includes("个人会话已失效")) feedback(errorMessage(error), "error", true);
});

window.addEventListener("aiw:locale-changed", () => { if (snapshot) render(); });

// Report a missing/failed language runtime separately: ordinary refresh feedback
// must not hide this error, and a select must not pretend a switch succeeded.
function updateLocaleAvailability() {
  const selector = byId("console-locale"), status = byId("locale-status");
  if (!selector || !status) return;
  const ready = window.aiwI18n?.ready === true;
  selector.disabled = !ready;
  status.hidden = ready;
  status.textContent = ready ? "" : window.aiwI18n
    ? "语言组件初始化失败。Language initialization failed."
    : "语言脚本未加载，请重启个人服务。Language script missing; restart the personal service.";
  status.dataset.i18nSkip = "";
}
window.addEventListener("aiw:i18n-ready", updateLocaleAvailability);
updateLocaleAvailability();
