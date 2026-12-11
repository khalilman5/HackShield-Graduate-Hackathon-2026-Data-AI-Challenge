/* VeriClaim
   A thin, honest view over the API: it renders the evidence store and the
   arbiter decision, and records a short spoken description for intake. */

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
    transcribing: false,
    request: 0,
    tab: "dossier",
    audioAvailable: false,
    startingMic: false,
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

  const FRAUD_LEVELS = {
    low: "faible",
    medium: "moyen",
    high: "élevé",
    unknown: "inconnu",
  };

  const READER_LABELS = {
    form: "formulaire",
    text: "texte",
    pdf: "document",
    image: "image",
    audio: "audio",
    rules: "règles",
    "svg-text": "texte SVG",
    vision: "vision",
    ocr: "OCR",
    llm: "modèle de texte",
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

  const DESCRIPTION_FR = {
    "CLM-SYN-001": "Impact latéral en stationnement.",
    "CLM-SYN-002": "Impact avant à faible vitesse.",
    "CLM-SYN-003": "Dommages importants après un incident nocturne.",
    "CLM-SYN-004": "Panne moteur sans collision.",
    "CLM-HOL-001": "Impact latéral dans un parking public.",
    "CLM-HOL-002": "Pare-chocs arrière endommagé dans un parking.",
    "CLM-HOL-003": "Boîte de vitesses défaillante sur autoroute.",
    "CLM-HOL-004": "Portière rayée en stationnement.",
    "CLM-HOL-005": "Porte arrière droite heurtée par un véhicule.",
    "CLM-HOL-006": "Pare-chocs arrière endommagé dans un parking.",
    "CLM-HOL-007": "Dommage avant gauche dans un parking.",
    "CLM-HOL-008": "Porte arrière droite endommagée pendant la nuit.",
    "CLM-HOL-009": "Porte avant gauche enfoncée dans un parking.",
    "CLM-HOL-010": "Impact latéral en stationnement.",
  };

  const SET_LABELS = {
    published: "publié",
    holdout: "validation",
    upload: "dépôt",
  };

  const ACCEPTED = /\.(pdf|txt|md|svg|png|jpe?g|webp|wav|mp3|m4a|ogg|webm)$/i;
  const INPUT_ACCEPT = ".pdf,.txt,.md,.svg,.png,.jpg,.jpeg,.webp,.wav,.mp3,.m4a,.ogg,.webm";
  const MAX_FILE = 20 * 1024 * 1024;
  const MAX_TOTAL = 60 * 1024 * 1024;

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
    if (value === null || value === undefined || value === "") return "-";
    return new Intl.NumberFormat("fr-FR", {
      style: "currency",
      currency: "EUR",
      maximumFractionDigits: 0,
    }).format(Number(value));
  };

  const shortDate = (value) => {
    if (!value) return "-";
    const date = new Date(`${value}T12:00:00`);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleDateString("fr-FR", { day: "2-digit", month: "short", year: "numeric" });
  };

  const bytes = (value) => {
    if (value < 1024) return `${value} o`;
    if (value < 1024 * 1024) return `${Math.round(value / 1024)} Ko`;
    return `${(value / (1024 * 1024)).toFixed(1)} Mo`;
  };

  const decisionLabel = (value) => DECISIONS[value] || value || "-";
  const routeLabel = (value) => ROUTES[value] || value || "-";
  const fraudLabel = (value) => FRAUD_LEVELS[value] || value || "inconnu";
  const readerLabel = (value) => READER_LABELS[value] || String(value || "").replace(/_/g, " ");

  const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  let toastTimer = 0;
  function toast(message) {
    const node = $("#toast");
    if (!node) return;
    node.textContent = message;
    node.hidden = false;
    requestAnimationFrame(() => node.classList.add("show"));
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => {
      node.classList.remove("show");
      window.setTimeout(() => { node.hidden = true; }, 220);
    }, 2800);
  }

  function formError(message) {
    const node = $("#formError");
    if (!node) return;
    node.textContent = message || "";
    node.classList.toggle("show", Boolean(message));
  }

  async function api(url, options = {}) {
    const headers = { Accept: "application/json", ...(options.headers || {}) };
    const response = await fetch(url, { ...options, headers });
    const text = await response.text();
    let body = null;
    try { body = text ? JSON.parse(text) : null; } catch (_) { body = null; }
    if (!response.ok) {
      const detail = body && typeof body.detail === "string" ? body.detail : "";
      const error = new Error(detail || `Erreur ${response.status}.`);
      error.status = response.status;
      throw error;
    }
    return body;
  }

  /* ---------------------------------------------------------------- theme */

  function storedTheme() {
    try {
      const saved = localStorage.getItem("vericlaim-theme");
      return saved === "light" || saved === "dark" ? saved : "";
    } catch (_) {
      return "";
    }
  }

  function currentTheme() {
    return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
  }

  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("vericlaim-theme", theme); } catch (_) { /* private mode */ }
    const button = $("#themeToggle");
    if (button) button.setAttribute("aria-label", theme === "light" ? "Passer au thème sombre" : "Passer au thème clair");
  }

  /* ----------------------------------------------------------- navigation */

  function moveIslandThumb() {
    const island = $("#island");
    if (!island) return;
    const active = $("button.active", island);
    const thumb = $(".island-thumb", island);
    if (!active || !thumb) return;
    thumb.style.width = `${active.offsetWidth}px`;
    thumb.style.transform = `translateX(${active.offsetLeft - 5}px)`;
  }

  function setView(view, options = {}) {
    if (!["intake", "cases", "results"].includes(view)) view = "intake";
    state.view = view;

    $$(".view").forEach((node) => {
      const active = node.id === `view-${view}`;
      node.hidden = !active;
      node.classList.toggle("is-active", active);
    });

    $$("#island button[data-view]").forEach((node) => {
      const active = node.dataset.view === view;
      node.classList.toggle("active", active);
      if (active) node.setAttribute("aria-current", "page");
      else node.removeAttribute("aria-current");
    });

    const island = $("#island");
    if (island && !reducedMotion()) {
      island.classList.add("is-shifting");
      window.setTimeout(() => island.classList.remove("is-shifting"), 380);
    }
    moveIslandThumb();

    if (view === "cases" && !state.cases) loadCases();
    if (view === "results" && !state.dossier) {
      $("#resultsEmpty").hidden = false;
      $("#resultRoot").hidden = true;
    }
    if (options.scroll !== false) window.scrollTo({ top: 0, behavior: reducedMotion() ? "auto" : "smooth" });
  }

  /* --------------------------------------------------------------- health */

  const CAPABILITY_ROWS = [
    ["vision", "dotVision", "capVision"],
    ["ocr", "dotOcr", "capOcr"],
    ["pdf_llm", "dotLlm", "capLlm"],
    ["rag", "dotRag", "capRag"],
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
      if (dot) {
        dot.classList.toggle("ready", available);
        dot.title = item && item.detail ? item.detail : "";
      }
      if (label) label.textContent = available ? "prêt" : "indisponible";
    });

    state.audioAvailable = Boolean(capabilities.audio && capabilities.audio.available);
    const chip = $("#modelChip");
    const text = $("#modelChipText");
    if (chip && text) {
      chip.classList.toggle("live", live > 0);
      text.textContent = live === 0 ? "Règles locales" : `${live} lecteur${live === 1 ? "" : "s"} prêt${live === 1 ? "" : "s"}`;
      chip.title = Object.entries(capabilities)
        .map(([key, item]) => `${readerLabel(key)} : ${item.available ? "prêt" : "indisponible"}`)
        .join("\n");
    }
  }

  async function loadHealth() {
    try {
      const body = await api("/api/health");
      renderCapabilities(body.capabilities);
    } catch (_) {
      const text = $("#modelChipText");
      if (text) text.textContent = "Statut inconnu";
    }
  }

  /* ---------------------------------------------------------------- cases */

  function expectedMatch(item) {
    const expected = item.expected;
    if (!expected) return null;
    const decisionMatch = expected.coverage_decision === item.decision;
    const routeMatch = expected.route === item.route;
    const required = expected.required_citations || [];
    const cited = new Set(item.citations || []);
    return decisionMatch && routeMatch && required.every((citation) => cited.has(citation));
  }

  function renderSampleCases(published) {
    const target = $("#sampleCases");
    if (!target) return;
    target.innerHTML = published.map((item) => {
      const matched = expectedMatch(item);
      const flag = matched === null ? "" : matched
        ? `<span class="sample-flag">${icon("check")}conforme</span>`
        : `<span class="sample-flag">${icon("alert")}à vérifier</span>`;
      return `<button class="sample-case" type="button" data-claim="${escapeHtml(item.claim_id)}">
        <span class="sample-id">${escapeHtml(item.claim_id)}</span>
        <span class="sample-desc">${escapeHtml(DESCRIPTION_FR[item.claim_id] || item.description || "Sinistre publié.")}</span>
        <span class="sample-verdict"><span class="verdict-dot ${escapeHtml(item.decision)}"></span>${escapeHtml(decisionLabel(item.decision))}</span>
        ${flag}
        <span class="sample-arrow">${icon("arrow")}</span>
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
        ? `<span class="match-pill">${icon("dots")}sans attente</span>`
        : matched
          ? `<span class="match-pill matched">${icon("check")}conforme</span>`
          : `<span class="match-pill">${icon("alert")}à vérifier</span>`;
      return `<button class="case-row" type="button" data-claim="${escapeHtml(item.claim_id)}">
        <span class="case-id-block">
          <span class="verdict-seal ${escapeHtml(item.decision)}">${icon(DECISION_ICON[item.decision] || "clock")}</span>
          <span><strong>${escapeHtml(item.claim_id)}</strong><small>${escapeHtml(DESCRIPTION_FR[item.claim_id] || item.description || "")}</small></span>
        </span>
        <span class="case-cell"><span class="cell-label">Attendu</span><span class="cell-value">${escapeHtml(decisionLabel(expected.coverage_decision))}</span></span>
        <span class="case-cell"><span class="cell-label">Réel</span><span class="cell-value">${escapeHtml(decisionLabel(item.decision))}</span>${pill}</span>
        <span class="case-cell"><span class="cell-label">Route</span><span class="cell-value">${escapeHtml(routeLabel(item.route))}</span></span>
        <span class="case-cell"><span class="cell-label">Éligible</span><span class="cell-value">${euro(item.eligible_amount_eur)}</span></span>
        <span class="case-arrow">${icon("arrow")}</span>
      </button>`;
    }).join("");

    $("#caseTable").innerHTML = head + rows;
    const matchedCount = published.filter((item) => expectedMatch(item) === true).length;
    $("#caseMatchStat").textContent = `${matchedCount}/${published.length}`;
  }

  function renderHoldout(holdout) {
    const box = $("#holdoutBox");
    if (!box) return;
    if (!holdout || !holdout.length) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    const summary = $("summary em", box);
    if (summary) summary.textContent = `${holdout.length} cas de contrôle`;
    $("#holdoutList").innerHTML = holdout.map((item) => `<button class="holdout-row" type="button" data-claim="${escapeHtml(item.claim_id)}">
      <strong>${escapeHtml(item.claim_id)}</strong>
      <span>${escapeHtml(decisionLabel(item.decision))}</span>
      <span>${escapeHtml(routeLabel(item.route))}</span>
      <span>risque ${escapeHtml(fraudLabel(item.fraud_level))}</span>
      <span>${euro(item.eligible_amount_eur)}</span>
    </button>`).join("");
  }

  async function loadCases() {
    try {
      const body = await api("/api/cases");
      state.cases = body;
      renderCapabilities(body.capabilities);
      const published = body.published || [];
      renderSampleCases(published);
      renderCaseTable(published);
      renderHoldout(body.holdout || []);
    } catch (error) {
      const table = $("#caseTable");
      if (table) {
        table.innerHTML = `<div class="error-banner">${icon("alert")}<div><strong>Dossiers indisponibles.</strong><p>${escapeHtml(error.message || "Réessayez dans un instant.")}</p></div></div>`;
      }
      const samples = $("#sampleCases");
      if (samples) samples.innerHTML = "";
      toast("Dossiers indisponibles.");
    }
  }

  /* -------------------------------------------------------------- dossier */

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
      .map((key) => `<span>${escapeHtml(key.replace(/_/g, " "))} : ${escapeHtml(attributes[key])}</span>`)
      .join("");
  }

  function evidenceGroup(item) {
    const source = item.source_type || "form";
    const meta = SOURCE_META[source] || { icon: "layers", label: source };
    return { source, ...meta };
  }

  function renderEvidence(evidences) {
    if (!evidences.length) {
      return `<p class="issue">${icon("alert")}Aucune ligne de preuve pour ce dossier.</p>`;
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
      <div class="evidence-group-head">${icon(group.icon)}<strong>${escapeHtml(group.label)}</strong><em>${group.rows.length}</em></div>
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
          ${why ? `<p class="evidence-quote">${escapeHtml(why)}</p>` : ""}
        </div>`;
      }).join("")}
    </div>`).join("");
  }

  function renderCitations(citations, evidences) {
    if (!citations || !citations.length) {
      return `<p class="issue">${icon("alert")}Aucune citation acceptée.</p>`;
    }
    const lookup = evidenceLookup(evidences);
    return `<div class="citation-list">${citations.map((citation) => {
      const item = lookup.get(citation);
      const claim = item ? item.claim : "Citation acceptée, liée à la clause de police.";
      const anchor = item ? ` href="#${escapeHtml(item.evidence_id)}"` : "";
      return `<a class="citation"${anchor}>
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
        : `<div class="signal">${icon("shield")}<span>Aucun signal de fraude.</span></div>`}
    </div>
    <p class="disclaimer">${escapeHtml(disclaimer)}</p>`;
  }

  function renderDataQuality(body) {
    const lines = [];
    (body.error_states || []).forEach((item) => lines.push(`État : ${item}`));
    (body.warnings || []).forEach((item) => lines.push(`Alerte : ${item}`));
    (body.issues || []).forEach((item) => lines.push(item));
    const rejected = (body.citation_report && body.citation_report.rejected) || [];
    rejected.forEach((item) => lines.push(`Citation refusée ${item.clause_id} : ${item.detail}`));
    if (!lines.length) {
      return `<div class="signal">${icon("check")}<span>Chaque citation pointe vers une preuve.</span></div>`;
    }
    return `<div class="issue-list">${lines.map((line) => `<div class="issue">${icon("alert")}<span>${escapeHtml(line)}</span></div>`).join("")}</div>`;
  }

  function renderReaders(readers) {
    if (!readers || !Object.keys(readers).length) return "";
    return `<div class="readers"><b>Lecteurs</b>${Object.entries(readers).map(
      ([key, value]) => `<span>${escapeHtml(readerLabel(key))} : ${escapeHtml(readerLabel(value))}</span>`,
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
    const description = DESCRIPTION_FR[claimId] || incident.description || "Dossier de sinistre.";
    const verdict = decisionLabel(decision.decision);
    const matched = body.expected ? expectedMatch({ ...body, ...decision }) : null;
    const policyEvidence = evidences.find((item) => item.evidence_id === "ev-form-policy");
    const policyAttrs = (policyEvidence && policyEvidence.attributes) || {};
    const coverageList = Array.isArray(policyAttrs.coverage) ? policyAttrs.coverage : [];
    const deductible = policyAttrs.deductible_eur
      ?? (claim.policy && claim.policy.deductible_eur)
      ?? null;

    const matchRibbon = body.expected
      ? `<span class="match-pill ${matched ? "matched" : ""}">${icon(matched ? "check" : "alert")}${matched ? "conforme" : "à vérifier"}</span>`
      : "";

    const facts = [
      ["Sinistre", claimId],
      ["Date", shortDate(incident.date)],
      ["Type", (incident.type || "-").replace(/_/g, " ")],
      ["Montant déclaré", euro(incident.estimated_amount_eur ?? claim.estimated_amount_eur)],
      ["Police", claim.policy_id || (claim.policy && claim.policy.policy_id) || "-"],
      ["Garanties", coverageList.length ? coverageList.join(", ") : "-"],
      ["Franchise", euro(deductible)],
      ["Pièces", String((claim.attachments || []).length)],
      ["Preuves", String(evidences.length)],
    ];

    $("#resultsEmpty").hidden = true;
    const root = $("#resultRoot");
    root.hidden = false;
    root.innerHTML = `
      <div class="dossier-head">
        <div class="dossier-labels">
          <p class="kicker">${escapeHtml(claimId)}</p>
          <span class="tag">${escapeHtml(SET_LABELS[body.set] || body.set || "dossier")}</span>
          ${matchRibbon}
        </div>
        <div class="dossier-title">
          <h1>${escapeHtml(description)}</h1>
          <div class="dossier-actions">
            <button class="quiet-button" type="button" data-action="copy-dossier">${icon("copy")}Copier</button>
            <button class="quiet-button" type="button" data-action="download-dossier">${icon("download")}Exporter</button>
          </div>
        </div>
      </div>

      <section class="verdict-card" data-decision="${escapeHtml(decision.decision)}" aria-label="Décision">
        <div class="verdict-main">
          <span class="verdict-kicker"><span class="seal-dot"></span>Décision</span>
          <div class="verdict-line">
            <h2>${escapeHtml(verdict)}</h2>
            <span class="verdict-mark">${icon(DECISION_ICON[decision.decision] || "clock")}</span>
          </div>
          <p class="verdict-meta">${escapeHtml(routeLabel(decision.route))} · ${Math.round((Number(decision.confidence) || 0) * 100)} % de confiance</p>
          <p class="verdict-why">${escapeHtml(decision.explanation || "Aucune explication fournie.")}</p>
        </div>
        <div class="verdict-amount">
          <span>Montant éligible</span>
          <strong>${euro(decision.eligible_amount_eur)}</strong>
          <small>${decision.eligible_amount_eur == null ? "Aucun montant libéré" : "après franchise"}</small>
        </div>
        <div class="verdict-metrics">
          <div class="verdict-metric"><span>Route</span><strong>${escapeHtml(routeLabel(decision.route))}</strong></div>
          <div class="verdict-metric"><span>Risque fraude</span><strong>${escapeHtml(fraudLabel(decision.fraud_risk))}</strong><div class="risk-line"><i style="width:${Math.round((Number(decision.fraud_score) || 0) * 100)}%"></i></div></div>
          <div class="verdict-metric"><span>Confiance</span><strong>${Math.round((Number(decision.confidence) || 0) * 100)} %</strong></div>
          <div class="verdict-metric"><span>Preuves</span><strong>${evidences.length}</strong></div>
        </div>
      </section>

      <section class="pipeline" aria-label="Chaîne de traitement">
        <div class="pipeline-step"><span class="step-icon">${icon("upload")}</span><div><strong>Lire</strong><em>${escapeHtml(Object.values(body.readers || {}).map(readerLabel).join(" · ") || "règles")}</em></div></div>
        <div class="pipeline-step"><span class="step-icon">${icon("layers")}</span><div><strong>Structurer</strong><em>${evidences.length} preuves</em></div></div>
        <div class="pipeline-step"><span class="step-icon">${icon("scale")}</span><div><strong>Décider</strong><em>${escapeHtml(routeLabel(decision.route))}</em></div></div>
        <div class="pipeline-step"><span class="step-icon">${icon("link")}</span><div><strong>Citer</strong><em>${citations.length} citations</em></div></div>
      </section>

      <div class="tabs" role="tablist" aria-label="Vues du dossier">
        <button class="result-tab active" type="button" role="tab" id="tab-dossier" aria-controls="dossierPane" aria-selected="true" data-tab="dossier">Dossier <span>${evidences.length}</span></button>
        <button class="result-tab" type="button" role="tab" id="tab-store" aria-controls="storePane" aria-selected="false" data-tab="store">JSON</button>
      </div>

      <div id="dossierPane" role="tabpanel" aria-labelledby="tab-dossier">
        <div class="result-grid">
          <div class="result-main">
            ${renderReaders(body.readers)}
            <section class="surface-block">
              <div class="block-head"><h3>Preuves</h3><span>chaque ligne a sa source</span></div>
              ${renderEvidence(evidences)}
            </section>
          </div>
          <aside class="result-side">
            <section class="surface-block">
              <div class="block-head"><h3>Faits</h3><span>dossier</span></div>
              <div class="extract">
                <div class="extract-cell">${icon("clock")}<strong>${shortDate(incident.date)}</strong><span>Date</span></div>
                <div class="extract-cell">${icon("doc")}<strong>${euro(incident.estimated_amount_eur ?? claim.estimated_amount_eur)}</strong><span>Déclaré</span></div>
                <div class="extract-cell">${icon("shield")}<strong>${escapeHtml((incident.type || "-").replace(/_/g, " "))}</strong><span>Type</span></div>
              </div>
              <dl class="fact-list">
                ${facts.map(([key, value]) => `<div class="fact-row"><dt>${escapeHtml(key)}</dt><dd>${escapeHtml(value)}</dd></div>`).join("")}
              </dl>
            </section>
            <section class="surface-block">
              <div class="block-head"><h3>Citations</h3><span>${citations.length}</span></div>
              ${renderCitations(citations, evidences)}
            </section>
            <section class="surface-block">
              <div class="block-head"><h3>Fraude</h3><span>risque ${escapeHtml(fraudLabel(decision.fraud_risk))}</span></div>
              ${renderFraud(decision)}
            </section>
            <section class="surface-block">
              <div class="block-head"><h3>Qualité</h3><span>validation</span></div>
              ${renderDataQuality(body)}
            </section>
          </aside>
        </div>
      </div>

      <div id="storePane" role="tabpanel" aria-labelledby="tab-store" hidden>
        <div class="json-toolbar">
          <span>EvidenceStore · ${evidences.length} lignes</span>
          <div class="json-actions">
            <button class="mini-action" type="button" data-action="copy-store">${icon("copy")}Copier</button>
            <button class="mini-action" type="button" data-action="download-store">${icon("download")}Télécharger</button>
          </div>
        </div>
        <pre class="raw-json" id="storeJson">${escapeHtml(JSON.stringify(store, null, 2))}</pre>
      </div>
    `;

    setView("results", { scroll: false });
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
    root.innerHTML = `<div class="error-banner">${icon("alert")}<div><strong>Dossier indisponible.</strong><p>${escapeHtml(message)}</p></div></div>
      <button class="ghost-button" type="button" data-view="cases">${icon("cases")}Voir les dossiers</button>`;
  }

  async function openClaim(claimId) {
    const token = ++state.request;
    setView("results");
    showResultSkeleton();
    try {
      const body = await api(`/api/claims/${encodeURIComponent(claimId)}`);
      if (token !== state.request) return;
      renderDossier(body);
    } catch (error) {
      if (token !== state.request) return;
      showResultError(error.message || "Réponse inattendue.");
    }
  }

  /* ---------------------------------------------------------------- files */

  function fileGroup(file) {
    const name = file.name.toLowerCase();
    if (file.type.startsWith("image/") || /\.(svg|png|jpe?g|webp)$/.test(name)) return "images";
    if (file.type.startsWith("audio/") || /\.(wav|mp3|m4a|ogg|webm)$/.test(name)) return "audio";
    return "documents";
  }

  function addFiles(list) {
    const incoming = Array.from(list || []);
    const rejected = [];
    let total = state.files.reduce((sum, item) => sum + item.file.size, 0);

    incoming.forEach((file) => {
      if (!ACCEPTED.test(file.name)) {
        rejected.push(`${file.name} : format refusé`);
        return;
      }
      if (file.size > MAX_FILE) {
        rejected.push(`${file.name} : plus de 20 Mo`);
        return;
      }
      if (total + file.size > MAX_TOTAL) {
        rejected.push(`${file.name} : total au-delà de 60 Mo`);
        return;
      }
      const duplicate = state.files.some(
        (item) => item.file.name === file.name
          && item.file.size === file.size
          && item.file.lastModified === file.lastModified,
      );
      if (duplicate) return;
      state.files.push({ file, kind: fileGroup(file) });
      total += file.size;
    });

    renderFileList();
    if (rejected.length) {
      formError(rejected.slice(0, 2).join(". ") + (rejected.length > 2 ? "." : ""));
    } else if (incoming.length) {
      formError("");
    }
  }

  function renderFileList() {
    const target = $("#fileList");
    if (!target) return;
    target.innerHTML = state.files.map((item, index) => {
      const group = fileGroup(item.file);
      const iconName = group === "images" ? "image" : group === "audio" ? "audio" : "doc";
      return `<span class="file-chip">${icon(iconName)}<span class="file-name">${escapeHtml(item.file.name)}</span><small>${bytes(item.file.size)}</small>
        <button type="button" data-remove-file="${index}" aria-label="Retirer ${escapeHtml(item.file.name)}">${icon("close")}</button></span>`;
    }).join("");
  }

  /* ------------------------------------------------------------ processing */

  let processTimer = 0;

  function setBusy(busy) {
    state.busy = busy;
    const run = $("#runButton");
    if (run) run.disabled = busy || state.transcribing;
    const mic = $("#micButton");
    if (mic) mic.disabled = busy || !micSupported();
    const layer = $("#processing");
    if (layer) layer.hidden = !busy;
    if (busy) {
      ["processRead", "processStore", "processDecide"].forEach((id, index) => {
        const node = document.getElementById(id);
        if (!node) return;
        node.classList.toggle("is-running", index === 0);
        node.classList.remove("is-done");
      });
      const sub = $("#processingSub");
      if (sub) sub.textContent = "Pièces et formulaire";
    }
  }

  function startProcessAnimation() {
    let step = 0;
    const nodes = ["processRead", "processStore", "processDecide"]
      .map((id) => document.getElementById(id))
      .filter(Boolean);
    processTimer = window.setInterval(() => {
      if (step >= nodes.length - 1) return;
      nodes[step].classList.remove("is-running");
      nodes[step].classList.add("is-done");
      step += 1;
      nodes[step].classList.add("is-running");
    }, 750);
  }

  function stopProcessAnimation(done = false) {
    window.clearInterval(processTimer);
    ["processRead", "processStore", "processDecide"].forEach((id) => {
      const node = document.getElementById(id);
      if (!node) return;
      node.classList.remove("is-running");
      if (done) node.classList.add("is-done");
    });
  }

  const wait = (ms) => new Promise((resolve) => window.setTimeout(resolve, ms));

  async function submitClaim(event) {
    event.preventDefault();
    if (state.busy) return;
    formError("");

    const description = $("#description").value.trim();
    const incidentDate = $("#incidentDate").value;
    const amount = $("#amount").value;
    if (!description) {
      formError("Décrivez le sinistre.");
      $("#description").focus();
      return;
    }
    if (!incidentDate) {
      formError("Choisissez la date.");
      $("#incidentDate").focus();
      return;
    }
    if (amount === "" || Number(amount) < 0) {
      formError("Saisissez un montant.");
      $("#amount").focus();
      return;
    }

    const form = new FormData();
    form.append("incident_date", incidentDate);
    form.append("description", description);
    form.append("incident_type", $("#incidentType").value);
    form.append("estimated_amount_eur", amount);
    form.append("policy_id", $("#policyId").value.trim() || "POL-UPLOAD");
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
      const request = fetch("/api/claims", {
        method: "POST",
        body: form,
        headers: { Accept: "application/json" },
      });
      const [response] = await Promise.all([request, wait(650)]);
      const text = await response.text();
      let body = {};
      try { body = text ? JSON.parse(text) : {}; } catch (_) { body = {}; }
      if (!response.ok) throw new Error(body.detail || "Le sinistre n'a pas pu être traité.");
      stopProcessAnimation(true);
      const sub = $("#processingSub");
      if (sub) sub.textContent = "Décision prête";
      await wait(260);
      setBusy(false);
      renderDossier(body);
      setView("results");
      toast(`Décision : ${decisionLabel(body.decision && body.decision.decision)}`);
    } catch (error) {
      stopProcessAnimation(false);
      setBusy(false);
      formError(error.message || "Le sinistre n'a pas pu être traité.");
      toast("Envoi impossible.");
    }
  }

  /* -------------------------------------------------------------- actions */

  function fullDossierJson() {
    return state.dossier ? JSON.stringify(state.dossier, null, 2) : "";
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
      catch (_) { toast("Copie bloquée."); }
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
    if (action === "copy-dossier") copyText(fullDossierJson(), "JSON copié.");
    if (action === "download-dossier") downloadText(fullDossierJson(), `${claimId}-dossier.json`);
    if (action === "copy-store") copyText(JSON.stringify(state.dossier.evidence_store, null, 2), "EvidenceStore copié.");
    if (action === "download-store") downloadText(JSON.stringify(state.dossier.evidence_store, null, 2), `${claimId}-evidence-store.json`);
  }

  function switchTab(tab) {
    state.tab = tab === "store" ? "store" : "dossier";
    $$(".result-tab").forEach((node) => {
      const active = node.dataset.tab === state.tab;
      node.classList.toggle("active", active);
      node.setAttribute("aria-selected", String(active));
      node.tabIndex = active ? 0 : -1;
    });
    $("#dossierPane").hidden = state.tab !== "dossier";
    $("#storePane").hidden = state.tab !== "store";
  }

  /* ------------------------------------------------------------ microphone */

  const mic = {
    recorder: null,
    stream: null,
    chunks: [],
    startedAt: 0,
    timer: 0,
    frame: 0,
    context: null,
    analyser: null,
    cancelled: false,
    mime: "",
    levelData: null,
  };

  function micSupported() {
    return Boolean(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
  }

  function preferredMime() {
    const options = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
    if (!window.MediaRecorder || !MediaRecorder.isTypeSupported) return "";
    return options.find((type) => MediaRecorder.isTypeSupported(type)) || "";
  }

  function micFilename() {
    const type = (mic.mime || "").toLowerCase();
    if (type.includes("mp4")) return "declaration.m4a";
    if (type.includes("ogg")) return "declaration.ogg";
    return "declaration.webm";
  }

  function micError(error) {
    if (!error) return "Micro indisponible.";
    if (error.name === "NotAllowedError" || error.name === "SecurityError") return "Micro refusé.";
    if (error.name === "NotFoundError" || error.name === "DevicesNotFoundError") return "Aucun micro détecté.";
    return "Micro indisponible.";
  }

  function buildMeter() {
    const meter = $("#micMeter");
    if (!meter || meter.childElementCount) return;
    meter.innerHTML = Array.from({ length: 28 }, () => "<i></i>").join("");
  }

  function setMicButton(recording) {
    const button = $("#micButton");
    if (!button) return;
    button.setAttribute("aria-pressed", String(recording));
    button.innerHTML = `${icon("audio")}<span>${recording ? "Arrêter" : "Dicter"}</span>`;
    button.title = recording ? "Arrêter l'enregistrement" : "Dicter la déclaration";
    button.disabled = state.busy || state.transcribing || !micSupported();
    const run = $("#runButton");
    if (run) run.disabled = state.busy || state.transcribing || Boolean(recording);
  }

  function setVoiceState(mode) {
    const panel = $("#voicePanel");
    if (!panel) return;
    panel.hidden = !mode;
    panel.dataset.state = mode || "idle";
    const status = $("#micStatus");
    if (status) status.textContent = mode === "working" ? "Transcription" : "Enregistrement";
    const stop = $("#micStop");
    if (stop) stop.textContent = mode === "working" ? "Patientez" : "Arrêter";
    if (stop) stop.disabled = mode === "working";
    const cancel = $("#micCancel");
    if (cancel) cancel.disabled = mode === "working";
  }

  function stopMeter() {
    window.cancelAnimationFrame(mic.frame);
    mic.frame = 0;
    if (mic.context) {
      mic.context.close().catch(() => {});
      mic.context = null;
    }
    mic.analyser = null;
    mic.levelData = null;
    const meter = $("#micMeter");
    if (meter) $$("i", meter).forEach((bar) => { bar.style.height = "4px"; });
    window.clearInterval(mic.timer);
    mic.timer = 0;
    if (!state.transcribing) {
      const run = $("#runButton");
      if (run) run.disabled = state.busy;
    }
  }

  function updateElapsed() {
    const node = $("#micTime");
    if (!node) return;
    const total = Math.max(0, Math.floor((performance.now() - mic.startedAt) / 1000));
    node.textContent = `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
  }

  function startMeter(stream) {
    const Meter = window.AudioContext || window.webkitAudioContext;
    if (!Meter) return;
    try {
      mic.context = new Meter();
      if (mic.context.state === "suspended") mic.context.resume().catch(() => {});
      const source = mic.context.createMediaStreamSource(stream);
      mic.analyser = mic.context.createAnalyser();
      mic.analyser.fftSize = 256;
      mic.analyser.smoothingTimeConstant = 0.72;
      source.connect(mic.analyser);
      mic.levelData = new Uint8Array(mic.analyser.frequencyBinCount);
    } catch (_) {
      mic.context = null;
      mic.analyser = null;
      return;
    }

    const paint = () => {
      if (!mic.analyser || !mic.levelData) return;
      mic.analyser.getByteFrequencyData(mic.levelData);
      const bars = $$("#micMeter i");
      bars.forEach((bar, index) => {
        const offset = Math.floor((index / Math.max(1, bars.length - 1)) * 54);
        const value = mic.levelData[offset] / 255;
        const height = 4 + Math.pow(value, 0.8) * 25;
        bar.style.height = `${height.toFixed(1)}px`;
      });
      mic.frame = window.requestAnimationFrame(paint);
    };
    paint();
  }

  function releaseStream() {
    if (mic.stream) {
      mic.stream.getTracks().forEach((track) => track.stop());
      mic.stream = null;
    }
  }

  function resetMic() {
    stopMeter();
    releaseStream();
    mic.recorder = null;
    mic.chunks = [];
    mic.startedAt = 0;
    mic.cancelled = false;
    setVoiceState(false);
    setMicButton(false);
    const time = $("#micTime");
    if (time) time.textContent = "0:00";
  }

  async function startRecording() {
    if (state.busy || state.transcribing || mic.recorder || state.startingMic) return;
    if (!micSupported()) {
      formError("Micro indisponible. Joignez un fichier audio.");
      return;
    }
    formError("");
    state.startingMic = true;
    try {
      mic.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (error) {
      formError(micError(error));
      return;
    } finally {
      state.startingMic = false;
    }

    try {
      mic.mime = preferredMime();
      mic.recorder = new MediaRecorder(mic.stream, mic.mime ? { mimeType: mic.mime } : undefined);
    } catch (_) {
      try { mic.recorder = new MediaRecorder(mic.stream); }
      catch (error) {
        releaseStream();
        formError("Enregistrement impossible.");
        return;
      }
    }

    mic.mime = mic.recorder.mimeType || mic.mime || "audio/webm";
    mic.chunks = [];
    mic.cancelled = false;
    mic.startedAt = performance.now();
    mic.recorder.addEventListener("dataavailable", (event) => {
      if (event.data && event.data.size) mic.chunks.push(event.data);
    });
    mic.recorder.addEventListener("stop", finishRecording, { once: true });

    try {
      mic.recorder.start(250);
    } catch (_) {
      resetMic();
      formError("Enregistrement impossible.");
      return;
    }

    buildMeter();
    setVoiceState("recording");
    setMicButton(true);
    updateElapsed();
    mic.timer = window.setInterval(updateElapsed, 250);
    startMeter(mic.stream);
  }

  function stopRecording(cancel = false) {
    if (!mic.recorder) return;
    mic.cancelled = cancel;
    if (cancel) {
      setVoiceState(false);
      setMicButton(false);
    }
    try {
      if (mic.recorder.state !== "inactive") mic.recorder.stop();
      else resetMic();
    } catch (_) {
      resetMic();
    }
  }

  async function finishRecording() {
    const duration = (performance.now() - mic.startedAt) / 1000;
    const type = mic.mime || "audio/webm";
    const blob = new Blob(mic.chunks, { type });
    stopMeter();
    releaseStream();
    mic.recorder = null;
    if (mic.cancelled) {
      resetMic();
      return;
    }
    mic.chunks = [];
    if (duration < 0.7 || blob.size < 500) {
      resetMic();
      formError("Enregistrement trop court. Réessayez.");
      return;
    }

    await transcribe(blob);
  }

  async function transcribe(blob) {
    state.transcribing = true;
    setVoiceState("working");
    setMicButton(false);
    const run = $("#runButton");
    if (run) run.disabled = true;
    const form = new FormData();
    form.append("file", blob, micFilename());
    try {
      const body = await api("/api/transcribe", { method: "POST", body: form });
      const text = body && typeof body.text === "string" ? body.text.trim() : "";
      if (!text) throw new Error("Aucune parole détectée.");
      const area = $("#description");
      const current = area.value.trim();
      area.value = current ? `${current} ${text}` : text;
      area.dispatchEvent(new Event("input", { bubbles: true }));
      toast("Transcription ajoutée.");
    } catch (error) {
      if (error.status === 503) {
        formError("Transcription indisponible. Joignez un fichier audio.");
      } else if (error.status === 413) {
        formError("Enregistrement trop long.");
      } else if (error.status === 422) {
        formError(error.message || "Enregistrement non lisible.");
      } else {
        formError("Transcription impossible. Joignez un fichier audio.");
      }
    } finally {
      state.transcribing = false;
      resetMic();
      if (run) run.disabled = false;
    }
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
        formError("");
      }
    });

    const input = $("#fileInput");
    input.accept = INPUT_ACCEPT;
    input.addEventListener("change", () => {
      addFiles(input.files);
      input.value = "";
    });

    const zone = $("#dropZone");
    zone.addEventListener("click", (event) => {
      if (event.target === input) return;
      input.accept = INPUT_ACCEPT;
      input.click();
    });
    zone.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        input.accept = INPUT_ACCEPT;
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
      window.setTimeout(() => { input.accept = INPUT_ACCEPT; }, 600);
    }));

    $("#claimForm").addEventListener("submit", submitClaim);

    const micButton = $("#micButton");
    if (!micSupported()) {
      micButton.disabled = true;
      micButton.title = "Micro indisponible";
      const label = $("span", micButton);
      if (label) label.textContent = "Micro";
    } else {
      micButton.addEventListener("click", () => {
        if (state.transcribing) return;
        if (mic.recorder) stopRecording(false);
        else startRecording();
      });
    }
    $("#micStop").addEventListener("click", () => stopRecording(false));
    $("#micCancel").addEventListener("click", () => stopRecording(true));

    document.addEventListener("keydown", (event) => {
      const tag = (event.target.tagName || "").toLowerCase();
      if (tag === "input" || tag === "textarea" || tag === "select") return;
      if (event.key.toLowerCase() === "n" && !event.metaKey && !event.ctrlKey) setView("intake");
    });

    window.addEventListener("resize", moveIslandThumb);
  }

  function boot() {
    applyTheme(storedTheme() || "light");
    bindEvents();
    renderFileList();
    if (!$("#incidentDate").value) $("#incidentDate").value = new Date().toISOString().slice(0, 10);
    buildMeter();
    setView("intake", { scroll: false });
    requestAnimationFrame(moveIslandThumb);
    loadHealth();
    loadCases();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
