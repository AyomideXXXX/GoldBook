(() => {
  "use strict";

  const PUBLIC_PAGES = new Set(["login.html", "signup.html", "forgot-password.html", "reset-password.html"]);
  const EDUCATOR_ONLY_PAGES = new Set(["sessions.html"]);
  const CONFIG_CACHE_KEY = "greenbook_runtime_config_v2";
  const ACCOUNT_CACHE_PREFIX = "greenbook_account_v2_";
  const PENDING_EDUCATOR_KEY = "greenbook_pending_educator_claim_v2";
  const CONFIG_CACHE_MS = 30 * 60 * 1000;
  const ACCOUNT_CACHE_MS = 10 * 60 * 1000;
  const PENDING_EDUCATOR_MS = 2 * 60 * 60 * 1000;

  let client = null;
  let session = null;
  let user = null;
  let me = null;
  let freshMePromise = Promise.resolve(null);
  let startupError = null;

  // Turns low-level failures into a message a student can act on.
  function friendlyError(error) {
    const text = String(error?.message || error || "");
    if (/invalid login credentials/i.test(text)) return "Email or password is wrong.";
    if (/email not confirmed/i.test(text)) return "Confirm your email first: open the link GoldBook sent you, then log in.";
    if (/failed to fetch|networkerror|load failed/i.test(text)) return "GoldBook couldn't reach the server. Check your internet connection and try again.";
    if (/did not load/i.test(text)) return "GoldBook couldn't load its sign-in tools. Refresh the page (Ctrl+F5); if it keeps happening, check your internet connection or turn off any ad blocker for this site.";
    if (/configuration is incomplete/i.test(text)) return `GoldBook isn't set up correctly on the server. ${text}`;
    return text || "Something went wrong while signing in. Please try again.";
  }

  function pageName() {
    return window.location.pathname.split("/").pop() || "dashboard.html";
  }

  const protectedPage = !PUBLIC_PAGES.has(pageName());
  if (protectedPage) document.documentElement.classList.add("auth-pending");

  function parseStoredJson(key) {
    try {
      return JSON.parse(localStorage.getItem(key) || "null");
    } catch {
      return null;
    }
  }

  function looksLikeRealConfig(config) {
    const url = String(config?.supabaseUrl || "");
    const key = String(config?.supabasePublishableKey || "");
    return /^https:\/\/[a-z0-9-]+\.supabase\.co$/i.test(url)
      && key.length > 20
      && !/YOUR_PROJECT_REF|REPLACE_ME/i.test(`${url} ${key}`);
  }

  async function loadConfig() {
    const cached = parseStoredJson(CONFIG_CACHE_KEY);
    if (cached?.savedAt && Date.now() - cached.savedAt < CONFIG_CACHE_MS && looksLikeRealConfig(cached.config)) {
      return cached.config;
    }

    const response = await fetch("/api/config", { cache: "default" });
    const config = await response.json();
    const missing = Array.isArray(config.missing) ? config.missing : [];
    if (!response.ok || !config.configured || !looksLikeRealConfig(config)) {
      const detail = missing.length ? ` Missing: ${missing.join(", ")}.` : " Replace the placeholder Supabase URL/key in .env.";
      throw new Error(`GoldBook configuration is incomplete.${detail}`);
    }
    try {
      localStorage.setItem(CONFIG_CACHE_KEY, JSON.stringify({ savedAt: Date.now(), config }));
    } catch {
      // Configuration caching is an optimization only.
    }
    if (!window.supabase?.createClient) throw new Error("Supabase client library did not load.");
    return config;
  }

  async function getAccessToken() {
    if (session?.access_token) return session.access_token;
    if (!client) return null;
    const result = await client.auth.getSession();
    session = result.data.session;
    return session?.access_token || null;
  }

  async function authenticatedFetch(url, options = {}) {
    const token = await getAccessToken();
    const headers = { ...(options.headers || {}) };
    if (token) headers.Authorization = `Bearer ${token}`;
    if (options.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
    return fetch(url, { ...options, headers });
  }

  function accountCacheKey(userId) {
    return `${ACCOUNT_CACHE_PREFIX}${userId}`;
  }

  function restoreCachedMe(userId) {
    if (!userId) return null;
    const cached = parseStoredJson(accountCacheKey(userId));
    if (!cached?.savedAt || Date.now() - cached.savedAt > ACCOUNT_CACHE_MS) return null;
    if (cached.payload?.user?.id !== userId) return null;
    return cached.payload;
  }

  function rememberMe(payload) {
    const userId = payload?.user?.id;
    if (!userId) return;
    try {
      localStorage.setItem(accountCacheKey(userId), JSON.stringify({ savedAt: Date.now(), payload }));
    } catch {
      // Account caching is an optimization only.
    }
  }

  function forgetMe(userId) {
    if (!userId) return;
    try { localStorage.removeItem(accountCacheKey(userId)); } catch { /* ignore */ }
  }

  function rememberPendingEducator(email, inviteCode) {
    try {
      localStorage.setItem(PENDING_EDUCATOR_KEY, JSON.stringify({
        email: String(email || "").trim().toLowerCase(),
        inviteCode: String(inviteCode || ""),
        savedAt: Date.now(),
      }));
    } catch {
      // If storage is unavailable, immediate-session educator signup still works.
    }
  }

  function pendingEducator() {
    const pending = parseStoredJson(PENDING_EDUCATOR_KEY);
    if (!pending?.savedAt || Date.now() - pending.savedAt > PENDING_EDUCATOR_MS) {
      clearPendingEducator();
      return null;
    }
    return pending;
  }

  function clearPendingEducator() {
    try { localStorage.removeItem(PENDING_EDUCATOR_KEY); } catch { /* ignore */ }
  }

  function useMe(payload) {
    me = payload || null;
    user = payload?.user || null;
    if (user?.role) document.documentElement.dataset.authRole = user.role;
  }

  function updateCurrentUser(patch = {}) {
    if (!user || !patch || typeof patch !== "object") return user;
    user = { ...user, ...patch };
    me = { ...(me || {}), user };
    rememberMe(me);
    applyNavigation();
    return user;
  }

  async function loadMe() {
    if (!session) {
      useMe(null);
      return null;
    }
    const response = await authenticatedFetch("/api/me", { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok) {
      if (response.status === 401) {
        forgetMe(session?.user?.id);
        await client.auth.signOut();
        session = null;
      }
      throw new Error(payload.error || "Unable to load your GoldBook account.");
    }
    useMe(payload);
    rememberMe(payload);
    return payload;
  }

  function destinationFor(account = user) {
    return account?.role === "educator" || account?.role === "admin" ? "sessions.html" : "dashboard.html";
  }

  function safeNext(account, value) {
    const next = String(value || "");
    if (!/^[a-z0-9-]+\.html(?:\?.*)?$/i.test(next)) return destinationFor(account);
    const nextPage = next.split("?")[0];
    if (account?.role === "student" && EDUCATOR_ONLY_PAGES.has(nextPage)) return destinationFor(account);
    return next;
  }

  function initials(name) {
    return String(name || "")
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0].toUpperCase())
      .join("");
  }

  function applyNavigation() {
    if (!user || !document.body) return;
    const educator = user.role === "educator" || user.role === "admin";
    document.body.classList.remove("role-student", "role-educator", "role-admin");
    document.body.classList.add(`role-${user.role}`);

    document.querySelectorAll('[data-role-only="educator"]').forEach((element) => {
      element.hidden = !educator;
    });
    document.querySelectorAll('[data-role-only="student"]').forEach((element) => {
      element.hidden = user.role !== "student";
    });
    // Workspace is educator-only everywhere, including the Dashboard and sidebar.
    document.querySelectorAll('a[href="sessions.html"]').forEach((element) => {
      element.hidden = !educator;
    });

    document.querySelectorAll(".nav-eyebrow").forEach((element) => {
      if (["Educator", "Classroom"].includes(element.textContent.trim())) {
        element.textContent = educator ? "Educator" : "Classroom";
      }
    });

    const note = document.querySelector(".demo-note");
    if (note) {
      note.innerHTML = educator
        ? "<strong>Educator account</strong><span>Class analytics, assignments, sessions, and announcements are connected to your educator account.</span>"
        : "<strong>Student account</strong><span>Your scores, Revisitor history, ScholarFind profile, assignments, and submissions are saved to your account.</span>";
    }

    const footer = document.querySelector(".nav-footer");
    if (footer) {
      footer.innerHTML = "";
      const card = document.createElement("div");
      card.className = "nav-user-card";
      const avatar = document.createElement("span");
      avatar.className = "nav-user-avatar";
      avatar.textContent = initials(user.name);
      const copy = document.createElement("span");
      copy.className = "nav-user-copy";
      const name = document.createElement("strong");
      name.textContent = user.name;
      const role = document.createElement("small");
      role.textContent = `${educator ? "Educator" : "Student"} account`;
      copy.append(name, role);
      card.append(avatar, copy);
      const button = document.createElement("button");
      button.type = "button";
      button.className = "nav-logout-button";
      button.textContent = "Log out";
      button.addEventListener("click", logout);
      footer.append(card, button);
    }

    document.querySelectorAll("[data-current-role]").forEach((element) => {
      element.textContent = educator ? "Educator" : "Student";
    });
    document.querySelectorAll("[data-current-user]").forEach((element) => {
      element.textContent = user.name;
    });
  }

  async function decorateNavigation() {
    await ready;
    applyNavigation();
  }

  function scheduleFreshAccount() {
    freshMePromise = new Promise((resolve) => {
      const refresh = async () => {
        try {
          const payload = await loadMe();
          applyNavigation();
          window.dispatchEvent(new CustomEvent("greenbook:account-refreshed", { detail: payload }));
          resolve(payload);
        } catch (error) {
          console.warn("GoldBook account refresh deferred:", error);
          resolve(null);
        }
      };
      if ("requestIdleCallback" in window) {
        window.requestIdleCallback(refresh, { timeout: 1500 });
      } else {
        window.setTimeout(refresh, 650);
      }
    });
    return freshMePromise;
  }

  async function validateEducatorInvite(inviteCode) {
    const response = await fetch("/api/auth/validate-educator-invite", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ inviteCode: String(inviteCode || "") }),
    });
    let payload = {};
    try { payload = await response.json(); } catch { /* use fallback message */ }
    return response.ok
      ? { ok: true }
      : { ok: false, error: payload.error || "Unable to validate the educator invitation." };
  }

  async function claimPendingEducator() {
    const pending = pendingEducator();
    if (!pending || !session) return { ok: true, skipped: true };
    const signedInEmail = String(session.user?.email || "").trim().toLowerCase();
    if (pending.email && signedInEmail && pending.email !== signedInEmail) {
      return { ok: true, skipped: true };
    }
    const claim = await claimEducator(pending.inviteCode);
    if (claim.ok) clearPendingEducator();
    return claim;
  }

  async function login(email, password) {
    try {
      return await loginInner(email, password);
    } catch (error) {
      console.error("GoldBook login failed:", error);
      return { ok: false, error: friendlyError(error) };
    }
  }

  async function loginInner(email, password) {
    await ready;
    if (!client) return { ok: false, error: friendlyError(startupError || "GoldBook couldn't start its sign-in service.") };
    const { data, error } = await client.auth.signInWithPassword({ email: String(email).trim(), password: String(password) });
    if (error) return { ok: false, error: friendlyError(error) };
    session = data.session;

    const pending = pendingEducator();
    const matchingPending = pending
      && String(pending.email || "").toLowerCase() === String(data.user?.email || "").toLowerCase();
    if (matchingPending) {
      const claim = await claimPendingEducator();
      if (!claim.ok) {
        await client.auth.signOut();
        session = null;
        return { ok: false, error: `${claim.error} Your account was created, but educator access could not be activated.` };
      }
    }

    await loadMe();
    return { ok: true, user };
  }

  async function register(details) {
    try {
      await ready;
      if (!client) return { ok: false, error: friendlyError(startupError || "GoldBook couldn't start its sign-in service.") };
      return await registerInner(details);
    } catch (error) {
      console.error("GoldBook signup failed:", error);
      return { ok: false, error: friendlyError(error) };
    }
  }

  async function registerInner({ name, email, password, role, inviteCode }) {
    await ready;
    const normalizedEmail = String(email).trim();
    const educator = role === "educator";

    if (educator) {
      if (!inviteCode) return { ok: false, error: "An educator invite code is required." };
      const validation = await validateEducatorInvite(inviteCode);
      if (!validation.ok) return validation;
      // Keep the claim across the email-verification redirect, which may open a new tab.
      rememberPendingEducator(normalizedEmail, inviteCode);
    }

    const redirectTo = `${window.location.origin}/login.html?verified=1`;
    const { data, error } = await client.auth.signUp({
      email: normalizedEmail,
      password: String(password),
      options: { emailRedirectTo: redirectTo, data: { full_name: String(name).trim() } },
    });
    if (error) {
      if (educator) clearPendingEducator();
      return { ok: false, error: error.message };
    }

    session = data.session;
    if (educator && session) {
      const claim = await claimPendingEducator();
      if (!claim.ok) return claim;
    }
    if (session) await loadMe();
    return { ok: true, user, needsEmailConfirmation: !session };
  }

  async function claimEducator(inviteCode) {
    const response = await authenticatedFetch("/api/auth/claim-educator", {
      method: "POST",
      body: JSON.stringify({ inviteCode }),
    });
    const payload = await response.json();
    if (!response.ok) return { ok: false, error: payload.error || "Unable to claim educator access." };
    user = payload.user;
    me = { ...(me || {}), user };
    document.documentElement.dataset.authRole = user.role;
    rememberMe(me);
    clearPendingEducator();
    applyNavigation();
    return { ok: true, user };
  }

  async function requestPasswordReset(email) {
    await ready;
    const { error } = await client.auth.resetPasswordForEmail(String(email).trim(), {
      redirectTo: `${window.location.origin}/reset-password.html`,
    });
    return error ? { ok: false, error: error.message } : { ok: true };
  }

  async function updatePassword(password) {
    await ready;
    const { error } = await client.auth.updateUser({ password: String(password) });
    return error ? { ok: false, error: error.message } : { ok: true };
  }

  async function logout() {
    const userId = session?.user?.id || user?.id;
    forgetMe(userId);
    if (client) await client.auth.signOut();
    window.location.href = "login.html";
  }

  const ready = (async () => {
    try {
      const config = await loadConfig();
      if (!window.supabase?.createClient) throw new Error("Supabase client library did not load.");
      client = window.supabase.createClient(config.supabaseUrl, config.supabasePublishableKey, {
        auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true },
      });

      const result = await client.auth.getSession();
      session = result.data.session;
      const page = pageName();
      if (!PUBLIC_PAGES.has(page) && !session) {
        const next = encodeURIComponent(`${page}${window.location.search || ""}`);
        window.location.replace(`login.html?next=${next}`);
        return;
      }

      if (session) {
        // Complete an educator signup after email verification even when the
        // verification link opened in a different browser tab.
        const pending = pendingEducator();
        const signedInEmail = String(session.user?.email || "").trim().toLowerCase();
        if (pending && (!pending.email || pending.email === signedInEmail)) {
          const claim = await claimPendingEducator();
          if (!claim.ok) console.warn("Educator access claim is still pending:", claim.error);
        }

        const cachedMe = restoreCachedMe(session.user?.id);
        if (cachedMe) useMe(cachedMe);

        // First visit and educator-only routes require a fresh profile before display.
        if (!cachedMe || EDUCATOR_ONLY_PAGES.has(page)) {
          await loadMe();
        } else {
          scheduleFreshAccount();
        }

        if (user?.role === "student" && EDUCATOR_ONLY_PAGES.has(page)) {
          window.location.replace("dashboard.html?notice=educator-only");
          return;
        }
      }

      client.auth.onAuthStateChange((event, nextSession) => {
        session = nextSession;
        if (event === "SIGNED_OUT" && !PUBLIC_PAGES.has(pageName())) window.location.replace("login.html");
      });
    } catch (error) {
      console.error(error);
      startupError = error;
      if (!PUBLIC_PAGES.has(pageName())) {
        document.addEventListener("DOMContentLoaded", () => {
          document.documentElement.classList.remove("auth-pending");
          document.body.innerHTML = `<main class="auth-screen"><section class="auth-card"><h1>Configuration required</h1><p>${error.message}</p><p>Complete <code>.env</code> using <code>.env.example</code>.</p></section></main>`;
        }, { once: true });
      }
      throw error;
    }
  })();

  document.addEventListener("DOMContentLoaded", async () => {
    try {
      await decorateNavigation();
    } catch (error) {
      console.error(error);
    } finally {
      document.documentElement.classList.remove("auth-pending");
    }
  }, { once: true });

  window.GreenbookAuth = {
    ready,
    startupError: () => startupError,
    friendlyError,
    getClient: () => client,
    getSession: () => session,
    getAccessToken,
    authenticatedFetch,
    currentUser: () => user,
    currentAccount: () => me,
    updateCurrentUser,
    whenFresh: () => freshMePromise,
    isEducator: () => user?.role === "educator" || user?.role === "admin",
    isStudent: () => user?.role === "student",
    login,
    register,
    requestPasswordReset,
    updatePassword,
    claimEducator,
    logout,
    destinationFor,
    safeNext,
    pageName,
  };
})();
