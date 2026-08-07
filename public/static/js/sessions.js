(() => {
  "use strict";
  const GB = window.Greenbook;
  const Auth = window.GreenbookAuth;
  let overview = { classes: [], students: [], focus: [], assignments: {} };
  let sessions = [];
  let showCompleted = false;
  const average = (values) => { const rows = values.filter(Number.isFinite); return rows.length ? Math.round(rows.reduce((a, b) => a + b, 0) / rows.length) : null; };
  const totalFor = (student) => Number.isFinite(student.total) ? student.total : Number.isFinite(student.english) && Number.isFinite(student.math) ? student.english + student.math : null;
  const band = (score) => !Number.isFinite(score) ? "incomplete" : score >= 1400 ? "high" : score >= 1200 ? "on-track" : "support";
  const initials = (name) => String(name || "").split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]).join("").toUpperCase();

  function renderSummary() {
    const students = overview.students || [];
    const selectedClass = overview.classes?.[0];
    GB.setText("class-name", selectedClass?.name || "Your classes");
    GB.setText("educator-student-count", students.length);
    GB.setText("educator-student-detail", `${overview.classes?.length || 0} active class${overview.classes?.length === 1 ? "" : "es"}`);
    const totals = students.map(totalFor); const avgTotal = average(totals);
    GB.setText("educator-average-score", avgTotal || "—");
    GB.setText("educator-score-detail", avgTotal ? `Based on ${totals.filter(Number.isFinite).length} complete projections` : "Students need English and Math results");
    const assignment = overview.assignments || {};
    const assigned = (assignment.active || 0) * Math.max(1, students.length);
    const completed = assignment.submissions || 0;
    GB.setText("educator-completion-rate", assigned ? `${Math.min(100, Math.round(100 * completed / assigned))}%` : "—");
    GB.setText("educator-completion-detail", `${completed} recorded submissions`);
    const upcoming = sessions.filter((item) => item.status === "scheduled" && new Date(item.startsAt) >= new Date()).sort((a, b) => new Date(a.startsAt) - new Date(b.startsAt))[0];
    if (upcoming) {
      GB.setText("educator-next-session", new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" }).format(new Date(upcoming.startsAt)));
      GB.setText("educator-next-session-detail", `${upcoming.title} · ${new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(new Date(upcoming.startsAt))}`);
    } else { GB.setText("educator-next-session", "—"); GB.setText("educator-next-session-detail", "Nothing scheduled"); }
    const english = average(students.map((s) => s.english)); const math = average(students.map((s) => s.math));
    GB.setText("class-english-average", english || "—"); GB.setText("class-math-average", math || "—");
    document.getElementById("class-english-bar").style.width = english ? `${Math.max(0, Math.min(100, (english - 200) / 6))}%` : "0%";
    document.getElementById("class-math-bar").style.width = math ? `${Math.max(0, Math.min(100, (math - 200) / 6))}%` : "0%";
  }

  function renderDistribution() {
    const rows = [{ label: "1400–1600", test: (x) => x >= 1400 }, { label: "1200–1390", test: (x) => x >= 1200 && x < 1400 }, { label: "1000–1190", test: (x) => x >= 1000 && x < 1200 }, { label: "Below 1000", test: (x) => x < 1000 }, { label: "Incomplete", test: (x) => !Number.isFinite(x) }]
      .map((item) => ({ ...item, count: overview.students.filter((s) => item.test(totalFor(s))).length }));
    const max = Math.max(1, ...rows.map((r) => r.count)); const host = document.getElementById("score-distribution"); host.innerHTML = "";
    rows.forEach((item) => { const row = document.createElement("div"); row.className = "distribution-row"; row.innerHTML = `<span>${item.label}</span><div class="distribution-track"><span style="width:${100 * item.count / max}%"></span></div><strong>${item.count}</strong>`; host.appendChild(row); });
  }

  function renderFocus() {
    const host = document.getElementById("focus-summary"); host.innerHTML = '<div class="focus-summary-heading">Lowest class skill areas</div>';
    const rows = overview.focus || [];
    if (!rows.length) { host.insertAdjacentHTML("beforeend", "<div><span>No attempts yet</span><strong>—</strong></div>"); return; }
    rows.slice(0, 4).forEach((item) => { const row = document.createElement("div"); row.innerHTML = `<span>${item.skill}</span><strong>${item.accuracy}%</strong>`; host.appendChild(row); });
  }

  function renderRoster() {
    const query = document.getElementById("student-search").value.trim().toLowerCase(); const filter = document.getElementById("student-performance-filter").value;
    const rows = overview.students.filter((s) => (!query || `${s.name} ${s.email}`.toLowerCase().includes(query)) && (filter === "all" || filter === band(totalFor(s))));
    const body = document.getElementById("student-table-body"); body.innerHTML = "";
    if (!rows.length) { body.innerHTML = '<tr><td colspan="7" class="educator-table-empty">No learners match those filters.</td></tr>'; return; }
    rows.forEach((s) => {
      const total = totalFor(s); const tr = document.createElement("tr");
      const last = s.lastActive ? `Last active ${GB.formatDate(s.lastActive)}` : "No recorded attempts";
      tr.innerHTML = `<td><div class="learner-cell"><span class="learner-avatar">${initials(s.name)}</span><div><strong>${s.name}</strong><small>${last}</small></div></div></td><td class="score-cell">${total ?? "—"}</td><td class="mono-cell">${s.english ?? "—"} / ${s.math ?? "—"}</td><td class="mono-cell">${s.accuracy == null ? "—" : `${s.accuracy}%`}</td><td><div class="table-progress"><span>${s.completed}/${s.assigned}</span><div><span style="width:${100 * s.completed / Math.max(1, s.assigned)}%"></span></div></div></td><td>${s.attempted ? `${s.attempted} attempts` : "Start training"}</td><td><span class="educator-status educator-status-${band(total)}">${band(total).replace("-", " ")}</span></td>`;
      body.appendChild(tr);
    });
  }

  function renderSessions() {
    const host = document.getElementById("session-list"); host.innerHTML = "";
    document.getElementById("show-completed-sessions").textContent = showCompleted ? "Hide completed" : "Show completed";
    const rows = sessions.filter((s) => showCompleted || s.status !== "completed").sort((a, b) => new Date(a.startsAt) - new Date(b.startsAt));
    if (!rows.length) { host.innerHTML = '<div class="empty-state compact">No sessions to display.</div>'; return; }
    rows.forEach((item) => {
      const card = document.createElement("article"); card.className = `educator-list-card${item.status === "completed" ? " is-completed" : ""}`;
      const date = new Date(item.startsAt);
      card.innerHTML = `<div class="session-date-block"><span>${new Intl.DateTimeFormat(undefined, { month: "short" }).format(date)}</span><strong>${date.getDate()}</strong><small>${new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(date)}</small></div><div class="educator-list-card-content"><div class="educator-list-card-top"><div><h3>${item.title}</h3><p>${item.focus}</p></div><span class="educator-status educator-status-${item.status === "completed" ? "completed" : "on-track"}">${item.status}</span></div><div class="educator-card-meta"><span>${item.className || "All classes"}</span><span>${item.format}</span><span>${item.duration} minutes</span></div>${item.notes ? `<p class="educator-card-notes">${item.notes}</p>` : ""}<div class="educator-card-actions"></div></div>`;
      const actions = card.querySelector(".educator-card-actions");
      if (item.status !== "completed") actions.appendChild(button("Mark completed", "btn ghost compact-btn", () => changeSession(item.id, { status: "completed" })));
      actions.appendChild(button("Delete", "text-button danger-inline", () => deleteSession(item)));
      host.appendChild(card);
    });
  }

  function button(text, className, handler) { const b = document.createElement("button"); b.type = "button"; b.className = className; b.textContent = text; b.addEventListener("click", handler); return b; }
  async function changeSession(id, payload) { try { await GB.api(`/api/sessions/${id}`, { method: "PATCH", body: JSON.stringify(payload) }); await load(); } catch (error) { GB.showToast(error.message, "error"); } }
  async function deleteSession(item) { if (!window.confirm(`Delete “${item.title}”?`)) return; try { await GB.api(`/api/sessions/${item.id}`, { method: "DELETE" }); await load(); } catch (error) { GB.showToast(error.message, "error"); } }

  function defaultDate() { const field = document.querySelector('#session-form [name="startsAt"]'); if (field.value) return; const date = new Date(Date.now() + 86400000); date.setHours(16, 0, 0, 0); field.value = new Date(date - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16); }
  async function saveSession() {
    const form = document.getElementById("session-form"); if (!form.reportValidity()) return; const data = new FormData(form);
    try { await GB.api("/api/sessions", { method: "POST", body: JSON.stringify({ title: data.get("title"), focus: data.get("focus"), startsAt: new Date(String(data.get("startsAt"))).toISOString(), duration: Number(data.get("duration")), format: data.get("format"), notes: data.get("notes"), classId: data.get("classId") || null }) }); form.reset(); document.getElementById("session-dialog").close(); GB.showToast("Session scheduled."); await load(); }
    catch (error) { GB.showToast(error.message, "error"); }
  }

  async function load() {
    const [overviewData, sessionsData] = await Promise.all([GB.api("/api/educator/overview"), GB.api("/api/sessions")]);
    overview = overviewData; sessions = sessionsData.sessions || [];
    renderSummary(); renderDistribution(); renderFocus(); renderRoster(); renderSessions();
  }

  document.addEventListener("DOMContentLoaded", async () => {
    await Auth.ready;
    document.querySelector(".notice").textContent = "Class analytics, assessment history, assignments, and sessions are loaded from PostgreSQL for learners enrolled in your classes.";
    document.querySelector(".page-sub").textContent = "Review enrolled learners, current score projections, assignment completion, and scheduled support sessions.";
    document.getElementById("reset-educator-demo").hidden = true;
    const dialog = document.getElementById("session-dialog");
    const classSelectLabel = document.createElement("label"); classSelectLabel.className = "educator-field"; classSelectLabel.innerHTML = '<span>Class</span><select name="classId"><option value="">All classes</option></select>';
    document.querySelector("#session-form .educator-form-grid").appendChild(classSelectLabel);
    document.getElementById("open-session-dialog").addEventListener("click", () => { defaultDate(); const select = classSelectLabel.querySelector("select"); select.innerHTML = '<option value="">All classes</option>'; (overview.classes || []).forEach((c) => select.insertAdjacentHTML("beforeend", `<option value="${c.id}">${c.name}</option>`)); dialog.showModal(); });
    document.getElementById("save-session").addEventListener("click", saveSession);
    document.getElementById("student-search").addEventListener("input", renderRoster);
    document.getElementById("student-performance-filter").addEventListener("change", renderRoster);
    document.getElementById("show-completed-sessions").addEventListener("click", () => { showCompleted = !showCompleted; renderSessions(); });
    try { await load(); } catch (error) { GB.showToast(error.message, "error"); }
  });
})();
