"use strict";

const PAGE_SIZE = 20;
const META_FIELDS = ["artist", "title", "user", "embedded_at", "source", "output"];
const EDIT_IDS = {
  artist: "edit-artist",
  title: "edit-title",
  user: "edit-user",
  embedded_at: "edit-time",
  source: "edit-source",
  output: "edit-output",
};
const FIELD_LABELS = {
  artist: "艺术家",
  title: "曲名",
  user: "用户",
  embedded_at: "嵌入时间",
  source: "源文件",
  output: "水印文件",
  new_message: "新消息",
  new_key_id: "新密钥标识",
};
const AI_FIELDS = {
  base_url: "ai-base",
  model: "ai-model",
  api_key: "ai-key",
};
const DEFAULT_EMPTY = "还没有作品。";

const state = {
  record: null,
  recordBase: null,
  conflictRecord: null,
  proposal: null,
  keys: [],
  paths: { input: "", output: "" },
  embedding: false,
  saving: false,
  rebinding: false,
  detecting: false,
  aiRunning: false,
  aiSaving: false,
  aiSettingsBase: null,
  library: {
    query: "",
    offset: 0,
    total: 0,
    exact: false,
    emptyAction: "",
    scroll: 0,
    stale: true,
    timer: null,
    requestSeq: 0,
    controller: null,
  },
  recordLoadSeq: 0,
  recordController: null,
};

let discardRequest = null;

function byId(id) {
  return document.getElementById(id);
}

function value(id) {
  return byId(id).value;
}

function setValue(id, next) {
  byId(id).value = next ?? "";
}

function setText(id, next) {
  byId(id).textContent = next ?? "";
}

function clearNotice(id) {
  byId(id).textContent = "";
}

function report(id, error) {
  byId(id).textContent = error?.message || String(error);
}

async function api(method, path, body, options = {}) {
  const init = { method, signal: options.signal };
  if (body !== undefined) {
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    if (error.name === "AbortError") {
      throw error;
    }
    const wrapped = new Error("网络请求失败，请确认本地服务仍在运行。");
    wrapped.cause = error;
    throw wrapped;
  }
  const raw = await response.text();
  let payload = {};
  if (raw) {
    try {
      payload = JSON.parse(raw);
    } catch {
      if (response.ok) {
        throw new Error("接口返回了无法解析的数据");
      }
    }
  }
  if (!response.ok) {
    const error = new Error(payload.error || `请求失败（${response.status}）`);
    error.status = response.status;
    error.payload = payload;
    throw error;
  }
  return payload;
}

function recordMetadata(record) {
  return Object.fromEntries(
    META_FIELDS.map((field) => [field, String(record?.[field] ?? "")])
  );
}

function formMetadata() {
  return Object.fromEntries(
    META_FIELDS.map((field) => [field, value(EDIT_IDS[field])])
  );
}

function isDirty() {
  if (!state.record || !state.recordBase) {
    return false;
  }
  const form = formMetadata();
  return META_FIELDS.some((field) => form[field] !== state.recordBase[field]);
}

function refreshDirty() {
  const dirty = isDirty();
  const save = byId("save");
  save.disabled = !dirty || state.saving || state.rebinding;
  save.textContent = state.saving ? "保存中…" : "保存修改";
  return dirty;
}

function confirmDiscard() {
  if (!isDirty()) {
    return Promise.resolve(true);
  }
  if (discardRequest) {
    return discardRequest.promise;
  }
  let resolve;
  const promise = new Promise((done) => {
    resolve = done;
  });
  discardRequest = { promise, resolve };
  const dialog = byId("confirm-dialog");
  dialog.showModal();
  requestAnimationFrame(() => byId("confirm-cancel").focus());
  return promise;
}

function finishDiscard(confirmed) {
  const request = discardRequest;
  discardRequest = null;
  const dialog = byId("confirm-dialog");
  if (dialog.open) {
    dialog.close();
  }
  if (request) {
    request.resolve(confirmed);
  }
}

function setForm(record) {
  for (const field of META_FIELDS) {
    setValue(EDIT_IDS[field], record?.[field] ?? "");
  }
}

function setSaveStatus(text, tone = "") {
  const status = byId("save-status");
  status.textContent = text;
  status.classList.remove("is-success", "is-error", "is-neutral");
  if (tone) {
    status.classList.add(`is-${tone}`);
  }
}

function setFileStatus(record) {
  const target = byId("detail-file-status");
  target.replaceChildren(
    statusPill(record.key_exists ? "密钥可用" : "密钥缺失", Boolean(record.key_exists)),
    statusPill(
      record.source_exists ? "源文件可用" : "源文件缺失",
      Boolean(record.source_exists)
    ),
    statusPill(
      record.output_exists ? "水印文件可用" : "水印文件缺失",
      Boolean(record.output_exists)
    )
  );
}

function setIdentity(record) {
  setText("detail-message", record.message);
  setText("detail-key", record.key_id);
  setText("detail-version", `v${record.version}`);
}

async function copyMessage() {
  const text = byId("detail-message").textContent;
  if (!text) {
    return;
  }
  const button = byId("copy-message");
  try {
    await navigator.clipboard.writeText(text);
    button.textContent = "已复制";
    setSaveStatus("128 位消息已复制。", "success");
  } catch {
    setSaveStatus("复制失败，请手动选择消息文本。", "error");
  } finally {
    setTimeout(() => {
      button.textContent = "复制";
    }, 1500);
  }
}

function statusPill(text, ok, label = "") {
  const pill = document.createElement("span");
  pill.className = `status-pill ${ok ? "status-ok" : "status-bad"}`;
  if (label) {
    pill.setAttribute("aria-label", label);
  }
  const icon = document.createElement("i");
  icon.className = `ti ${ok ? "ti-circle-check" : "ti-alert-circle"}`;
  icon.setAttribute("aria-hidden", "true");
  pill.append(icon, document.createTextNode(text));
  return pill;
}

