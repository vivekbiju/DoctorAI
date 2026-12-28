"use strict";
const $ = id => document.getElementById(id);
async function request(path, options) {
  const response = await window.doctorFetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Request failed.");
  return data;
}
function row(values) {
  const tr = document.createElement("tr");
  values.forEach(value => {const td = document.createElement("td"); td.textContent = value; tr.append(td);});
  return tr;
}
function format(value) { return new Date(value).toLocaleString(); }
let reviewers = [], managing = false;
function selected() { return reviewers.find(u => u.username === $("target").value); }
function updateControls() {
  const user = selected();
  $("toggle-active").textContent = user?.active === false ? "Reactivate" : "Deactivate";
  for (const id of ["toggle-active","revoke","reset-button","reset-password","reset-confirm","target"])
    $(id).disabled = managing || !reviewers.length;
}
function renderReviewers(users) {
  const previous = $("target").value;
  reviewers = users.filter(u => u.role === "reviewer");
  const options = reviewers.map(u => {
    const option = document.createElement("option"); option.value = u.username;
    option.textContent = u.username + (u.active ? " · Active" : " · Deactivated"); return option;
  });
  if (!options.length) {
    const option = document.createElement("option"); option.textContent = "No reviewer accounts"; options.push(option);
  }
  $("target").replaceChildren(...options);
  if (reviewers.some(u => u.username === previous)) $("target").value = previous;
  updateControls();
}
async function load() {
  try {
    const [users, events] = await Promise.all([request("/v1/admin/users"), request("/v1/admin/audit")]);
    $("users").replaceChildren(...users.map(u => row([u.username,u.role,u.active ? "Active" : "Deactivated",format(u.created_at)])));
    renderReviewers(users);
    $("audit").replaceChildren(...events.map(e => row([format(e.occurred_at),e.actor,e.action,e.target])));
  } catch (e) { $("admin-status").textContent = e.message; }
}
$("refresh").addEventListener("click", load);
$("create-user").addEventListener("submit", async event => {
  event.preventDefault(); const f = event.currentTarget; $("create-button").disabled = true;
  try {
    const u = await request("/v1/admin/users", {method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({username:f.username.value,password:f.password.value,role:f.role.value})});
    $("admin-status").textContent = "Created account: " + u.username;
    f.reset(); await load();
  } catch (e) { $("admin-status").textContent = e.message; }
  finally { f.password.value = ""; $("create-button").disabled = false; }
});
$("target").addEventListener("change", () => {
  $("reset-password").value = ""; $("reset-confirm").value = ""; $("manage-status").textContent = ""; updateControls();
});
async function manage(action, body, message) {
  const user = selected();
  if (!user || managing) return;
  managing = true; updateControls();
  try {
    await request("/v1/admin/users/" + encodeURIComponent(user.username) + "/" + action, {
      method:"POST", headers:{"Content-Type":"application/json"}, ...(body ? {body:JSON.stringify(body)} : {})
    });
    $("manage-status").textContent = message; await load();
  } catch(e) { $("manage-status").textContent = e.message; }
  finally {
    $("reset-password").value = ""; $("reset-confirm").value = ""; managing = false; updateControls();
  }
}
$("toggle-active").addEventListener("click", () => {
  const user = selected(); if (!user) return;
  const action = user.active ? "Deactivate" : "Reactivate";
  if (confirm(action + " " + user.username + "? Existing sessions will be revoked."))
    manage("status", {active:!user.active}, action + " completed: " + user.username);
});
$("revoke").addEventListener("click", () => {
  const user = selected(); if (!user) return;
  if (confirm("Sign out all sessions for " + user.username + "?"))
    manage("revoke", null, "Sessions revoked for " + user.username);
});
$("manage-user").addEventListener("submit", event => {
  event.preventDefault(); const user = selected(); if (!user) return;
  if ($("reset-password").value !== $("reset-confirm").value) {
    $("manage-status").textContent = "Passphrases do not match."; return;
  }
  if (confirm("Reset the passphrase and sign out all sessions for " + user.username + "?"))
    manage("password", {new_password:$("reset-password").value}, "Passphrase reset for " + user.username);
});
updateControls();
load();
