"use strict";
const $ = (id) => document.getElementById(id);
const statuses = {pending_review: "Awaiting review", reviewed: "Accepted", rejected: "Rejected"};
const names = {"demo-intake": "Intake example", "demo-report": "Report example"};
let cases = [], selected = new URLSearchParams(location.search).get("case"), busy = false;
const drafts = new Map();
const reports = new Map();
const interviews = new Map();

async function request(path, options = {}) {
  const response = await window.doctorFetch(path, {headers: {"Content-Type": "application/json"}, ...options});
  if (!response.ok) {
    let detail;
    try { detail = (await response.json()).detail; } catch (_) { /* non-JSON error */ }
    throw new Error(typeof detail === "string" ? detail : "Request failed (" + response.status + "). Refresh and try again.");
  }
  return response.json();
}
function showError(message) {
  $("feedback").textContent = message;
  $("feedback").hidden = !message;
}
function status(element, value) {
  element.className = "status " + value;
  element.textContent = statuses[value] || "Unknown";
}
function setBusy(value) {
  busy = value;
  ["intake", "report", "refresh", "accept", "reject", "generate-draft", "extract-report"].forEach(id => $(id).disabled = value);
  document.querySelectorAll(".case-button, .observation-action").forEach(button => button.disabled = value);
}
function render() {
  $("total").textContent = cases.length;
  $("pending").textContent = cases.filter(c => c.status === "pending_review").length;
  $("completed").textContent = cases.filter(c => c.status !== "pending_review").length;
  const visible = cases.filter(c => $("filter").value === "all" || c.status === $("filter").value);
  $("queue-count").textContent = visible.length + (visible.length === 1 ? " case" : " cases");
  $("queue").replaceChildren();
  $("empty").hidden = visible.length !== 0;
  visible.slice().reverse().forEach(c => {
    const li = document.createElement("li");
    const button = document.createElement("button");
    button.className = "case-button";
    button.type = "button";
    button.disabled = busy;
    button.setAttribute("aria-pressed", String(selected === c.id));
    const line = document.createElement("span"); line.className = "case-line";
    const title = document.createElement("strong"); title.textContent = names[c.fixture] || "Fictional case";
    const badge = document.createElement("span"); status(badge, c.status);
    const id = document.createElement("small"); id.textContent = "Case " + c.id.slice(0, 8);
    line.append(title, badge); button.append(line, id); li.append(button); $("queue").append(li);
    button.addEventListener("click", () => { selected = c.id; render(); run(loadDetails); });
  });
  const caseItem = cases.find(c => c.id === selected);
  $("placeholder").hidden = Boolean(caseItem);
  $("detail").hidden = !caseItem;
  if (!caseItem) return;
  status($("detail-status"), caseItem.status);
  $("detail-name").textContent = names[caseItem.fixture] || "Fictional case";
  $("detail-id").textContent = caseItem.id;
  $("detail-summary").textContent = caseItem.summary;
  renderInterview(caseItem);
  renderReport(caseItem);
  renderDraft(caseItem);
  $("review-actions").hidden = caseItem.status !== "pending_review";
  $("review-done").hidden = caseItem.status === "pending_review";
  $("events").replaceChildren();
  const eventLabels = {created:"Case created", accepted:"Example accepted", rejected:"Example rejected"};
  (caseItem.events || []).forEach(event => {
    const item = document.createElement("li");
    const title = document.createElement("strong");
    title.textContent = eventLabels[event.event_type] || "Workflow event";
    const stamp = document.createElement("small");
    stamp.textContent = new Date(event.occurred_at).toLocaleString() + " · " + event.actor;
    item.append(title, stamp); $("events").append(item);
  });
}
function renderInterview(caseItem) {
  const interview = interviews.get(caseItem.id);
  $("interview-section").hidden = !interview;
  if (!interview) return;
  $("interview-progress").textContent = interview.answers.length + "/" + interview.total_questions + " fictional answers recorded.";
  $("interview-answers").replaceChildren();
  interview.answers.forEach(answer => {
    const li = document.createElement("li"); li.textContent = answer.field + " · " + answer.label;
    $("interview-answers").append(li);
  });
  $("continue-interview").hidden = interview.complete || caseItem.status !== "pending_review";
  $("continue-interview").href = "/intake?case=" + encodeURIComponent(caseItem.id);
}
function renderReport(caseItem) {
  $("report-section").hidden = caseItem.fixture !== "demo-report";
  if (caseItem.fixture !== "demo-report") return;
  const report = reports.get(caseItem.id);
  $("report-output").hidden = !report;
  $("extract-report").hidden = Boolean(report) || caseItem.status !== "pending_review";
  $("report-hint").textContent = report ? "Compare the extracted strings with the original PDF. These values and units are invented." :
      "Generate and extract a fictional PDF. Real patient uploads are disabled.";
  if (!report) return;
  $("source-pdf").href = "/v1/cases/" + encodeURIComponent(caseItem.id) + "/report/pdf";
  $("report-provenance").textContent = report.page_count + " page · SHA-256 " + report.sha256.slice(0, 16) + "…";
  $("observations").replaceChildren();
  report.observations.forEach(item => {
    const card = document.createElement("article"); card.className = "observation-card";
    const header = document.createElement("div"); header.className = "case-line";
    const name = document.createElement("strong"); name.textContent = item.analyte;
    const badge = document.createElement("span"); badge.className = "status " + ({pending:"pending_review",verified:"reviewed",rejected:"rejected"}[item.verification] || "");
    badge.textContent = {pending:"Unverified",verified:"Verified",rejected:"Rejected"}[item.verification];
    header.append(name,badge);
    const value = document.createElement("p"); value.className = "observation-value"; value.textContent = item.value + " " + item.unit;
    const range = document.createElement("p"); range.className = "muted"; range.textContent = "Printed synthetic range: " + item.reference_range;
    const source = document.createElement("p"); source.className = "source-line"; source.textContent = "Page " + item.source_page + " · " + item.source_text;
    card.append(header,value,range,source);
    if (item.verification === "pending" && caseItem.status === "pending_review") {
      const actions = document.createElement("div"); actions.className = "actions";
      for (const decision of ["reject","verify"]) {
        const button = document.createElement("button"); button.type = "button";
        button.className = "observation-action " + (decision === "verify" ? "primary" : "secondary");
        button.textContent = decision === "verify" ? "Verify field" : "Reject field";
        button.disabled = busy;
        button.addEventListener("click", () => run(async () => {
          const result = await request("/v1/cases/" + encodeURIComponent(caseItem.id) + "/report/observations/" + encodeURIComponent(item.id) + "/verify", {method:"POST",body:JSON.stringify({decision})});
          reports.set(caseItem.id,result); render();
        }));
        actions.append(button);
      }
      card.append(actions);
    }
    $("observations").append(card);
  });
  const verified = report.observations.filter(entry => entry.verification === "verified").length;
  $("verification-summary").textContent = verified + "/" + report.observations.length + " fields verified. " + (verified === report.observations.length ? "All extracted fields reviewed." : "Verify every field before accepting this report case.");
}
function renderDraft(caseItem) {
  const draft = drafts.get(caseItem.id);
  $("draft-output").hidden = !draft;
  const report = reports.get(caseItem.id);
  const interview = interviews.get(caseItem.id);
  const ready = caseItem.fixture === "demo-report"
    ? Boolean(report?.observations.length && report.observations.every(item => item.verification === "verified"))
    : (!interview || interview.complete);
  $("generate-draft").hidden = Boolean(draft) || caseItem.status !== "pending_review" || !ready;
  $("draft-hint").textContent = draft ? "Saved fictional draft; no medical advice." :
    caseItem.status === "pending_review" ? (ready ? "Generate a draft using fictional data and the invented checklist index." : caseItem.fixture === "demo-report" ? "Extract the report and verify every field first." : "Complete the guided interview first.") : "No draft was generated before this case was reviewed.";
  if (!draft) return;
  $("draft-mode").textContent = (draft.model_mode === "demo" ? "Deterministic demo" : (draft.model_mode === "gemini" ? "Gemini API · " : "OpenAI API · ") + draft.model_name) + " · " + draft.engine;
  $("draft-inference").hidden = !draft.inference;
  if (draft.inference) {
    const t = draft.inference;
    $("inference-model").textContent = t.model;
    $("inference-provider").textContent = t.provider === "gemini" ? "Gemini" : "OpenAI";
    $("inference-tokens").textContent = (t.input_tokens ?? "unavailable") + " input / " + (t.output_tokens ?? "unavailable") + " output tokens";
    $("inference-latency").textContent = t.latency_ms + " ms";
    $("inference-id").textContent = t.response_id;
  }
  for (const [id, entries] of [["draft-facts", draft.facts], ["draft-missing", draft.missing_fields]]) {
    $(id).replaceChildren();
    (id === "draft-missing" && !entries.length ? ["No missing information within interview scope."] : entries).forEach(text => { const item = document.createElement("li"); item.textContent = text; $(id).append(item); });
  }
  $("draft-retrieval").textContent = draft.retrieval_method === "tfidf-cosine-v1"
    ? "TF-IDF cosine retrieval · " + draft.corpus_version + " · mandatory review policy added separately"
    : "Earlier keyword retrieval draft";
  $("draft-document-link").hidden = !draft.report_sha256;
  if (draft.report_sha256) {
    $("draft-document-provenance").textContent = "Source SHA-256 " + draft.report_sha256;
    $("draft-observations").replaceChildren();
    (draft.verified_observations || []).forEach(item => {
      const row = document.createElement("li"); row.textContent = "Page " + item.source_page + " · " + item.source_text;
      $("draft-observations").append(row);
    });
  } else if (caseItem.fixture === "demo-report") {
    $("draft-hint").textContent = "Saved earlier fixture-only draft. Create a new verified report case to generate a document-linked draft.";
  }
  $("draft-evidence").replaceChildren();
  draft.evidence.forEach(source => {
    const card = document.createElement("article");
    card.className = "evidence-card";
    const heading = document.createElement("strong");
    heading.textContent = source.id + " · " + source.title + (source.score == null ? " · Policy / unscored" : " · Similarity " + source.score.toFixed(3));
    const body = document.createElement("p"); body.textContent = source.text;
    card.append(heading, body); $("draft-evidence").append(card);
  });
  $("draft-steps").textContent = draft.steps.join(" → ");
}
async function loadDraft() {
  if (!selected) return;
  const id = selected;
  const draft = await request("/v1/cases/" + encodeURIComponent(id) + "/draft");
  drafts.set(id, draft);
  render();
}
async function loadDetails() {
  if (!selected) return;
  const id = selected;
  const item = cases.find(c => c.id === id);
  if (item && item.fixture === "demo-report") reports.set(id, await request("/v1/cases/" + encodeURIComponent(id) + "/report"));
  if (item && item.fixture === "demo-intake") interviews.set(id, await request("/v1/cases/" + encodeURIComponent(id) + "/interview"));
  await loadDraft();
}
async function refresh() {
  const health = await request("/health");
  if (health.clinical_use !== false) throw new Error("Unexpected service mode. Stop using this demo.");
  cases = await request("/v1/cases");
  $("connection").textContent = health.model_mode === "openai" ? "Local API online · OpenAI configured" : health.model_mode === "gemini" ? "Local API online · Gemini configured" : "Local API online · Demo mode";
  $("connection").classList.remove("offline");
  render();
  await loadDetails();
}
async function run(task) {
  if (busy) return;
  showError("");
  setBusy(true);
  try { await task(); }
  catch (err) { showError(err.message || "Something went wrong."); }
  finally { setBusy(false); }
}
function create(fixture) {
  run(async () => {
    const item = await request("/v1/cases", {method:"POST",body:JSON.stringify({fixture})});
    selected = item.id;
    $("filter").value = "all";
    await refresh();
  });
}
function review(decision) {
  if (!selected) return;
  run(async () => {
    await request("/v1/cases/" + encodeURIComponent(selected) + "/review", {method:"POST",body:JSON.stringify({decision})});
    await refresh();
  });
}
$("intake").addEventListener("click", () => create("demo-intake"));
$("report").addEventListener("click", () => create("demo-report"));
$("refresh").addEventListener("click", () => run(refresh));
$("filter").addEventListener("change", render);
$("accept").addEventListener("click", () => review("accept"));
$("reject").addEventListener("click", () => review("reject"));
$("extract-report").addEventListener("click", () => run(async () => {
  if (!selected) return;
  const id = selected;
  reports.set(id, await request("/v1/cases/" + encodeURIComponent(id) + "/report", {method:"POST"}));
  render();
}));
$("generate-draft").addEventListener("click", () => run(async () => {
  if (!selected) return;
  const id = selected;
  const draft = await request("/v1/cases/" + encodeURIComponent(id) + "/draft", {method:"POST"});
  drafts.set(id, draft);
  render();
}));
run(async () => {
  try { await refresh(); }
  catch (err) {
    $("connection").textContent = "Local API unavailable";
    $("connection").classList.add("offline");
    throw err;
  }
});
