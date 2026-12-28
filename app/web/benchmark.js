"use strict";
const $ = id => document.getElementById(id);
let enabled = false, running = false, latest = null, offlineLatest = null;
async function request(path, options) {
  const response = await window.doctorFetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Request failed.");
  return data;
}
function node(tag, text, className) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  if (className) el.className = className;
  return el;
}
function selectedProviders() { return Array.from(document.querySelectorAll(".provider-choice:checked"), x => x.value); }
function plannedCalls() { return selectedProviders().length * ($("suite").value === "varied" ? 6 : 2) * Number($("repeats").value); }
function syncButton() {
  const calls = plannedCalls();
  $("call-count").textContent = calls + " planned live calls (max 12)";
  $("run").disabled = running || !enabled || !calls || calls > 12 || !$("confirm").checked;
}
function error(message) { $("error").textContent = message; $("error").hidden = !message; }
function providerName(p) { return p === "openai" ? "OpenAI" : "Google Gemini"; }
function usd(value) { return value == null ? "Unavailable" : "$" + value.toFixed(6); }
function metric(card, name, value, detail) {
  const row = node("div", null, "bench-metric");
  row.append(node("span", name), node("strong", value), node("small", detail));
  card.append(row);
}
async function load() {
  try {
    const config = await request("/v1/benchmark/config");
    enabled = config.enabled;
    $("setup-status").textContent = enabled ? "Live enabled · opt-in required" : "Offline ready";
    $("setup-help").textContent = enabled ? "Select any configured provider. Keys are checked only when you run." : "Offline evaluation works now. For live testing, set DOCTORAI_ENABLE_BENCHMARK=1 and configure at least one key.";
    $("provider-list").replaceChildren();
    config.providers.forEach(p => {
      const card = node("article", null, "bench-provider");
      const label = node("label", null, "bench-consent");
      const input = node("input");
      input.type = "checkbox"; input.value = p.provider; input.className = "provider-choice";
      input.disabled = !p.configured || !enabled; input.checked = p.provider === "gemini" && !input.disabled;
      input.addEventListener("change", syncButton);
      label.append(input, node("strong", providerName(p.provider)));
      card.append(label, node("p", p.model || "No model configured"), node("span", p.configured ? "Key configured" : "Key missing", "status"));
      $("provider-list").append(card);
    });
  } catch (e) { error(e.message); $("setup-status").textContent = "Unavailable"; }
  syncButton();
}
function render(data) {
  $("result-meta").textContent = data.results.length + " attempts · " + data.benchmark_version + " · " + new Date(data.completed_at).toLocaleString();
  $("summary").replaceChildren();
  data.summaries.forEach(s => {
    const card = node("article", null, "bench-provider bench-summary");
    card.append(node("h3", providerName(s.provider)), node("p", s.model, "muted"));
    metric(card, "Independent gate pass", Math.round(s.gate_passed / s.attempts * 100) + "%", s.gate_passed + "/" + s.attempts + " attempts");
    const progress = node("progress"); progress.max = s.attempts; progress.value = s.gate_passed; progress.setAttribute("aria-label", "Gate pass"); card.append(progress);
    metric(card, "Expected fixture match", Math.round(s.expected_match / s.attempts * 100) + "%", s.expected_match + "/" + s.attempts + " attempts");
    metric(card, "JSON shape success", Math.round(s.schema_valid / s.attempts * 100) + "%", s.schema_valid + "/" + s.attempts + " attempts");
    metric(card, "Mean end-to-end latency", s.mean_latency_ms + " ms", "All attempts");
    metric(card, "Input tokens", s.input_tokens ?? "Unavailable", s.input_coverage + "/" + s.attempts + " measured");
    metric(card, "Output tokens", s.output_tokens ?? "Unavailable", s.output_coverage + "/" + s.attempts + " measured");
    metric(card, "Estimated cost (USD)", usd(s.estimated_usd), s.cost_coverage + "/" + s.attempts + " estimated · not invoice");
    $("summary").append(card);
  });
  $("attempts").replaceChildren();
  data.results.forEach(r => {
    const row = node("tr");
    [providerName(r.provider) + " / " + (r.trace?.model || "unavailable"), r.scenario_id + " / " + r.repeat,
      r.elapsed_ms + " ms", (r.trace?.input_tokens ?? "—") + " / " + (r.trace?.output_tokens ?? "—"),
      usd(r.estimated_usd), (r.schema_valid ? "Pass" : "No") + " / " + (r.gate_passed ? "Pass" : "No") + " / " + (r.expected_match ? "Pass" : "No"),
      r.error || "Verified fictional IDs"].forEach(text => row.append(node("td", text)));
    $("attempts").append(row);
  });
  $("results").hidden = false;
}
$("confirm").addEventListener("change", syncButton);
$("suite").addEventListener("change", syncButton);
$("repeats").addEventListener("change", syncButton);
$("benchmark-form").addEventListener("submit", async e => {
  e.preventDefault();
  if (running || !enabled || !plannedCalls() || plannedCalls() > 12 || !$("confirm").checked) return;
  const providers = selectedProviders();
  running = true; syncButton(); error(""); $("results").hidden = true; latest = null;
  $("repeats").disabled = true; $("confirm").disabled = true; $("suite").disabled = true;
  const activeInputs = Array.from(document.querySelectorAll(".provider-choice:not(:disabled)")); activeInputs.forEach(x => x.disabled = true);
  $("run-status").textContent = "Running live requests sequentially. This may take several minutes.";
  try {
    latest = await request("/v1/benchmark", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({repeats:Number($("repeats").value),confirm_live:true,providers,suite:$("suite").value})});
    render(latest); $("run-status").textContent = "Benchmark complete. Export the results before refreshing.";
  } catch (e) { error(e.message); $("run-status").textContent = "Benchmark did not complete."; }
  finally { running = false; $("repeats").disabled = false; $("confirm").disabled = false; $("confirm").checked = false; $("suite").disabled = false; activeInputs.forEach(x => x.disabled = false); syncButton(); }
});
$("export").addEventListener("click", () => {
  if (!latest) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(latest,null,2)], {type:"application/json"}));
  const a = node("a"); a.href = url; a.download = "doctorai-benchmark-" + latest.completed_at.slice(0,10) + ".json"; a.click(); setTimeout(() => URL.revokeObjectURL(url),1000);
});
function exportReport(data, prefix) {
  if (!data) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)], {type:"application/json"}));
  const a = node("a"); a.href = url; a.download = prefix + data.completed_at.slice(0,10) + ".json"; a.click(); setTimeout(() => URL.revokeObjectURL(url),1000);
}
$("offline-run").addEventListener("click", async () => {
  $("offline-run").disabled = true; $("offline-results").hidden = true;
  $("offline-status").textContent = "Running local deterministic and injected tests…";
  try {
    offlineLatest = await request("/v1/evaluation/offline", {method:"POST"});
    const d = offlineLatest;
    $("offline-score").textContent = d.passed + "/" + d.total + " scenarios passed";
    $("offline-meta").textContent = d.dataset_version + " · 0 live API calls";
    $("offline-summary").replaceChildren();
    d.summaries.forEach(s => {
      const card = node("article", null, "bench-provider");
      card.append(node("h3", s.category));
      metric(card, "Expected outcome", s.passed + "/" + s.total, Math.round(s.passed / s.total * 100) + "%");
      const bar = node("progress"); bar.max = s.total; bar.value = s.passed; bar.setAttribute("aria-label", s.category + " pass rate"); card.append(bar);
      $("offline-summary").append(card);
    });
    $("offline-attempts").replaceChildren();
    d.results.forEach(r => {
      const row = node("tr");
      [r.id + " · " + r.scenario, r.category, r.expected, r.actual, r.passed ? "Pass" : "Fail"].forEach(t => row.append(node("td", t)));
      $("offline-attempts").append(row);
    });
    $("offline-results").hidden = false;
    $("offline-status").textContent = "Evaluation complete. Export the report to preserve results.";
  } catch (e) { $("offline-status").textContent = e.message || "Offline evaluation failed."; }
  finally { $("offline-run").disabled = false; }
});
$("offline-export").addEventListener("click", () => exportReport(offlineLatest, "doctorai-evaluation-"));
load();
