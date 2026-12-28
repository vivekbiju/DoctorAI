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
async function load() {
  try {
    const [users, events] = await Promise.all([request("/v1/admin/users"), request("/v1/admin/audit")]);
    $("users").replaceChildren(...users.map(u => row([u.username,u.role,format(u.created_at)])));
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
load();
