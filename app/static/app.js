/* VeriClaim claim desk
   The interface is a thin, honest view over the API: it never decides, it only
   renders the EvidenceStore and the blind arbiter's decision. */

(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  const state = {
    cases: null,
    dossier: null,
    view: "intake",
    files: [],
    busy: false,
    request: 0,
    tab: "dossier",
  };

  const DECISIONS = {
    covered: "Couvert",
    not_covered: "Non couvert",
    undetermined: "Indéterminé",
  };

  const ROUTES = {
    automatic: "Automatique",
    human_review: "Revue humaine",
    fraud_review: "Revue fraude",
  };

  const DECISION_ICON = {
    covered: "check",
    not_covered: "cross",
    undetermined: "clock",
  };

  const SOURCE_META = {
    form: { icon: "clipboard", label: "Formulaire" },
    pdf: { icon: "doc", label: "Documents" },
    document: { icon: "doc", label: "Documents" },
    image: { icon: "image", label: "Images" },
    audio: { icon: "audio", label: "Audio" },
    contract: { icon: "scale", label: "Clauses de police" },
  };

  const SOURCE_ORDER = ["form", "pdf", "document", "image", "audio", "contract"];

  const READER_LABELS = {
    form: "formulaire",
    text: "texte",
    pdf: "document",
    image: "image",
    audio: "audio",
  };

  const DESCRIPTION_FR = {
    "CLM-SYN-001": "Impact latéral en stationnement.",
    "CLM-SYN-002": "Impact avant à faible vitesse.",
    "CLM-SYN-003": "Dommages importants signalés après un incident nocturne présumé.",
    "CLM-SYN-004": "Panne moteur sans collision.",
  };

  const SET_LABELS = {
    published: "publié",
    holdout: "validation",
    upload: "dépôt",
  };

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
    return `${new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 }).format(Number(value))} EUR`;
  };

  const shortDate = (value) => {
    if (!value) return "—";
    const date = new Date(`${value}T12:00:00`);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleDateString("fr-FR", { day: "2-digit", month: "short", year: "numeric" });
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
    button.setAttribute("aria-label", theme === "light" ? "Passer au thème sombre" : "Passer au thème clair");
  }

  /* ------------------------------------------------------------- navigation */

  const VIEW_INDEX = { results: 0, intake: 1, cases: 2 };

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

    $("#topContext").textContent = {
      intake: "Nouvelle déclaration",
      cases: "Dossiers",
      results: state.dossier ? "Dossier de décision" : "Décision",
    }[view];

    if (view === "cases" && !state.cases) loadCases();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  /* ---------------------------------------------------------------- health */

  const CAPABILITY_ROWS = [
    ["vision", "dotVision", "capVision", "ready"],
    ["ocr", "dotOcr", "capOcr", "ready"],
    ["pdf_llm", "dotLlm", "capLlm", "ready"],
    ["rag", "dotRag", "capRag", "ready"],
  ];

  function renderCapabilities(capabilities) {
    if (!capabilities) return;
    let live = 0;
    CAPABILITY_ROWS.forEach(([key, dotId, labelId]) => {
      const item = capabilities[key];
      const available = Boolean(item && item.available);
      if (available) live += 1;
      const dot = document.getElementById(dotId);
      const label = document.getElementById(labelId);
      if (dot) dot.classList.toggle("ready", available);
      if (label) label.textContent = available ? "prêt" : "indisponible";
      if (dot && item && item.detail) dot.title = item.detail;
    });

    const chip = $("#modelChip");
    const text = $("#modelChipText");
    chip.classList.toggle("live", live > 0);
    text.textContent = live === 0 ? "Règles hors ligne" : `${live} lecteur${live === 1 ? "" : "s"} IA`;
    chip.title = Object.entries(capabilities)
      .map(([key, item]) => `${key}: ${item.available ? "prêt" : "indisponible"} — ${item.detail}`)
      .join("\n");
  }

  async function loadHealth() {
    try {
      const response = await fetch("/api/health", { headers: { Accept: "application/json" } });
      if (!response.ok) return;
      const body = await response.json();
      renderCapabilities(body.capabilities);
    } catch (_) {
      $("#modelChipText").textContent = "Statut inconnu";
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
        <span><strong>${escapeHtml(item.claim_id)}</strong><small>${escapeHtml(DESCRIPTION_FR[item.claim_id] || item.description || "Dossier de sinistre")}</small></span>
        <em>${escapeHtml(decisionLabel(item.decision).toLowerCase())}</em>
      </button>`;
    }).join("");
  }

  function renderSampleCases(published) {
    $("#sampleCases").innerHTML = published.map((item) => {
      const matched = expectedMatch(item);
      const badge = matched === null ? "" : matched
        ? `${icon("check")} attendu`
        : `${icon("alert")} vérifier`;
      return `<button class="sample-case" type="button" data-claim="${escapeHtml(item.claim_id)}">
        <span class="sample-top"><strong>${escapeHtml(item.claim_id)}</strong><span class="mini-state">${badge}</span></span>
        <small>${escapeHtml(DESCRIPTION_FR[item.claim_id] || item.description || "Sinistre publié")}</small>
        <small>${escapeHtml(decisionLabel(item.decision))} · ${escapeHtml(routeLabel(item.route))}</small>
      </button>`;
    }).join("");
  }

  function renderCaseTable(published) {
    const head = `<div class="case-row head" aria-hidden="true">
      <span>Dossier</span><span>Attendu</span><span>Réel</span><span>Route</span><span>Éligible</span><span></span>
    </div>`;

    const rows = published.map((item) => {
      const expected = item.expected || {};
      const matched = expectedMatch(item);
      const pill = matched === null
        ? `<span class="match-pill">${icon("dots")} aucune attente</span>`
        : matched
          ? `<span class="match-pill matched">${icon("check")} conforme</span>`
          : `<span class="match-pill">${icon("alert")} à vérifier</span>`;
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
    $("summary em", box).textContent = `${holdout.length} cas de contrôle, écrits après les règles`;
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
      if (!response.ok) throw new Error("Impossible de charger la bibliothèque de dossiers.");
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
      toast(error.message || "Bibliothèque de dossiers indisponible");
    }
  }

  /* --------------------------------------------------------------- dossier */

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
      return `<p class="issue">${icon("alert")} Aucune ligne de preuve n'a été stockée pour ce dossier.</p>`;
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
            <span class="confidence" title="Confiance du lecteur"><i style="--conf:${Math.round(confidence * 100)}%"></i>${confidence.toFixed(2)}</span>
          </div>
          <div class="evidence-meta">
            ${item.source_ref ? `<span>${escapeHtml(item.source_ref)}</span>` : ""}
            ${attributeChips(item)}
          </div>
          ${why ? `<p class="evidence-quote">Récupérée parce que : ${escapeHtml(why)}</p>` : ""}
        </div>`;
      }).join("")}
    </div>`).join("");
  }

  function renderCitations(citations, evidences) {
    if (!citations || !citations.length) {
      return `<p class="issue">${icon("alert")} Aucune citation n'a été acceptée pour cette décision.</p>`;
    }
    const lookup = evidenceLookup(evidences);
    return `<div class="citation-list">${citations.map((citation) => {
      const item = lookup.get(citation);
      const claim = item ? item.claim : "Citation acceptée, liée à la clause de police ou à la ligne de preuve.";
      const anchor = item ? ` href="#${escapeHtml(item.evidence_id)}"` : "";
      return `<a class="citation-card"${anchor} style="text-decoration:none">
        <code>${escapeHtml(citation)}</code>
        <p>${escapeHtml(claim)}<span>${item ? escapeHtml((SOURCE_META[item.source_type] || {}).label || item.source_type) : "citation"}</span></p>
      </a>`;
    }).join("")}</div>`;
  }

  function renderFraud(decision) {
    const signals = (decision.fraud_signals || []).filter(
      (signal) => !/preuve de fraude|proof of fraud/i.test(signal),
    );
    const disclaimer = (decision.fraud_signals || []).find(
      (signal) => /preuve de fraude|proof of fraud/i.test(signal),
    ) || "Un score de fraude est un signal de risque, pas une preuve de fraude.";
    return `<div class="signal-list">
      ${signals.length
        ? signals.map((signal) => `<div class="signal">${icon("alert")}<span>${escapeHtml(signal)}</span></div>`).join("")
        : `<div class="signal">${icon("shield")}<span>Aucun signal de fraude déclenché sur ce dossier.</span></div>`}
    </div>
    <p class="disclaimer">${escapeHtml(disclaimer)}</p>`;
  }

  function renderDataQuality(body) {
    const lines = [];
    (body.error_states || []).forEach((item) => lines.push(`État d'erreur : ${item}`));
    (body.warnings || []).forEach((item) => lines.push(`Avertissement : ${item}`));
    (body.issues || []).forEach((item) => lines.push(item));
    const rejected = (body.citation_report && body.citation_report.rejected) || [];
    rejected.forEach((item) => lines.push(`Citation rejetée ${item.clause_id} : ${item.detail}`));
    if (!lines.length) {
      return `<div class="signal">${icon("check")}<span>Validation réussie. Chaque citation pointe vers une ligne stockée.</span></div>`;
    }
    return `<div class="issue-list">${lines.map((line) => `<div class="issue">${icon("alert")}<span>${escapeHtml(line)}</span></div>`).join("")}</div>`;
  }

  function readerLine(readers) {
    if (!readers || !Object.keys(readers).length) return "";
    return `<div class="reader-line"><b>Lecteurs</b>${Object.entries(readers).map(
      ([key, value]) => `<span>${escapeHtml(READER_LABELS[key] || key)} : ${escapeHtml(value)}</span>`,
    ).join("")}</div>`;
  }

  function renderDossier(body) {
    state.dossier = body;
    state.tab = "dossier";

    const claim = body.claim || {};
    const incident = claim.incident || {};
    const decision = body.decision || {};
    const store = body.evidence_store || {};
    const evidences = store.evidences || [];
    const citations = decision.citations || [];
    const claimId = claim.claim_id || decision.claim_id || "Sinistre";
    const description = DESCRIPTION_FR[claimId] || incident.description || "Dossier de sinistre";
    const verdict = decisionLabel(decision.decision);
    const matched = body.expected ? expectedMatch({ ...body, ...decision }) : null;
    const policyEvidence = evidences.find((item) => item.evidence_id === "ev-form-policy");
    const policyAttrs = (policyEvidence && policyEvidence.attributes) || {};
    const coverageList = Array.isArray(policyAttrs.coverage) ? policyAttrs.coverage : [];
    const deductible = policyAttrs.deductible_eur
      ?? (claim.policy && claim.policy.deductible_eur)
      ?? null;

    const matchRibbon = body.expected
      ? `<span class="match-pill ${matched ? "matched" : ""}">${icon(matched ? "check" : "alert")}${matched ? "conforme au résultat attendu" : "diffère du résultat attendu"}</span>`
      : "";

    const facts = [
      ["Sinistre", claimId],
      ["Date du sinistre", shortDate(incident.date)],
      ["Type de sinistre", (incident.type || "—").replace(/_/g, " ")],
      ["Montant déclaré", euro(incident.estimated_amount_eur ?? claim.estimated_amount_eur)],
      ["Police", claim.policy_id || (claim.policy && claim.policy.policy_id) || "—"],
      ["Garanties", coverageList.length ? coverageList.join(", ") : "—"],
      ["Franchise", euro(deductible)],
      ["Pièces jointes", String((claim.attachments || []).length)],
      ["Lignes de preuve", String(evidences.length)],
    ];

    $("#resultsEmpty").hidden = true;
    const root = $("#resultRoot");
    root.hidden = false;
    root.innerHTML = `
      <div class="result-head">
        <div>
          <div class="result-title-line">
            <p class="eyebrow"><span class="eyebrow-line"></span>${escapeHtml(claimId)}</p>
            <span class="case-set-label">${escapeHtml(SET_LABELS[body.set] || body.set || "dossier")}</span>
            ${matchRibbon}
          </div>
          <h1>${escapeHtml(description)}</h1>
          <p class="result-description">${escapeHtml(decision.explanation || "")}</p>
        </div>
        <div class="result-actions">
          <button class="action-btn" type="button" data-action="copy-dossier">${icon("copy")} Copier le JSON</button>
          <button class="action-btn" type="button" data-action="download-dossier">${icon("download")} Télécharger</button>
        </div>
      </div>

      <section class="decision-card" data-decision="${escapeHtml(decision.decision)}">
        <div class="decision-top">
          <div class="decision-verdict">
            <span class="decision-kicker"><span class="seal-dot"></span> Décision de l'arbitre aveugle</span>
            <h2>${escapeHtml(verdict)}</h2>
            <p>Route ${escapeHtml(routeLabel(decision.route).toLowerCase())} · ${Math.round((Number(decision.confidence) || 0) * 100)} % de confiance</p>
          </div>
          <div class="decision-amount">
            <span>Montant éligible</span>
            <strong>${euro(decision.eligible_amount_eur)}</strong>
            <small>${decision.eligible_amount_eur == null ? "Aucun montant libéré" : "après franchise de police"}</small>
          </div>
        </div>
        <div class="decision-why">
          ${icon("scale")}
          <p>${escapeHtml(decision.explanation || "L'arbitre n'a pas fourni d'explication.")}</p>
        </div>
        <div class="decision-metrics">
          <div class="decision-metric"><span>Route</span><strong>${escapeHtml(routeLabel(decision.route))}</strong></div>
          <div class="decision-metric"><span>Risque fraude</span><strong>${escapeHtml(decision.fraud_risk || "inconnu")}</strong><div class="risk-line"><i style="width:${Math.round((Number(decision.fraud_score) || 0) * 100)}%"></i></div></div>
          <div class="decision-metric"><span>Confiance</span><strong>${Math.round((Number(decision.confidence) || 0) * 100)} %</strong></div>
          <div class="decision-metric"><span>Lignes de preuve</span><strong>${evidences.length} stockées</strong></div>
        </div>
      </section>

      <section class="pipeline" aria-label="Trace de la chaîne">
        <div class="pipeline-step done"><span class="step-icon">${icon("upload")}</span><div><strong>Lire</strong><em>${escapeHtml(Object.values(body.readers || {}).join(" · ") || "règles")}</em></div></div>
        <div class="pipeline-step done"><span class="step-icon">${icon("layers")}</span><div><strong>Structurer</strong><em>${evidences.length} lignes de preuve</em></div></div>
        <div class="pipeline-step done"><span class="step-icon">${icon("scale")}</span><div><strong>Décider</strong><em>${escapeHtml(routeLabel(decision.route))}</em></div></div>
        <div class="pipeline-step done"><span class="step-icon">${icon("link")}</span><div><strong>Citer</strong><em>${citations.length} acceptées</em></div></div>
      </section>

      <div class="result-tabs" role="tablist" aria-label="Vues du dossier">
        <button class="result-tab active" type="button" role="tab" data-tab="dossier" aria-selected="true">Dossier <span>${evidences.length}</span></button>
        <button class="result-tab" type="button" role="tab" data-tab="store" aria-selected="false">JSON EvidenceStore</button>
      </div>

      <div id="dossierPane">
        <div class="result-grid">
          <div class="result-main">
            ${readerLine(body.readers)}
            <section class="panel">
              <div class="panel-head"><h3>Preuves</h3><span>Chaque ligne remonte à sa source</span></div>
              ${renderEvidence(evidences)}
            </section>
          </div>
          <aside class="result-side">
            <section class="panel">
              <div class="panel-head"><h3>Faits extraits</h3><span>Données du dossier</span></div>
              <div class="extract-summary">
                <div class="extract-cell">${icon("clock")}<strong>${shortDate(incident.date)}</strong><span>Sinistre</span></div>
                <div class="extract-cell">${icon("doc")}<strong>${euro(incident.estimated_amount_eur ?? claim.estimated_amount_eur)}</strong><span>Déclaré</span></div>
                <div class="extract-cell">${icon("shield")}<strong>${escapeHtml((incident.type || "—").replace(/_/g, " "))}</strong><span>Type</span></div>
              </div>
              <dl class="fact-list">
                ${facts.map(([key, value]) => `<div class="fact-row"><dt>${escapeHtml(key)}</dt><dd>${escapeHtml(value)}</dd></div>`).join("")}
              </dl>
            </section>
            <section class="panel">
              <div class="panel-head"><h3>Citations acceptées</h3><span>${citations.length}</span></div>
              ${renderCitations(citations, evidences)}
            </section>
            <section class="panel">
              <div class="panel-head"><h3>Évaluation fraude</h3><span>risque ${escapeHtml(decision.fraud_risk || "inconnu")}</span></div>
              ${renderFraud(decision)}
            </section>
            <section class="panel">
              <div class="panel-head"><h3>Qualité des données</h3><span>Validation</span></div>
              ${renderDataQuality(body)}
            </section>
          </aside>
        </div>
      </div>

      <div id="storePane" hidden>
        <div class="json-toolbar">
          <span>EvidenceStore transformé · ${evidences.length} lignes validées</span>
          <div class="json-actions">
            <button class="mini-action" type="button" data-action="copy-store">${icon("copy")} Copier</button>
            <button class="mini-action" type="button" data-action="download-store">${icon("download")} Télécharger</button>
          </div>
        </div>
        <pre class="raw-json" id="storeJson">${escapeHtml(JSON.stringify(store, null, 2))}</pre>
      </div>
    `;

    if (state.cases && state.cases.published) renderSideCases(state.cases.published);
    $("#topContext").textContent = "Dossier de décision";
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
    root.innerHTML = `<div class="error-banner">${icon("alert")}<div><strong>Le dossier n'a pas pu être ouvert.</strong><p>${escapeHtml(message)}</p></div></div>
      <button class="empty-action" type="button" data-view="cases">${icon("cases")} Retour aux dossiers</button>`;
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
        throw new Error(detail.detail || "Dossier inconnu.");
      }
      const body = await response.json();
      if (token !== state.request) return;
      renderDossier(body);
    } catch (error) {
      if (token !== state.request) return;
      showResultError(error.message || "Réponse inattendue du serveur.");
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
      formError(`Non ajouté : ${rejected.slice(0, 2).join(", ")}${rejected.length > 2 ? "…" : ""}. Utilisez une photo, un PDF, un texte ou un audio.`);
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
        <button type="button" data-remove-file="${index}" aria-label="Retirer ${escapeHtml(item.file.name)}">${icon("close")}</button></span>`;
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
      $("#processingSub").textContent = "Lecture des pièces et exécution de la chaîne de modèles";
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

  async function submitClaim(event) {
    event.preventDefault();
    if (state.busy) return;
    formError("");

    const description = $("#description").value.trim();
    const incidentDate = $("#incidentDate").value;
    const amount = $("#amount").value;
    if (!description) { formError("Décrivez le sinistre avant de lancer la revue."); $("#description").focus(); return; }
    if (!incidentDate) { formError("Choisissez la date du sinistre."); $("#incidentDate").focus(); return; }
    if (amount === "" || Number(amount) < 0) { formError("Saisissez le montant réclamé."); $("#amount").focus(); return; }

    const form = new FormData();
    form.append("incident_date", incidentDate);
    form.append("description", description);
    form.append("incident_type", $("#incidentType").value);
    form.append("estimated_amount_eur", amount);
    form.append("policy_id", $("#policyId").value || "POL-UPLOAD");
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
      if (!response.ok) throw new Error(body.detail || "Le sinistre n'a pas pu être traité.");
      stopProcessAnimation(true);
      $("#processingSub").textContent = "Décision prête";
      await new Promise((resolve) => window.setTimeout(resolve, 260));
      setBusy(false);
      renderDossier(body);
      setView("results");
      toast(`Décision prête · ${decisionLabel(body.decision && body.decision.decision)}`);
    } catch (error) {
      stopProcessAnimation(false);
      setBusy(false);
      formError(error.message || "Le sinistre n'a pas pu être traité.");
      toast("Échec de l'envoi");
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
      catch (_) { toast("Copie bloquée par le navigateur"); }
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
    if (action === "copy-dossier") copyText(fullDossierJson(), "JSON du dossier copié");
    if (action === "download-dossier") downloadText(fullDossierJson(), `${claimId}-dossier.json`);
    if (action === "copy-store") {
      copyText(JSON.stringify(state.dossier.evidence_store, null, 2), "EvidenceStore copié");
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
