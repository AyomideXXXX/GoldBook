(() => {
  "use strict";
  const GB = window.Greenbook;
  const desmos = window.GreenbookDesmos.create({ hostId: "test-desmos-host", storageKey: "greenbook_desmos_practice_v1" });
  const STATE_KEY = "greenbook_current_practice_v1";
  const TEST_CACHE_PREFIX = "greenbook_practice_payload_v2_";
  const testRequests = new Map();

  let catalog = [];
  let testData = null;
  let state = null;
  let timer = null;
  let activities = [];
  let savedState = null;
  let stateSaveTimer = null;

  const catalogShell = document.getElementById("test-catalog");
  const runner = document.getElementById("test-runner");
  const moduleBreak = document.getElementById("module-break");
  const results = document.getElementById("test-results");

  function readState() {
    return savedState && typeof savedState === "object" ? savedState : null;
  }

  function activeSeconds() {
    if (!state) return 0;
    return state.activeStartedAt ? Math.max(0, (Date.now() - state.activeStartedAt) / 1000) : 0;
  }

  function snapshotState() {
    if (!state) return null;
    const active = activeSeconds();
    return {
      ...state,
      moduleElapsedSeconds: (state.moduleElapsedSeconds || 0) + active,
      totalElapsedSeconds: (state.totalElapsedSeconds || 0) + active,
      activeStartedAt: null,
    };
  }

  function saveState() {
    const snapshot = snapshotState();
    if (!snapshot) return;
    savedState = snapshot;
    window.clearTimeout(stateSaveTimer);
    stateSaveTimer = window.setTimeout(() => {
      GB.saveState("current-practice-test", savedState).catch((error) => GB.showToast(error.message, "error"));
    }, 250);
  }

  async function clearSavedState() {
    savedState = null;
    window.clearTimeout(stateSaveTimer);
    await GB.deleteState("current-practice-test");
  }

  function pauseClock() {
    if (!state || !state.activeStartedAt) return;
    const active = activeSeconds();
    state.moduleElapsedSeconds = (state.moduleElapsedSeconds || 0) + active;
    state.totalElapsedSeconds = (state.totalElapsedSeconds || 0) + active;
    state.activeStartedAt = null;
    window.clearInterval(timer);
  }

  function resumeClock() {
    if (!state) return;
    state.activeStartedAt = Date.now();
    window.clearInterval(timer);
    timer = window.setInterval(() => {
      GB.setText("test-clock", GB.formatDuration((state.moduleElapsedSeconds || 0) + activeSeconds()));
    }, 1000);
  }

  function currentModule() {
    return testData?.modules[state?.moduleIndex || 0];
  }

  function currentQuestion() {
    return currentModule()?.questions[state?.questionIndex || 0];
  }

  function completionFor(testId) {
    return activities.find((activity) => activity.type === "practice-test" && Number(activity.testId) === Number(testId));
  }

  function cachedTest(testId) {
    try {
      const cached = JSON.parse(localStorage.getItem(`${TEST_CACHE_PREFIX}${testId}`) || "null");
      return cached?.id === Number(testId) ? cached : null;
    } catch {
      return null;
    }
  }

  function rememberTest(payload) {
    if (!payload?.id) return;
    try { localStorage.setItem(`${TEST_CACHE_PREFIX}${payload.id}`, JSON.stringify(payload)); } catch { /* cache is optional */ }
  }

  function prefetchTest(testId) {
    const cached = cachedTest(testId);
    if (cached) return Promise.resolve(cached);
    if (testRequests.has(testId)) return testRequests.get(testId);
    const request = GB.api(`/api/practice-tests/${testId}`)
      .then((payload) => { rememberTest(payload); return payload; })
      .finally(() => testRequests.delete(testId));
    testRequests.set(testId, request);
    return request;
  }

  function renderCatalog() {
    desmos.setMathMode(false);
    desmos.close();
    catalogShell.hidden = false;
    runner.hidden = true;
    moduleBreak.hidden = true;
    results.hidden = true;
    catalogShell.innerHTML = "";
    const saved = readState();
    catalog.forEach((test) => {
      const completion = completionFor(test.id);
      const inProgress = saved?.testId === test.id;
      const card = document.createElement("article");
      card.className = "test-card";
      const top = document.createElement("div");
      top.className = "test-card-top";
      const title = document.createElement("h2");
      title.textContent = test.title;
      const statusPill = document.createElement("span");
      statusPill.className = `pill ${completion ? "success-pill" : ""}`;
      statusPill.textContent = inProgress ? "In progress" : completion ? "Completed" : "Available";
      top.append(title, statusPill);
      const description = document.createElement("p");
      description.textContent = test.description;
      const modules = document.createElement("div");
      modules.className = "test-module-list";
      test.modules.forEach((module) => {
        const item = document.createElement("span");
        item.textContent = `${module.title} · ${module.question_count} Q`;
        modules.appendChild(item);
      });
      const footer = document.createElement("div");
      footer.className = "test-card-footer";
      const status = document.createElement("span");
      status.className = "test-status";
      if (inProgress) {
        const module = test.modules[saved.moduleIndex] || test.modules[0];
        status.textContent = `${module.title}, question ${(saved.questionIndex || 0) + 1}`;
      } else if (completion) {
        status.textContent = `${completion.totalScore}/1600 · ${completion.percentage}%`;
      } else {
        status.textContent = "98 questions · four modules";
      }
      const actionWrap = document.createElement("div");
      actionWrap.style.display = "flex";
      actionWrap.style.gap = "7px";
      if (inProgress) {
        const restart = document.createElement("button");
        restart.type = "button";
        restart.className = "btn ghost";
        restart.textContent = "Restart";
        restart.addEventListener("click", async () => {
          if (!window.confirm("Restart this test and discard its saved progress?")) return;
          await clearSavedState();
          startTest(test.id, true);
        });
        actionWrap.appendChild(restart);
      }
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn";
      button.textContent = inProgress ? "Resume" : completion ? "Retake" : "Start test";
      button.addEventListener("click", () => startTest(test.id, !inProgress));
      button.addEventListener("pointerenter", () => { prefetchTest(test.id).catch(() => {}); }, { once: true });
      button.addEventListener("focus", () => { prefetchTest(test.id).catch(() => {}); }, { once: true });
      actionWrap.appendChild(button);
      footer.append(status, actionWrap);
      card.append(top, description, modules, footer);
      catalogShell.appendChild(card);
    });
  }

  async function loadCatalog() {
    try {
      // One authenticated bootstrap request replaces the old three-request startup.
      const data = await GB.api("/api/practice-tests");
      catalog = data.tests || [];
      savedState = data.currentState || null;
      activities = data.activities || [];
      renderCatalog();

      // Warm the most likely test payload after the catalog is already visible.
      const likelyTestId = savedState?.testId || catalog[0]?.id;
      if (likelyTestId) {
        const warm = () => prefetchTest(likelyTestId).catch(() => {});
        if ("requestIdleCallback" in window) window.requestIdleCallback(warm, { timeout: 2200 });
        else window.setTimeout(warm, 900);
      }
      desmos.preload?.();
    } catch (error) {
      catalogShell.innerHTML = `<div class="loading-card">${error.message}</div>`;
      GB.showToast(error.message, "error");
    }
  }

  async function startTest(testId, forceNew = false) {
    const saved = readState();
    if (saved && saved.testId !== testId) {
      if (!window.confirm("Starting this test will replace progress saved for another practice test. Continue?")) return;
    }
    try {
      testData = await prefetchTest(testId);
      if (!forceNew && saved?.testId === testId) {
        state = { ...saved, activeStartedAt: Date.now() };
      } else {
        state = {
          testId,
          moduleIndex: 0,
          questionIndex: 0,
          answers: {},
          moduleElapsedSeconds: 0,
          totalElapsedSeconds: 0,
          activeStartedAt: Date.now(),
        };
      }
      catalogShell.hidden = true;
      results.hidden = true;
      moduleBreak.hidden = true;
      runner.hidden = false;
      resumeClock();
      renderQuestion();
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (error) {
      GB.showToast(error.message, "error");
    }
  }

  function renderMap() {
    const module = currentModule();
    const container = document.getElementById("test-question-map");
    container.innerHTML = "";
    module.questions.forEach((question, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "map-button";
      if (index === state.questionIndex) button.classList.add("current");
      if (state.answers[question.question_id]) button.classList.add("answered");
      button.textContent = index + 1;
      button.addEventListener("click", () => { state.questionIndex = index; renderQuestion(); });
      container.appendChild(button);
    });
  }

  function renderQuestion() {
    const module = currentModule();
    const question = currentQuestion();
    if (!module || !question) return;
    GB.setText("test-module-pill", module.title);
    GB.setText("test-progress-label", `Question ${state.questionIndex + 1} of ${module.questions.length}`);
    GB.setText("test-map-title", module.title);
    GB.setText("test-meta", `${question.domain} · ${question.skill} · ${question.difficulty}`);
    GB.setText("test-passage", question.passage || "");
    GB.setText("test-prompt", question.prompt);
    desmos.setMathMode(module.section === "Math" || question.section === "Math");
    GB.setText("test-clock", GB.formatDuration((state.moduleElapsedSeconds || 0) + activeSeconds()));
    document.getElementById("test-progress-bar").style.width = `${100 * (state.questionIndex + 1) / module.questions.length}%`;
    GB.createChoiceButtons(
      document.getElementById("test-choices"),
      question,
      state.answers[question.question_id],
      (letter) => {
        state.answers[question.question_id] = letter;
        saveState();
        renderQuestion();
      },
    );
    document.getElementById("test-previous").disabled = state.questionIndex === 0;
    const isLast = state.questionIndex === module.questions.length - 1;
    document.getElementById("test-next").hidden = isLast;
    document.getElementById("test-finish-module").hidden = !isLast;
    renderMap();
  }

  function finishModule() {
    const module = currentModule();
    const unanswered = module.questions.filter((question) => !state.answers[question.question_id]).length;
    if (unanswered && !window.confirm(`${unanswered} questions in this module are unanswered. Finish the module anyway?`)) return;
    pauseClock();
    saveState();
    desmos.setMathMode(false);
    desmos.close();
    runner.hidden = true;
    moduleBreak.hidden = false;
    GB.setText("completed-module-pill", `${module.section} module complete`);
    GB.setText("module-break-title", `${module.title} complete`);
    const isLastModule = state.moduleIndex === testData.modules.length - 1;
    GB.setText("module-break-copy", isLastModule
      ? "All four modules are complete. Submit the full test to calculate your projected score."
      : `Your answers are saved to your account. Next: ${testData.modules[state.moduleIndex + 1].title}.`);
    const continueButton = document.getElementById("continue-module");
    continueButton.textContent = isLastModule ? "Submit and score test" : "Continue to next module";
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function continueAfterBreak() {
    const isLastModule = state.moduleIndex === testData.modules.length - 1;
    if (isLastModule) {
      await submitTest();
      return;
    }
    state.moduleIndex += 1;
    state.questionIndex = 0;
    state.moduleElapsedSeconds = 0;
    state.activeStartedAt = Date.now();
    moduleBreak.hidden = true;
    runner.hidden = false;
    saveState();
    resumeClock();
    renderQuestion();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function submitTest() {
    const button = document.getElementById("continue-module");
    button.disabled = true;
    button.textContent = "Scoring…";
    const questionIds = testData.modules.flatMap((module) => module.questions.map((question) => question.question_id));
    try {
      const grade = await GB.api("/api/grade", {
        method: "POST",
        body: JSON.stringify({ question_ids: questionIds, answers: state.answers }),
      });
      const durationSeconds = Math.round(state.totalElapsedSeconds || 0);
      const savedActivity = await GB.recordActivity({
        type: "practice-test",
        testId: testData.id,
        title: testData.title,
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
      await clearSavedState();
      activities = [savedActivity, ...activities.filter((item) => Number(item.testId) !== Number(testData.id))];
      state = null;
      showResults(grade);
    } catch (error) {
      GB.showToast(error.message, "error");
    } finally {
      button.disabled = false;
      button.textContent = "Submit and score test";
    }
  }

  function showResults(grade) {
    desmos.setMathMode(false);
    desmos.close();
    runner.hidden = true;
    moduleBreak.hidden = true;
    catalogShell.hidden = true;
    results.hidden = false;
    GB.setText("test-total-score", grade.projected_total_score);
    GB.setText("test-result-summary", `You answered ${grade.correct} of ${grade.total} questions correctly. The result now contributes to the dashboard projection.`);
    GB.setText("test-english-score", grade.section_summary.English.projected_score);
    GB.setText("test-math-score", grade.section_summary.Math.projected_score);
    GB.setText("test-english-raw", `${grade.section_summary.English.correct}/${grade.section_summary.English.total} correct`);
    GB.setText("test-math-raw", `${grade.section_summary.Math.correct}/${grade.section_summary.Math.total} correct`);
    GB.setText("test-accuracy", `${grade.percentage}%`);
    GB.setText("test-correct-raw", `${grade.correct} correct · ${grade.incorrect} missed`);
    GB.renderDomainBars(document.getElementById("test-domain-results"), grade.domain_summary);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function exitTest() {
    desmos.setMathMode(false);
    desmos.close();
    pauseClock();
    saveState();
    testData = null;
    state = null;
    renderCatalog();
    GB.showToast("Practice-test progress saved to your account.");
  }

  document.getElementById("test-previous").addEventListener("click", () => {
    if (state?.questionIndex > 0) { state.questionIndex -= 1; renderQuestion(); }
  });
  document.getElementById("test-next").addEventListener("click", () => {
    const module = currentModule();
    if (state && module && state.questionIndex < module.questions.length - 1) { state.questionIndex += 1; renderQuestion(); }
  });
  document.getElementById("test-finish-module").addEventListener("click", finishModule);
  document.getElementById("continue-module").addEventListener("click", continueAfterBreak);
  document.getElementById("test-exit").addEventListener("click", exitTest);
  document.getElementById("return-tests").addEventListener("click", () => { renderCatalog(); });
  window.addEventListener("beforeunload", () => { if (state) saveState(); });

  loadCatalog();
})();
