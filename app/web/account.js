"use strict";
const $ = id => document.getElementById(id);
$("change-password").addEventListener("submit", async event => {
  event.preventDefault();
  const current = $("current-password").value, password = $("new-password").value;
  if (password !== $("confirm-password").value) {
    $("password-status").textContent = "Passphrases do not match."; return;
  }
  if (!confirm("Change your passphrase and sign out all sessions?")) return;
  $("save-password").disabled = true;
  try {
    const response = await window.doctorFetch("/v1/auth/password", {method:"POST",
      headers:{"Content-Type":"application/json"},body:JSON.stringify({current_password:current,new_password:password})});
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Password change failed.");
    location.replace("/login");
  } catch(e) { $("password-status").textContent = e.message; }
  finally { $("change-password").reset(); $("save-password").disabled = false; }
});
