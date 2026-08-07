(() => {
  "use strict";
  const GB = window.Greenbook;
  const Auth = window.GreenbookAuth;
  const form = document.getElementById("profile-form");
  const educatorAccessForm = document.getElementById("educator-access-form");
  const educatorAccessPanel = document.getElementById("educator-access-panel");
  const waecSubjects = ["English", "Mathematics", "Subject 3", "Subject 4", "Subject 5"];

  async function load() {
    const data = await GB.api("/api/profile");
    const profile = data.profile;
    form.elements.name.value = profile.name || "";
    form.elements.email.value = profile.email || "";
    form.elements.schoolName.value = profile.schoolName || "";
    form.elements.graduationYear.value = profile.graduationYear || "";
    form.elements.gpa.value = profile.gpa ?? "";
    form.elements.role.value = profile.role;
    const gradeList = Array.isArray(profile.waecScores?.grades) ? profile.waecScores.grades : [];
    waecSubjects.forEach((subject, index) => {
      form.elements[`waec${index + 1}`].value = profile.waecScores?.[subject] || gradeList[index] || "";
    });
    GB.setText("profile-projected-score", profile.projectedEnglish && profile.projectedMath ? profile.projectedEnglish + profile.projectedMath : "—");
    GB.setText("profile-english-score", profile.projectedEnglish || "—");
    GB.setText("profile-math-score", profile.projectedMath || "—");
  }

  async function save(event) {
    event.preventDefault();
    const button = form.querySelector('button[type="submit"]'); button.disabled = true; button.textContent = "Saving…";
    const waecScores = {};
    const waecGrades = waecSubjects.map((subject, index) => {
      const value = form.elements[`waec${index + 1}`].value;
      if (value) waecScores[subject] = value;
      return value;
    });
    waecScores.grades = waecGrades;
    try {
      const result = await GB.api("/api/profile", { method: "PUT", body: JSON.stringify({
        name: form.elements.name.value.trim(), schoolName: form.elements.schoolName.value.trim(),
        graduationYear: form.elements.graduationYear.value || null, gpa: form.elements.gpa.value || null, waecScores,
      }) });
      Auth.updateCurrentUser?.(result.profile);
      GB.showToast("Profile saved."); await load();
    } catch (error) { GB.showToast(error.message, "error"); }
    finally { button.disabled = false; button.textContent = "Save profile"; }
  }

  async function activateEducator(event) {
    event.preventDefault();
    const button = educatorAccessForm.querySelector('button[type="submit"]');
    button.disabled = true;
    button.textContent = "Activating…";
    try {
      const result = await Auth.claimEducator(educatorAccessForm.elements.inviteCode.value);
      if (!result.ok) throw new Error(result.error);
      Auth.updateCurrentUser?.(result.user);
      form.elements.role.value = result.user.role;
      if (educatorAccessPanel) educatorAccessPanel.hidden = true;
      GB.showToast("Educator access activated.");
      window.setTimeout(() => window.location.replace("sessions.html"), 500);
    } catch (error) {
      GB.showToast(error.message, "error");
    } finally {
      button.disabled = false;
      button.textContent = "Activate educator access";
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    await Auth.ready;
    form.addEventListener("submit", save);
    educatorAccessForm?.addEventListener("submit", activateEducator);
    try { await load(); } catch (error) { GB.showToast(error.message, "error"); }
  });
})();
