"use strict";
const $ = id => document.getElementById(id);
let interview = null, busy = false;
async function request(path, options = {}) {
  const response = await window.doctorFetch(path, {headers:{"Content-Type":"application/json"}, ...options});
  if (!response.ok) {
    let detail;
    try { detail = (await response.json()).detail; } catch (_) {}
    throw new Error(typeof detail === "string" ? detail : "Request failed (" + response.status + ").");
  }
  return response.json();
}
function message(label, text, className) {
  const box = document.createElement("div");
  box.className = "message " + className;
  const header = document.createElement("strong");
  header.textContent = label;
  const body = document.createElement("p");
  body.textContent = text;
  box.append(header,body);
  return box;
}
function render() {
  const state = interview;
  $("transcript").replaceChildren();
  $("question-area").hidden = !state || state.complete;
  $("complete").hidden = !state?.complete;
  $("choices").replaceChildren();
  if (!state) {
    $("progress").value = 0;
    $("progress-text").textContent = "Start a fictional case to begin.";
    $("transcript").append(message("DoctorAI simulator","Choose a predefined scenario. I will record only fictional responses for a reviewer.","assistant-message"));
    return;
  }
  $("progress").max = state.total_questions;
  $("progress").value = state.answers.length;
  $("progress-text").textContent = state.answers.length + " of " + state.total_questions + " questions complete";
  state.answers.forEach(answer => $("transcript").append(message(answer.field,answer.label,"patient-message")));
  if (state.complete) {
    $("review-link").href = "/?case=" + encodeURIComponent(state.case_id);
    return;
  }
  $("question").textContent = state.next_question.prompt;
  state.next_question.choices.forEach(choice => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "choice";
    button.textContent = choice.label;
    button.disabled = busy;
    button.addEventListener("click", () => run(async () => {
      interview = await request("/v1/cases/" + encodeURIComponent(state.case_id) + "/interview/reply", {
        method:"POST", body:JSON.stringify({question_id:state.next_question.id,option_id:choice.id})
      });
      render();
    }));
    $("choices").append(button);
  });
}
async function run(task) {
  if (busy) return;
  busy = true;
  $("start").disabled = true;
  $("intake-error").hidden = true;
  $("choices").querySelectorAll("button").forEach(b => b.disabled = true);
  try { await task(); }
  catch (err) { $("intake-error").textContent = err.message; $("intake-error").hidden = false; }
  finally {
    busy = false; $("start").disabled = false;
    $("choices").querySelectorAll("button").forEach(b => b.disabled = false);
  }
}
$("start").addEventListener("click", () => run(async () => {
  interview = await request("/v1/interviews",{method:"POST",body:"{}"});
  window.history.replaceState(null,"","/intake?case=" + encodeURIComponent(interview.case_id));
  render();
}));
const caseId = new URLSearchParams(location.search).get("case");
render();
if (caseId) run(async () => {
  interview = await request("/v1/cases/" + encodeURIComponent(caseId) + "/interview");
  if (!interview) throw new Error("This case does not have a guided interview.");
  render();
});
