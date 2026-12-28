(() => {
  "use strict";

  const GB = window.Greenbook;
  const WAEC_GRADES = ["A1", "B2", "B3", "C4", "C5", "C6", "D7", "E8", "F9"];
  const gradeNumber = Object.fromEntries(WAEC_GRADES.map((grade, index) => [grade, index + 1]));

  const elements = {
    sat: document.getElementById("profile-sat"),
    gpa: document.getElementById("profile-gpa"),
    projectionSource: document.getElementById("projection-source"),
    completeness: document.getElementById("profile-completeness"),
    useProjection: document.getElementById("use-projection"),
    search: document.getElementById("school-search"),
    state: document.getElementById("state-filter"),
    group: document.getElementById("group-filter"),
    satFilter: document.getElementById("sat-filter"),
    aid: document.getElementById("aid-filter"),
    sort: document.getElementById("sort-filter"),
    resetFilters: document.getElementById("reset-scholar-filters"),
    grid: document.getElementById("school-grid"),
    resultSummary: document.getElementById("result-summary"),
    schoolCount: document.getElementById("school-count"),
    schoolCountDetail: document.getElementById("school-count-detail"),
    aboveCount: document.getElementById("above-count"),
    matchCount: document.getElementById("match-count"),
    nextDeadline: document.getElementById("next-deadline"),
    nextDeadlineDetail: document.getElementById("next-deadline-detail"),
    dialog: document.getElementById("school-dialog"),
    dialogName: document.getElementById("dialog-school-name"),
    dialogLocation: document.getElementById("dialog-location"),
    dialogContent: document.getElementById("dialog-content"),
    dialogClose: document.getElementById("close-school-dialog"),
  };

  let schools = [];
  let dataMeta = null;
  let projectedSAT = null;
  let projectionDescription = "No complete English and Math projection yet";
  let renderTimer = null;
  let profileSaveTimer = null;
  let serverPreferences = {};
  let serverWaecScores = {};

  function clamp(value, min, max) {
    return Math.max(min, Math.min(max, value));
  }

  async function loadAccountProfile() {
    // Auth already restores the account profile. Reuse it instead of making a
    // second authenticated round-trip before ScholarFind can render.
    await window.GreenbookAuth.ready;
    const profile = window.GreenbookAuth.currentUser() || {};
    projectedSAT = profile.projectedEnglish && profile.projectedMath
      ? profile.projectedEnglish + profile.projectedMath
      : null;
    serverPreferences = profile.preferences || {};
    serverWaecScores = profile.waecScores || {};
    projectionDescription = projectedSAT
      ? `Using your saved GoldBook projection: English ${profile.projectedEnglish} + Math ${profile.projectedMath}.`
      : "Complete English and Math work to replace the 1200 starting point automatically.";
    return {
      sat: serverPreferences.scholarSatOverride ?? projectedSAT ?? 1200,
      gpa: profile.gpa ?? null,
      waec: Array.isArray(profile.waecScores?.grades)
        ? profile.waecScores.grades
        : ["English", "Mathematics", "Subject 3", "Subject 4", "Subject 5"].map((subject) => profile.waecScores?.[subject] || ""),
    };
  }

  function scheduleProfileSave() {
    window.clearTimeout(profileSaveTimer);
    profileSaveTimer = window.setTimeout(async () => {
      const profile = currentProfile();
      try {
        serverPreferences = { ...serverPreferences, scholarSatOverride: profile.sat };
        const saved = await GB.api("/api/scholar-profile", {
          method: "PUT",
          body: JSON.stringify({
            gpa: profile.gpa,
            waecScores: {
              ...serverWaecScores,
              English: profile.waec[0] || null,
              Mathematics: profile.waec[1] || null,
              "Subject 3": profile.waec[2] || null,
              "Subject 4": profile.waec[3] || null,
              "Subject 5": profile.waec[4] || null,
              grades: profile.waec,
            },
            preferences: serverPreferences,
          }),
        });
        window.GreenbookAuth.updateCurrentUser?.(saved.profile);
      } catch (error) {
        GB.showToast(error.message, "error");
      }
    }, 500);
  }

  function populateWaecOptions() {
    document.querySelectorAll("select[data-waec]").forEach((select) => {
      WAEC_GRADES.forEach((grade) => {
        const option = document.createElement("option");
        option.value = grade;
        option.textContent = grade;
        select.appendChild(option);
      });
    });
  }

  function currentProfile() {
    const sat = Number(elements.sat.value);
    const gpa = Number(elements.gpa.value);
    const waec = [...document.querySelectorAll("select[data-waec]")]
      .map((select) => select.value)
      .filter(Boolean);
    return {
      sat: Number.isFinite(sat) ? clamp(Math.round(sat / 10) * 10, 400, 1600) : 1200,
      gpa: Number.isFinite(gpa) && elements.gpa.value !== "" ? clamp(gpa, 0, 4) : null,
      waec,
      waecAverage: waec.length === 5 ? waec.reduce((sum, grade) => sum + gradeNumber[grade], 0) / 5 : null,
    };
  }

  function applyProfile(profile) {
    elements.sat.value = profile.sat ?? projectedSAT ?? 1200;
    elements.gpa.value = profile.gpa ?? "";
    const selects = [...document.querySelectorAll("select[data-waec]")];
    selects.forEach((select, index) => {
      select.value = Array.isArray(profile.waec) ? (profile.waec[index] || "") : "";
    });
  }

  function profileLabel(profile) {
    if (profile.gpa != null && profile.waecAverage != null) return "SAT + GPA + WAEC";
    if (profile.gpa != null) return "SAT + GPA";
    if (profile.waecAverage != null) return "SAT + WAEC";
    return "SAT only";
  }

  function satRelationship(school, sat) {
    if (school.sat_median == null) {
      return { key: "test-free", label: "SAT not considered", className: "sat-test-free" };
    }
    const difference = sat - school.sat_median;
    if (difference >= 50) return { key: "above", label: `${difference} above median`, className: "sat-above" };
    if (difference <= -50) return { key: "below", label: `${Math.abs(difference)} below median`, className: "sat-below" };
    const wording = difference === 0 ? "At median" : `${Math.abs(difference)} ${difference > 0 ? "above" : "below"} median`;
    return { key: "match", label: wording, className: "sat-match" };
  }

  function logit(probability) {
    const safe = clamp(probability, 0.005, 0.995);
    return Math.log(safe / (1 - safe));
  }

  function logistic(value) {
    return 1 / (1 + Math.exp(-value));
  }

  function estimateProfile(school, profile) {
    let odds = logit(school.admission_rate / 100);
    const components = [];

    if (school.sat_median != null) {
      const satDelta = (profile.sat - school.sat_median) / 100;
      const satEffect = clamp(satDelta * 0.55, -2.1, 1.7);
      odds += satEffect;
      components.push({ label: "SAT", value: satEffect });
    }

    if (profile.gpa != null) {
      const gpaEffect = clamp((profile.gpa - school.gpa_target) * 1.35, -1.6, 1.25);
      odds += gpaEffect;
      components.push({ label: "GPA", value: gpaEffect });
    }

    if (profile.waecAverage != null) {
      const waecEffect = clamp((school.waec_target - profile.waecAverage) * 0.32, -1.45, 1.15);
      odds += waecEffect;
      components.push({ label: "WAEC", value: waecEffect });
    }

    let percentage = Math.round(logistic(odds) * 100);
    percentage = clamp(percentage, 1, 95);

    let band = "Reach";
    if (percentage >= 65) band = "Likely";
    else if (percentage >= 35) band = "Target";
    else if (percentage >= 15) band = "Competitive";

    return { percentage, band, components };
  }

  function parseDate(dateString) {
    const date = new Date(`${dateString}T12:00:00`);
    return Number.isNaN(date.getTime()) ? null : date;
  }

  function futureDeadlines(school) {
    const now = new Date();
    now.setHours(0, 0, 0, 0);
    return school.deadlines
      .map((deadline) => ({ ...deadline, parsed: parseDate(deadline.date) }))
      .filter((deadline) => deadline.parsed && deadline.parsed >= now)
      .sort((a, b) => a.parsed - b.parsed);
  }

  function nextDeadline(school) {
    return futureDeadlines(school)[0] || null;
  }

  function formatDeadline(deadline) {
    if (!deadline) return "Confirm next cycle";
    return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" }).format(deadline.parsed);
  }

  function daysUntil(deadline) {
    if (!deadline?.parsed) return null;
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    return Math.ceil((deadline.parsed - today) / 86400000);
  }

  function matchesGroup(school, group) {
    if (!group) return true;
    if (group === "Private" || group === "Public") return school.type === group;
    return school.tags.includes(group) || school.aid_tags.includes(group);
  }

  function matchesAid(school, aid) {
    if (!aid) return true;
    const text = `${school.international_aid} ${school.aid_tags.join(" ")}`.toLowerCase();
    if (aid === "need") return text.includes("need-based") || text.includes("full demonstrated need");
    if (aid === "merit") return text.includes("merit");
    if (aid === "need-blind") return school.tags.includes("Need-blind international") || text.includes("need-blind");
    return true;
  }

  function getFilteredSchools(profile) {
    const search = elements.search.value.trim().toLowerCase();
    const state = elements.state.value;
    const group = elements.group.value;
    const relationship = elements.satFilter.value;
    const aid = elements.aid.value;

    const results = schools
      .map((school) => ({
        ...school,
        relationship: satRelationship(school, profile.sat),
        estimate: estimateProfile(school, profile),
        nextDeadline: nextDeadline(school),
      }))
      .filter((school) => {
        const haystack = `${school.name} ${school.city} ${school.state} ${school.region} ${school.tags.join(" ")}`.toLowerCase();
        return (!search || haystack.includes(search))
          && (!state || school.state === state)
          && matchesGroup(school, group)
          && (!relationship || school.relationship.key === relationship)
          && matchesAid(school, aid);
      });

    const sort = elements.sort.value;
    results.sort((a, b) => {
      if (sort === "sat-low") return (a.sat_median ?? 9999) - (b.sat_median ?? 9999) || a.name.localeCompare(b.name);
      if (sort === "sat-high") return (b.sat_median ?? -1) - (a.sat_median ?? -1) || a.name.localeCompare(b.name);
      if (sort === "admit-high") return b.admission_rate - a.admission_rate || a.name.localeCompare(b.name);
      if (sort === "deadline") {
        const aTime = a.nextDeadline?.parsed?.getTime() ?? Number.MAX_SAFE_INTEGER;
        const bTime = b.nextDeadline?.parsed?.getTime() ?? Number.MAX_SAFE_INTEGER;
        return aTime - bTime || a.name.localeCompare(b.name);
      }
      if (sort === "name") return a.name.localeCompare(b.name);
      return b.estimate.percentage - a.estimate.percentage || b.admission_rate - a.admission_rate;
    });
    return results;
  }

  function aidSummary(school) {
    if (school.tags.includes("Need-blind international")) return "Need-blind international aid";
    if (school.aid_tags.includes("International need-based aid")) return "International need-based aid available";
    if (school.aid_tags.includes("International merit scholarships")) return "International merit scholarships";
    if (school.aid_tags.includes("Merit scholarships")) return "Merit scholarships available";
    return "Review official aid policy";
  }

  function createPill(text, className = "") {
    const span = document.createElement("span");
    span.className = `school-pill ${className}`.trim();
    span.textContent = text;
    return span;
  }

  function createMetric(label, value, detail = "") {
    const div = document.createElement("div");
    div.className = "school-metric";
    const small = document.createElement("span");
    small.textContent = label;
    const strong = document.createElement("strong");
    strong.textContent = value;
    div.append(small, strong);
    if (detail) {
      const note = document.createElement("em");
      note.textContent = detail;
      div.appendChild(note);
    }
    return div;
  }

  function renderSchoolCard(school, profile) {
    const card = document.createElement("article");
    card.className = "school-card";

    const top = document.createElement("div");
    top.className = "school-card-top";
    const identity = document.createElement("div");
    const location = document.createElement("span");
    location.className = "school-location";
    location.textContent = `${school.city}, ${school.state} · ${school.type}`;
    const name = document.createElement("h3");
    name.textContent = school.name;
    identity.append(location, name);
    const fit = document.createElement("div");
    fit.className = `fit-badge fit-${school.estimate.band.toLowerCase()}`;
    fit.innerHTML = `<strong>${school.estimate.percentage}%</strong><span>${school.estimate.band}</span>`;
    top.append(identity, fit);

    const pills = document.createElement("div");
    pills.className = "school-pills";
    pills.append(createPill(school.relationship.label, school.relationship.className));
    pills.append(createPill(school.test_policy.includes("Test-free") ? "Test-free" : school.test_policy.includes("required") ? "Testing required" : "Test optional", "policy-pill"));

    const metrics = document.createElement("div");
    metrics.className = "school-metrics";
    metrics.append(
      createMetric("Recent admit rate", `${school.admission_rate}%`, "Historical context"),
      createMetric("SAT reference", school.sat_median == null ? "Not used" : `${school.sat_median}`, school.sat_median == null ? "Test-free" : `${school.sat_low}–${school.sat_high} middle range`),
      createMetric("Your SAT", `${profile.sat}`, school.relationship.key === "test-free" ? "Not part of review" : school.relationship.label),
    );

    const deadline = document.createElement("div");
    deadline.className = "school-deadline-row";
    const deadlineText = document.createElement("div");
    const deadlineLabel = document.createElement("span");
    deadlineLabel.textContent = school.nextDeadline?.label || "Deadline";
    const deadlineValue = document.createElement("strong");
    deadlineValue.textContent = formatDeadline(school.nextDeadline);
    deadlineText.append(deadlineLabel, deadlineValue);
    const dayCount = daysUntil(school.nextDeadline);
    const countdown = document.createElement("span");
    countdown.className = "deadline-countdown";
    countdown.textContent = dayCount == null ? "Verify" : `${dayCount} days`;
    deadline.append(deadlineText, countdown);

    const aid = document.createElement("p");
    aid.className = "school-aid-summary";
    aid.textContent = aidSummary(school);

    const footer = document.createElement("div");
    footer.className = "school-card-footer";
    const detailButton = document.createElement("button");
    detailButton.type = "button";
    detailButton.className = "btn ghost";
    detailButton.textContent = "View application guide";
    detailButton.addEventListener("click", () => openSchoolDialog(school, profile));
    const applyLink = document.createElement("a");
    applyLink.className = "btn";
    applyLink.href = school.application_url;
    applyLink.target = "_blank";
    applyLink.rel = "noopener noreferrer";
    applyLink.textContent = "Open application ↗";
    footer.append(detailButton, applyLink);

    card.append(top, pills, metrics, deadline, aid, footer);
    return card;
  }

  function renderSummary(results, profile) {
    const above = results.filter((school) => school.relationship.key === "above").length;
    const match = results.filter((school) => school.relationship.key === "match").length;
    elements.schoolCount.textContent = results.length;
    elements.schoolCountDetail.textContent = `of ${schools.length} curated U.S. schools`;
    elements.aboveCount.textContent = above;
    elements.matchCount.textContent = match;

    const nearest = results
      .filter((school) => school.nextDeadline)
      .sort((a, b) => a.nextDeadline.parsed - b.nextDeadline.parsed)[0];
    if (nearest) {
      elements.nextDeadline.textContent = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" }).format(nearest.nextDeadline.parsed);
      elements.nextDeadlineDetail.textContent = `${nearest.name} · ${nearest.nextDeadline.label}`;
    } else {
      elements.nextDeadline.textContent = "Verify";
      elements.nextDeadlineDetail.textContent = "No future dated deadline in current results";
    }

    elements.resultSummary.textContent = `${results.length} schools · SAT ${profile.sat}${profile.gpa != null ? ` · GPA ${profile.gpa.toFixed(2)}` : ""}${profile.waecAverage != null ? ` · WAEC average ${profile.waecAverage.toFixed(1)}` : ""}`;
  }

  function render() {
    if (!schools.length) return;
    const profile = currentProfile();
    elements.completeness.textContent = profileLabel(profile);
    const results = getFilteredSchools(profile);
    renderSummary(results, profile);
    elements.grid.innerHTML = "";
    if (!results.length) {
      const empty = document.createElement("div");
      empty.className = "large-empty school-empty";
      empty.innerHTML = "<h2>No schools match those filters.</h2><p>Try resetting the filters or broadening the SAT relationship and aid selections.</p>";
      elements.grid.appendChild(empty);
      return;
    }
    results.forEach((school) => elements.grid.appendChild(renderSchoolCard(school, profile)));
  }

  function scheduleRender() {
    window.clearTimeout(renderTimer);
    renderTimer = window.setTimeout(render, 80);
  }

  function detailList(title, items) {
    const section = document.createElement("section");
    section.className = "dialog-section";
    const heading = document.createElement("h3");
    heading.textContent = title;
    const list = document.createElement("ul");
    items.forEach((item) => {
      const li = document.createElement("li");
      li.textContent = item;
      list.appendChild(li);
    });
    section.append(heading, list);
    return section;
  }

  function openSchoolDialog(school, profile) {
    const relationship = satRelationship(school, profile.sat);
    const estimate = estimateProfile(school, profile);
    elements.dialogName.textContent = school.name;
    elements.dialogLocation.textContent = `${school.city}, ${school.state} · ${school.type}`;
    elements.dialogContent.innerHTML = "";

    const overview = document.createElement("section");
    overview.className = "dialog-overview";
    const estimateBlock = document.createElement("div");
    estimateBlock.className = `dialog-fit fit-${estimate.band.toLowerCase()}`;
    estimateBlock.innerHTML = `<span>GoldBook profile estimate</span><strong>${estimate.percentage}%</strong><em>${estimate.band}</em>`;
    const overviewMetrics = document.createElement("div");
    overviewMetrics.className = "dialog-overview-metrics";
    overviewMetrics.append(
      createMetric("Published admit rate", `${school.admission_rate}%`),
      createMetric("SAT comparison", relationship.label),
      createMetric("Testing policy", school.test_policy),
    );
    overview.append(estimateBlock, overviewMetrics);

    const deadlineSection = document.createElement("section");
    deadlineSection.className = "dialog-section";
    const deadlineHeading = document.createElement("h3");
    deadlineHeading.textContent = "Application deadlines";
    const deadlineList = document.createElement("div");
    deadlineList.className = "dialog-deadline-list";
    school.deadlines.forEach((deadline) => {
      const row = document.createElement("div");
      const label = document.createElement("span");
      label.textContent = deadline.label;
      const value = document.createElement("strong");
      const parsed = parseDate(deadline.date);
      value.textContent = parsed ? new Intl.DateTimeFormat(undefined, { month: "long", day: "numeric", year: "numeric" }).format(parsed) : deadline.date;
      row.append(label, value);
      if (deadline.note) {
        const note = document.createElement("small");
        note.textContent = deadline.note;
        row.appendChild(note);
      }
      deadlineList.appendChild(row);
    });
    deadlineSection.append(deadlineHeading, deadlineList);

    const aidSection = document.createElement("section");
    aidSection.className = "dialog-section dialog-aid-section";
    const aidHeading = document.createElement("h3");
    aidHeading.textContent = "Aid and affordability";
    const aidPills = document.createElement("div");
    aidPills.className = "school-pills";
    school.aid_tags.forEach((tag) => aidPills.appendChild(createPill(tag)));
    const aidText = document.createElement("p");
    aidText.textContent = school.international_aid;
    aidSection.append(aidHeading, aidPills, aidText);

    const actionSection = document.createElement("section");
    actionSection.className = "dialog-actions";
    const apply = document.createElement("a");
    apply.className = "btn";
    apply.href = school.application_url;
    apply.target = "_blank";
    apply.rel = "noopener noreferrer";
    apply.textContent = `Apply via ${school.application_platform} ↗`;
    const admissions = document.createElement("a");
    admissions.className = "btn ghost";
    admissions.href = school.admissions_url;
    admissions.target = "_blank";
    admissions.rel = "noopener noreferrer";
    admissions.textContent = "Official admissions page ↗";
    const aidLink = document.createElement("a");
    aidLink.className = "btn ghost";
    aidLink.href = school.aid_url;
    aidLink.target = "_blank";
    aidLink.rel = "noopener noreferrer";
    aidLink.textContent = "Official aid page ↗";
    actionSection.append(apply, admissions, aidLink);

    const sourceSection = document.createElement("section");
    sourceSection.className = "dialog-section dialog-source-section";
    const sourceHeading = document.createElement("h3");
    sourceHeading.textContent = "Sources and verification";
    const sourceText = document.createElement("p");
    sourceText.textContent = `${school.data_note} Last reviewed for this demo: ${school.verified_date}.`;
    const sourceLinks = document.createElement("div");
    sourceLinks.className = "dialog-source-links";
    school.sources.forEach((source) => {
      const link = document.createElement("a");
      link.href = source.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = `${source.title} ↗`;
      sourceLinks.appendChild(link);
    });
    sourceSection.append(sourceHeading, sourceText, sourceLinks);

    // Common Data Set: the standard yearly report counsellors use to compare colleges.
    const cdsSection = document.createElement("section");
    cdsSection.className = "dialog-section dialog-cds-section";
    const cdsHeading = document.createElement("h3");
    cdsHeading.textContent = "Check the Common Data Set";
    const cdsText = document.createElement("p");
    cdsText.textContent = "Open this college's latest Common Data Set and read section H6 first: it shows whether the college gives its own aid to international students, how many receive it and the average award. Then C7 (what counts in admission) and C9 (SAT ranges of enrolled students).";
    const cdsLink = document.createElement("a");
    cdsLink.className = "btn ghost";
    cdsLink.href = school.cds_url || `https://www.google.com/search?q=${encodeURIComponent(`${school.name} common data set 2025-2026`)}`;
    cdsLink.target = "_blank";
    cdsLink.rel = "noopener noreferrer";
    cdsLink.textContent = school.cds_url ? "Open the Common Data Set ↗" : "Find the Common Data Set ↗";
    cdsSection.append(cdsHeading, cdsText, cdsLink);

    elements.dialogContent.append(
      overview,
      deadlineSection,
      detailList("Baseline application requirements", school.requirements),
      aidSection,
      detailList("General application guide", school.guide),
      actionSection,
      cdsSection,
      sourceSection,
    );

    if (typeof elements.dialog.showModal === "function") elements.dialog.showModal();
    else elements.dialog.setAttribute("open", "");
  }

  function closeDialog() {
    if (typeof elements.dialog.close === "function") elements.dialog.close();
    else elements.dialog.removeAttribute("open");
  }

  function populateStates() {
    [...new Set(schools.map((school) => school.state))]
      .sort()
      .forEach((state) => {
        const option = document.createElement("option");
        option.value = state;
        option.textContent = state;
        elements.state.appendChild(option);
      });
  }

  function resetFilters() {
    elements.search.value = "";
    elements.state.value = "";
    elements.group.value = "";
    elements.satFilter.value = "";
    elements.aid.value = "";
    elements.sort.value = "fit";
    render();
  }

  function bindEvents() {
    [elements.sat, elements.gpa].forEach((element) => element.addEventListener("input", () => { scheduleRender(); scheduleProfileSave(); }));
    elements.search.addEventListener("input", scheduleRender);
    [elements.state, elements.group, elements.satFilter, elements.aid, elements.sort].forEach((element) => element.addEventListener("change", render));
    document.querySelectorAll("select[data-waec]").forEach((select) => select.addEventListener("change", () => { render(); scheduleProfileSave(); }));
    elements.resetFilters.addEventListener("click", resetFilters);
    elements.useProjection.addEventListener("click", () => {
      if (projectedSAT == null) {
        GB.showToast("Complete English and Math work to create a live SAT projection.", "error");
        return;
      }
      elements.sat.value = projectedSAT;
      render();
      scheduleProfileSave();
      GB.showToast(`ScholarFind updated to your ${projectedSAT} projection.`);
    });
    elements.dialogClose.addEventListener("click", closeDialog);
    elements.dialog.addEventListener("click", (event) => {
      if (event.target === elements.dialog) closeDialog();
    });
  }

  window.addEventListener("greenbook:account-refreshed", (event) => {
    const profile = event.detail?.user;
    if (!profile) return;
    const nextProjection = profile.projectedEnglish && profile.projectedMath
      ? profile.projectedEnglish + profile.projectedMath
      : null;
    projectedSAT = nextProjection;
    serverPreferences = profile.preferences || serverPreferences;
    serverWaecScores = profile.waecScores || serverWaecScores;
    projectionDescription = nextProjection
      ? `Using your saved GoldBook projection: English ${profile.projectedEnglish} + Math ${profile.projectedMath}.`
      : "Complete English and Math work to replace the 1200 starting point automatically.";
    elements.projectionSource.textContent = projectionDescription;
  });

  async function initialize() {
    populateWaecOptions();
    try {
      const [accountProfile, response] = await Promise.all([
        loadAccountProfile(),
        fetch("static/data/schools.json"),
      ]);
      elements.projectionSource.textContent = projectionDescription;
      applyProfile(accountProfile);
      bindEvents();
      if (!response.ok) throw new Error(`School data failed to load (${response.status})`);
      dataMeta = await response.json();
      schools = dataMeta.schools || [];
      populateStates();
      render();
    } catch (error) {
      elements.grid.innerHTML = `<div class="large-empty school-empty"><h2>ScholarFind could not load.</h2><p>${error.message}</p></div>`;
      GB.showToast(error.message, "error");
    }
  }

  initialize();
})();
