(() => {
  "use strict";
  const GB = window.Greenbook;
  const desmos = window.GreenbookDesmos.create({ hostId: "review-desmos-host", storageKey: "greenbook_desmos_revisitor_v2" });
  let records = [];
  let filteredRecords = [];
  let currentRecord = null;
  let currentQuestion = null;
  let selectedAnswer = null;
  let checked = false;

  const statusFilter = document.getElementById("review-status-filter");
  const sectionFilter = document.getElementById("review-section-filter");
  const difficultyFilter = document.getElementById("review-difficulty-filter");
  const searchInput = document.getElementById("review-search");
  const sortSelect = document.getElementById("review-sort");
  const empty = document.getElementById("review-empty");
  const workspace = document.getElementById("review-workspace");
  const questionCard = document.getElementById("review-question-card");
  const feedback = document.getElementById("review-feedback");
  const selectPrompt = document.getElementById("review-select-prompt");

  async function refreshRecords() {
    try {
      const data = await GB.api("/api/revisitor");
      records = data.records || [];
      renderStats();
      applyFilters();
    } catch (error) {
      GB.showToast(error.message, "error");
    }
  }

  function renderStats() {
    GB.setText("review-needs-count", records.filter((item) => item.status === "needs-review").length);
    GB.setText("review-mastered-count", records.filter((item) => item.status === "mastered").length);
    GB.setText("review-english-count", records.filter((item) => item.section === "English").length);
    GB.setText("review-math-count", records.filter((item) => item.section === "Math").length);
  }

  function applyFilters() {
    const status = statusFilter.value;
    const section = sectionFilter.value;
    const difficulty = difficultyFilter.value;
    const search = searchInput.value.trim().toLowerCase();
    filteredRecords = records.filter((record) => {
      if (status !== "all" && record.status !== status) return false;
      if (section && record.section !== section) return false;
      if (difficulty && record.difficulty !== difficulty) return false;
      if (search && !`${record.domain} ${record.skill} ${record.section}`.toLowerCase().includes(search)) return false;
      return true;
    });
    filteredRecords.sort((a, b) => {
      if (sortSelect.value === "most-missed") return b.wrongCount - a.wrongCount || new Date(b.lastWrongAt) - new Date(a.lastWrongAt);
      if (sortSelect.value === "oldest") return new Date(a.firstWrongAt) - new Date(b.firstWrongAt);
      return new Date(b.lastWrongAt) - new Date(a.lastWrongAt);
    });
    renderQueue();
  }

  function renderQueue() {
    const container = document.getElementById("review-queue");
    container.innerHTML = "";
    empty.hidden = records.length > 0;
    workspace.hidden = records.length === 0;
    const statusLabel = statusFilter.options[statusFilter.selectedIndex].textContent;
    GB.setText("review-filter-summary", `${filteredRecords.length} ${statusLabel.toLowerCase()} question${filteredRecords.length === 1 ? "" : "s"} match`);
    GB.setText("review-queue-copy", `${filteredRecords.length} question${filteredRecords.length === 1 ? "" : "s"} matching the current filters`);
    if (!filteredRecords.length) {
      const noResults = document.createElement("div");
      noResults.className = "empty-state compact";
      noResults.textContent = records.length ? "No previously missed questions match these filters." : "No missed questions yet.";
      container.appendChild(noResults);
      return;
    }
    filteredRecords.forEach((record, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "revisitor-queue-item";
      if (currentRecord?.question_id === record.question_id) button.classList.add("active");
      const number = document.createElement("span");
      number.className = "revisitor-queue-number";
      number.textContent = String(index + 1).padStart(2, "0");
      const copy = document.createElement("span");
      copy.className = "revisitor-queue-copy";
      const title = document.createElement("strong");
      title.textContent = record.skill || record.domain || `${record.section} question`;
      const meta = document.createElement("small");
      meta.textContent = `${record.section} · ${record.difficulty} · missed ${record.wrongCount} time${record.wrongCount === 1 ? "" : "s"}`;
      copy.append(title, meta);
      const pill = document.createElement("span");
      pill.className = `educator-status ${record.status === "mastered" ? "educator-status-high" : "educator-status-support"}`;
      pill.textContent = record.status === "mastered" ? "Mastered" : "Review";
      button.append(number, copy, pill);
      button.addEventListener("click", () => loadRecord(record));
      container.appendChild(button);
    });
  }

  async function loadRecord(record) {
    currentRecord = record;
    selectedAnswer = null;
    checked = false;
    feedback.hidden = true;
    questionCard.hidden = false;
    selectPrompt.hidden = true;
    renderQueue();
    try {
      const data = await GB.api(`/api/questions/${encodeURIComponent(record.question_id)}`);
      currentQuestion = data.question;
      renderQuestion();
      questionCard.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      GB.showToast(error.message, "error");
    }
  }

  function renderQuestion() {
    if (!currentQuestion) return;
    GB.setText("review-meta", `${currentQuestion.section} · ${currentQuestion.domain} · ${currentQuestion.skill} · ${currentQuestion.difficulty}`);
    GB.setText("review-passage", currentQuestion.passage || "");
    GB.setText("review-prompt", currentQuestion.prompt);
    desmos.setMathMode(currentQuestion.section === "Math");
    GB.createChoiceButtons(
      document.getElementById("review-choices"), currentQuestion, selectedAnswer,
      (letter) => { if (!checked) { selectedAnswer = letter; renderQuestion(); } },
      checked ? { correctAnswer: feedback.dataset.correctAnswer } : null,
    );
    document.getElementById("submit-review-answer").disabled = !selectedAnswer || checked;
  }

  async function checkAnswer() {
    if (!currentQuestion || !selectedAnswer || checked) return;
    const button = document.getElementById("submit-review-answer");
    button.disabled = true;
    button.textContent = "Checking…";
    try {
      const grade = await GB.api("/api/grade", {
        method: "POST",
        body: JSON.stringify({ question_ids: [currentQuestion.question_id], answers: { [currentQuestion.question_id]: selectedAnswer } }),
      });
      const detail = grade.details[0];
      checked = true;
      feedback.hidden = false;
      feedback.className = `panel feedback-panel ${detail.correct ? "correct" : "incorrect"}`;
      feedback.dataset.correctAnswer = detail.correct_answer;
      const status = document.getElementById("review-feedback-status");
      status.className = `pill ${detail.correct ? "success-pill" : ""}`;
      status.textContent = detail.correct ? "Mastered" : "Keep reviewing";
      GB.setText("review-feedback-heading", detail.correct ? "Correct — this question is now mastered." : `Not yet. The correct answer is ${detail.correct_answer}.`);
      GB.setText("review-feedback-rationale", detail.rationale);
      await GB.recordActivity({
        type: "revisitor",
        title: `Revisitor — ${currentQuestion.section}: ${currentQuestion.skill}`,
        details: grade.details,
      });
      renderQuestion();
      await refreshRecords();
    } catch (error) {
      GB.showToast(error.message, "error");
      button.disabled = false;
    } finally {
      button.textContent = "Check answer";
    }
  }

  function startReview(shuffle = false) {
    if (!filteredRecords.length) {
      GB.showToast(records.length ? "No questions match the current filters." : "Answer a question incorrectly first.", "error");
      return;
    }
    loadRecord(filteredRecords[shuffle ? Math.floor(Math.random() * filteredRecords.length) : 0]);
  }

  function nextQuestion() {
    if (!filteredRecords.length) return;
    const currentIndex = currentRecord ? filteredRecords.findIndex((item) => item.question_id === currentRecord.question_id) : -1;
    loadRecord(filteredRecords[(currentIndex + 1 + filteredRecords.length) % filteredRecords.length]);
  }

  [statusFilter, sectionFilter, difficultyFilter, sortSelect].forEach((element) => element.addEventListener("change", applyFilters));
  searchInput.addEventListener("input", applyFilters);
  document.getElementById("review-first").addEventListener("click", () => startReview(false));
  document.getElementById("shuffle-review").addEventListener("click", () => startReview(true));
  document.getElementById("submit-review-answer").addEventListener("click", checkAnswer);
  document.getElementById("next-review-question").addEventListener("click", nextQuestion);
  refreshRecords();
})();
