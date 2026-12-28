(() => {
  "use strict";
  const MAX_ACTIVITIES = 200;
  let activityCache = null;

  async function api(url, options = {}) {
    await window.GreenbookAuth.ready;
    const response = await window.GreenbookAuth.authenticatedFetch(url, options);
    let data;
    try { data = await response.json(); } catch { data = { error: "The server returned an unreadable response." }; }
    if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
    return data;
  }

  async function getActivities(force = false) {
    if (activityCache && !force) return activityCache;
    const data = await api(`/api/activity?limit=${MAX_ACTIVITIES}`);
    activityCache = data.activities || [];
    return activityCache;
  }

  function sanitizeDetails(details) {
    if (!Array.isArray(details)) return [];
    return details.map((item) => ({
      question_id: item.question_id,
      section: item.section,
      domain: item.domain,
      skill: item.skill,
      difficulty: item.difficulty,
      submitted_answer: item.submitted_answer ?? null,
      correct: Boolean(item.correct),
    }));
  }

  async function recordActivity(activity) {
    const data = await api("/api/activity", {
      method: "POST",
      body: JSON.stringify({ ...activity, details: sanitizeDetails(activity.details) }),
    });
    activityCache = null;
    if (["diagnostic", "practice-test"].includes(activity.type) && data.grade?.section_summary) {
      window.GreenbookAuth.updateCurrentUser?.({
        projectedEnglish: data.grade.section_summary.English?.projected_score ?? null,
        projectedMath: data.grade.section_summary.Math?.projected_score ?? null,
      });
    }
    return data.activity;
  }

  async function clearActivities() {
    await api("/api/activity", { method: "DELETE" });
    activityCache = [];
  }

  function allAttempts(activities = []) {
    return activities.flatMap((activity) => Array.isArray(activity.details) ? activity.details : []);
  }

  async function loadState(key) {
    const data = await api(`/api/state/${encodeURIComponent(key)}`);
    return data.payload;
  }

  async function saveState(key, payload) {
    return api(`/api/state/${encodeURIComponent(key)}`, { method: "PUT", body: JSON.stringify({ payload }) });
  }

  async function deleteState(key) {
    return api(`/api/state/${encodeURIComponent(key)}`, { method: "DELETE" });
  }

  function scoreFromAccuracy(correct, total) {
    if (!total) return null;
    return Math.max(200, Math.min(800, Math.round((200 + 600 * (correct / total)) / 10) * 10));
  }

  function formatDuration(totalSeconds) {
    const seconds = Math.max(0, Math.floor(Number(totalSeconds) || 0));
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const remaining = seconds % 60;
    return (hours ? [hours, minutes, remaining] : [minutes, remaining]).map((value) => String(value).padStart(2, "0")).join(":");
  }

  function formatDate(iso) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "—";
    return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" }).format(date);
  }

  function showToast(message, type = "info") {
    const toast = document.getElementById("toast");
    if (!toast) return;
    toast.textContent = message;
    toast.className = `toast show ${type === "error" ? "error" : ""}`;
    window.clearTimeout(showToast.timer);
    showToast.timer = window.setTimeout(() => { toast.className = "toast"; }, 3200);
  }

  function createChoiceButtons(container, question, selectedAnswer, onSelect, reveal = null) {
    container.innerHTML = "";
    if (window.GoldBookFigures) window.GoldBookFigures.attach(container, question);
    Object.entries(question.choices).forEach(([letter, text]) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "choice-button";
      if (selectedAnswer === letter) button.classList.add("selected");
      if (reveal) {
        if (letter === reveal.correctAnswer) button.classList.add("correct-choice");
        if (letter === selectedAnswer && selectedAnswer !== reveal.correctAnswer) button.classList.add("incorrect-choice");
        button.disabled = true;
      }
      const letterSpan = document.createElement("span");
      letterSpan.className = "choice-letter";
      letterSpan.textContent = letter;
      const textSpan = document.createElement("span");
      textSpan.textContent = text;
      button.append(letterSpan, textSpan);
      if (!reveal) button.addEventListener("click", () => onSelect(letter));
      container.appendChild(button);
    });
  }

  function renderDomainBars(container, domains, emptyText = "No domain results yet.") {
    container.innerHTML = "";
    if (!domains?.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state compact";
      empty.textContent = emptyText;
      container.appendChild(empty);
      return;
    }
    domains.forEach((item) => {
      const row = document.createElement("div");
      row.className = "domain-row";
      const label = document.createElement("div");
      label.className = "domain-label";
      const name = document.createElement("span");
      name.textContent = `${item.section ? `${item.section} — ` : ""}${item.domain}`;
      const value = document.createElement("strong");
      value.textContent = `${item.percentage}% (${item.correct}/${item.total})`;
      label.append(name, value);
      const track = document.createElement("div");
      track.className = "bar-track";
      const fill = document.createElement("span");
      fill.style.width = `${Math.max(0, Math.min(100, item.percentage))}%`;
      if (item.percentage < 60) fill.classList.add("weak");
      track.appendChild(fill);
      row.append(label, track);
      container.appendChild(row);
    });
  }

  function setText(id, value) {
    const element = document.getElementById(id);
    if (element) element.textContent = value;
  }

  function setupNavigation() {
    const sidebar = document.getElementById("sidebar");
    const scrim = document.getElementById("nav-scrim");
    const toggle = document.getElementById("nav-toggle");
    const close = document.getElementById("nav-close");
    if (!sidebar || !scrim || !toggle) return;
    const openNav = () => { sidebar.classList.add("open"); scrim.hidden = false; toggle.setAttribute("aria-expanded", "true"); };
    const closeNav = () => { sidebar.classList.remove("open"); scrim.hidden = true; toggle.setAttribute("aria-expanded", "false"); };
    toggle.addEventListener("click", openNav);
    close?.addEventListener("click", closeNav);
    scrim.addEventListener("click", closeNav);
    sidebar.querySelectorAll("a").forEach((link) => link.addEventListener("click", closeNav));
  }

  document.addEventListener("DOMContentLoaded", () => {
    setupNavigation();
    const notice = new URLSearchParams(window.location.search).get("notice");
    if (notice === "educator-only") showToast("The educator workspace is available only to educator accounts.", "error");
  });

  window.Greenbook = {
    api, getActivities, recordActivity, clearActivities, allAttempts,
    loadState, saveState, deleteState,
    scoreFromAccuracy, formatDuration, formatDate, showToast,
    createChoiceButtons, renderDomainBars, setText,
  };
})();
