(() => {
  "use strict";
  const GB = window.Greenbook;
  const Auth = window.GreenbookAuth;
  let items = [];
  let role = "student";
  const dialog = document.getElementById("announcement-dialog");

  const effectiveStatus = (item) => item.status === "scheduled" && item.publishAt && new Date(item.publishAt) <= new Date() ? "published" : item.status;
  const statusLabel = (item) => ({ published: "Published", scheduled: "Scheduled", draft: "Draft" }[effectiveStatus(item)] || item.status);
  const statusClass = (item) => ({ published: "on-track", scheduled: "high", draft: "incomplete" }[effectiveStatus(item)] || "incomplete");
  const audienceLabel = (value) => ({ all: "All learners", students: "Students", educators: "Educators" }[value] || value);

  function renderStats() {
    const statuses = items.map(effectiveStatus);
    GB.setText("published-announcement-count", statuses.filter((v) => v === "published").length);
    GB.setText("scheduled-announcement-count", statuses.filter((v) => v === "scheduled").length);
    GB.setText("draft-announcement-count", statuses.filter((v) => v === "draft").length);
    GB.setText("pinned-announcement-count", items.filter((v) => v.pinned && effectiveStatus(v) === "published").length);
    if (role === "student") {
      document.querySelectorAll(".stat-grid .stat").forEach((card, index) => { if (index > 1) card.hidden = true; });
      document.querySelector(".stat-grid")?.classList.add("student-stat-grid");
      document.getElementById("announcement-status-filter").closest("label").hidden = true;
    }
  }

  function filtered() {
    const status = role === "student" ? "published" : document.getElementById("announcement-status-filter").value;
    const audience = document.getElementById("announcement-audience-filter").value;
    const search = document.getElementById("announcement-search").value.trim().toLowerCase();
    return items.filter((item) => (status === "all" || effectiveStatus(item) === status))
      .filter((item) => audience === "all" || item.audience === audience)
      .filter((item) => !search || `${item.title} ${item.message}`.toLowerCase().includes(search))
      .sort((a, b) => Number(b.pinned) - Number(a.pinned) || new Date(b.publishAt || b.createdAt) - new Date(a.publishAt || a.createdAt));
  }

  function action(label, className, fn) {
    const button = document.createElement("button");
    button.type = "button"; button.className = className; button.textContent = label;
    button.addEventListener("click", fn); return button;
  }

  function render() {
    renderStats();
    const container = document.getElementById("announcement-list");
    container.innerHTML = "";
    const rows = filtered();
    if (!rows.length) {
      container.innerHTML = `<div class="empty-state large-empty">${role === "student" ? "There are no published announcements for your classes." : "No announcements match those filters."}</div>`;
      return;
    }
    rows.forEach((item) => {
      const card = document.createElement("article");
      card.className = `announcement-card${item.pinned ? " is-pinned" : ""}`;
      const top = document.createElement("div"); top.className = "announcement-card-top";
      const heading = document.createElement("div");
      const labels = document.createElement("div"); labels.className = "announcement-labels";
      if (item.pinned) { const p = document.createElement("span"); p.className = "pill"; p.textContent = "Pinned"; labels.appendChild(p); }
      const aud = document.createElement("span"); aud.className = "pill"; aud.textContent = audienceLabel(item.audience); labels.appendChild(aud);
      const title = document.createElement("h2"); title.textContent = item.title;
      heading.append(labels, title);
      const status = document.createElement("span"); status.className = `educator-status educator-status-${statusClass(item)}`; status.textContent = statusLabel(item);
      top.append(heading, status);
      const body = document.createElement("p"); body.className = "announcement-body"; body.textContent = item.message;
      const meta = document.createElement("div"); meta.className = "announcement-meta";
      meta.textContent = `${item.className ? `${item.className} · ` : ""}${effectiveStatus(item) === "scheduled" ? "Publishes" : statusLabel(item)} ${GB.formatDate(item.publishAt || item.createdAt)}`;
      card.append(top, body, meta);
      if (Auth.isEducator()) {
        const actions = document.createElement("div"); actions.className = "educator-card-actions";
        actions.append(
          action("Edit", "btn ghost compact-btn", () => openForm(item)),
          action(item.pinned ? "Unpin" : "Pin", "text-button", () => update(item.id, { pinned: !item.pinned })),
          action(effectiveStatus(item) === "published" ? "Move to draft" : "Publish now", "text-button", () => update(item.id, effectiveStatus(item) === "published" ? { status: "draft" } : { status: "published", publishAt: new Date().toISOString() })),
          action("Delete", "text-button danger-inline", () => remove(item))
        );
        card.appendChild(actions);
      }
      container.appendChild(card);
    });
  }

  function updateScheduleField() {
    const form = document.getElementById("announcement-form");
    const scheduled = form.elements.status.value === "scheduled";
    document.getElementById("announcement-schedule-field").hidden = !scheduled;
    form.elements.publishAt.required = scheduled;
    if (scheduled && !form.elements.publishAt.value) {
      const date = new Date(Date.now() + 86400000); date.setHours(8, 0, 0, 0);
      form.elements.publishAt.value = new Date(date - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
    }
  }

  function openForm(item = null) {
    const form = document.getElementById("announcement-form"); form.reset();
    form.elements.id.value = item?.id || "";
    form.elements.title.value = item?.title || "";
    form.elements.audience.value = item?.audience || "students";
    form.elements.status.value = item ? effectiveStatus(item) : "published";
    form.elements.body.value = item?.message || "";
    form.elements.pinned.checked = Boolean(item?.pinned);
    if (item?.publishAt) {
      const date = new Date(item.publishAt);
      form.elements.publishAt.value = new Date(date - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
    }
    document.getElementById("announcement-dialog-eyebrow").textContent = item ? "Edit announcement" : "New announcement";
    document.getElementById("announcement-dialog-title").textContent = item ? "Update message" : "Create a message";
    document.getElementById("save-announcement").textContent = item ? "Save changes" : "Save announcement";
    updateScheduleField(); dialog.showModal();
  }

  async function save() {
    const form = document.getElementById("announcement-form"); if (!form.reportValidity()) return;
    const data = new FormData(form); const id = String(data.get("id") || "");
    const status = String(data.get("status") || "draft");
    const payload = {
      title: String(data.get("title") || "").trim(), message: String(data.get("body") || "").trim(),
      audience: String(data.get("audience") || "students"), status, pinned: data.get("pinned") === "on",
      publishAt: status === "scheduled" ? new Date(String(data.get("publishAt"))).toISOString() : status === "published" ? new Date().toISOString() : null,
    };
    try {
      await GB.api(id ? `/api/announcements/${id}` : "/api/announcements", { method: id ? "PATCH" : "POST", body: JSON.stringify(payload) });
      dialog.close(); GB.showToast(id ? "Announcement updated." : "Announcement saved."); await load();
    } catch (error) { GB.showToast(error.message, "error"); }
  }

  async function update(id, payload) {
    try { await GB.api(`/api/announcements/${id}`, { method: "PATCH", body: JSON.stringify(payload) }); await load(); }
    catch (error) { GB.showToast(error.message, "error"); }
  }

  async function remove(item) {
    if (!window.confirm(`Delete “${item.title}”?`)) return;
    try { await GB.api(`/api/announcements/${item.id}`, { method: "DELETE" }); GB.showToast("Announcement deleted."); await load(); }
    catch (error) { GB.showToast(error.message, "error"); }
  }

  async function load() {
    const data = await GB.api("/api/announcements"); items = data.announcements || []; role = data.role || "student"; render();
  }

  document.addEventListener("DOMContentLoaded", async () => {
    await Auth.ready;
    document.querySelector(".notice").textContent = Auth.isEducator()
      ? "Announcements are saved to PostgreSQL and delivered to students in the selected class or audience."
      : "Published announcements for your enrolled classes are shown here in read-only mode.";
    const filterAudience = document.getElementById("announcement-audience-filter");
    filterAudience.innerHTML = '<option value="all">All audiences</option><option value="students">Students</option><option value="educators">Educators</option>';
    const formAudience = document.querySelector('#announcement-form [name="audience"]');
    if (formAudience) formAudience.innerHTML = '<option value="students">Students</option><option value="all">All users</option><option value="educators">Educators</option>';
    ["announcement-status-filter", "announcement-audience-filter"].forEach((id) => document.getElementById(id).addEventListener("change", render));
    document.getElementById("announcement-search").addEventListener("input", render);
    if (Auth.isEducator()) {
      document.getElementById("open-announcement-dialog").addEventListener("click", () => openForm());
      document.getElementById("announcement-status-input").addEventListener("change", updateScheduleField);
      document.getElementById("save-announcement").addEventListener("click", save);
    }
    try { await load(); } catch (error) { GB.showToast(error.message, "error"); }
  });
})();
