"use strict";
(() => {
  let pending;
  async function session() {
    if (!pending) pending = fetch("/v1/auth/me", {cache:"no-store"}).then(async r => {
      if (r.status === 401) { location.replace("/login"); throw new Error("Sign in required."); }
      if (!r.ok) throw new Error("Unable to load account.");
      return r.json();
    });
    return pending;
  }
  window.doctorFetch = async (path, options = {}) => {
    const user = await session();
    const headers = new Headers(options.headers || {});
    if (!["GET","HEAD","OPTIONS"].includes((options.method || "GET").toUpperCase())) {
      headers.set("X-DoctorAI-Request", "1");
      headers.set("X-DoctorAI-CSRF", user.csrf);
    }
    const response = await fetch(path, {...options, headers, cache:"no-store"});
    if (response.status === 401) location.replace("/login");
    return response;
  };
  session().then(user => {
    const nav = document.querySelector(".sidebar nav");
    if (nav && user.role === "admin" && !nav.querySelector('a[href="/admin"]')) {
      const link = document.createElement("a"); link.href = "/admin"; link.textContent = "Account administration"; nav.append(link);
    }
    if (nav && user.role === "admin" && !nav.querySelector('a[href="/observability"]')) {
      const link = document.createElement("a"); link.href = "/observability"; link.textContent = "Observability"; nav.append(link);
    }
    if (nav && user.role !== "admin") {
      nav.querySelector('a[href="/benchmark"]')?.remove();
      nav.querySelector('a[href="/observability"]')?.remove();
    }
    const box = document.createElement("div"); box.className = "account-box";
    const name = document.createElement("strong"); name.textContent = user.username;
    const role = document.createElement("span"); role.textContent = user.role === "admin" ? "Administrator" : "Reviewer";
    const logout = document.createElement("button"); logout.type = "button"; logout.className = "secondary"; logout.textContent = "Sign out";
    logout.addEventListener("click", async () => {
      logout.disabled = true;
      try {
        const response = await window.doctorFetch("/v1/auth/logout", {method:"POST"});
        if (!response.ok) throw new Error("Sign-out failed.");
        location.replace("/login");
      } catch (_) { logout.disabled = false; logout.textContent = "Retry sign out"; }
    });
    const settings = document.createElement("a"); settings.href = "/account"; settings.className = "account-settings"; settings.textContent = "Change passphrase";
    box.append(name, role, settings, logout);
    nav?.after(box);
  }).catch(() => {});
})();
