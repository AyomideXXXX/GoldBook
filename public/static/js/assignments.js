(() => {
  "use strict";
  const GB = window.Greenbook;
  const Auth = window.GreenbookAuth;
  let assignments = [];
  let classes = [];
  let role = "student";

  const list = document.getElementById("assignment-list");
  const dialog = document.getElementById("assignment-dialog");
  const detailDialog = document.getElementById("assignment-detail-dialog");

  function formatDue(value) {
    if (!value) return "No deadline";
    const date = new Date(value);
    return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" }).format(date);
  }

  function dueSoon(assignment) {
    if (!assignment.dueDate || assignment.status !== "active") return false;
    const days = (new Date(assignment.dueDate) - new Date()) / 86400000;
    return days >= 0 && days <= 3;
  }

  function activityRoute(assignment) {
    const route = assignment.route || "question-bank.html";
    if (!route.includes("question-bank")) return route;
    const params = new URLSearchParams();
    if (assignment.section && assignment.section !== "Both") params.set("section", assignment.section);
    if (assignment.difficulty && assignment.difficulty !== "Mixed") params.set("difficulty", assignment.difficulty);
    if (assignment.topic && assignment.topic !== "All domains") params.set("topic", assignment.topic);
    return `${route}${params.toString() ? `?${params}` : ""}`;
  }

  function renderStats() {
    const active = assignments.filter((item) => item.status === "active");
    const assigned = active.reduce((sum, item) => sum + (item.assignedCount || 0), 0);
    const completed = active.reduce((sum, item) => sum + (item.completedCount || Number(item.submitted) || 0), 0);
    GB.setText("active-assignment-count", active.length);
    GB.setText("average-assignment-completion", assigned ? `${Math.round(100 * completed / assigned)}%` : role === "student" ? `${assignments.filter((item) => item.submitted).length}/${assignments.length}` : "—");
    GB.setText("assignment-submission-count", role === "student" ? "Your submitted assignments" : `${completed} of ${assigned} student submissions`);
    GB.setText("assignment-due-soon", active.filter(dueSoon).length);
    GB.setText("assignment-question-volume", active.reduce((sum, item) => sum + Number(item.questionCount || 0), 0));
  }

  function filteredAssignments() {
    const status = document.getElementById("assignment-status-filter").value;
    const type = document.getElementById("assignment-type-filter").value;
    const section = document.getElementById("assignment-section-filter").value;
    const search = document.getElementById("assignment-search").value.trim().toLowerCase();
    return assignments.filter((item) => {
      if (status !== "all" && item.status !== status) return false;
      if (type !== "all" && item.type !== type) return false;
      if (section !== "all" && item.section !== section) return false;
      if (search && !`${item.title} ${item.topic} ${item.instructions}`.toLowerCase().includes(search)) return false;
      return true;
    });
  }

  function metric(label, value) {
    const box = document.createElement("div");
    const span = document.createElement("span");
    span.textContent = label;
    const strong = document.createElement("strong");
    strong.textContent = value;
    box.append(span, strong);
    return box;
  }

  async function submitAssignment(assignment) {
    try {
      await GB.api(`/api/assignments/${assignment.id}/submit`, { method: "POST", body: JSON.stringify({}) });
      GB.showToast("Assignment submitted.");
      await loadAssignments();
    } catch (error) {
      GB.showToast(error.message, "error");
    }
  }

  async function changeStatus(assignment, status) {
    try {
      await GB.api(`/api/assignments/${assignment.id}`, { method: "PATCH", body: JSON.stringify({ status, published: status !== "draft" }) });
      GB.showToast(`Assignment ${status === "closed" ? "closed" : "reopened"}.`);
      await loadAssignments();
    } catch (error) { GB.showToast(error.message, "error"); }
  }

  async function deleteAssignment(assignment) {
    if (!window.confirm(`Delete “${assignment.title}”?`)) return;
    try {
      await GB.api(`/api/assignments/${assignment.id}`, { method: "DELETE" });
      await loadAssignments();
      GB.showToast("Assignment deleted.");
    } catch (error) { GB.showToast(error.message, "error"); }
  }

  function openDetails(assignment) {
    const content = document.getElementById("assignment-detail-content");
    content.innerHTML = "";
    const header = document.createElement("div");
    header.className = "educator-dialog-header";
    const wrap = document.createElement("div");
    wrap.innerHTML = `<div class="page-eyebrow">${assignment.type}</div><h2>${assignment.title}</h2>`;
    const close = document.createElement("button");
    close.type = "button";
    close.className = "icon-button";
    close.textContent = "×";
    close.addEventListener("click", () => detailDialog.close());
    header.append(wrap, close);
    const metrics = document.createElement("div");
    metrics.className = "assignment-detail-metrics";
    metrics.append(metric("Section", assignment.section), metric("Difficulty", assignment.difficulty), metric("Questions", assignment.questionCount), metric("Due", formatDue(assignment.dueDate)));
    const instructions = document.createElement("p");
    instructions.className = "announcement-body";
    instructions.textContent = assignment.instructions || "No additional instructions.";
    const code = document.createElement("div");
    code.className = "assignment-code-panel";
    code.innerHTML = `<span>Assignment code</span><strong>${assignment.code}</strong>`;
    const copy = document.createElement("button");
    copy.className = "btn ghost";
    copy.type = "button";
    copy.textContent = "Copy code";
    copy.addEventListener("click", async () => { await navigator.clipboard.writeText(assignment.code); GB.showToast("Code copied."); });
    code.appendChild(copy);
    const actions = document.createElement("div");
    actions.className = "educator-dialog-actions";
    const open = document.createElement("a");
    open.className = "btn";
    open.href = activityRoute(assignment);
    open.textContent = assignment.submitted ? "Review activity" : "Open activity";
    actions.appendChild(open);
    if (role === "student" && !assignment.submitted) {
      const submit = document.createElement("button");
      submit.type = "button";
      submit.className = "btn success-button";
      submit.textContent = "Submit assignment";
      submit.addEventListener("click", () => submitAssignment(assignment));
      actions.appendChild(submit);
    }
    content.append(header, metrics, instructions, code, actions);
    detailDialog.showModal();
  }

  function renderCards() {
    list.innerHTML = "";
    const visible = filteredAssignments();
    if (!visible.length) {
      list.innerHTML = '<div class="empty-state compact">No assignments match these filters.</div>';
      return;
    }
    visible.forEach((assignment) => {
      const card = document.createElement("article");
      card.className = "educator-assignment-card";
      if (assignment.status === "closed" || assignment.submitted) card.classList.add("is-completed");
      const top = document.createElement("div");
      top.className = "educator-assignment-card-top";
      const copy = document.createElement("div");
      copy.innerHTML = `<div class="assignment-kicker">${assignment.type}${assignment.className ? ` · ${assignment.className}` : ""}</div><h2>${assignment.title}</h2><p>${assignment.topic}</p>`;
      const status = document.createElement("span");
      status.className = `educator-status ${assignment.submitted ? "educator-status-high" : assignment.status === "active" ? "educator-status-on-track" : "educator-status-completed"}`;
      status.textContent = assignment.submitted ? "Submitted" : assignment.status;
      top.append(copy, status);
      const metrics = document.createElement("div");
      metrics.className = "assignment-card-metrics";
      metrics.append(metric("Section", assignment.section), metric("Difficulty", assignment.difficulty), metric("Questions", assignment.questionCount), metric("Due", formatDue(assignment.dueDate)));
      const progress = document.createElement("div");
      progress.className = "assignment-progress-block";
      if (role === "educator" || role === "admin") {
        const percent = assignment.assignedCount ? Math.round(100 * assignment.completedCount / assignment.assignedCount) : 0;
        progress.innerHTML = `<div><span>Completion</span><strong>${assignment.completedCount}/${assignment.assignedCount}</strong></div><div class="assignment-progress-track"><span style="width:${percent}%"></span></div>`;
      } else {
        progress.innerHTML = `<div><span>Your status</span><strong>${assignment.submitted ? "Submitted" : "Pending"}</strong></div><div class="assignment-progress-track"><span style="width:${assignment.submitted ? 100 : 0}%"></span></div>`;
      }
      const actions = document.createElement("div");
      actions.className = "educator-card-actions educator-assignment-actions";
      const details = document.createElement("button");
      details.type = "button";
      details.className = "btn ghost compact-btn";
      details.textContent = "View details";
      details.addEventListener("click", () => openDetails(assignment));
      const open = document.createElement("a");
      open.className = "btn compact-btn";
      open.href = activityRoute(assignment);
      open.textContent = "Open activity";
      actions.append(details, open);
      if (role === "educator" || role === "admin") {
        const toggle = document.createElement("button");
        toggle.type = "button";
        toggle.className = "btn ghost compact-btn";
        toggle.textContent = assignment.status === "closed" ? "Reopen" : "Close";
        toggle.addEventListener("click", () => changeStatus(assignment, assignment.status === "closed" ? "active" : "closed"));
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "text-button danger-inline";
        remove.textContent = "Delete";
        remove.addEventListener("click", () => deleteAssignment(assignment));
        actions.append(toggle, remove);
      }
      card.append(top, metrics, progress, actions);
      list.appendChild(card);
    });
  }

  async function loadAssignments() {
    const data = await GB.api("/api/assignments");
    assignments = data.assignments || [];
    role = data.role;
    renderStats();
    renderCards();
  }

  async function loadClasses() {
    if (!Auth.isEducator()) return;
    const data = await GB.api("/api/classes");
    classes = data.classes || [];
    const form = document.getElementById("assignment-form");
    let select = document.getElementById("assignment-class-input");
    if (!select) {
      const label = document.createElement("label");
      label.className = "educator-field";
      label.innerHTML = '<span>Class</span><select name="classId" id="assignment-class-input"><option value="">All students</option></select>';
      form.querySelector(".educator-form-grid").appendChild(label);
      select = label.querySelector("select");
    }
    classes.forEach((item) => {
      const option = document.createElement("option");
      option.value = item.id;
      option.textContent = `${item.name} (${item.student_count} learners)`;
      select.appendChild(option);
    });
  }

  function setDefaultDueDate() {
    const field = document.querySelector('#assignment-form [name="dueDate"]');
    if (field.value) return;
    const date = new Date();
    date.setDate(date.getDate() + 7);
    field.value = date.toISOString().slice(0, 10);
  }

  async function createAssignment() {
    const form = document.getElementById("assignment-form");
    if (!form.reportValidity()) return;
    const data = new FormData(form);
    const route = data.get("type") === "Diagnostic" ? "diagnostic.html" : data.get("type") === "Practice test" ? "practice-test.html" : "question-bank.html";
    const due = new Date(`${data.get("dueDate")}T23:59:00`);
    try {
      await GB.api("/api/assignments", {
        method: "POST",
        body: JSON.stringify({
          title: data.get("title"), type: data.get("type"), section: data.get("section"), difficulty: data.get("difficulty"),
          topic: data.get("topic"), questionCount: Number(data.get("questionCount")), dueDate: due.toISOString(),
          instructions: data.get("instructions"), classId: data.get("classId") || null, route, status: "active", published: true,
        }),
      });
      form.reset();
      dialog.close();
      GB.showToast("Assignment created.");
      await loadAssignments();
    } catch (error) { GB.showToast(error.message, "error"); }
  }

  function injectStudentJoinClass() {
    if (!Auth.isStudent()) return;
    const notice = document.querySelector(".notice");
    const wrap = document.createElement("div");
    wrap.className = "assignment-code-panel";
    wrap.innerHTML = '<span>Join another class</span><input id="join-class-code" placeholder="Class code"><button class="btn ghost" id="join-class-button" type="button">Join class</button>';
    notice.after(wrap);
    document.getElementById("join-class-button").addEventListener("click", async () => {
      const code = document.getElementById("join-class-code").value;
      try {
        const data = await GB.api("/api/classes/join", { method: "POST", body: JSON.stringify({ code }) });
        GB.showToast(`Joined ${data.classroom.name}.`);
        await loadAssignments();
      } catch (error) { GB.showToast(error.message, "error"); }
    });
  }

  document.addEventListener("DOMContentLoaded", async () => {
    await Auth.ready;
    document.querySelector(".notice").textContent = Auth.isStudent()
      ? "Assignments are saved to your account. Open the activity, complete it, then submit the assignment once."
      : "Create and manage assignments for your classes. Student submissions and completion counts update automatically.";
    injectStudentJoinClass();
    ["assignment-status-filter", "assignment-type-filter", "assignment-section-filter"].forEach((id) => document.getElementById(id).addEventListener("change", renderCards));
    document.getElementById("assignment-search").addEventListener("input", renderCards);
    if (Auth.isEducator()) {
      document.getElementById("open-assignment-dialog").addEventListener("click", () => { setDefaultDueDate(); dialog.showModal(); });
      document.getElementById("save-assignment").addEventListener("click", createAssignment);
      await loadClasses();
    }
    await loadAssignments();
  });
})();