function formatDate(iso) {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) {
    return iso || "时间未知";
  }
  const pad = (number) => String(number).padStart(2, "0");
  const date = parsed.getFullYear() === new Date().getFullYear()
    ? `${pad(parsed.getMonth() + 1)}-${pad(parsed.getDate())}`
    : `${parsed.getFullYear()}-${pad(parsed.getMonth() + 1)}-${pad(parsed.getDate())}`;
  return `${date} ` +
    `${pad(parsed.getHours())}:${pad(parsed.getMinutes())}`;
}

function fullDate(iso) {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) {
    return iso || "时间未知";
  }
  const pad = (number) => String(number).padStart(2, "0");
  return [
    parsed.getFullYear(),
    pad(parsed.getMonth() + 1),
    pad(parsed.getDate()),
  ].join("-") + ` ${pad(parsed.getHours())}:${pad(parsed.getMinutes())}`;
}

function formatClock(date) {
  const pad = (number) => String(number).padStart(2, "0");
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

function recordTitle(record) {
  return String(record.title || "").trim() || "未命名作品";
}

function recordByline(record) {
  return [record.artist, record.user]
    .map((part) => String(part || "").trim())
    .filter(Boolean)
    .join(" · ");
}

function recordNames(record) {
  return [recordTitle(record), record.artist, record.user].filter(Boolean).join(" / ");
}

function recordAvailability(record) {
  const parts = [
    {
      ok: Boolean(record.key_exists),
      good: "密钥可用",
      missing: "密钥缺失",
    },
    {
      ok: Boolean(record.source_exists),
      good: "源文件可用",
      missing: "源文件缺失",
    },
    {
      ok: Boolean(record.output_exists),
      good: "水印文件可用",
      missing: "水印缺失",
    },
  ];
  const missing = parts.filter((part) => !part.ok);
  const detail = parts
    .map((part) => (part.ok ? part.good : part.missing))
    .join("，");
  if (missing.length === 0) {
    return { ok: true, text: "文件齐全", detail };
  }
  if (missing.length === 1) {
    return { ok: false, text: missing[0].missing, detail };
  }
  return { ok: false, text: `缺少 ${missing.length} 项`, detail };
}

function showView(name) {
  for (const id of ["view-home", "view-record", "view-write", "view-detect"]) {
    byId(id).hidden = id !== name;
  }
}

function rememberLibraryScroll() {
  if (!byId("view-home").hidden) {
    state.library.scroll = window.scrollY;
  }
}

function restoreLibraryScroll() {
  requestAnimationFrame(() => {
    window.scrollTo(0, state.library.scroll);
  });
}

function captureLibraryPositionIfHome() {
  if (!byId("view-home").hidden) {
    rememberLibraryScroll();
  }
}

function clearRecordState() {
  state.recordLoadSeq += 1;
  state.recordController?.abort();
  state.recordController = null;
  state.record = null;
  state.recordBase = null;
  state.conflictRecord = null;
  byId("record-content").hidden = true;
  byId("record-loading").hidden = true;
  clearNotice("record-notice");
  setSaveStatus("");
  byId("record-conflict-reload").hidden = true;
}

async function returnToLibrary() {
  if (!(await confirmDiscard())) {
    return;
  }
  const needsRefresh = state.library.stale;
  clearRecordState();
  showView("view-home");
  if (needsRefresh) {
    await loadRecords();
  }
  restoreLibraryScroll();
}

function setLibraryBusy(busy) {
  const list = byId("records");
  list.setAttribute("aria-busy", busy ? "true" : "false");
  list.classList.toggle("is-loading", busy);
  byId("records-loading").hidden = !busy;
  if (busy) {
    byId("records-empty").hidden = true;
    byId("records-retry").hidden = true;
    byId("records-total").textContent = "读取中…";
  }
  updatePagination(busy);
}

function updatePagination(busy = false) {
  const library = state.library;
  const pagination = byId("pagination");
  if (library.total <= PAGE_SIZE) {
    pagination.hidden = true;
    return;
  }
  pagination.hidden = false;
  const start = Math.min(library.total, library.offset + 1);
  const end = Math.min(library.total, library.offset + PAGE_SIZE);
  const range = start === end ? `第 ${start} 条` : `第 ${start}–${end} 条`;
  byId("page-label").textContent =
    `${range}，共 ${library.total} 条`;
  byId("page-prev").disabled = busy || library.offset <= 0;
  byId("page-next").disabled =
    busy || library.offset + PAGE_SIZE >= library.total;
}

function renderRecords(payload) {
  const list = byId("records");
  const empty = byId("records-empty");
  list.replaceChildren();
  state.library.total = payload.total;
  state.library.exact = Boolean(payload.exact);
  byId("records-total").textContent = `共 ${payload.total} 条`;
  clearNotice("query-notice");
  byId("records-retry").hidden = true;

  if (payload.total === 0) {
    const hasQuery = Boolean(state.library.query.trim());
    byId("search-box").hidden = !hasQuery && !payload.exact;
    empty.hidden = false;
    const action = byId("empty-action");
    if (payload.exact) {
      byId("empty-text").textContent = "没有找到这条消息对应的记录。";
      action.textContent = "清除搜索";
      state.library.emptyAction = "clear";
    } else if (hasQuery) {
      byId("empty-text").textContent = "没有匹配的作品。";
      action.textContent = "清除搜索";
      state.library.emptyAction = "clear";
    } else {
      byId("empty-text").textContent = DEFAULT_EMPTY;
      action.textContent = "写入第一件作品";
      state.library.emptyAction = "write";
    }
    action.hidden = false;
    updatePagination();
    return;
  }

  byId("search-box").hidden = false;
  empty.hidden = true;
  const fragment = document.createDocumentFragment();
  for (const record of payload.records) {
    fragment.append(recordRow(record, Boolean(payload.exact)));
  }
  list.append(fragment);
  updatePagination();
}

function recordRow(record, exact) {
  const item = document.createElement("article");
  item.className = "record-item";
  if (exact) {
    item.classList.add("is-exact");
  }
  item.setAttribute("role", "listitem");

  const copy = document.createElement("div");
  copy.className = "record-copy";
  const head = document.createElement("div");
  head.className = "record-head";
  const name = document.createElement("p");
  name.className = "record-name";
  name.textContent = recordTitle(record);
  head.append(name);

  const meta = document.createElement("p");
  meta.className = "record-meta";
  const availability = recordAvailability(record);
  const message = document.createElement("span");
  message.className = "record-message mono";
  message.title = record.message;
  if (exact) {
    const marked = document.createElement("mark");
    marked.textContent = record.message;
    message.append(marked);
  } else {
    message.textContent =
      `${record.message.slice(0, 8)}…${record.message.slice(-4)}`;
    message.title = record.message;
  }
  meta.append(
    statusPill(availability.text, availability.ok, availability.detail),
    metaSeparator(),
    message,
    metaSeparator(),
    timeSpan(record.embedded_at),
    metaSeparator(),
    textSpan(`密钥 ${record.key_id}`)
  );
  copy.append(head);
  const byline = recordByline(record);
  if (byline) {
    const bylineNode = document.createElement("p");
    bylineNode.className = "record-byline";
    bylineNode.textContent = byline;
    copy.append(bylineNode);
  }
  copy.append(meta);

  const open = document.createElement("button");
  open.type = "button";
  open.className = "record-open";
  open.textContent = "查看";
  open.setAttribute(
    "aria-label",
    `查看 ${recordNames(record)}，消息 ${record.message}，${availability.detail}`
  );
  open.addEventListener("click", () => {
    openRecord(record.message).catch((error) => report("query-notice", error));
  });

  item.append(copy, open);
  return item;
}

function textSpan(text) {
  const span = document.createElement("span");
  span.textContent = text;
  return span;
}

function timeSpan(iso) {
  const span = textSpan(formatDate(iso));
  span.title = fullDate(iso);
  return span;
}

function metaSeparator() {
  const span = document.createElement("span");
  span.textContent = "·";
  span.setAttribute("aria-hidden", "true");
  return span;
}

function renderLibraryError(error) {
  state.library.stale = true;
  state.library.total = 0;
  byId("records").replaceChildren();
  byId("records-total").textContent = "读取失败";
  byId("records-empty").hidden = true;
  byId("pagination").hidden = true;
  byId("records-retry").hidden = false;
  byId("query-notice").textContent = error?.message || "作品库读取失败";
}

async function loadRecords({ restoreScroll = false } = {}) {
  const sequence = ++state.library.requestSeq;
  state.library.controller?.abort();
  const controller = new AbortController();
  state.library.controller = controller;
  setLibraryBusy(true);
  clearNotice("query-notice");

  try {
    const params = new URLSearchParams({
      q: state.library.query,
      limit: String(PAGE_SIZE),
      offset: String(state.library.offset),
    });
    const payload = await api("GET", `/api/records?${params}`, undefined, {
      signal: controller.signal,
    });
    if (sequence !== state.library.requestSeq) {
      return;
    }
    if (payload.total > 0 && state.library.offset >= payload.total) {
      state.library.offset =
        Math.max(0, Math.floor((payload.total - 1) / PAGE_SIZE) * PAGE_SIZE);
      return loadRecords({ restoreScroll });
    }
    state.library.stale = false;
    renderRecords(payload);
  } catch (error) {
    if (error.name === "AbortError" || sequence !== state.library.requestSeq) {
      return;
    }
    renderLibraryError(error);
  } finally {
    if (sequence === state.library.requestSeq) {
      setLibraryBusy(false);
      if (restoreScroll) {
        restoreLibraryScroll();
      }
    }
  }
}

function scheduleSearch() {
  state.library.query = value("library-search");
  state.library.offset = 0;
  clearTimeout(state.library.timer);
  state.library.requestSeq += 1;
  state.library.controller?.abort();
  state.library.timer = setTimeout(() => {
    loadRecords();
  }, 250);
}

async function changePage(delta) {
  const next = state.library.offset + delta * PAGE_SIZE;
  if (next < 0 || next >= state.library.total) {
    return;
  }
  state.library.offset = next;
  await loadRecords();
  byId("library-heading").scrollIntoView({ block: "start" });
}

async function openRecord(message) {
  if (!(await confirmDiscard())) {
    return;
  }
  rememberLibraryScroll();
  state.recordLoadSeq += 1;
  const sequence = state.recordLoadSeq;
  state.recordController?.abort();
  const controller = new AbortController();
  state.recordController = controller;
  state.record = null;
  state.recordBase = null;
  state.conflictRecord = null;
  showView("view-record");
  window.scrollTo(0, 0);
  byId("record-content").hidden = true;
  byId("record-loading").hidden = false;
  byId("record-conflict-reload").hidden = true;
  clearNotice("record-notice");
  setSaveStatus("");

  try {
    const payload = await api(
      "GET",
      `/api/records/${encodeURIComponent(message)}`,
      undefined,
      { signal: controller.signal }
    );
    if (sequence !== state.recordLoadSeq) {
      return;
    }
    displayRecord(payload.record, { focus: true });
  } catch (error) {
    if (error.name === "AbortError" || sequence !== state.recordLoadSeq) {
      return;
    }
    report("record-notice", error);
  } finally {
    if (sequence === state.recordLoadSeq) {
      byId("record-loading").hidden = true;
      state.recordController = null;
    }
  }
}

function displayRecord(record, { resetForm = true, focus = false } = {}) {
  state.record = record;
  state.recordBase = recordMetadata(record);
  state.conflictRecord = null;
  if (resetForm) {
    setForm(record);
  }
  setIdentity(record);
  setFileStatus(record);
  byId("missing-key-action").hidden = Boolean(record.key_exists);
  byId("record-content").hidden = false;
  byId("record-loading").hidden = true;
  byId("record-conflict-reload").hidden = true;
  clearNotice("record-notice");
  setSaveStatus("");
  refreshDirty();
  if (focus) {
    requestAnimationFrame(() => {
      byId("record-heading").focus({ preventScroll: true });
    });
  }
}

async function saveRecord() {
  if (!state.record || state.saving) {
    return;
  }
  if (!isDirty()) {
    setSaveStatus("没有需要保存的修改。", "neutral");
    return;
  }
  const changes = formMetadata();
  if (!changes.embedded_at.trim()) {
    setSaveStatus("嵌入时间不能为空。", "error");
    byId("edit-time").focus();
    return;
  }

  state.saving = true;
  refreshDirty();
  setSaveStatus("正在保存…", "neutral");
  try {
    const payload = await api(
      "PATCH",
      `/api/records/${encodeURIComponent(state.record.message)}`,
      { changes, version: state.record.version }
    );
    state.saving = false;
    displayRecord(payload.record, { resetForm: true });
    setSaveStatus(`已保存 ${formatClock(new Date())}`, "success");
    state.library.stale = true;
  } catch (error) {
    if (error.status === 409 && error.payload?.record) {
      state.conflictRecord = error.payload.record;
      byId("record-conflict-reload").hidden = false;
      setSaveStatus(error.message, "error");
      state.library.stale = true;
    } else {
      setSaveStatus(error.message, "error");
    }
  } finally {
    state.saving = false;
    refreshDirty();
  }
}

async function loadLatestRecord() {
  if (!state.record) {
    return;
  }
  try {
    const payload = await api(
      "GET",
      `/api/records/${encodeURIComponent(state.record.message)}`
    );
    displayRecord(payload.record, { resetForm: true });
    setSaveStatus("已载入最新记录。", "neutral");
    state.library.stale = true;
  } catch (error) {
    setSaveStatus(error.message, "error");
  }
}

function populateRebindKeySelect(selected) {
  const select = byId("rebind-key");
  const ids = [...state.keys];
  if (selected && !ids.includes(selected)) {
    ids.unshift(selected);
  }
  select.replaceChildren();
  if (ids.length === 0) {
    const option = document.createElement("option");
    option.value = "";
    option.textContent = "还没有密钥";
    select.append(option);
    return;
  }
  for (const keyId of ids) {
    const option = document.createElement("option");
    option.value = keyId;
    option.textContent =
      selected === keyId && !state.keys.includes(keyId)
        ? `${keyId}（文件缺失）`
        : keyId;
    select.append(option);
  }
  select.value = ids.includes(selected) ? selected : ids[0];
}

function openRebindDialog(prefill = {}) {
  if (!state.record) {
    return;
  }
  setValue("rebind-message", prefill.new_message ?? state.record.message);
  populateRebindKeySelect(prefill.new_key_id ?? state.record.key_id);
  clearNotice("rebind-notice");
  const confirm = byId("rebind-confirm");
  confirm.disabled = false;
  confirm.textContent = "确认重新绑定";
  const dialog = byId("rebind-dialog");
  if (!dialog.open) {
    dialog.showModal();
  }
  requestAnimationFrame(() => {
    byId("rebind-message").focus();
    byId("rebind-message").select();
  });
}

function closeRebindDialog() {
  const dialog = byId("rebind-dialog");
  if (dialog.open) {
    dialog.close();
  }
  clearNotice("rebind-notice");
}

async function confirmRebind() {
  if (!state.record || state.rebinding) {
    return;
  }
  const newMessage = value("rebind-message").trim().toLowerCase();
  const newKey = value("rebind-key");
  const body = { version: state.record.version, confirmed: true };
  let changed = false;

  if (newMessage !== state.record.message) {
    if (!/^[0-9a-f]{32}$/.test(newMessage)) {
      byId("rebind-notice").textContent = "消息必须是 32 位十六进制。";
      byId("rebind-message").focus();
      return;
    }
    body.new_message = newMessage;
    changed = true;
  }
  if (newKey !== state.record.key_id) {
    if (!newKey) {
      byId("rebind-notice").textContent = "请选择新的密钥标识。";
      byId("rebind-key").focus();
      return;
    }
    body.new_key_id = newKey;
    changed = true;
  }
  if (!changed) {
    byId("rebind-notice").textContent = "请修改消息或密钥标识后再确认。";
    return;
  }

  state.rebinding = true;
  const button = byId("rebind-confirm");
  button.disabled = true;
  button.textContent = "正在重新绑定…";
  clearNotice("rebind-notice");
  try {
    const payload = await api(
      "POST",
      `/api/records/${encodeURIComponent(state.record.message)}/rebind`,
      body
    );
    closeRebindDialog();
    applyRebind(payload.record);
  } catch (error) {
    if (error.status === 409 && error.payload?.record) {
      state.conflictRecord = error.payload.record;
      closeRebindDialog();
      byId("record-conflict-reload").hidden = false;
      setSaveStatus(error.message, "error");
      state.library.stale = true;
    } else {
      byId("rebind-notice").textContent = error.message;
    }
  } finally {
    state.rebinding = false;
    button.disabled = false;
    button.textContent = "确认重新绑定";
    refreshDirty();
  }
}

function applyRebind(record) {
  const dirty = isDirty();
  const oldMessage = state.record?.message;
  state.record = record;
  state.recordBase = recordMetadata(record);
  state.conflictRecord = null;
  if (!dirty) {
    setForm(record);
  }
  setIdentity(record);
  setFileStatus(record);
  byId("missing-key-action").hidden = Boolean(record.key_exists);
  byId("record-conflict-reload").hidden = true;
  if (
    oldMessage &&
    state.library.query.trim().toLowerCase() === oldMessage.toLowerCase()
  ) {
    state.library.query = record.message;
    setValue("library-search", record.message);
  }
  state.library.stale = true;
  setSaveStatus("已重新绑定；已写入音频未改变。", "success");
  refreshDirty();
}

function setKeyOptions(select, selected) {
  const current = selected ?? select.value;
  const ids = [...state.keys];
  if (current && !ids.includes(current)) {
    ids.push(current);
  }
  select.replaceChildren();
  if (ids.length === 0) {
    const option = document.createElement("option");
    option.value = "";
    option.textContent = "还没有密钥";
    select.append(option);
    return;
  }
  for (const keyId of ids) {
    const option = document.createElement("option");
    option.value = keyId;
    option.textContent = keyId;
    select.append(option);
  }
  select.value = ids.includes(current) ? current : ids[0];
}

async function loadKeys() {
  const payload = await api("GET", "/api/keys");
  state.keys = Array.isArray(payload.keys) ? payload.keys : [];
  for (const select of document.querySelectorAll("select.key:not(#rebind-key)")) {
    setKeyOptions(select, select.value);
  }
}

async function loadPaths() {
  state.paths = await api("GET", "/api/paths");
}

async function loadSettings() {
  const config = await api("GET", "/api/ai");
  state.aiSettingsBase = {};
  for (const [field, id] of Object.entries(AI_FIELDS)) {
    const saved = String(config[field] ?? "");
    state.aiSettingsBase[field] = saved;
    setValue(id, saved);
  }
  setAiSettingsStatus("");
  refreshAiControls();
}

function currentAiSettings() {
  return Object.fromEntries(
    Object.entries(AI_FIELDS).map(([field, id]) => [field, value(id)])
  );
}

function aiSettingsDirty() {
  if (!state.aiSettingsBase) {
    return false;
  }
  const current = currentAiSettings();
  return Object.keys(AI_FIELDS).some(
    (field) => current[field] !== state.aiSettingsBase[field]
  );
}

function setAiSettingsStatus(text, tone = "") {
  const status = byId("ai-settings-status");
  status.textContent = text;
  status.classList.remove("is-success", "is-error");
  if (tone) {
    status.classList.add(`is-${tone}`);
  }
}

function refreshAiControls() {
  const run = byId("ai-run");
  run.disabled = state.aiRunning || aiSettingsDirty();
  run.textContent = state.aiRunning ? "执行中…" : "执行";
  const save = byId("ai-save");
  save.disabled = state.aiSaving || !aiSettingsDirty();
  save.textContent = state.aiSaving ? "保存中…" : "保存设置";
}

function toggleAi() {
  const body = byId("ai-body");
  const toggle = byId("ai-toggle");
  body.hidden = !body.hidden;
  toggle.setAttribute("aria-expanded", String(!body.hidden));
}

function toggleSettings() {
  const panel = byId("ai-config");
  const toggle = byId("ai-settings");
  panel.hidden = !panel.hidden;
  toggle.setAttribute("aria-expanded", String(!panel.hidden));
  if (!panel.hidden) {
    requestAnimationFrame(() => {
      const active = document.activeElement;
      if (active === toggle || active === document.body || active === document.documentElement) {
        byId("ai-base").focus();
      }
    });
  }
}

async function saveAiSettings() {
  if (state.aiSaving) {
    return;
  }
  state.aiSaving = true;
  refreshAiControls();
  setAiSettingsStatus("");
  try {
    const saved = await api("POST", "/api/ai/settings", currentAiSettings());
    state.aiSettingsBase = {};
    for (const [field, id] of Object.entries(AI_FIELDS)) {
      const next = String(saved[field] ?? "");
      state.aiSettingsBase[field] = next;
      setValue(id, next);
    }
    setAiSettingsStatus("设置已保存。", "success");
  } catch (error) {
    setAiSettingsStatus(error.message, "error");
  } finally {
    state.aiSaving = false;
    refreshAiControls();
  }
}

async function embed() {
  if (state.embedding) {
    return;
  }
  state.embedding = true;
  clearNotice("write-notice");
  const button = byId("embed");
  button.disabled = true;
  button.textContent = "写入中…";
  const strength = value("write-strength");
  const body = {
    source: value("write-source"),
    output: value("write-output"),
    artist: value("write-artist"),
    title: value("write-title"),
    user: value("write-user"),
    key_id: value("write-key"),
  };
  if (strength !== "") {
    body.strength = strength;
  }
  try {
    const payload = await api("POST", "/api/embed", body);
    setValue("write-result", payload.record.message);
    byId("write-card").replaceChildren();
    state.library.query = "";
    state.library.offset = 0;
    state.library.scroll = 0;
    state.library.stale = true;
    setValue("library-search", "");
    showView("view-record");
    window.scrollTo(0, 0);
    displayRecord(payload.record, { focus: true });
  } catch (error) {
    report("write-notice", error);
  } finally {
    state.embedding = false;
    button.disabled = false;
    button.textContent = "写入";
  }
}

async function detectWork() {
  if (!state.record) {
    return;
  }
  const dirty = isDirty();
  if (dirty && !(await confirmDiscard())) {
    return;
  }
  if (dirty) {
    setForm(state.recordBase);
    refreshDirty();
  }
  if (!state.record.key_exists) {
    byId("record-notice").textContent =
      "这条记录的密钥文件缺失，无法检出。";
    byId("missing-key-action").hidden = false;
    return;
  }
  const output = state.record.output;
  if (!output) {
    byId("record-notice").textContent = "这条记录还没有水印文件。";
    return;
  }
  setKeyOptions(byId("detect-key"), state.record.key_id);
  setValue("detect-source", output);
  byId("detect-key").value = state.record.key_id;
  rememberLibraryScroll();
  showView("view-detect");
  window.scrollTo(0, 0);
  await detect();
}

async function detect() {
  if (state.detecting) {
    return;
  }
  state.detecting = true;
  const button = byId("detect-run");
  button.disabled = true;
  button.textContent = "检出中…";
  clearNotice("detect-notice");
  try {
    const payload = await api("POST", "/api/detect", {
      source: value("detect-source"),
      key_id: value("detect-key"),
    });
    const legend = byId("detect-legend");
    const patterns = Array.isArray(payload.patterns) ? payload.patterns : [];
    legend.hidden = patterns.length === 0;
    renderDetectResults(patterns);
  } catch (error) {
    report("detect-notice", error);
  } finally {
    state.detecting = false;
    button.disabled = false;
    button.textContent = "检出";
  }
}

function renderDetectResults(patterns) {
  const card = byId("detect-card");
  card.replaceChildren();
  if (patterns.length === 0) {
    const empty = document.createElement("p");
    empty.className = "empty-state detect-empty";
    empty.textContent = "没有检出任何可识别模式。请确认文件包含水印，并选用对应的密钥。";
    card.append(empty);
    return;
  }

  const hits = new Map();
  const misses = [];
  for (const pattern of patterns) {
    if (!pattern.hit) {
      misses.push(pattern);
      continue;
    }
    const key = String(pattern.bits || "");
    if (!hits.has(key)) {
      hits.set(key, []);
    }
    hits.get(key).push(pattern);
  }

  for (const group of hits.values()) {
    card.append(renderDetectHit(group));
  }
  if (misses.length > 0) {
    card.append(renderDetectMisses(misses));
  }
}

function renderDetectHit(patterns) {
  const first = patterns[0];
  const all = patterns.find((pattern) => pattern.type === "ALL");
  const metrics = all
    ? [
        ["整段同步分", all.quality],
        ["整段误差", all.error],
      ]
    : [
        ["最高同步分", strongestPattern(patterns).quality],
        ["模式条数", patterns.length],
      ];
  const group = detectGroup("hit");
  group.append(
    detectHead("命中", first.title?.trim() || "未命名作品", `${patterns.length} 条模式`)
  );

  const meta = [];
  if (first.key_id) {
    meta.push(`密钥 ${first.key_id}`);
  }
  if (first.artist?.trim()) {
    meta.push(`艺术家 ${first.artist.trim()}`);
  }
  if (first.user?.trim()) {
    meta.push(`用户 ${first.user.trim()}`);
  }
  if (first.embedded_at) {
    meta.push(`嵌入 ${first.embedded_at}`);
  }
  if (meta.length > 0) {
    group.append(detectMeta(meta.join(" · ")));
  }

  if (first.bits) {
    group.append(detectDetailLine("消息", first.bits));
  }
  group.append(detectMetrics(metrics));
  if (first.source) {
    group.append(detectDetailLine("源文件", first.source));
  }
  group.append(detectDetails(patterns, false));
  return group;
}

function renderDetectMisses(patterns) {
  const strongest = strongestPattern(patterns);
  const group = detectGroup("miss");
  group.append(detectHead("解码错误", "未能对应作品库记录", `${patterns.length} 条候选`));
  group.append(detectMeta("这些位串不在作品库中，按解码错误处理。"));
  group.append(
    detectMetrics([
      ["最高同步分", strongest.quality],
      ["对应误差", strongest.error],
    ])
  );
  group.append(detectDetails(patterns, true));
  return group;
}

function detectGroup(kind) {
  const group = document.createElement("article");
  group.className = `detect-group is-${kind}`;
  return group;
}

function detectHead(status, title, count) {
  const head = document.createElement("div");
  head.className = "detect-head";

  const badge = document.createElement("span");
  badge.className = `status-pill ${status === "命中" ? "hit" : "miss"}`;
  badge.textContent = status;

  const heading = document.createElement("h3");
  heading.className = "detect-title";
  heading.textContent = title;

  const total = document.createElement("span");
  total.className = "detect-count";
  total.textContent = count;

  head.append(badge, heading, total);
  return head;
}

function detectMeta(text) {
  const meta = document.createElement("p");
  meta.className = "detect-meta";
  meta.textContent = text;
  return meta;
}

function detectDetailLine(label, content) {
  const line = document.createElement("p");
  line.className = "detect-detail-line";
  const field = document.createElement("span");
  field.className = "detect-detail-label";
  field.textContent = label;
  const value = document.createElement("span");
  value.className = "detect-detail-value mono";
  value.textContent = content;
  line.append(field, value);
  return line;
}

function detectMetrics(items) {
  const row = document.createElement("div");
  row.className = "detect-metrics";
  for (const [label, value] of items) {
    const metric = document.createElement("span");
    metric.className = "detect-metric";
    const field = document.createElement("span");
    field.className = "detect-metric-label";
    field.textContent = label;
    const number = document.createElement("span");
    number.className = "detect-metric-value";
    number.textContent = detectValue(value);
    metric.append(field, number);
    row.append(metric);
  }
  return row;
}

function detectDetails(patterns, showBits) {
  const details = document.createElement("details");
  details.className = "detect-details";
  const summary = document.createElement("summary");
  summary.textContent = `查看 ${patterns.length} 条原始结果`;
  const list = document.createElement("ol");
  list.className = "detect-patterns";
  for (const pattern of sortDetectPatterns(patterns)) {
    list.append(detectPatternRow(pattern, showBits));
  }
  details.append(summary, list);
  return details;
}

function detectPatternRow(pattern, showBits) {
  const row = document.createElement("li");
  row.className = `detect-pattern ${pattern.hit ? "is-hit" : "is-miss"}`;

  const type = document.createElement("span");
  type.className = "detect-pattern-type";
  type.textContent = pattern.type || "—";
  row.append(type);

  if (showBits) {
    const bits = document.createElement("span");
    bits.className = "detect-pattern-bits mono";
    bits.textContent = pattern.bits || "—";
    row.append(bits);
  }

  const metrics = document.createElement("span");
  metrics.className = "detect-pattern-metrics";
  metrics.textContent =
    `同步分 ${detectValue(pattern.quality)} · 误差 ${detectValue(pattern.error)}`;
  row.append(metrics);

  if (!pattern.hit) {
    const status = document.createElement("span");
    status.className = "detect-pattern-status";
    status.textContent = pattern.status || "解码错误";
    row.append(status);
  }
  return row;
}

function sortDetectPatterns(patterns) {
  return [...patterns].sort((left, right) => {
    if (left.type === "ALL" && right.type !== "ALL") {
      return -1;
    }
    if (right.type === "ALL" && left.type !== "ALL") {
      return 1;
    }
    return 0;
  });
}

function strongestPattern(patterns) {
  return patterns.reduce((best, pattern) => {
    if (best === null) {
      return pattern;
    }
    const quality = Number(pattern.quality);
    const bestQuality = Number(best.quality);
    if (!Number.isFinite(quality)) {
      return best;
    }
    if (!Number.isFinite(bestQuality) || quality > bestQuality) {
      return pattern;
    }
    return best;
  }, null);
}

function detectValue(value) {
  return value === null || value === undefined || value === "" ? "—" : String(value);
}

async function browse(inputId, buttonId, kind, noticeId) {
  const button = byId(buttonId);
  clearNotice(noticeId);
  const body = { kind };
  const current = value(inputId);
  if (current) {
    body.initial = current;
  } else if (
    kind === "save" ||
    inputId === "detect-source" ||
    inputId === "edit-output"
  ) {
    body.initial = state.paths.output;
  } else {
    body.initial = state.paths.input;
  }
  button.disabled = true;
  try {
    const payload = await api("POST", "/api/browse", body);
    if (payload.path) {
      setValue(inputId, payload.path);
      if (META_FIELDS.some((field) => EDIT_IDS[field] === inputId)) {
        setSaveStatus("");
        refreshDirty();
      }
    }
  } finally {
    button.disabled = false;
  }
}

async function generateKey() {
  const button = byId("generate-key");
  if (button.disabled) {
    return;
  }
  clearNotice("write-notice");
  button.disabled = true;
  button.textContent = "生成中…";
  try {
    const created = await api("POST", "/api/keys", { key_id: value("new-key") });
    await loadKeys();
    if (!created.key_id) {
      return;
    }
    for (const select of document.querySelectorAll("select.key:not(#rebind-key)")) {
      if ([...select.options].some((option) => option.value === created.key_id)) {
        select.value = created.key_id;
      }
    }
  } catch (error) {
    report("write-notice", error);
  } finally {
    button.disabled = false;
    button.textContent = "生成";
  }
}

async function openToolView(name) {
  if (!(await confirmDiscard())) {
    return;
  }
  if (state.record) {
    setForm(state.recordBase);
    refreshDirty();
  }
  rememberLibraryScroll();
  showView(name);
  window.scrollTo(0, 0);
}

async function handleEmptyAction() {
  if (state.library.emptyAction === "write") {
    await openToolView("view-write");
    return;
  }
  state.library.query = "";
  state.library.offset = 0;
  setValue("library-search", "");
  await loadRecords();
  byId("library-search").focus();
}

async function createMissingKey() {
  const keyId = state.record?.key_id || "";
  await openToolView("view-write");
  if (keyId) {
    setValue("new-key", keyId);
    requestAnimationFrame(() => byId("new-key").focus());
  }
}

function setAiProposalNotice(text) {
  const notice = document.querySelector("[data-proposal-notice]");
  if (notice) {
    notice.textContent = text;
  }
}

function proposalValue(text) {
  return text === "" || text == null ? "（空）" : String(text);
}

function appendProposalRow(list, label, text, mono = false) {
  const row = document.createElement("li");
  const field = document.createElement("span");
  field.className = "proposal-field";
  field.textContent = label;
  const content = document.createElement("span");
  content.className = `proposal-value${mono ? " mono" : ""}`;
  content.textContent = proposalValue(text);
  row.append(field, content);
  list.append(row);
}

function renderProposal(proposal) {
  state.proposal = proposal;
  const card = byId("ai-card");
  card.replaceChildren();
  const changes = proposal.changes || {};
  const hasMetadata = Object.keys(changes).length > 0;
  const hasIdentity = Boolean(proposal.new_message || proposal.new_key_id);

  const title = document.createElement("p");
  title.className = "ai-proposal-title";
  title.textContent = "AI 修改草案";
  const target = document.createElement("p");
  target.className = "proposal-note mono";
  target.textContent = `记录 ${proposal.message}`;
  const note = document.createElement("p");
  note.className = "proposal-note";
  note.textContent = "只生成草案，不会自动保存。";

  const list = document.createElement("ul");
  list.className = "proposal-list";
  for (const field of META_FIELDS) {
    if (Object.prototype.hasOwnProperty.call(changes, field)) {
      appendProposalRow(list, FIELD_LABELS[field], changes[field], field === "embedded_at");
    }
  }
  if (proposal.new_message) {
    appendProposalRow(list, FIELD_LABELS.new_message, proposal.new_message, true);
  }
  if (proposal.new_key_id) {
    appendProposalRow(list, FIELD_LABELS.new_key_id, proposal.new_key_id);
  }

  const notice = document.createElement("p");
  notice.className = "notice proposal-notice";
  notice.setAttribute("role", "alert");
  notice.dataset.proposalNotice = "";

  const actions = document.createElement("div");
  actions.className = "actions proposal-actions";
  if (hasMetadata) {
    const fill = document.createElement("button");
    fill.type = "button";
    fill.id = "ai-proposal-fill";
    fill.className = hasIdentity ? "" : "primary";
    fill.textContent = "填入表单";
    fill.addEventListener("click", () => {
      fillProposal().catch((error) => setAiProposalNotice(error.message));
    });
    actions.append(fill);
  }
  if (hasIdentity) {
    const rebind = document.createElement("button");
    rebind.type = "button";
    rebind.id = "ai-proposal-rebind";
    rebind.className = hasMetadata ? "" : "primary";
    rebind.textContent = "打开重新绑定";
    rebind.addEventListener("click", () => {
      openProposalRebind().catch((error) => setAiProposalNotice(error.message));
    });
    actions.append(rebind);
  }

  card.append(title, target, note, list, notice);
  if (actions.childElementCount > 0) {
    card.append(actions);
  }
}

async function runAi() {
  if (state.aiRunning) {
    return;
  }
  if (aiSettingsDirty()) {
    byId("ai-reply").className = "notice";
    byId("ai-reply").textContent = "请先保存 AI 设置，再执行任务。";
    byId("ai-settings").focus();
    return;
  }
  state.aiRunning = true;
  refreshAiControls();
  clearNotice("ai-reply");
  byId("ai-reply").className = "";
  byId("ai-card").replaceChildren();
  state.proposal = null;
  try {
    const payload = await api("POST", "/api/ai", {
      instruction: value("ai-task"),
      open_message: state.record ? state.record.message : "",
    });
    byId("ai-reply").textContent = payload.error || payload.reply || "";
    if (payload.error) {
      byId("ai-reply").className = "notice";
    }
    if (payload.proposal) {
      renderProposal(payload.proposal);
    }
  } catch (error) {
    byId("ai-reply").className = "notice";
    report("ai-reply", error);
  } finally {
    state.aiRunning = false;
    refreshAiControls();
  }
}

async function fillProposal() {
  const proposal = state.proposal;
  if (!proposal) {
    return;
  }
  if (isDirty()) {
    setAiProposalNotice("当前表单有未保存修改，请先保存或放弃后再填入草案。");
    return;
  }
  captureLibraryPositionIfHome();
  let record = state.record;
  if (!record || record.message !== proposal.message) {
    record = await fetchRecord(proposal.message);
    showView("view-record");
    window.scrollTo(0, 0);
    displayRecord(record, { focus: false });
  } else {
    showView("view-record");
    displayRecord(record, { focus: false });
  }
  if (isDirty()) {
    setAiProposalNotice("当前表单有未保存修改，草案没有填入。");
    return;
  }
  for (const [field, next] of Object.entries(proposal.changes || {})) {
    if (EDIT_IDS[field]) {
      setValue(EDIT_IDS[field], next);
    }
  }
  setSaveStatus("AI 草案已填入表单，请检查后保存。", "neutral");
  refreshDirty();
  const firstField = Object.keys(proposal.changes || {}).find(
    (field) => EDIT_IDS[field]
  );
  const target = firstField ? byId(EDIT_IDS[firstField]) : byId("save");
  requestAnimationFrame(() => target.focus());
}

async function openProposalRebind() {
  const proposal = state.proposal;
  if (!proposal) {
    return;
  }
  captureLibraryPositionIfHome();
  const sameRecord = state.record?.message === proposal.message;
  if (!sameRecord && isDirty()) {
    setAiProposalNotice("当前记录有未保存修改，请先保存或放弃后再切换记录。");
    return;
  }

  if (!sameRecord) {
    const record = await fetchRecord(proposal.message);
    showView("view-record");
    window.scrollTo(0, 0);
    displayRecord(record, { focus: false });
  } else if (!isDirty()) {
    showView("view-record");
    displayRecord(state.record, { focus: false });
  } else {
    showView("view-record");
  }
  openRebindDialog({
    new_message: proposal.new_message || undefined,
    new_key_id: proposal.new_key_id || undefined,
  });
}

async function fetchRecord(message) {
  const payload = await api(
    "GET",
    `/api/records/${encodeURIComponent(message)}`
  );
  return payload.record;
}

function bindClick(id, action, noticeId) {
  const element = byId(id);
  if (!element) {
    return;
  }
  element.addEventListener("click", () => {
    Promise.resolve(action()).catch((error) => {
      if (noticeId) {
        report(noticeId, error);
      }
    });
  });
}

function bindEvents() {
  bindClick("open-write", () => openToolView("view-write"), "write-notice");
  bindClick("open-detect", () => openToolView("view-detect"), "detect-notice");
  bindClick("ai-toggle", toggleAi, "ai-reply");
  bindClick("empty-action", handleEmptyAction, "query-notice");
  bindClick("copy-message", copyMessage, "save-status");
  bindClick("create-missing-key", createMissingKey, "record-notice");
  bindClick("back-home-write", returnToLibrary, "write-notice");
  bindClick("back-home-detect", returnToLibrary, "detect-notice");
  bindClick("back-to-library", returnToLibrary, "record-notice");
  bindClick("embed", embed, "write-notice");
  bindClick("detect-run", detect, "detect-notice");
  bindClick("save", saveRecord, "save-status");
  bindClick("detect-work", detectWork, "record-notice");
  bindClick("generate-key", generateKey, "write-notice");
  bindClick("ai-run", runAi, "ai-reply");
  bindClick("ai-save", saveAiSettings, "ai-settings-status");
  bindClick("ai-settings", toggleSettings, "ai-reply");
  bindClick("records-retry", () => loadRecords(), "query-notice");
  bindClick("page-prev", () => changePage(-1), "query-notice");
  bindClick("page-next", () => changePage(1), "query-notice");
  bindClick("record-conflict-reload", loadLatestRecord, "save-status");
  bindClick("open-rebind", () => openRebindDialog(), "record-notice");
  bindClick("rebind-close", closeRebindDialog, "rebind-notice");
  bindClick("rebind-cancel", closeRebindDialog, "rebind-notice");
  bindClick("rebind-confirm", confirmRebind, "rebind-notice");
  bindClick(
    "browse-source",
    () => browse("write-source", "browse-source", "open", "write-notice"),
    "write-notice"
  );
  bindClick(
    "browse-output",
    () => browse("write-output", "browse-output", "save", "write-notice"),
    "write-notice"
  );
  bindClick(
    "browse-detect",
    () => browse("detect-source", "browse-detect", "open", "detect-notice"),
    "detect-notice"
  );
  bindClick(
    "browse-edit-source",
    () => browse("edit-source", "browse-edit-source", "open", "save-status"),
    "save-status"
  );
  bindClick(
    "browse-edit-output",
    () => browse("edit-output", "browse-edit-output", "open", "save-status"),
    "save-status"
  );

  byId("library-search").addEventListener("input", scheduleSearch);
  for (const id of Object.values(AI_FIELDS)) {
    byId(id).addEventListener("input", () => {
      setAiSettingsStatus("");
      refreshAiControls();
    });
  }
  byId("record-form").addEventListener("input", () => {
    setSaveStatus("");
    refreshDirty();
  });
  byId("record-form").addEventListener("submit", (event) => {
    event.preventDefault();
    saveRecord().catch((error) => setSaveStatus(error.message, "error"));
  });
  byId("rebind-form").addEventListener("submit", (event) => {
    event.preventDefault();
    confirmRebind().catch((error) => {
      byId("rebind-notice").textContent = error.message;
    });
  });
  byId("confirm-form").addEventListener("submit", (event) => {
    event.preventDefault();
  });
  byId("rebind-dialog").addEventListener("click", (event) => {
    if (event.target === byId("rebind-dialog")) {
      closeRebindDialog();
    }
  });
  byId("rebind-dialog").addEventListener("close", () => {
    clearNotice("rebind-notice");
  });
  byId("confirm-cancel").addEventListener("click", () => finishDiscard(false));
  byId("confirm-accept").addEventListener("click", () => finishDiscard(true));
  byId("confirm-dialog").addEventListener("click", (event) => {
    if (event.target === byId("confirm-dialog")) {
      finishDiscard(false);
    }
  });
  byId("confirm-dialog").addEventListener("close", () => {
    if (!discardRequest) {
      return;
    }
    const request = discardRequest;
    discardRequest = null;
    request.resolve(false);
  });
  window.addEventListener("beforeunload", (event) => {
    if (isDirty() && !state.saving) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
}

async function initialize() {
  bindEvents();
  await Promise.all([
    loadKeys().catch((error) => report("write-notice", error)),
    loadPaths().catch((error) => report("write-notice", error)),
    loadSettings().catch((error) => report("ai-reply", error)),
  ]);
  await loadRecords();
}

initialize();
