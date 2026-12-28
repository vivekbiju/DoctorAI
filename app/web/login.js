"use strict";
const form = document.getElementById("login-form");
const error = document.getElementById("login-error");
const button = document.getElementById("sign-in");
form.addEventListener("submit", async event => {
  event.preventDefault(); button.disabled = true; error.hidden = true;
  try {
    const r = await fetch("/v1/auth/login", {method:"POST", headers:{"Content-Type":"application/json","X-DoctorAI-Request":"1"},
      body:JSON.stringify({username:form.username.value,password:form.password.value}), cache:"no-store"});
    const data = await r.json();
    if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Sign in failed.");
    location.replace("/");
  } catch (e) { error.textContent = e.message || "Sign in failed."; error.hidden = false; }
  finally { form.password.value = ""; button.disabled = false; }
});
