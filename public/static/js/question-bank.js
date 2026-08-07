(() => {
  "use strict";
  const GB = window.Greenbook;
  const desmos = window.GreenbookDesmos.create({ hostId: "bank-desmos-host", storageKey: "greenbook_desmos_question_bank_v1" });
  let filters = null;
  let currentQuestion = null;
  let selectedAnswer = null;
  let checked = false;
  let sessionCorrect = 0;
  let sessionAttempted = 0;

  const sectionSelect = document.getElementById("filter-section");
  const difficultySelect = document.getElementById("filter-difficulty");
  const domainSelect = document.getElementById("filter-domain");
  const skillSelect = document.getElementById("filter-skill");

  function fillSelect(select, values, allLabel) {
    const current = select.value;
    select.innerHTML = "";
    const all = document.createElement("option");
    all.value = "";
    all.textContent = allLabel;
    select.appendChild(all);
    values.forEach((value) => {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = value;
      select.appendChild(option);
    });
    if ([...select.options].some((option) => option.value === current)) select.value = current;
  }

  function updateFilterOptions() {
    if (!filters) return;
    const section = filters.sections[sectionSelect.value];
    if (!section) return;
    fillSelect(difficultySelect, section.difficulties, "All difficulties");
    fillSelect(domainSelect, Object.keys(section.domains), "All domains");
    updateSkillOptions();
    document.getElementById("filter-count").textContent = `${section.count.toLocaleString()} ${sectionSelect.value} questions before filters`;
  }

  function updateSkillOptions() {
    const section = filters?.sections[sectionSelect.value];
    if (!section) return;
    const domain = domainSelect.value;
    const skills = domain
      ? section.domains[domain]?.skills || []
      : [...new Set(Object.values(section.domains).flatMap((item) => item.skills))].sort();
    fillSelect(skillSelect, skills, "All topics");
  }

  async function loadFilters() {
    try {
      filters = await GB.api("/api/filters");
      updateFilterOptions();
    } catch (error) {
      GB.showToast(error.message, "error");
    }
  }

  function renderQuestion() {
    if (!currentQuestion) return;
    GB.setText("bank-meta", `${currentQuestion.section} · ${currentQuestion.domain} · ${currentQuestion.skill} · ${currentQuestion.difficulty}`);
    GB.setText("bank-passage", currentQuestion.passage || "");
    GB.setText("bank-prompt", currentQuestion.prompt);
    desmos.setMathMode(currentQuestion.section === "Math");
    GB.createChoiceButtons(
      document.getElementById("bank-choices"),
      currentQuestion,
      selectedAnswer,
      (letter) => {
        if (checked) return;
        selectedAnswer = letter;
        document.getElementById("submit-bank-answer").disabled = false;
        renderQuestion();
      },
      checked ? { correctAnswer: document.getElementById("bank-feedback").dataset.correctAnswer } : null,
    );
  }

  async function loadQuestion() {
    const button = document.getElementById("load-question");
    button.disabled = true;
    button.textContent = "Loading…";
    const params = new URLSearchParams({ section: sectionSelect.value });
    if (difficultySelect.value) params.set("difficulty", difficultySelect.value);
    if (domainSelect.value) params.set("domain", domainSelect.value);
    if (skillSelect.value) params.set("skill", skillSelect.value);
    try {
      const data = await GB.api(`/api/question-bank/random?${params}`);
      currentQuestion = data.question;
      selectedAnswer = null;
      checked = false;
      document.getElementById("bank-empty").hidden = true;
      document.getElementById("bank-question-shell").hidden = false;
      document.getElementById("bank-feedback").hidden = true;
      document.getElementById("submit-bank-answer").disabled = true;
      document.getElementById("filter-count").textContent = `${data.available.toLocaleString()} questions match these filters`;
      renderQuestion();
    } catch (error) {
      GB.showToast(error.message, "error");
    } finally {
      button.disabled = false;
      button.textContent = "Load random question";
    }
  }

  function updateSessionStats() {
    GB.setText("bank-correct", sessionCorrect);
    GB.setText("bank-attempted", sessionAttempted);
    GB.setText("bank-rate", sessionAttempted ? `${Math.round(1000 * sessionCorrect / sessionAttempted) / 10}%` : "—");
  }

  async function checkAnswer() {
    if (!currentQuestion || !selectedAnswer || checked) return;
    const button = document.getElementById("submit-bank-answer");
    button.disabled = true;
    button.textContent = "Checking…";
    try {
      const grade = await GB.api("/api/grade", {
        method: "POST",
        body: JSON.stringify({ question_ids: [currentQuestion.question_id], answers: { [currentQuestion.question_id]: selectedAnswer } }),
      });
      const detail = grade.details[0];
      checked = true;
      sessionAttempted += 1;
      sessionCorrect += Number(detail.correct);
      updateSessionStats();
      const panel = document.getElementById("bank-feedback");
      panel.hidden = false;
      panel.className = `panel feedback-panel ${detail.correct ? "correct" : "incorrect"}`;
      panel.dataset.correctAnswer = detail.correct_answer;
      const status = document.getElementById("feedback-status");
      status.className = `pill ${detail.correct ? "success-pill" : ""}`;
      status.textContent = detail.correct ? "Correct" : "Review";
      GB.setText("feedback-heading", detail.correct ? "That is correct." : `The correct answer is ${detail.correct_answer}.`);
      GB.setText("feedback-rationale", detail.rationale);
      await GB.recordActivity({
        type: "question-bank",
        title: `Question Bank — ${currentQuestion.section}: ${currentQuestion.skill}`,
        correct: grade.correct,
        total: 1,
        percentage: grade.percentage,
        details: grade.details,
      });
      renderQuestion();
    } catch (error) {
      GB.showToast(error.message, "error");
      button.disabled = false;
    } finally {
      button.textContent = "Check answer";
    }
  }

  sectionSelect.addEventListener("change", updateFilterOptions);
  domainSelect.addEventListener("change", updateSkillOptions);
  [difficultySelect, skillSelect].forEach((element) => element.addEventListener("change", () => {
    document.getElementById("filter-count").textContent = "Load a question to see the exact match count";
  }));
  document.getElementById("load-question").addEventListener("click", loadQuestion);
  document.getElementById("next-bank-question").addEventListener("click", loadQuestion);
  document.getElementById("submit-bank-answer").addEventListener("click", checkAnswer);
  loadFilters();
})();
