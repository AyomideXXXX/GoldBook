(() => {
  "use strict";
  const GB = window.Greenbook;
  const desmos = window.GreenbookDesmos.create({ hostId: "ch-desmos-host", storageKey: "goldbook_desmos_challenge_v1" });
  const $ = (id) => document.getElementById(id);
  const views = ["ch-home", "ch-lobby", "ch-runner", "ch-results"];

  let current = null;      // challenge payload from the server
  let questions = [];
  let answers = {};
  let index = 0;
  let deadline = 0;        // ms timestamp when time runs out
  let timer = null;
  let submitting = false;

  function show(id) {
    views.forEach((view) => { $(view).hidden = view !== id; });
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function minutesLabel(seconds) {
    const m = Math.round(seconds / 60);
    return `${m} min`;
  }

  function inviteLink(code) {
    return `${window.location.origin}/challenge.html?code=${encodeURIComponent(code)}`;
  }

  function setCodeInUrl(code) {
    const url = new URL(window.location.href);
    if (code) url.searchParams.set("code", code); else url.searchParams.delete("code");
    window.history.replaceState(null, "", url);
  }

  // ----- Home: create, join, list -----
  function updatePace() {
    const count = Number($("ch-count").value) || 0;
    const minutes = Number($("ch-minutes").value) || 0;
    $("ch-pace").textContent = count && minutes
      ? `That is about ${Math.round((minutes * 60) / count)} seconds a question. The real SAT allows about 71 seconds for English and 95 for Math.`
      : "";
  }

  async function createChallenge(event) {
    event.preventDefault();
    const button = $("ch-create-btn");
    button.disabled = true;
    button.textContent = "Creating…";
    try {
      const difficulty = document.querySelector('input[name="ch-difficulty"]:checked')?.value || "Mixed";
      const data = await GB.api("/api/challenges", {
        method: "POST",
        body: JSON.stringify({
          title: $("ch-title").value,
          subject: $("ch-subject").value,
          difficulty,
          questionCount: Number($("ch-count").value),
          timeLimitMinutes: Number($("ch-minutes").value),
        }),
      });
      GB.showToast("Challenge created. Send the code to your friends.");
      openLobby(data.challenge);
    } catch (error) {
      GB.showToast(error.message, "error");
    } finally {
      button.disabled = false;
      button.textContent = "Create challenge";
    }
  }

  async function openCode(code) {
    const clean = String(code || "").trim().toUpperCase();
    if (!clean) return;
    try {
      const data = await GB.api(`/api/challenges/${encodeURIComponent(clean)}`);
      openLobby(data.challenge);
    } catch (error) {
      GB.showToast(error.message, "error");
      setCodeInUrl(null);
    }
  }

  async function loadList() {
    const list = $("ch-list");
    try {
      const data = await GB.api("/api/challenges");
      list.innerHTML = "";
      if (!data.challenges.length) {
        list.innerHTML = '<p class="fine-print">No challenges yet. Set one, or open a friend\'s code.</p>';
        return;
      }
      data.challenges.forEach((ch) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "ch-list-item";
        const title = document.createElement("strong");
        title.textContent = ch.title;
        const meta = document.createElement("span");
        const mine = ch.leaderboard.find((row) => row.you);
        meta.textContent = `${ch.code} · ${ch.questionCount} questions · ${minutesLabel(ch.timeLimitSeconds)} · `
          + (mine ? `you: ${mine.correct}/${mine.total} (rank ${mine.rank})` : ch.isCreator ? "set by you" : "not taken yet");
        button.append(title, meta);
        button.addEventListener("click", () => openLobby(ch));
        list.appendChild(button);
      });
    } catch (error) {
      list.innerHTML = "";
      const p = document.createElement("p");
      p.className = "fine-print";
      p.textContent = error.message;
      list.appendChild(p);
    }
  }

  // ----- Lobby -----
  function renderBoard(container, board) {
    container.innerHTML = "";
    if (!board.length) {
      container.innerHTML = '<p class="fine-print">Nobody has finished yet.</p>';
      return;
    }
    const table = document.createElement("table");
    table.className = "ch-board";
    table.innerHTML = "<thead><tr><th>#</th><th>Name</th><th>Score</th><th>Time</th></tr></thead>";
    const body = document.createElement("tbody");
    board.forEach((row) => {
      const tr = document.createElement("tr");
      if (row.you) tr.className = "ch-you";
      [String(row.rank), row.name + (row.you ? " (you)" : ""), `${row.correct}/${row.total}`,
        GB.formatDuration(row.durationSeconds) + (row.late ? " · late" : "")].forEach((value) => {
        const td = document.createElement("td");
        td.textContent = value;
        tr.appendChild(td);
      });
      body.appendChild(tr);
    });
    table.appendChild(body);
    container.appendChild(table);
  }

  function openLobby(ch) {
    current = ch;
    setCodeInUrl(ch.code);
    $("ch-lobby-title").textContent = ch.title;
    $("ch-lobby-by").textContent = `Set by ${ch.createdBy} · ${ch.expired ? "expired" : `open until ${GB.formatDate(ch.expiresAt)}`}`;
    $("ch-f-count").textContent = ch.questionCount;
    $("ch-f-time").textContent = minutesLabel(ch.timeLimitSeconds);
    $("ch-f-subject").textContent = ch.subject;
    $("ch-f-diff").textContent = ch.difficulty;
    $("ch-share-code").textContent = ch.code;
    const message = `I challenge you on GoldBook: ${ch.questionCount} ${ch.subject} questions in ${minutesLabel(ch.timeLimitSeconds)}. Code ${ch.code}: ${inviteLink(ch.code)}`;
    $("ch-whatsapp").href = `https://wa.me/?text=${encodeURIComponent(message)}`;
    const start = $("ch-start");
    start.hidden = ch.status === "submitted" || ch.status === "time-up" || (ch.expired && ch.status === "new");
    start.textContent = ch.status === "in-progress" ? "Continue" : "Start";
    $("ch-lobby-pill").textContent = ch.status === "submitted" ? "You've taken this one"
      : ch.status === "in-progress" ? "In progress" : ch.status === "time-up" ? "Time's up" : "Challenge";
    $("ch-lobby-note").hidden = ch.status === "submitted";
    renderBoard($("ch-board"), ch.leaderboard);
    show("ch-lobby");
    if (ch.status === "time-up") submitNow(true);
  }

  // ----- Runner -----
  function tick() {
    const left = Math.max(0, Math.round((deadline - Date.now()) / 1000));
    $("ch-clock").textContent = GB.formatDuration(left);
    $("ch-clock").classList.toggle("ch-low", left <= 30);
    if (left <= 0) submitNow(true);
  }

  function renderMap() {
    const map = $("ch-map");
    map.innerHTML = "";
    questions.forEach((q, i) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "map-button";
      if (i === index) b.classList.add("current");
      if (answers[q.question_id]) b.classList.add("answered");
      b.textContent = i + 1;
      b.addEventListener("click", () => { index = i; renderQuestion(); });
      map.appendChild(b);
    });
  }

  function renderQuestion() {
    const q = questions[index];
    if (!q) return;
    $("ch-section").textContent = q.section;
    $("ch-progress-label").textContent = `Question ${index + 1} of ${questions.length}`;
    $("ch-meta").textContent = `${q.domain} · ${q.skill} · ${q.difficulty}`;
    $("ch-passage").textContent = q.passage || "";
    $("ch-passage").hidden = !q.passage;
    $("ch-prompt").textContent = q.prompt;
    desmos.setMathMode(q.section === "Math");
    $("ch-progress-bar").style.width = `${(100 * (index + 1)) / questions.length}%`;
    GB.createChoiceButtons($("ch-choices"), q, answers[q.question_id], (letter) => {
      answers[q.question_id] = letter;
      saveDraft();
      renderQuestion();
    });
    $("ch-prev").disabled = index === 0;
    $("ch-next").hidden = index === questions.length - 1;
    renderMap();
  }

  function draftKey() { return `goldbook_challenge_${current?.code}`; }
  function saveDraft() { try { localStorage.setItem(draftKey(), JSON.stringify(answers)); } catch { /* optional */ } }
  function loadDraft() { try { return JSON.parse(localStorage.getItem(draftKey()) || "{}") || {}; } catch { return {}; } }
  function clearDraft() { try { localStorage.removeItem(draftKey()); } catch { /* optional */ } }

  async function start() {
    const button = $("ch-start");
    button.disabled = true;
    try {
      const data = await GB.api(`/api/challenges/${encodeURIComponent(current.code)}/start`, { method: "POST" });
      current = data.challenge;
      questions = data.questions;
      answers = loadDraft();
      index = 0;
      deadline = Date.now() + data.remainingSeconds * 1000;
      show("ch-runner");
      renderQuestion();
      window.clearInterval(timer);
      timer = window.setInterval(tick, 500);
      tick();
    } catch (error) {
      GB.showToast(error.message, "error");
    } finally {
      button.disabled = false;
    }
  }

  async function submitNow(auto = false) {
    if (submitting || !current) return;
    if (!auto) {
      const unanswered = questions.filter((q) => !answers[q.question_id]).length;
      if (unanswered && !window.confirm(`${unanswered} question${unanswered > 1 ? "s are" : " is"} unanswered and will be marked wrong. Submit anyway?`)) return;
    }
    submitting = true;
    window.clearInterval(timer);
    $("ch-submit").disabled = true;
    try {
      const data = await GB.api(`/api/challenges/${encodeURIComponent(current.code)}/submit`, {
        method: "POST",
        body: JSON.stringify({ answers }),
      });
      clearDraft();
      current = data.challenge;
      showResults(data, auto);
    } catch (error) {
      GB.showToast(error.message, "error");
      if (!auto) timer = window.setInterval(tick, 500);
    } finally {
      submitting = false;
      $("ch-submit").disabled = false;
    }
  }

  // ----- Results -----
  function showResults(data, auto) {
    desmos.setMathMode(false);
    desmos.close();
    const g = data.grade;
    const me = current.leaderboard.find((row) => row.you);
    $("ch-res-score").textContent = `${g.correct}/${g.total}`;
    $("ch-res-pill").textContent = data.late ? "Submitted late" : auto ? "Time's up" : "Challenge complete";
    $("ch-res-summary").textContent = `${g.percentage}% correct${me ? `, rank ${me.rank} of ${current.leaderboard.length} so far` : ""}.`
      + (data.late ? " Your answers arrived after the time limit, so you are listed below on-time finishers." : "")
      + " Missed questions now appear in your Revisitor.";
    const review = $("ch-review");
    review.innerHTML = "";
    const byId = Object.fromEntries(questions.map((q) => [q.question_id, q]));
    g.details.forEach((d, i) => {
      const q = byId[d.question_id];
      const item = document.createElement("details");
      item.className = d.correct ? "ch-ok" : "ch-miss";
      const summary = document.createElement("summary");
      summary.textContent = `${i + 1}. ${d.correct ? "Correct" : "Missed"} · ${d.domain} · ${d.difficulty} · your answer ${d.submitted_answer || "blank"}, correct ${d.correct_answer}`;
      const prompt = document.createElement("p");
      prompt.textContent = q ? q.prompt : "";
      const why = document.createElement("p");
      why.className = "fine-print";
      why.textContent = d.rationale || "";
      item.append(summary, prompt, why);
      review.appendChild(item);
    });
    show("ch-results");
  }

  // ----- Wiring -----
  $("ch-create").addEventListener("submit", createChallenge);
  $("ch-count").addEventListener("input", updatePace);
  $("ch-minutes").addEventListener("input", updatePace);
  $("ch-join").addEventListener("submit", (event) => { event.preventDefault(); openCode($("ch-code").value); });
  $("ch-start").addEventListener("click", start);
  $("ch-back").addEventListener("click", () => { setCodeInUrl(null); loadList(); show("ch-home"); });
  $("ch-prev").addEventListener("click", () => { if (index > 0) { index -= 1; renderQuestion(); } });
  $("ch-next").addEventListener("click", () => { if (index < questions.length - 1) { index += 1; renderQuestion(); } });
  $("ch-submit").addEventListener("click", () => submitNow(false));
  $("ch-res-board").addEventListener("click", () => openLobby(current));
  $("ch-res-new").addEventListener("click", () => { setCodeInUrl(null); loadList(); show("ch-home"); });
  $("ch-copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(inviteLink(current.code));
      GB.showToast("Invite link copied.");
    } catch {
      GB.showToast(`Copy this link: ${inviteLink(current.code)}`);
    }
  });

  updatePace();
  const code = new URLSearchParams(window.location.search).get("code");
  if (code) openCode(code); else show("ch-home");
  loadList();
})();
