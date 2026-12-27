"use strict";
const $ = id => document.getElementById(id);
let ready = false, running = false, latest = null;
async function request(path, options) {
  const response = await fetch(path, options);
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
function syncButton() { $("run").disabled = running || !ready || !$("confirm").checked; }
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
    ready = config.enabled && config.providers.every(p => p.configured);
    $("setup-status").textContent = ready ? "Ready · opt-in required" : "Setup required";
    $("setup-help").textContent = ready ? "Both API keys are configured; connectivity is checked only when you run." : "Set both API keys and DOCTORAI_ENABLE_BENCHMARK=1 in the server terminal, then restart.";
    $("provider-list").replaceChildren();
    config.providers.forEach(p => {
      const card = node("article", null, "bench-provider");
      card.append(node("h3", providerName(p.provider)), node("p", p.model || "No model configured"), node("span", p.configured ? "Key configured" : "Key missing", "status"));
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
    [providerName(r.provider) + " / " + (r.trace?.model || "unavailable"), r.fixture + " / " + r.repeat,
      r.elapsed_ms + " ms", (r.trace?.input_tokens ?? "—") + " / " + (r.trace?.output_tokens ?? "—"),
      usd(r.estimated_usd), (r.schema_valid ? "Pass" : "No") + " / " + (r.gate_passed ? "Pass" : "No"),
      r.error || "Verified fictional IDs"].forEach(text => row.append(node("td", text)));
    $("attempts").append(row);
  });
  $("results").hidden = false;
}
$("confirm").addEventListener("change", syncButton);
$("benchmark-form").addEventListener("submit", async e => {
  e.preventDefault();
  if (running || !ready || !$("confirm").checked) return;
  running = true; syncButton(); error(""); $("results").hidden = true; latest = null;
  $("repeats").disabled = true; $("confirm").disabled = true;
  $("run-status").textContent = "Running live requests sequentially. This may take several minutes.";
  try {
    latest = await request("/v1/benchmark", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({repeats:Number($("repeats").value),confirm_live:true})});
    render(latest); $("run-status").textContent = "Benchmark complete. Export the results before refreshing.";
  } catch (e) { error(e.message); $("run-status").textContent = "Benchmark did not complete."; }
  finally { running = false; $("repeats").disabled = false; $("confirm").disabled = false; $("confirm").checked = false; syncButton(); }
});
$("export").addEventListener("click", () => {
  if (!latest) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(latest,null,2)], {type:"application/json"}));
  const a = node("a"); a.href = url; a.download = "doctorai-benchmark-" + latest.completed_at.slice(0,10) + ".json"; a.click(); setTimeout(() => URL.revokeObjectURL(url),1000);
});
load();
