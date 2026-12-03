// Toolbar popup (UC3 view warnings, UC4 quick settings, UC6 report incorrect verdict).
import { applyI18n, t } from "../lib/i18n.js";
import { REPORTABLE_LABELS, hostOf, isAllowlisted, mergeAllowlists, normalizeDomain } from "../lib/policy.js";
import { getSettings, saveSettings } from "../lib/storage.js";

const LEVELS = ["LOW", "MEDIUM", "HIGH"];
const $ = (id) => document.getElementById(id);

let tab;
let lang = "vi";

async function init() {
  [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const s = await getSettings();
  lang = s.lang;
  applyI18n(document, lang);
  for (const b of document.querySelectorAll("[data-lang]")) b.setAttribute("aria-pressed", String(b.dataset.lang === lang));

  $("enabled").checked = s.enabled;
  $("enabledText").textContent = t(lang, s.enabled ? "popup.on" : "popup.off");
  $("consentBanner").hidden = s.consented;
  setSensitivityUi(s.sensitivity);

  const host = hostOf(tab?.url || "");
  $("host").textContent = host;
  const state = tab ? await chrome.runtime.sendMessage({ type: "getTabState", tabId: tab.id }) : null;
  const mergedAllowlist = mergeAllowlists(state?.globalAllowlist || [], s.allowlist);
  const allowed = isAllowlisted(host, mergedAllowlist);
  $("allowlistBtn").disabled = !host || allowed;
  $("allowlistBtn").textContent = t(lang, allowed ? "popup.siteAllowed" : "popup.allowSite");

  await renderItems(s, host, allowed, state);
  checkBackend();
}

function setSensitivityUi(level) {
  const i = Math.max(0, LEVELS.indexOf(level));
  const text = t(lang, `level.${LEVELS[i]}`);
  $("sensitivity").value = String(i);
  $("sensValue").textContent = text;
  $("sensitivity").setAttribute("aria-valuetext", text);
}

function buildFeedbackBox(verdict) {
  const details = document.createElement("details");
  details.className = "fb-details";
  const summary = document.createElement("summary");
  summary.textContent = t(lang, "fb.toggle");

  const form = document.createElement("form");
  form.className = "fb-form";
  const lbl = document.createElement("label");
  lbl.textContent = t(lang, "fb.correctLabel");
  const select = document.createElement("select");
  for (const code of REPORTABLE_LABELS) {
    if (code === verdict.label) continue;
    const opt = document.createElement("option");
    opt.value = code;
    opt.textContent = t(lang, `label.${code}`);
    select.append(opt);
  }
  const note = document.createElement("input");
  note.type = "text";
  note.maxLength = 500;
  note.placeholder = t(lang, "fb.notePlaceholder");

  const submit = document.createElement("button");
  submit.type = "submit";
  submit.className = "primary";
  submit.textContent = t(lang, "fb.send");

  const status = document.createElement("p");
  status.className = "muted fb-status";

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    submit.disabled = true;
    status.textContent = "";
    const res = await chrome.runtime.sendMessage({
      type: "reportFeedback",
      detectionId: verdict.detectionId,
      suggestedLabel: select.value,
      note: note.value.trim(),
    });
    if (res?.error) {
      status.className = "error fb-status";
      status.textContent = t(lang, "fb.failed", { error: res.error });
      submit.disabled = false;
    } else {
      status.className = "muted fb-status";
      status.textContent = t(lang, "fb.sent");
    }
  });

  form.append(lbl, select, note, submit, status);
  details.append(summary, form);
  return details;
}

async function renderItems(s, host, allowed, state) {
  const list = $("items");
  list.replaceChildren();
  const status = (key, vars) => ($("status").textContent = t(lang, key, vars));
  if (!s.consented) return status("popup.statusConsent");
  if (!s.enabled) return status("popup.statusOff");
  if (!host) return status("popup.statusCantScan");
  if (allowed) return status("popup.statusAllowlisted");

  const items = (state?.items || []).slice().sort((a, b) => b.ts - a.ts);
  items.length ? status("popup.statusItems", { n: items.length }) : status("popup.statusClean");

  for (const item of items) {
    const v = item.verdict;
    const li = document.createElement("li");

    const head = document.createElement("div");
    head.className = "row between";
    const pill = document.createElement("span");
    pill.className = `label-pill label-${v.label}`;
    pill.textContent = t(lang, `label.${v.label}`);
    const conf = document.createElement("span");
    conf.className = "muted";
    conf.textContent = `${t(lang, item.kind === "image" ? "source.IMAGE" : "source.TEXT")} · ${Math.round((v.confidence || 0) * 100)}%`;
    head.append(pill, conf);

    const rationale = document.createElement("p");
    rationale.className = "rationale";
    rationale.textContent = v.rationale || "";

    const snippet = document.createElement("p");
    snippet.className = "snippet";
    snippet.textContent = item.snippet ? `“${item.snippet}”` : "";

    const actions = document.createElement("div");
    actions.className = "actions";
    const dismiss = document.createElement("button");
    dismiss.textContent = t(lang, "common.dismiss");
    dismiss.setAttribute("aria-label", t(lang, "popup.dismissAria", { label: pill.textContent }));
    dismiss.addEventListener("click", async () => {
      await chrome.runtime.sendMessage({ type: "dismissItem", tabId: tab.id, itemId: item.id });
      li.remove();
    });
    actions.append(dismiss);

    li.append(head, rationale, snippet, actions);
    if (v.detectionId) li.append(buildFeedbackBox(v));
    list.append(li);
  }
}

async function checkBackend() {
  const res = await chrome.runtime.sendMessage({ type: "health" });
  const el = $("backend");
  el.className = res?.ok ? "muted ok" : "muted bad";
  el.textContent = res?.ok ? t(lang, "popup.backendOk", { model: res.llm }) : t(lang, "popup.backendOff");
}

for (const b of document.querySelectorAll("[data-lang]")) {
  b.addEventListener("click", async () => {
    if (b.dataset.lang === lang) return;
    await saveSettings({ lang: b.dataset.lang });
    init();
  });
}

$("enabled").addEventListener("change", async (e) => {
  await saveSettings({ enabled: e.target.checked });
  init();
});

$("sensitivity").addEventListener("input", (e) => setSensitivityUi(LEVELS[Number(e.target.value)]));
$("sensitivity").addEventListener("change", (e) => saveSettings({ sensitivity: LEVELS[Number(e.target.value)] }));

$("allowlistBtn").addEventListener("click", async () => {
  const domain = normalizeDomain(hostOf(tab?.url || ""));
  if (!domain) return ($("allowlistErr").textContent = t(lang, "popup.cantAllow"));
  await chrome.runtime.sendMessage({ type: "allowlistDomain", domain, reason: "From popup" });
  init();
});

$("openOptions").addEventListener("click", () => chrome.runtime.openOptionsPage());
$("openConsent").addEventListener("click", () => chrome.tabs.create({ url: chrome.runtime.getURL("consent/consent.html") }));

init();
