(() => {
  "use strict";
  const Auth = window.GreenbookAuth;

  function showMessage(message, type = "error") {
    const box = document.getElementById("auth-message");
    if (!box) return;
    box.hidden = false;
    box.className = `auth-message ${type === "success" ? "success" : "error"}`;
    box.textContent = message;
  }

  function nextDestination(account) {
    return Auth.safeNext(account, new URLSearchParams(window.location.search).get("next"));
  }

  function fillDemo(role) {
    const email = document.getElementById("login-email");
    const password = document.getElementById("login-password");
    if (email) email.value = role === "educator" ? "educator@greenbook.demo" : "student@greenbook.demo";
    if (password) password.value = role === "educator" ? "Educator123!" : "Student123!";
    email?.focus();
  }

  async function setupLogin() {
    const form = document.getElementById("login-form");
    if (!form) return;
    await Auth.ready.catch(() => null);
    document.querySelectorAll("[data-demo-login]").forEach((button) => {
      button.addEventListener("click", () => fillDemo(button.dataset.demoLogin));
    });
    if (Auth.startupError?.()) showMessage(Auth.friendlyError(Auth.startupError()));
    if (new URLSearchParams(window.location.search).get("verified")) {
      showMessage("Email verified. You can now log in.", "success");
    }
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const submit = form.querySelector('button[type="submit"]');
      submit.disabled = true;
      submit.textContent = "Signing in…";
      const result = await Auth.login(form.elements.email.value, form.elements.password.value);
      if (!result.ok) {
        showMessage(result.error);
        submit.disabled = false;
        submit.textContent = "Log in";
        return;
      }
      showMessage("Signed in successfully.", "success");
      window.location.replace(nextDestination(result.user));
    });
  }

  async function setupSignup() {
    const form = document.getElementById("signup-form");
    if (!form) return;
    await Auth.ready.catch(() => null);
    const roleSelect = form.elements.role;
    const inviteField = document.getElementById("educator-invite-field");
    roleSelect?.addEventListener("change", () => {
      if (inviteField) inviteField.hidden = roleSelect.value !== "educator";
    });
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (form.elements.password.value !== form.elements.confirmPassword.value) {
        showMessage("The passwords do not match.");
        return;
      }
      const submit = form.querySelector('button[type="submit"]');
      submit.disabled = true;
      submit.textContent = "Creating account…";
      const result = await Auth.register({
        name: form.elements.name.value,
        email: form.elements.email.value,
        password: form.elements.password.value,
        role: form.elements.role.value,
        inviteCode: form.elements.inviteCode?.value,
      });
      if (!result.ok) {
        showMessage(result.error);
        submit.disabled = false;
        submit.textContent = "Create account";
        return;
      }
      if (result.needsEmailConfirmation) {
        showMessage("Check your email to verify the account, then return to log in.", "success");
        submit.textContent = "Verification email sent";
        return;
      }
      window.location.replace(Auth.destinationFor(result.user));
    });
  }

  async function setupForgotPassword() {
    const form = document.getElementById("reset-form");
    if (!form) return;
    await Auth.ready.catch(() => null);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const result = await Auth.requestPasswordReset(form.elements.email.value);
      showMessage(result.ok ? "Password reset instructions have been sent." : result.error, result.ok ? "success" : "error");
    });
  }

  async function setupUpdatePassword() {
    const form = document.getElementById("update-password-form");
    if (!form) return;
    await Auth.ready.catch(() => null);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (form.elements.password.value !== form.elements.confirmPassword.value) {
        showMessage("The passwords do not match.");
        return;
      }
      const result = await Auth.updatePassword(form.elements.password.value);
      if (!result.ok) {
        showMessage(result.error);
        return;
      }
      showMessage("Password updated. Redirecting to login…", "success");
      window.setTimeout(async () => {
        await Auth.logout();
      }, 1200);
    });
  }

  setupLogin();
  setupSignup();
  setupForgotPassword();
  setupUpdatePassword();
})();
