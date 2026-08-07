(() => {
  "use strict";
  const GB = window.Greenbook;
  const desmos = window.GreenbookDesmos.create({ hostId: "diag-desmos-host", storageKey: "greenbook_desmos_diagnostic_v1" });
  let diagnostic = null;
  let questions = [];
  let answers = {};
  let currentIndex = 0;
  let startedAt = 0;
  let timer = null;

  const intro = document.getElementById("diagnostic-intro");
  const runner = document.getElementById("diagnostic-runner");
  const results = document.getElementById("diagnostic-results");

  function flattenDiagnostic(data) {
    return data.sections.flatMap((section) => section.questions);
  }

  function startTimer() {
    window.clearInterval(timer);
    timer = window.setInterval(() => {
      GB.setText("diag-clock", GB.formatDuration((Date.now() - startedAt) / 1000));
    }, 1000);
  }

  function renderMap() {
    const container = document.getElementById("diag-question-map");
    container.innerHTML = "";
    questions.forEach((question, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "map-button";
      if (index === currentIndex) button.classList.add("current");
      if (answers[question.question_id]) button.classList.add("answered");
      button.textContent = index + 1;
      button.addEventListener("click", () => { currentIndex = index; renderQuestion(); });
      container.appendChild(button);
    });
  }

  function renderQuestion() {
    const question = questions[currentIndex];
    if (!question) return;
    GB.setText("diag-section", question.section);
    GB.setText("diag-progress-label", `Question ${currentIndex + 1} of ${questions.length}`);
    GB.setText("diag-meta", `${question.domain} · ${question.skill} · ${question.difficulty}`);
    GB.setText("diag-passage", question.passage || "");
    GB.setText("diag-prompt", question.prompt);
    desmos.setMathMode(question.section === "Math");
    document.getElementById("diag-progress-bar").style.width = `${100 * (currentIndex + 1) / questions.length}%`;
    GB.createChoiceButtons(
      document.getElementById("diag-choices"),
      question,
      answers[question.question_id],
      (letter) => {
        answers[question.question_id] = letter;
        renderQuestion();
      },
    );
    document.getElementById("diag-previous").disabled = currentIndex === 0;
    const isLast = currentIndex === questions.length - 1;
    document.getElementById("diag-next").hidden = isLast;
    document.getElementById("diag-submit").hidden = !isLast;
    renderMap();
  }

  async function startDiagnostic() {
    const button = document.getElementById("start-diagnostic");
    button.disabled = true;
    button.textContent = "Generating…";
    try {
      diagnostic = await GB.api("/api/diagnostic/new");
      questions = flattenDiagnostic(diagnostic);
      answers = {};
      currentIndex = 0;
      startedAt = Date.now();
      intro.hidden = true;
      results.hidden = true;
      runner.hidden = false;
      startTimer();
      renderQuestion();
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (error) {
      GB.showToast(error.message, "error");
    } finally {
      button.disabled = false;
      button.textContent = "Generate diagnostic";
    }
  }

  async function submitDiagnostic() {
    const unanswered = questions.filter((question) => !answers[question.question_id]).length;
    if (unanswered && !window.confirm(`${unanswered} questions are unanswered and will be scored incorrect. Submit anyway?`)) return;
    const submit = document.getElementById("diag-submit");
    submit.disabled = true;
    submit.textContent = "Scoring…";
    try {
      const grade = await GB.api("/api/grade", {
        method: "POST",
        body: JSON.stringify({ question_ids: questions.map((question) => question.question_id), answers }),
      });
      const durationSeconds = Math.round((Date.now() - startedAt) / 1000);
      await GB.recordActivity({
        type: "diagnostic",
        title: "40-Question Diagnostic",
        correct: grade.correct,
        total: grade.total,
        percentage: grade.percentage,
        totalScore: grade.projected_total_score,
        englishScore: grade.section_summary.English.projected_score,
        mathScore: grade.section_summary.Math.projected_score,
        durationSeconds,
        domainSummary: grade.domain_summary,
        details: grade.details,
      });
      window.clearInterval(timer);
      showResults(grade);
    } catch (error) {
      GB.showToast(error.message, "error");
    } finally {
      submit.disabled = false;
      submit.textContent = "Submit diagnostic";
    }
  }

  function showResults(grade) {
    desmos.setMathMode(false);
    desmos.close();
    runner.hidden = true;
    results.hidden = false;
    GB.setText("diag-total-score", grade.projected_total_score);
    GB.setText("diag-result-summary", `You answered ${grade.correct} of ${grade.total} questions correctly. This result has been added to the personal dashboard.`);
    GB.setText("diag-english-score", grade.section_summary.English.projected_score);
    GB.setText("diag-math-score", grade.section_summary.Math.projected_score);
    GB.setText("diag-english-raw", `${grade.section_summary.English.correct}/${grade.section_summary.English.total} correct`);
    GB.setText("diag-math-raw", `${grade.section_summary.Math.correct}/${grade.section_summary.Math.total} correct`);
    GB.setText("diag-accuracy", `${grade.percentage}%`);
    GB.setText("diag-correct-raw", `${grade.correct} correct · ${grade.incorrect} missed`);
    GB.renderDomainBars(document.getElementById("diag-domain-results"), grade.domain_summary);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  document.getElementById("start-diagnostic").addEventListener("click", startDiagnostic);
  document.getElementById("diag-previous").addEventListener("click", () => { if (currentIndex > 0) { currentIndex -= 1; renderQuestion(); } });
  document.getElementById("diag-next").addEventListener("click", () => { if (currentIndex < questions.length - 1) { currentIndex += 1; renderQuestion(); } });
  document.getElementById("diag-submit").addEventListener("click", submitDiagnostic);
  document.getElementById("retake-diagnostic").addEventListener("click", () => {
    desmos.setMathMode(false);
    results.hidden = true;
    intro.hidden = false;
    window.scrollTo({ top: 0, behavior: "smooth" });
  });
})();
