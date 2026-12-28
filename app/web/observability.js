"use strict";
const $ = id => document.getElementById(id);
const number = value => value == null ? "Unavailable" : value.toLocaleString();
const ms = value => value == null ? "—" : number(value) + " ms";
const usd = value => value == null ? "Unavailable" : "$" + value.toFixed(6);
const set = (id, value) => { $(id).textContent = value; };
function table(id, rows, columns, empty) {
  const target = $(id);
  if (!rows.length) {
    const tr = document.createElement("tr"), td = document.createElement("td");
    td.colSpan = columns; td.textContent = empty; tr.append(td); target.replaceChildren(tr); return;
  }
  target.replaceChildren(...rows.map(values => {
    const tr = document.createElement("tr");
    for (const value of values) {
      const td = document.createElement("td"); td.textContent = value; tr.append(td);
    }
    return tr;
  }));
}
function render(data) {
  const a = data.api, p = data.providers, s = data.system;
  set("system-status", "Local API online");
  $("system-status").classList.remove("offline");
  set("runtime", "v" + s.version + " · " + s.storage + " · " + s.workflow_engine + " · " + s.model_mode + " mode");
  set("updated", "Updated " + new Date(data.generated_at).toLocaleString() + " · Uptime " + Math.floor(data.uptime_seconds / 60) + "m " + data.uptime_seconds % 60 + "s");
  set("api-window", "Latest " + a.window_limit + " API requests maximum; excluding health probes and monitoring.");
  set("api-count", number(a.requests)); set("api-total", number(a.total_since_start) + " since restart");
  set("api-mean", ms(a.mean_ms)); set("api-p95", ms(a.p95_ms)); set("api-client", number(a.client_errors)); set("api-server", number(a.server_errors));
  set("api-error-rate", a.requests ? (100 * a.server_errors / a.requests).toFixed(1) + "% of sampled requests" : "No requests recorded");
  table("routes", a.routes.map(r => [r.method + " " + r.route, r.requests, r.client_errors, r.server_errors, ms(r.mean_ms), ms(r.p95_ms)]), 6, "No API requests recorded yet.");
  set("provider-window", "Latest " + p.window_limit + " live selector attempts maximum, from drafts and benchmarks. Offline and cached drafts are excluded.");
  set("provider-count", number(p.attempts)); set("provider-total", number(p.total_since_start) + " since restart");
  set("provider-success", number(p.success)); set("provider-fail", number(p.failures));
  set("input", number(p.input_tokens)); set("input-cover", p.input_tokens_coverage + "/" + p.attempts + " measured");
  set("output", number(p.output_tokens)); set("output-cover", p.output_tokens_coverage + "/" + p.attempts + " measured");
  set("cost", usd(p.estimated_usd)); set("cost-cover", p.estimated_usd_coverage + "/" + p.attempts + " estimated · not invoice");
  table("providers", p.groups.map(g => [
    (g.provider === "openai" ? "OpenAI" : "Google Gemini") + " / " + g.source, g.attempts, g.failures,
    ms(g.mean_ms) + " / " + ms(g.p95_ms),
    number(g.input_tokens) + " / " + number(g.output_tokens) + " (" + g.input_tokens_coverage + "/" + g.output_tokens_coverage + " measured)",
    usd(g.estimated_usd) + " (" + g.estimated_usd_coverage + "/" + g.attempts + " estimated)"
  ]), 6, "No live provider attempts yet. Generate a new live draft or run an opt-in benchmark to populate this table.");
  set("pricing", "Cost estimates use configured rates dated " + data.pricing_as_of + "; exclude unreported usage, free tiers, discounts and taxes. Missing values are unavailable, not zero.");
  table("recent", a.recent.map(r => [new Date(r.at).toLocaleTimeString(), r.method + " " + r.route, r.status, ms(r.elapsed_ms)]), 4, "No recent API requests.");
}
async function refresh() {
  $("refresh").disabled = true; $("monitor-error").hidden = true;
  try {
    const response = await window.doctorFetch("/v1/observability");
    if (!response.ok) throw new Error("Unable to load metrics (" + response.status + ").");
    render(await response.json());
  } catch (e) {
    set("monitor-error", e.message); $("monitor-error").hidden = false;
    set("system-status", "Metrics unavailable"); $("system-status").classList.add("offline");
  } finally { $("refresh").disabled = false; }
}
$("refresh").addEventListener("click", refresh);
refresh();
