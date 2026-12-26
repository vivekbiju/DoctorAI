"use strict";
const $ = (id) => document.getElementById(id);
const statuses = {pending_review: "Awaiting review", reviewed: "Accepted", rejected: "Rejected"};
const names = {"demo-intake": "Intake example", "demo-report": "Report example"};
let cases = [], selected = null, busy = false;

async function request(path, options = {}) {
  const response = await fetch(path, {headers: {"Content-Type": "application/json"}, ...options});
  if (!response.ok) throw new Error("Request failed (" + response.status + "). Refresh and try again.");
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
  ["intake", "report", "refresh", "accept", "reject"].forEach(id => $(id).disabled = value);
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
    button.setAttribute("aria-pressed", String(selected === c.id));
    const line = document.createElement("span"); line.className = "case-line";
    const title = document.createElement("strong"); title.textContent = names[c.fixture] || "Fictional case";
    const badge = document.createElement("span"); status(badge, c.status);
    const id = document.createElement("small"); id.textContent = "Case " + c.id.slice(0, 8);
    line.append(title, badge); button.append(line, id); li.append(button); $("queue").append(li);
    button.addEventListener("click", () => { selected = c.id; render(); });
  });
  const caseItem = cases.find(c => c.id === selected);
  $("placeholder").hidden = Boolean(caseItem);
  $("detail").hidden = !caseItem;
  if (!caseItem) return;
  status($("detail-status"), caseItem.status);
  $("detail-name").textContent = names[caseItem.fixture] || "Fictional case";
  $("detail-id").textContent = caseItem.id;
  $("detail-summary").textContent = caseItem.summary;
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
async function refresh() {
  const health = await request("/health");
  if (health.clinical_use !== false) throw new Error("Unexpected service mode. Stop using this demo.");
  cases = await request("/v1/cases");
  $("connection").textContent = "Local API online";
  $("connection").classList.remove("offline");
  render();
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
run(async () => {
  try { await refresh(); }
  catch (err) {
    $("connection").textContent = "Local API unavailable";
    $("connection").classList.add("offline");
    throw err;
  }
});
