/* VeriClaim claim desk
   The interface is a thin, honest view over the API: it never decides, it only
   renders the EvidenceStore and the blind arbiter's decision. */

(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  const state = {
    cases: null,
    metrics: null,
    dossier: null,
    view: "intake",
    files: [],
    busy: false,
    request: 0,
    tab: "dossier",
  };

  const DECISIONS = {
    covered: "Covered",
    not_covered: "Not covered",
    undetermined: "Undetermined",
    human_review: "Human review",
    fraud_review: "Fraud review",
  };

  const ROUTES = {
    automatic: "Automatic",
    human_review: "Human review",
    fraud_review: "Fraud review",
  };

  const DECISION_ICON = {
    covered: "check",
    not_covered: "cross",
    undetermined: "clock",
    human_review: "clock",
    fraud_review: "shield",
  };

  const SOURCE_META = {
    form: { icon: "clipboard", label: "Claim form" },
    pdf: { icon: "doc", label: "Documents" },
    document: { icon: "doc", label: "Documents" },
    image: { icon: "image", label: "Images" },
    audio: { icon: "audio", label: "Audio" },
    contract: { icon: "scale", label: "Policy clauses" },
  };

  const SOURCE_ORDER = ["form", "pdf", "document", "image", "audio", "contract"];

  const ACCEPTED = /\.(pdf|txt|md|svg|png|jpe?g|webp|wav|mp3|m4a|ogg)$/i;

  const escapeHtml = (value) =>
    String(value ?? "").replace(/[&<>"']/g, (char) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[char]));

  const icon = (name, className = "") =>
    `<svg${className ? ` class="${className}"` : ""} aria-hidden="true"><use href="#i-${name}"></use></svg>`;

  const euro = (value) => {
    if (value === null || value === undefined) return "—";
    return `${new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 }).format(Number(value))} EUR`;
  };

  const shortDate = (value) => {
    if (!value) return "—";
    const date = new Date(`${value}T12:00:00`);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
  };

  const bytes = (value) => {
    if (value < 1024) return `${value} B`;
    if (value < 1024 * 1024) return `${Math.round(value / 1024)} KB`;
    return `${(value / (1024 * 1024)).toFixed(1)} MB`;
  };

  const decisionLabel = (value) => DECISIONS[value] || value || "—";
  const routeLabel = (value) => ROUTES[value] || value || "—";

  let toastTimer = 0;
  function toast(message) {
    const node = $("#toast");
    node.textContent = message;
    node.hidden = false;
    requestAnimationFrame(() => node.classList.add("show"));
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => {
      node.classList.remove("show");
      window.setTimeout(() => { node.hidden = true; }, 220);
    }, 2600);
  }

  function formError(message) {
    const node = $("#formError");
    node.textContent = message || "";
    node.classList.toggle("show", Boolean(message));
  }

  /* ---------------------------------------------------------------- theme */

  function currentTheme() {
    return document.documentElement.dataset.theme === "light" ? "light" : "dark";
  }

  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("vericlaim-theme", theme); } catch (_) { /* private mode */ }
    const button = $("#themeToggle");
    button.setAttribute("aria-label", theme === "light" ? "Switch to dark theme" : "Switch to light theme");
  }

  /* ------------------------------------------------------------- navigation */

  const VIEW_INDEX = { results: 0, intake: 1, cases: 2, metrics: 3 };

  function setView(view) {
    if (!VIEW_INDEX.hasOwnProperty(view)) view = "intake";
    state.view = view;

    $$(".view").forEach((node) => {
      const active = node.id === `view-${view}`;
      node.hidden = !active;
      node.classList.toggle("is-active", active);
    });

    $$("[data-view]").forEach((node) => {
      const active = node.dataset.view === view;
      node.classList.toggle("active", active);
      if (node.getAttribute("role") === "tab") node.setAttribute("aria-selected", String(active));
      if (node.classList.contains("side-link")) {
        if (active) node.setAttribute("aria-current", "page");
        else node.removeAttribute("aria-current");
      }
    });

    const island = $("#island");
    island.style.setProperty("--island-index", String(VIEW_INDEX[view]));


    if (view === "cases" && !state.cases) loadCases();
    if (view === "metrics" && !state.metrics) loadMetrics();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  /* ---------------------------------------------------------------- health */

  function renderCapabilities(capabilities) {
    if (!capabilities) return;
    let live = 0;
    $$(".agent-badge").forEach((badge) => {
      const key = badge.dataset.agent;
      const item = capabilities[key];
      const available = key === "core" || Boolean(item && item.available);
      badge.dataset.status = available ? "on" : "standby";
      badge.title = `${badge.dataset.name} agent: ${available ? "available" : "AI reader unavailable; fallback or review may apply"}${item && item.detail ? " ? " + item.detail : ""}`;
      badge.setAttribute("aria-label", badge.title);
    });
    live = Object.values(capabilities).filter((item) => item.available).length;

    const chip = $("#modelChip");
    const text = $("#modelChipText");
    chip.classList.toggle("live", live > 0);
    text.textContent = live === 0 ? "Offline rules" : `${live} AI reader${live === 1 ? "" : "s"}`;
    chip.title = Object.entries(capabilities)
      .map(([key, item]) => `${key}: ${item.available ? "ready" : "off"} — ${item.detail}`)
      .join("\n");
  }

  async function loadHealth() {
    try {
      const response = await fetch("/api/health", { headers: { Accept: "application/json" } });
      if (!response.ok) return;
      const body = await response.json();
      renderCapabilities(body.capabilities);
    } catch (_) {
      $("#modelChipText").textContent = "Status unknown";
    }
  }

  /* ----------------------------------------------------------------- cases */

  function expectedMatch(item) {
    const expected = item.expected;
    if (!expected) return null;
    const decisionMatch = expected.coverage_decision === item.decision;
    const routeMatch = expected.route === item.route;
    const required = expected.required_citations || [];
    const cited = new Set(item.citations || []);
    const citationsMatch = required.every((citation) => cited.has(citation));
    return decisionMatch && routeMatch && citationsMatch;
  }

  function renderSideCases(published) {
    const target = $("#sideCases");
    $("#sideCaseCount").textContent = String(published.length);
    target.innerHTML = published.map((item) => {
      const current = state.dossier && state.dossier.claim
        && state.dossier.claim.claim_id === item.claim_id ? " current" : "";
      return `<button class="side-case${current}" type="button" data-claim="${escapeHtml(item.claim_id)}" data-decision="${escapeHtml(item.decision)}">
        <span class="mini-dot"></span>
        <span><strong>${escapeHtml(item.claim_id)}</strong><small>${escapeHtml(item.description || "Claim dossier")}</small></span>
        <em>${escapeHtml(decisionLabel(item.decision).toLowerCase())}</em>
      </button>`;
    }).join("");
  }

  function renderSampleCases(published) {
    $("#sampleCases").innerHTML = published.map((item) => {
      const matched = expectedMatch(item);
      const badge = matched === null ? "" : matched
        ? `${icon("check")} expected`
        : `${icon("alert")} check`;
      return `<button class="sample-case" type="button" data-claim="${escapeHtml(item.claim_id)}">
        <span class="sample-top"><strong>${escapeHtml(item.claim_id)}</strong><span class="mini-state">${badge}</span></span>
        <small>${escapeHtml(item.description || "Published claim")}</small>
        <small>${escapeHtml(decisionLabel(item.decision))} · ${escapeHtml(routeLabel(item.route))}</small>
      </button>`;
    }).join("");
  }

  function renderCaseTable(published) {
    const head = `<div class="case-row head" aria-hidden="true">
      <span>Case</span><span>Expected</span><span>Actual</span><span>Route</span><span>Eligible</span><span></span>
    </div>`;

    const rows = published.map((item) => {
      const expected = item.expected || {};
      const matched = expectedMatch(item);
      const pill = matched === null
        ? `<span class="match-pill">${icon("dots")} no expectation</span>`
        : matched
          ? `<span class="match-pill matched">${icon("check")} matched</span>`
          : `<span class="match-pill">${icon("alert")} review</span>`;
      return `<button class="case-row" type="button" data-claim="${escapeHtml(item.claim_id)}">
        <span class="case-id-block">
          <span class="verdict-seal ${escapeHtml(item.decision)}">${icon(DECISION_ICON[item.decision] || "clock")}</span>
          <span><strong>${escapeHtml(item.claim_id)}</strong><small>${escapeHtml(item.description || "")}</small></span>
        </span>
        <span>
          <span class="cell-value">${escapeHtml(decisionLabel(expected.coverage_decision))}</span>
        </span>
        <span>
          <span class="cell-value">${escapeHtml(decisionLabel(item.decision))}</span>
          ${pill}
        </span>
        <span>
          <span class="cell-value">${escapeHtml(routeLabel(item.route))}</span>
        </span>
        <span>
          <span class="cell-value">${euro(item.eligible_amount_eur)}</span>
        </span>
        <span class="case-arrow">${icon("arrow")}</span>
      </button>`;
    }).join("");

    $("#caseTable").innerHTML = head + rows;

    const matchedCount = published.filter((item) => expectedMatch(item) === true).length;
    $("#caseMatchStat").textContent = `${matchedCount}/${published.length}`;
  }

  function renderHoldout(holdout) {
    const box = $("#holdoutBox");
    if (!holdout || !holdout.length) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    $("summary em", box).textContent = `${holdout.length} held-out cases, written after the rules`;
    $("#holdoutList").innerHTML = holdout.map((item) => `<button class="holdout-row" type="button" data-claim="${escapeHtml(item.claim_id)}">
      <strong>${escapeHtml(item.claim_id)}</strong>
      <span>${escapeHtml(decisionLabel(item.decision))}</span>
      <span>${escapeHtml(routeLabel(item.route))}</span>
      <span>${escapeHtml(item.fraud_level || "unknown")} risk</span>
      <span>${euro(item.eligible_amount_eur)}</span>
    </button>`).join("");
  }

  async function loadCases() {
    try {
      const response = await fetch("/api/cases", { headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error("The case library could not be loaded.");
      const body = await response.json();
      state.cases = body;
      renderCapabilities(body.capabilities);
      const published = body.published || [];
      const holdout = body.holdout || [];
      renderSideCases(published);
      renderSampleCases(published);
      renderCaseTable(published);
      renderHoldout(holdout);
      if (state.dossier && state.dossier.claim) renderSideCases(published);
    } catch (error) {
      $("#caseTable").innerHTML = `<div class="case-loading"><span></span><span></span><span></span></div>`;
      toast(error.message || "Case library unavailable");
    }
  }

  /* --------------------------------------------------------------- dossier */
  function renderMetrics({ cv, ocr, rag, cr, fa, cases }) {
    const percent = (value) => Number.isFinite(value) ? `${(value * 100).toFixed(1)}%` : "Unscored";
    const score = (value) => Number.isFinite(value) ? value.toFixed(3) : "Unscored";
    const card = (title, dataset, values, method) => `
      <article class="metrics-card">
        <h2>${escapeHtml(title)}</h2>
        <p class="metrics-dataset">${escapeHtml(dataset)}</p>
        <dl>${values.map(([label, value]) => `<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(String(value))}</dd></div>`).join("")}</dl>
        <p>${escapeHtml(method)}</p>
      </article>`;
    const matched = cases.filter((row) => row.expected === row.actual).length;
    const cited = cases.filter((row) => row.required_citations_match).length;
    $("#metricsContent").innerHTML = `
      <div class="metrics-grid">
        ${card("Computer vision", `${cv.model} · ${cv.dataset} · ${cv.images.toLocaleString("en-US")} images`, [
          ["Precision", percent(cv.precision)], ["Recall", percent(cv.recall)],
          ["mAP@0.50", percent(cv.map50)], ["mAP@0.50–0.95", percent(cv.map50_95)],
        ], "Match predicted damage boxes and classes against annotations. Precision counts correct detections among predictions. Recall counts detected objects among annotations. mAP averages precision–recall performance over classes and the listed box-overlap thresholds. These are checkpoint validation metrics.")}
        ${card("OCR", `${ocr.pages} synthetic English and French raster-only PDF pages`, [
          ["Character error rate", percent(ocr.character_error_rate)], ["Word error rate", percent(ocr.word_error_rate)],
          ["Exact amount and date fields", `${ocr.fields_correct}/${ocr.fields_total}`], ["Failed pages", `${ocr.ocr_failures}/${ocr.pages}`],
        ], "Compare Tesseract output with the source text after collapsing whitespace. Character and word error rates divide edit distance by reference length. The exact-match check compares parsed amount and date with the known values. This is a small clean-scan test.")}
        ${card("Contract retrieval", `Multilingual E5 · ${rag.cases} organizer claims`, [
          ["Recall@3", percent(rag.recall_at_3)], ["Recall@12", percent(rag.recall_at_12)],
        ], "Count organizer-required clauses found in the top k passages, divide by the number required, then average across claims. This measures retrieval of expected clauses. The production shortlist uses k = 12.")}
        ${card("Contract Reasoner", "Local NLI and policy rules · selected organizer condition labels", [
          ["Conditions matched", `${cr.matched}/${cr.checked}`],
        ], "Check whether selected conditions are supported, insufficient, or a confirmed exclusion. Net conformity averages valid entailment-minus-contradiction scores floored at zero. Mandatory-condition sufficiency tracks how many applicable checks were evaluated. The condition sample is a regression check.")}
        ${card("Fraud Aggregator", `Organizer fraud-review labels · ${cases.length} claims`, [
          ["Precision", percent(fa.precision)], ["Recall", percent(fa.recall)], ["F1", percent(fa.f1)],
          ["TP / FP / FN / TN", `${fa.tp} / ${fa.fp} / ${fa.fn} / ${fa.tn}`],
        ], `Compare final fraud-review referrals with the expected routes. F1 is the harmonic mean of precision and recall. FA averages net contradiction scores across assessed evidence pairs. Net risk above ${score(fa.review_threshold)} or a raw pair at least ${score(fa.critical_threshold)} can trigger review. These labels evaluate review routing and do not establish fraud.`)}
      </div>
      <section class="metrics-table-section" aria-labelledby="metricsCasesTitle">
        <h2 id="metricsCasesTitle">Organizer cases</h2>
        <p>${matched}/${cases.length} expected outcomes matched · ${cited}/${cases.length} cases included all expected citations. Conformity and risk scores are uncalibrated.</p>
        <div class="metrics-table-wrap" tabindex="0" role="region" aria-labelledby="metricsCasesTitle">
          <table class="metrics-table">
            <thead><tr><th scope="col">Case</th><th scope="col">Expected</th><th scope="col">Actual</th><th scope="col">Conformity</th><th scope="col">Net risk</th><th scope="col">Critical pairs</th></tr></thead>
            <tbody>${cases.map((row) => `<tr><th scope="row">${escapeHtml(row.claim_id)}</th>
              <td>${escapeHtml(DECISIONS[row.expected] || row.expected)}</td>
              <td class="${row.expected === row.actual ? "" : "metrics-mismatch"}">${escapeHtml(DECISIONS[row.actual] || row.actual)}</td>
              <td>${score(row.conformity)}</td><td>${score(row.risk)}</td><td>${escapeHtml(String(row.critical_pairs))}</td></tr>`).join("")}</tbody>
          </table>
        </div>
        <a class="metrics-source" href="/api/metrics" download="model-metrics.json">Download benchmark results</a>
      </section>`;
  }

  async function loadMetrics() {
    const status = $("#metricsStatus");
    status.textContent = "Loading benchmark results…";
    try {
      const response = await fetch("/api/metrics", { headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error("Benchmark results are unavailable.");
      const metrics = await response.json();
      renderMetrics(metrics);
      state.metrics = metrics;
      status.textContent = "";
    } catch (error) {
      status.textContent = "Benchmark results are unavailable. Reopen Metrics to retry.";
    }
  }


  function evidenceLookup(evidences) {
    const map = new Map();
    evidences.forEach((item) => {
      map.set(item.evidence_id, item);
      if (item.attributes && item.attributes.clause_id) map.set(item.attributes.clause_id, item);
    });
    return map;
  }

  function attributeChips(item) {
    const attributes = item.attributes || {};
    const wanted = ["clause_id", "zone", "severity", "finding", "amount_eur", "incident_date"];
    return wanted
      .filter((key) => attributes[key] !== undefined && attributes[key] !== null && attributes[key] !== "")
      .slice(0, 4)
      .map((key) => `<span>${escapeHtml(key.replace(/_/g, " "))}: ${escapeHtml(attributes[key])}</span>`)
      .join("");
  }

  function evidenceGroup(item) {
    const source = item.source_type || "form";
    const meta = SOURCE_META[source] || { icon: "layers", label: source };
    return { source, ...meta };
  }

  function renderEvidence(evidences) {
    if (!evidences.length) {
      return `<p class="issue">${icon("alert")} No evidence row was stored for this claim.</p>`;
    }

    const groups = new Map();
    evidences.forEach((item) => {
      const group = evidenceGroup(item);
      if (!groups.has(group.source)) groups.set(group.source, { ...group, rows: [] });
      groups.get(group.source).rows.push(item);
    });

    const ordered = Array.from(groups.values()).sort(
      (a, b) => SOURCE_ORDER.indexOf(a.source) - SOURCE_ORDER.indexOf(b.source),
    );

    return ordered.map((group) => `<div class="evidence-group">
      <div class="evidence-group-head">${icon(group.icon)}<strong>${escapeHtml(group.label)}</strong><span>${group.rows.length}</span></div>
      ${group.rows.map((item) => {
        const confidence = Math.max(0, Math.min(1, Number(item.confidence) || 0));
        const why = item.attributes && item.attributes.why;
        return `<div class="evidence-row" id="${escapeHtml(item.evidence_id)}">
          <div class="evidence-row-top">
            <code>${escapeHtml(item.evidence_id)}</code>
            <p class="evidence-claim">${escapeHtml(item.claim)}</p>
            <span class="confidence" title="Reader confidence"><i style="--conf:${Math.round(confidence * 100)}%"></i>${confidence.toFixed(2)}</span>
          </div>
          <div class="evidence-meta">
            ${item.source_ref ? `<span>${escapeHtml(item.source_ref)}</span>` : ""}
            ${attributeChips(item)}
          </div>
          ${why ? `<p class="evidence-quote">Retrieved because: ${escapeHtml(why)}</p>` : ""}
        </div>`;
      }).join("")}
    </div>`).join("");
  }

  function renderCitations(citations, evidences) {
    if (!citations || !citations.length) {
      return `<p class="issue">${icon("alert")} No citation was accepted for this decision.</p>`;
    }
    const lookup = evidenceLookup(evidences);
    return `<div class="citation-list">${citations.map((citation) => {
      const item = lookup.get(citation);
      const claim = item ? item.claim : "Accepted citation, linked to the policy clause or evidence row.";
      const anchor = item ? ` href="#${escapeHtml(item.evidence_id)}"` : "";
      return `<a class="citation-card"${anchor} style="text-decoration:none">
        <code>${escapeHtml(citation)}</code>
        <p>${escapeHtml(claim)}<span>${item ? escapeHtml(item.source_type) : "citation"}</span></p>
      </a>`;
    }).join("")}</div>`;
  }

  function renderFraud(decision) {
    const signals = (decision.fraud_signals || []).filter(
      (signal) => !/preuve de fraude|proof of fraud/i.test(signal),
    );
    const disclaimer = (decision.fraud_signals || []).find(
      (signal) => /preuve de fraude|proof of fraud/i.test(signal),
    ) || "A fraud score is a risk signal, not a proof of fraud.";
    return `<div class="signal-list">
      ${signals.length
        ? signals.map((signal) => `<div class="signal">${icon("alert")}<span>${escapeHtml(signal)}</span></div>`).join("")
        : `<div class="signal">${icon("shield")}<span>No fraud signal fired on this dossier.</span></div>`}
    </div>
    <p class="disclaimer">${escapeHtml(disclaimer)}</p>`;
  }

  function renderDataQuality(body) {
    const lines = [];
    (body.error_states || []).forEach((item) => lines.push(`Error state: ${item}`));
    (body.warnings || []).forEach((item) => lines.push(`Warning: ${item}`));
    (body.issues || []).forEach((item) => lines.push(item));
    const rejected = (body.citation_report && body.citation_report.rejected) || [];
    rejected.forEach((item) => lines.push(`Rejected citation ${item.clause_id}: ${item.detail}`));
    if (!lines.length) {
      return `<div class="signal">${icon("check")}<span>Validation passed. Every citation resolved to a stored row.</span></div>`;
    }
    return `<div class="issue-list">${lines.map((line) => `<div class="issue">${icon("alert")}<span>${escapeHtml(line)}</span></div>`).join("")}</div>`;
  }

  function readerLine(readers) {
    if (!readers || !Object.keys(readers).length) return "";
    return `<div class="reader-line"><b>Readers</b>${Object.entries(readers).map(
      ([key, value]) => `<span>${escapeHtml(key)}: ${escapeHtml(value)}</span>`,
    ).join("")}</div>`;
  }

  function renderDossier(body) {
    for (const url of localPhotoUrls) {
      if (!(body.photos || []).some((photo) => photo.preview_url === url)) {
        URL.revokeObjectURL(url);
        localPhotoUrls.delete(url);
      }
    }
    state.dossier = body;
    state.tab = "dossier";

    const claim = body.claim || {};
    const incident = claim.incident || {};
    const display = body.report_display || {};
    const decision = display.decision || body.decision || {};
    const store = body.evidence_store || {};
    const evidences = (store.evidences || []).map((item) => {
      const wording = (display.evidence_text || {})[item.evidence_id];
      return wording ? { ...item, claim: wording.claim, attributes: { ...item.attributes, ...(wording.why ? {why: wording.why} : {}) } } : item;
    });
    const citations = decision.citations || [];
    const claimId = claim.claim_id || decision.claim_id || "Claim";
    const description = incident.description || "Claim dossier";
    const verdict = decisionLabel(decision.decision);
    const matched = body.expected ? expectedMatch({ ...body, ...decision }) : null;
    const policyEvidence = evidences.find((item) => item.evidence_id === "ev-form-policy");
    const policyAttrs = (policyEvidence && policyEvidence.attributes) || {};
    const coverageList = Array.isArray(policyAttrs.coverage) ? policyAttrs.coverage : [];
    const deductible = policyAttrs.deductible_eur
      ?? (claim.policy && claim.policy.deductible_eur)
      ?? null;

    const matchRibbon = body.expected
      ? `<span class="match-pill ${matched ? "matched" : ""}">${icon(matched ? "check" : "alert")}${matched ? "matches organiser expectation" : "differs from expected result"}</span>`
      : "";

    const facts = [
      ["Claim", claimId],
      ["Incident date", shortDate(incident.date)],
      ["Incident type", (incident.type || "—").replace(/_/g, " ")],
      ["Declared amount", euro(incident.estimated_amount_eur ?? claim.estimated_amount_eur)],
      ["Coverage", coverageList.length ? coverageList.join(", ") : "—"],
      ["Deductible", euro(deductible)],
      ["Attachments", String((claim.attachments || []).length)],
      ["Evidence rows", String(evidences.length)],
    ];

    $("#resultsEmpty").hidden = true;
    const root = $("#resultRoot");
    root.hidden = false;
    root.innerHTML = `
      <div class="result-head">
        <div>
          <div class="result-title-line">
            <p class="eyebrow"><span class="eyebrow-line"></span>${escapeHtml(claimId)}</p>
            <span class="case-set-label">${escapeHtml(body.set || "dossier")}</span>
            ${matchRibbon}
          </div>
          <h1>Claim assessment report</h1>
          <p class="result-description">${escapeHtml(decision.explanation || "")}</p>
        </div>
        <div class="result-actions">
          <button class="action-btn" type="button" data-action="copy-dossier">${icon("copy")} Copy JSON</button>
          <button class="action-btn" type="button" data-action="download-dossier">${icon("download")} Download</button>
        </div>
      </div>

      <section class="decision-card" data-decision="${escapeHtml(decision.decision)}">
        <div class="decision-top">
          <div class="decision-verdict">
            <span class="decision-kicker"><span class="seal-dot"></span> Blind arbiter decision</span>
            <h2>${escapeHtml(verdict)}</h2>
            <p>${escapeHtml(routeLabel(decision.route))} route${typeof decision.confidence === "number" ? ` · ${Math.round(decision.confidence * 100)}% confidence` : ""}</p>
          </div>
          <div class="decision-amount">
            <span>Eligible amount</span>
            <strong>${euro(decision.eligible_amount_eur)}</strong>
            <small>${decision.eligible_amount_eur == null ? "No amount released" : decision.decision === "not_covered" ? "No compensation under the policy" : "after policy deductible"}</small>
          </div>
        </div>
        <div class="decision-why">
          ${icon("scale")}
          <p>${escapeHtml(decision.explanation || "The arbiter returned no explanation.")}</p>
        </div>
        <div class="decision-metrics">
          <div class="decision-metric"><span>Route</span><strong>${escapeHtml(routeLabel(decision.route))}</strong></div>
          <div class="decision-metric"><span>Fraud risk</span><strong>${escapeHtml(decision.fraud_risk || "unknown")}</strong><div class="risk-line"><i style="width:${Math.round((Number(decision.fraud_score) || 0) * 100)}%"></i></div></div>
          ${typeof decision.confidence === "number" ? `<div class="decision-metric"><span>Confidence</span><strong>${Math.round(decision.confidence * 100)}%</strong></div>` : ""}
          <div class="decision-metric"><span>Evidence rows</span><strong>${evidences.length} stored</strong></div>
        </div>
      </section>

      <section class="pipeline" aria-label="Pipeline trace">
        <div class="pipeline-step done"><span class="step-icon">${icon("upload")}</span><div><strong>Read</strong><em>${escapeHtml(Object.values(body.readers || {}).join(" · ") || "rules")}</em></div></div>
        <div class="pipeline-step done"><span class="step-icon">${icon("layers")}</span><div><strong>Structure</strong><em>${evidences.length} evidence rows</em></div></div>
        <div class="pipeline-step done"><span class="step-icon">${icon("scale")}</span><div><strong>Decide</strong><em>${escapeHtml(routeLabel(decision.route))}</em></div></div>
        <div class="pipeline-step done"><span class="step-icon">${icon("link")}</span><div><strong>Cite</strong><em>${citations.length} accepted</em></div></div>
      </section>

      <div class="result-tabs" role="tablist" aria-label="Dossier views">
        <button class="result-tab active" type="button" role="tab" data-tab="dossier" aria-selected="true">Dossier <span>${evidences.length}</span></button>
        <button class="result-tab" type="button" role="tab" data-tab="store" aria-selected="false">EvidenceStore JSON</button>
      </div>

      <div id="dossierPane">
        <div class="result-grid">
          <div class="result-main">
            ${readerLine(body.readers)}
            ${renderPhotos(body.photos)}
            <section class="panel">
              <div class="panel-head"><h3>Evidence</h3><span>Every row is traceable to a source</span></div>
              ${renderEvidence(evidences.filter((item) => item.attributes?.report_box !== false))}
            </section>
          </div>
          <aside class="result-side">
            <section class="panel">
              <div class="panel-head"><h3>Client statement</h3><span>As submitted</span></div>
              <p class="client-statement">${escapeHtml(description)}</p>
            </section>
            <section class="panel">
              <div class="panel-head"><h3>Extracted facts</h3><span>Claim input</span></div>
              <div class="extract-summary">
                <div class="extract-cell">${icon("clock")}<strong>${shortDate(incident.date)}</strong><span>Incident</span></div>
                <div class="extract-cell">${icon("doc")}<strong>${euro(incident.estimated_amount_eur ?? claim.estimated_amount_eur)}</strong><span>Declared</span></div>
                <div class="extract-cell">${icon("shield")}<strong>${escapeHtml((incident.type || "—").replace(/_/g, " "))}</strong><span>Type</span></div>
              </div>
              <dl class="fact-list">
                ${facts.map(([key, value]) => `<div class="fact-row"><dt>${escapeHtml(key)}</dt><dd>${escapeHtml(value)}</dd></div>`).join("")}
              </dl>
            </section>
            <section class="panel">
              <div class="panel-head"><h3>Accepted citations</h3><span>${citations.length}</span></div>
              ${renderCitations(citations, evidences)}
            </section>
            <section class="panel">
              <div class="panel-head"><h3>Fraud assessment</h3><span>${escapeHtml(decision.fraud_risk || "unknown")} risk</span></div>
              ${renderFraud(decision)}
            </section>
            <section class="panel">
              <div class="panel-head"><h3>Data quality</h3><span>Validation</span></div>
              ${renderDataQuality({ ...body, ...display })}
            </section>
          </aside>
        </div>
      </div>

      <div id="storePane" hidden>
        <div class="json-toolbar">
          <span>Transformed EvidenceStore · ${evidences.length} validated rows</span>
          <div class="json-actions">
            <button class="mini-action" type="button" data-action="copy-store">${icon("copy")} Copy</button>
            <button class="mini-action" type="button" data-action="download-store">${icon("download")} Download</button>
          </div>
        </div>
        <pre class="raw-json" id="storeJson">${escapeHtml(JSON.stringify(store, null, 2))}</pre>
      </div>
    `;

    if (state.cases && state.cases.published) renderSideCases(state.cases.published);
  }

  function renderPhotos(photos) {
    if (!Array.isArray(photos) || !photos.length) return "";
    return `<section class="panel damage-photos"><div class="panel-head"><h3>Damage photos</h3><span>Detected damage areas</span></div>
      <div class="damage-photo-grid">${photos.map((photo) => {
        const width = Number(photo.width), height = Number(photo.height);
        const preview = typeof photo.preview_url === "string" && (/^data:image\/jpeg;base64,[A-Za-z0-9+/=]+$/.test(photo.preview_url) || localPhotoUrls.has(photo.preview_url));
        const boxes = (photo.detections || []).filter((item) => Array.isArray(item.box_xyxy_pixels)
          && item.box_xyxy_pixels.length === 4 && item.box_xyxy_pixels.every(Number.isFinite)
          && item.box_xyxy_pixels[0] >= 0 && item.box_xyxy_pixels[1] >= 0
          && item.box_xyxy_pixels[2] > item.box_xyxy_pixels[0] && item.box_xyxy_pixels[2] <= width
          && item.box_xyxy_pixels[3] > item.box_xyxy_pixels[1] && item.box_xyxy_pixels[3] <= height);
        const overlay = boxes.map((item) => {
          const [x1, y1, x2, y2] = item.box_xyxy_pixels;
          return `<rect x="${x1}" y="${y1}" width="${x2 - x1}" height="${y2 - y1}" vector-effect="non-scaling-stroke"/>`;
        }).join("");
        return `<figure class="damage-photo-card"><figcaption>${escapeHtml(photo.name)}</figcaption>
          ${preview && width > 0 && height > 0 ? `<div class="damage-photo-frame"><img src="${photo.preview_url}" alt="Uploaded claim photo: ${escapeHtml(photo.name)}" width="${width}" height="${height}"><svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" aria-hidden="true">${overlay}</svg></div>` : ""}
          ${!boxes.length ? `<p class="damage-photo-note">${escapeHtml(photo.message || "No damage box detected.")}</p>` : ""}
          ${boxes.length && photo.message ? `<p class="damage-photo-note">${escapeHtml(photo.message)}</p>` : ""}</figure>`;
      }).join("")}</div></section>`;
  }

  const localPhotoUrls = new Set();

  async function retainUploadedPhotos(body) {
    if (Array.isArray(body.photos) && body.photos.some((photo) => photo.preview_url)) return;
    for (const url of localPhotoUrls) URL.revokeObjectURL(url);
    localPhotoUrls.clear();
    const files = state.files.filter((item) => /\.(jpe?g|png|webp)$/i.test(item.file.name));
    if (!files.length) return;
    const attachments = (body.attachments || []).filter((item) => item.type === "image");
    const evidence = (body.evidence_store || {}).evidences || [];
    const usedSources = new Set();
    body.photos = await Promise.all(files.map(async ({ file }) => {
      const source = attachments.find((item) => item.original_name === file.name && !usedSources.has(item.path));
      if (source) usedSources.add(source.path);
      const url = URL.createObjectURL(file);
      localPhotoUrls.add(url);
      const dimensions = await new Promise((resolve) => {
        const image = new Image();
        image.onload = () => resolve([image.naturalWidth, image.naturalHeight]);
        image.onerror = () => resolve([0, 0]);
        image.src = url;
      });
      const sourceName = source ? source.path : file.name;
      const detections = evidence.filter((item) => item.source_type === "image" && (item.source_ref || "").split("#")[0] === sourceName
          && item.attributes?.report_box !== false
          && Number(item.confidence) >= 0.6
          && Array.isArray((item.attributes || {}).box_xyxy_pixels))
          .map((item) => ({ evidence_id: item.evidence_id, damage_type: item.attributes.damage_type,
            confidence: item.confidence, box_xyxy_pixels: item.attributes.box_xyxy_pixels }));
      return { name: file.name, preview_url: url, width: dimensions[0], height: dimensions[1],
        detections, ...(!detections.length ? {message: "No reliable damage coordinates were returned by the image reader."} : {}) };
    }));
  }

  function showResultSkeleton() {
    $("#resultsEmpty").hidden = true;
    const root = $("#resultRoot");
    root.hidden = false;
    root.innerHTML = `<div class="skeleton-result">
      <div class="skeleton-block one"></div>
      <div class="skeleton-block two"></div>
      <div class="skeleton-block three"></div>
    </div>`;
  }

  function showResultError(message) {
    $("#resultsEmpty").hidden = true;
    const root = $("#resultRoot");
    root.hidden = false;
    root.innerHTML = `<div class="error-banner">${icon("alert")}<div><strong>The dossier could not be opened.</strong><p>${escapeHtml(message)}</p></div></div>
      <button class="empty-action" type="button" data-view="cases">${icon("cases")} Back to case files</button>`;
  }

  async function openClaim(claimId) {
    const token = ++state.request;
    setView("results");
    showResultSkeleton();
    try {
      const response = await fetch(`/api/claims/${encodeURIComponent(claimId)}`, {
        headers: { Accept: "application/json" },
      });
      if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        throw new Error(detail.detail || "Unknown claim.");
      }
      const body = await response.json();
      if (token !== state.request) return;
      renderDossier(body);
    } catch (error) {
      if (token !== state.request) return;
      showResultError(error.message || "Unexpected server response.");
    }
  }

  /* ----------------------------------------------------------------- files */

  function fileGroup(file) {
    const name = file.name.toLowerCase();
    if (file.type.startsWith("image/") || /\.(svg|png|jpe?g|webp)$/.test(name)) return "images";
    if (file.type.startsWith("audio/") || /\.(wav|mp3|m4a|ogg)$/.test(name)) return "audio";
    return "documents";
  }

  function addFiles(list) {
    const incoming = Array.from(list || []);
    const rejected = [];
    incoming.forEach((file) => {
      if (!ACCEPTED.test(file.name)) {
        rejected.push(file.name);
        return;
      }
      if (file.size > 20 * 1024 * 1024) {
        rejected.push(`${file.name} (over 20 MB)`);
        return;
      }
      const duplicate = state.files.some(
        (item) => item.file.name === file.name
          && item.file.size === file.size
          && item.file.lastModified === file.lastModified,
      );
      if (!duplicate) state.files.push({ file, kind: fileGroup(file) });
    });
    renderFileList();
    if (rejected.length) {
      formError(`Not added: ${rejected.slice(0, 2).join(", ")}${rejected.length > 2 ? "…" : ""}. Use photo, PDF, text or audio files.`);
    } else if (incoming.length) {
      formError("");
    }
  }

  function renderFileList() {
    const target = $("#fileList");
    target.innerHTML = state.files.map((item, index) => {
      const group = fileGroup(item.file);
      const iconName = group === "images" ? "image" : group === "audio" ? "audio" : "doc";
      return `<span class="file-chip">${icon(iconName)}<span>${escapeHtml(item.file.name)}</span><small>${bytes(item.file.size)}</small>
        <button type="button" data-remove-file="${index}" aria-label="Remove ${escapeHtml(item.file.name)}">${icon("close")}</button></span>`;
    }).join("");
  }

  function setBusy(busy) {
    state.busy = busy;
    $("#runButton").disabled = busy;
    $("#processing").hidden = !busy;
    if (busy) {
      ["processRead", "processStore", "processDecide"].forEach((id, index) => {
        const node = document.getElementById(id);
        node.classList.toggle("is-running", index === 0);
        node.classList.remove("is-done");
      });
      $("#processingSub").textContent = "Reading files and running the model pipeline";
    }
  }

  let processTimer = 0;
  function startProcessAnimation() {
    let step = 0;
    const nodes = ["processRead", "processStore", "processDecide"].map((id) => document.getElementById(id));
    processTimer = window.setInterval(() => {
      if (step >= nodes.length - 1) return;
      nodes[step].classList.remove("is-running");
      nodes[step].classList.add("is-done");
      step += 1;
      nodes[step].classList.add("is-running");
    }, 850);
  }

  function stopProcessAnimation(done = false) {
    window.clearInterval(processTimer);
    const nodes = ["processRead", "processStore", "processDecide"].map((id) => document.getElementById(id));
    nodes.forEach((node) => node.classList.remove("is-running"));
    if (done) nodes.forEach((node) => node.classList.add("is-done"));
  }

  function syncIncidentOther(focus = false) {
    const show = $("#incidentType").value === "other";
    $("#incidentOtherField").hidden = !show;
    $("#incidentType").setAttribute("aria-expanded", String(show));
    const input = $("#incidentTypeOther");
    input.disabled = !show;
    input.required = show;
    if (show && focus) input.focus();
  }

  async function submitClaim(event) {
    event.preventDefault();
    if (state.busy) return;
    formError("");

    const description = $("#description").value.trim();
    const incidentDate = $("#incidentDate").value;
    const amount = $("#amount").value;
    if (!description) { formError("Describe what happened before running the review."); $("#description").focus(); return; }
    if (!incidentDate) { formError("Choose the incident date."); $("#incidentDate").focus(); return; }
    if (amount === "" || Number(amount) < 0) { formError("Enter the amount claimed."); $("#amount").focus(); return; }
    const otherType = $("#incidentTypeOther").value.trim();
    if ($("#incidentType").value === "other" && !otherType) {
      formError("Please specify the other incident type.");
      $("#incidentTypeOther").focus();
      return;
    }

    const form = new FormData();
    form.append("incident_date", incidentDate);
    form.append("description", description);
    form.append("incident_type", $("#incidentType").value);
    if ($("#incidentType").value === "other") form.append("incident_type_other", otherType);
    form.append("estimated_amount_eur", amount);
    form.append("coverage", $("#coverage").value);
    form.append("deductible_eur", $("#deductible").value || "0");
    form.append("effective_from", $("#validFrom").value || "2026-01-01");
    form.append("effective_to", $("#validTo").value || "2026-12-31");
    const location = $("#location").value.trim();
    if (location) form.append("location", location);
    state.files.forEach((item) => form.append(item.kind, item.file, item.file.name));

    setBusy(true);
    startProcessAnimation();
    try {
      const response = await fetch("/api/claims", { method: "POST", body: form });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || "The claim could not be processed.");
      await retainUploadedPhotos(body);
      stopProcessAnimation(true);
      $("#processingSub").textContent = "Decision ready";
      await new Promise((resolve) => window.setTimeout(resolve, 260));
      setBusy(false);
      renderDossier(body);
      setView("results");
      toast(`Decision ready · ${decisionLabel(body.decision && body.decision.decision)}`);
    } catch (error) {
      stopProcessAnimation(false);
      setBusy(false);
      formError(error.message || "The claim could not be processed.");
      toast("Upload failed");
    }
  }

  /* --------------------------------------------------------------- actions */

  function fullDossierJson() {
    if (!state.dossier) return "";
    return JSON.stringify(state.dossier, null, 2);
  }

  async function copyText(text, message) {
    try {
      await navigator.clipboard.writeText(text);
      toast(message);
    } catch (_) {
      const area = document.createElement("textarea");
      area.value = text;
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      try { document.execCommand("copy"); toast(message); }
      catch (_) { toast("Copy is blocked by the browser"); }
      area.remove();
    }
  }

  function downloadText(text, filename) {
    const blob = new Blob([`${text}\n`], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function handleAction(action) {
    if (!state.dossier) return;
    const claimId = state.dossier.claim && state.dossier.claim.claim_id
      ? state.dossier.claim.claim_id : "vericlaim";
    if (action === "copy-dossier") copyText(fullDossierJson(), "Dossier JSON copied");
    if (action === "download-dossier") downloadText(fullDossierJson(), `${claimId}-dossier.json`);
    if (action === "copy-store") {
      copyText(JSON.stringify(state.dossier.evidence_store, null, 2), "EvidenceStore copied");
    }
    if (action === "download-store") {
      downloadText(JSON.stringify(state.dossier.evidence_store, null, 2), `${claimId}-evidence-store.json`);
    }
  }

  function switchTab(tab) {
    state.tab = tab === "store" ? "store" : "dossier";
    $$(".result-tab").forEach((node) => {
      const active = node.dataset.tab === state.tab;
      node.classList.toggle("active", active);
      node.setAttribute("aria-selected", String(active));
    });
    $("#dossierPane").hidden = state.tab !== "dossier";
    $("#storePane").hidden = state.tab !== "store";
  }

  /* ------------------------------------------------------------------ boot */

  function bindEvents() {
    $("#themeToggle").addEventListener("click", () => {
      applyTheme(currentTheme() === "dark" ? "light" : "dark");
    });

    document.addEventListener("click", (event) => {
      const viewTarget = event.target.closest("[data-view]");
      if (viewTarget) {
        event.preventDefault();
        setView(viewTarget.dataset.view);
        return;
      }
      const claimTarget = event.target.closest("[data-claim]");
      if (claimTarget) {
        event.preventDefault();
        openClaim(claimTarget.dataset.claim);
        return;
      }
      const tabTarget = event.target.closest("[data-tab]");
      if (tabTarget) {
        switchTab(tabTarget.dataset.tab);
        return;
      }
      const actionTarget = event.target.closest("[data-action]");
      if (actionTarget) {
        handleAction(actionTarget.dataset.action);
        return;
      }
      const removeTarget = event.target.closest("[data-remove-file]");
      if (removeTarget) {
        state.files.splice(Number(removeTarget.dataset.removeFile), 1);
        renderFileList();
      }
    });

    const input = $("#fileInput");
    input.addEventListener("change", () => {
      addFiles(input.files);
      input.value = "";
    });

    const zone = $("#dropZone");
    zone.addEventListener("click", () => input.click());
    zone.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        input.click();
      }
    });
    ["dragenter", "dragover"].forEach((name) => zone.addEventListener(name, (event) => {
      event.preventDefault();
      zone.classList.add("drag");
    }));
    ["dragleave", "drop"].forEach((name) => zone.addEventListener(name, (event) => {
      event.preventDefault();
      zone.classList.remove("drag");
    }));
    zone.addEventListener("drop", (event) => {
      if (event.dataTransfer && event.dataTransfer.files) addFiles(event.dataTransfer.files);
    });

    $$(".quick-chip").forEach((chip) => chip.addEventListener("click", () => {
      input.accept = chip.dataset.accept;
      input.click();
      input.accept = ".pdf,.txt,.md,.svg,.png,.jpg,.jpeg,.webp,.wav,.mp3,.m4a,.ogg";
    }));

    $("#claimForm").addEventListener("submit", submitClaim);

    document.addEventListener("keydown", (event) => {
      const tag = (event.target.tagName || "").toLowerCase();
      if (tag === "input" || tag === "textarea" || tag === "select") return;
      if (event.key.toLowerCase() === "n" && !event.metaKey && !event.ctrlKey) setView("intake");
    });
  }

  function boot() {
    applyTheme(currentTheme());
    bindEvents();
    $("#incidentType").addEventListener("change", () => syncIncidentOther(true));
    $("#claimForm").addEventListener("reset", () => setTimeout(() => syncIncidentOther(), 0));
    syncIncidentOther();
    renderFileList();
    if (!$("#incidentDate").value) {
      $("#incidentDate").value = new Date().toISOString().slice(0, 10);
    }
    loadHealth();
    loadCases();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
