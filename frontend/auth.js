(() => {
  "use strict";

  const loginForm = document.getElementById("login-form");
  const registerForm = document.getElementById("register-form");
  const loginTab = document.getElementById("login-tab");
  const registerTab = document.getElementById("register-tab");
  const title = document.getElementById("auth-title");
  const status = document.getElementById("auth-status");
  const params = new URLSearchParams(location.search);
  const returnTo = getSafeReturnPath(params.get("return"));

  function getSafeReturnPath(value) {
    if (!value) {
      return "index.html#hero";
    }
    try {
      const target = new URL(value, location.href);
      if (
        target.origin === location.origin
        && target.pathname !== "/auth.html"
        && !target.pathname.endsWith("/auth.html")
    ) {
        return `${target.pathname}${target.search}${target.hash}`;
      }
    } catch {
      // Use the safe home route for malformed return paths.
    }
    return "index.html#hero";
  }

  function selectMode(mode) {
    const registering = mode === "register";
    loginForm.hidden = registering;
    registerForm.hidden = !registering;
    loginTab.setAttribute("aria-selected", String(!registering));
    registerTab.setAttribute("aria-selected", String(registering));
    title.textContent = registering ? "Create your account." : "Welcome back.";
    status.hidden = true;
    status.textContent = "";
  }

  function showMessage(message, isError = false) {
    status.textContent = message;
    status.dataset.kind = isError ? "error" : "success";
    status.hidden = false;
  }

  async function completeSignIn(message) {
    await window.MentalWellAuth.refreshSession();
    showMessage(message);
    try {
      if (window.opener && window.opener.location.origin === location.origin) {
        window.opener.postMessage(
          { type: "mentalwell:authenticated" },
          location.origin,
        );
        window.close();
        return;
      }
    } catch {
      // Fall back to the validated same-origin return page.
    }
    location.assign(returnTo);
  }

  loginTab.addEventListener("click", () => selectMode("login"));
  registerTab.addEventListener("click", () => selectMode("register"));

  document.querySelectorAll("[data-password-toggle]").forEach((toggle) => {
    toggle.addEventListener("click", () => {
      const input = document.getElementById(toggle.dataset.passwordToggle);
      const showing = input.type === "password";
      input.type = showing ? "text" : "password";
      toggle.setAttribute("aria-pressed", String(showing));
      toggle.setAttribute("aria-label", showing ? "Hide password" : "Show password");
    });
  });

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submit = loginForm.querySelector('button[type="submit"]');
    submit.disabled = true;
    try {
      await window.MentalWellAuth.request("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({
          email: loginForm.elements.email.value,
          password: loginForm.elements.password.value,
        }),
      });
      await completeSignIn("You're signed in. Your public identity remains Anonymous.");
    } catch (error) {
      showMessage(error.message, true);
    } finally {
      submit.disabled = false;
    }
  });

  registerForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submit = registerForm.querySelector('button[type="submit"]');
    submit.disabled = true;
    try {
      await window.MentalWellAuth.request("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          email: registerForm.elements.email.value,
          password: registerForm.elements.password.value,
          confirm_password: registerForm.elements.confirm_password.value,
        }),
      });
      await completeSignIn("Your account is ready. Your public identity remains Anonymous.");
    } catch (error) {
      showMessage(error.message, true);
    } finally {
      submit.disabled = false;
    }
  });

  selectMode(params.get("mode") === "register" ? "register" : "login");
})();
