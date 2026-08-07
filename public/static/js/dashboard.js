(() => {
  "use strict";
  const GB = window.Greenbook;

  function renderActivity(activities) {
    const container = document.getElementById("recent-activity");
    container.innerHTML = "";
    if (!activities.length) {
      container.innerHTML = '<div class="empty-state compact">Nothing completed yet.</div>';
      return;
    }
    activities.forEach((activity) => {
      const row = document.createElement("div");
      row.className = "activity-row";
      const date = document.createElement("span");
      date.className = "activity-date";
      date.textContent = GB.formatDate(activity.completedAt);
      const title = document.createElement("span");
      title.className = "activity-title";
      title.textContent = activity.title || "Training activity";
      const score = document.createElement("span");
      score.className = "activity-score";
      score.textContent = activity.totalScore ? `${activity.totalScore} projected` : `${activity.correct || 0}/${activity.total || 0}`;
      const accuracy = document.createElement("span");
      accuracy.className = "activity-accuracy";
      accuracy.textContent = activity.percentage != null ? `${activity.percentage}%` : "—";
      row.append(date, title, score, accuracy);
      container.appendChild(row);
    });
  }

  async function render() {
    try {
      const data = await GB.api("/api/dashboard");
      const { summary, projected, sections, domains, activities } = data;
      const english = sections.find((item) => item.section === "English") || {};
      const math = sections.find((item) => item.section === "Math") || {};
      GB.setText("projected-total", projected.total || "—");
      GB.setText("projected-detail", projected.total ? `English ${projected.English} + Math ${projected.Math}` : "Complete a diagnostic or full practice test");
      GB.setText("questions-correct", summary.correct);
      GB.setText("questions-attempted", `of ${summary.attempted} attempted`);
      GB.setText("questions-missed", summary.missed);
      GB.setText("weakest-area", domains.length ? `Lowest: ${domains[0].domain} (${domains[0].percentage}%)` : "No weak area yet");
      GB.setText("correct-rate", summary.percentage == null ? "—" : `${summary.percentage}%`);
      GB.setText("activity-count", activities.length ? `${activities.length} recent ${activities.length === 1 ? "activity" : "activities"}` : "No completed activities");
      GB.setText("english-score", projected.English || "—");
      GB.setText("math-score", projected.Math || "—");
      GB.setText("english-accuracy", english.total ? `${english.percentage}% across ${english.total} questions` : "No attempts");
      GB.setText("math-accuracy", math.total ? `${math.percentage}% across ${math.total} questions` : "No attempts");
      document.getElementById("english-score-bar").style.width = projected.English ? `${(projected.English - 200) / 6}%` : "0%";
      document.getElementById("math-score-bar").style.width = projected.Math ? `${(projected.Math - 200) / 6}%` : "0%";
      GB.renderDomainBars(document.getElementById("domain-bars"), domains);
      renderActivity(activities);
      if (activities.length) {
        GB.setText("dashboard-sub", `Latest activity: ${activities[0].title} on ${GB.formatDate(activities[0].completedAt)}. Your account updates across devices.`);
      }
    } catch (error) {
      GB.showToast(error.message, "error");
    }
  }

  document.getElementById("clear-progress")?.addEventListener("click", async () => {
    if (!window.confirm("Clear all saved assessment progress for this account? Assignment submissions remain recorded.")) return;
    try {
      await GB.clearActivities();
      await GB.deleteState("current-practice-test");
      await render();
      GB.showToast("Account progress cleared.");
    } catch (error) {
      GB.showToast(error.message, "error");
    }
  });

  render();
})();
