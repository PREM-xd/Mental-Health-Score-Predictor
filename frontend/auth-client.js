(() => {
  "use strict";

  const API_BASE = window.MENTALWELL_API_BASE
    || `${location.protocol}//${location.hostname}:8000`;
  let csrfToken = null;
  let currentUser = null;

  function updateNavigation() {
    for (const navigation of document.querySelectorAll("[data-auth-nav]")) {
      const signedIn = currentUser !== null;
      navigation.querySelector("[data-auth-guest]")?.toggleAttribute("hidden", signedIn);
      navigation.querySelector("[data-auth-user]")?.toggleAttribute("hidden", !signedIn);
    }
  }

  function publishAuthState() {
    updateNavigation();
    window.dispatchEvent(
      new CustomEvent("mentalwell:auth-state", {
        detail: { authenticated: currentUser !== null },
      }),
    );
  }

  async function getCsrfToken() {
    if (csrfToken) {
      return csrfToken;
    }
    let response;
    try {
      response = await fetch(`${API_BASE}/api/auth/csrf`, {
        credentials: "include",
        cache: "no-store",
      });
    } catch {
      throw new Error("Can't reach the MentalWell API. Check that the backend is running.");
    }
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || "Could not initialize a secure session.");
    }
    csrfToken = data.csrf_token;
    return csrfToken;
  }

  async function request(path, options = {}) {
    const fetchOptions = { ...options };
    const method = (fetchOptions.method || "GET").toUpperCase();
    const headers = new Headers(fetchOptions.headers || {});
    if (fetchOptions.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
      headers.set("X-CSRF-Token", await getCsrfToken());
    }

    let response;
    try {
      response = await fetch(`${API_BASE}${path}`, {
        ...fetchOptions,
        method,
        headers,
        credentials: "include",
        cache: "no-store",
      });
    } catch {
      throw new Error("Can't reach the MentalWell API. Check that the backend is running.");
    }

    if (response.status === 204) {
      return null;
    }
    let data;
    try {
      data = await response.json();
    } catch {
      throw new Error("The server returned an unreadable response.");
    }
    if (!response.ok) {
      throw new Error(data.detail || "The request could not be completed.");
    }
    return data;
  }

  async function refreshSession() {
    try {
      const session = await request("/api/auth/me");
      currentUser = session.authenticated ? { identity: session.identity } : null;
    } catch {
      currentUser = null;
    }
    publishAuthState();
    return currentUser;
  }

  async function logout() {
    await request("/api/auth/logout", { method: "POST" });
    currentUser = null;
    publishAuthState();
  }

  const ready = (async () => {
    try {
      await getCsrfToken();
    } catch {
      // Requests show the actionable network or configuration error to the user.
    }
    await refreshSession();
  })();

  document.addEventListener("click", async (event) => {
    const button = event.target instanceof Element
      ? event.target.closest("[data-auth-logout]")
      : null;
    if (!button) {
      return;
    }
    button.disabled = true;
    try {
      await logout();
      window.location.assign("index.html#hero");
    } catch (error) {
      const status = document.querySelector("[data-auth-status]");
      if (status) {
        status.textContent = error.message;
        status.hidden = false;
      }
    } finally {
      button.disabled = false;
    }
  });

  window.MentalWellAuth = {
    ready,
    request,
    refreshSession,
    get currentUser() {
      return currentUser;
    },
    get authenticated() {
      return currentUser !== null;
    },
  };
})();
