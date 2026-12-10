"""Review portal: one screen, read only, served locally.

The hackathon asks for a demonstration. This UI has one job: make the decision
auditable in front of a judge. Every number on screen links back to the evidence
row that produced it, so a click always lands on a stored fact instead of a
prose claim.

The UI never sends email and never writes a decision. It only shows what the
pipeline produced.

Visual direction: a white paper dossier. Ink on white, hairline rules instead of
stacked cards, one emblem per verdict, and icons carrying the meaning so the
screen stays readable from the back of a jury room. Long evidence text folds
away until someone asks for it.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from .agents import consistency, contract, fraud
from .contracts import load_clauses
from .loader import load_claims, load_policies, resolve_policy
from .models import Claim, EvidenceStore
from .orchestrator import run_claim

REPO_ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"
HOLDOUT = REPO_ROOT / "data" / "holdout" / "claims.json"
POLICY_DOC = (
    REPO_ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
)

app = FastAPI(title="VeriClaim review portal", docs_url=None, redoc_url=None)

_CACHE: dict[str, dict] = {}


def _cases() -> dict[str, tuple[Path, dict]]:
    """Every claim in both sets, keyed by id, with where it came from."""
    if _CACHE:
        return _CACHE["cases"]

    cases: dict[str, tuple[Path, dict]] = {}
    for path, label in ((SYNTHETIC, "labelled"), (HOLDOUT, "holdout")):
        for item in json.loads(path.read_text(encoding="utf-8")):
            cases[item["claim_id"]] = (path, {"claim": item, "set": label})

    _CACHE["cases"] = cases
    return cases


def _decision_for(claim_id: str):
    cases = _cases()
    if claim_id not in cases:
        raise HTTPException(status_code=404, detail=f"unknown claim {claim_id}")
    path, meta = cases[claim_id]
    return run_claim(path, claim_id=claim_id), meta


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "claims": len(_cases())}


@app.get("/api/decision/{claim_id}")
def decision_json(claim_id: str) -> dict:
    result, meta = _decision_for(claim_id)
    return {
        "claim": meta["claim"],
        "set": meta["set"],
        "evidence_store": result.store.model_dump(mode="json"),
        "decision": result.decision.as_dict(),
        "error_states": result.error_states,
    }


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    rows = []
    tally = {"covered": 0, "not_covered": 0, "undetermined": 0}
    for claim_id, (_, meta) in _cases().items():
        result = run_claim(_cases()[claim_id][0], claim_id=claim_id)
        decision = result.decision
        tone = _tone(decision.decision)
        tally[decision.decision] = tally.get(decision.decision, 0) + 1
        rows.append(
            f'<a class="row" href="/claim/{html.escape(claim_id)}"'
            f' data-decision="{html.escape(decision.decision)}"'
            f' data-route="{html.escape(decision.route)}">'
            f'<span class="seal {tone}">{_icon(_verdict_icon(decision.decision))}</span>'
            f'<span class="who"><span class="mono id">{html.escape(claim_id)}</span>'
            f'<span class="sub">{html.escape(_DECISION_LABEL.get(decision.decision, decision.decision))}'
            f" &middot; {html.escape(meta['set'])}</span></span>"
            f'<span class="cell">{_icon("route")}<span>{html.escape(_ROUTE_LABEL.get(decision.route, decision.route))}</span></span>'
            f'<span class="cell risk-{html.escape(decision.fraud_level)}">{_icon("gauge")}'
            f'<span>{html.escape(decision.fraud_level)}</span></span>'
            f"<span class='num'>{_eur(decision.eligible_amount_eur)}</span>"
            f'<span class="go">{_icon("chevron")}</span>'
            f"</a>"
        )

    summary = "".join(
        f'<div class="tally"><span class="seal sm {_tone(key)}">{_icon(_verdict_icon(key))}</span>'
        f'<span class="tally-num">{tally.get(key, 0)}</span>'
        f'<span class="tally-label">{html.escape(_DECISION_LABEL[key])}</span></div>'
        for key in ("covered", "not_covered", "undetermined")
    )

    return _page(
        "VeriClaim review portal",
        f"""
        <header class="masthead">
          <h1>Claim queue</h1>
          <p class="lead">{len(_cases())} dossiers. Every verdict traced to a stored evidence row.</p>
        </header>
        <section class="tallies" aria-label="Decisions overview">{summary}</section>
        <section class="dossier">
          <div class="rows">{''.join(rows)}</div>
        </section>
        <p class="footnote">{_icon("lock")} Read only. No letter is sent, no decision is written.</p>
        """,
    )


@app.get("/claim/{claim_id}", response_class=HTMLResponse)
def claim_page(claim_id: str) -> str:
    result, meta = _decision_for(claim_id)
    decision = result.decision
    store = result.store

    evidence_rows = "".join(
        f'<tr id="{html.escape(item.evidence_id)}">'
        f'<td class="mono">{html.escape(item.evidence_id)}</td>'
        f'<td><span class="source">{_icon(_source_icon(item.source_type.value))}'
        f'{html.escape(item.source_type.value)}</span></td>'
        f"<td>{html.escape(item.claim)}</td>"
        f'<td class="num">{item.confidence:.2f}</td>'
        f"</tr>"
        for item in store.evidences
    )

    clause_ids = sorted(
        {
            item.attributes["clause_id"]
            for item in store.evidences
            if item.source_type.value == "contract"
        }
    )
    clause_blocks = ""
    for clause_id in clause_ids:
        evidence = next(
            item
            for item in store.evidences
            if item.attributes.get("clause_id") == clause_id
        )
        why = evidence.attributes.get("why", "")
        clause_blocks += (
            f'<details class="clause" id="{html.escape(clause_id)}">'
            f'<summary>{_icon("doc")}<span class="mono strong">{html.escape(clause_id)}</span>'
            f'<span class="clause-title">{html.escape(evidence.attributes.get("clause_title", ""))}</span>'
            f'<span class="twist">{_icon("chevron")}</span></summary>'
            f'<div class="clause-body"><p>{html.escape(evidence.claim.split(": ", 1)[-1])}</p>'
            f'<p class="why">Retrieved because: {html.escape(why)}</p></div>'
            f"</details>"
        ) or ""

    signals = [
        item for item in decision.fraud_signals if item != fraud.DISCLAIMER
    ]
    signal_rows = "".join(
        f'<li>{_icon("flag")}<span>{html.escape(item)}</span></li>' for item in signals
    ) or f'<li class="quiet">{_icon("check")}<span>No fraud signal fired on this dossier.</span></li>'

    citation_rows = "".join(
        f'<li><a class="cite" href="#{html.escape(cid)}">{_icon("link")}'
        f'<span class="mono">{html.escape(cid)}</span></a></li>'
        for cid in decision.citations
    ) or "<li class='quiet'>No citation on this dossier.</li>"

    rejected = decision.citation_report.rejected
    rejected_block = ""
    if rejected:
        rejected_block = (
            f'<div class="alert">{_icon("alert")}<div><strong>Rejected citations</strong><ul>'
            + "".join(
                f"<li class='mono'>{html.escape(item.clause_id)}: {html.escape(item.detail)}</li>"
                for item in rejected
            )
            + "</ul></div></div>"
        )

    error_block = ""
    if result.error_states:
        error_block = (
            f'<div class="alert">{_icon("alert")}<div><strong>Error states</strong> '
            + " ".join(
                f'<span class="chip">{html.escape(state)}</span>'
                for state in result.error_states
            )
            + "</div></div>"
        )

    tone = _tone(decision.decision)
    trace = "".join(
        (
            f'<a class="trace-step" href="#{anchor}">{_icon(icon)}'
            f'<span class="trace-num">{count}</span><span class="trace-label">{label}</span></a>'
        )
        for anchor, icon, count, label in (
            ("evidence", "layers", len(store.evidences), "evidence rows"),
            ("clauses", "doc", len(clause_ids), "clauses"),
            ("signals", "flag", len(signals), "fraud signals"),
            ("citations", "link", len(decision.citations), "citations"),
        )
    )

    description = meta["claim"].get("incident", {}).get("description", "")

    return _page(
        f"{claim_id} | VeriClaim",
        f"""
        <nav class="crumb"><a href="/">{_icon("back")} Queue</a>
          <span class="muted">/ {html.escape(claim_id)}</span></nav>

        <section class="verdict" data-decision="{html.escape(decision.decision)}">
          <span class="seal xl {tone}">{_icon(_verdict_icon(decision.decision))}</span>
          <div class="verdict-text">
            <h1>{html.escape(_DECISION_LABEL.get(decision.decision, decision.decision))}</h1>
            <p class="lead"><span class="mono">{html.escape(claim_id)}</span>
              &middot; {html.escape(meta['set'])} dossier</p>
          </div>
        </section>

        <section class="metrics">
          <div class="metric" data-route="{html.escape(decision.route)}">{_icon("route")}<span class="label">Route</span>
            <span class="value">{html.escape(_ROUTE_LABEL.get(decision.route, decision.route))}</span></div>
          <div class="metric">{_icon("gauge")}<span class="label">Fraud risk</span>
            <span class="value">{html.escape(decision.fraud_level)} <span class="muted">({decision.fraud_score:.2f})</span></span></div>
          <div class="metric">{_icon("euro")}<span class="label">Eligible</span>
            <span class="value">{_eur(decision.eligible_amount_eur)}</span></div>
          <div class="metric">{_icon("gauge")}<span class="label">Confidence</span>
            <span class="value">{decision.confidence:.2f}</span></div>
        </section>

        <section class="trace" aria-label="Trace this verdict">{trace}</section>

        <section class="block" id="why">
          <h2>{_icon("scale")} Why</h2>
          <p class="explanation">{html.escape(decision.explanation)}</p>
          <p class="incident">{html.escape(description)}</p>
          <div class="amounts">{_amounts(decision.amounts)}</div>
        </section>

        {error_block}
        {rejected_block}

        <section class="block" id="citations">
          <h2>{_icon("link")} Cited evidence</h2>
          <ul class="links">{citation_rows}</ul>
        </section>

        <section class="block" id="signals">
          <h2>{_icon("fraud")} Fraud signals</h2>
          <ul class="signals">{signal_rows}</ul>
          <p class="footnote">{html.escape(fraud.DISCLAIMER)}</p>
        </section>

        <section class="block" id="clauses">
          <h2>{_icon("doc")} Policy clauses <span class="muted">{len(clause_ids)}</span></h2>
          {clause_blocks or '<p class="quiet">No clause retrieved for this dossier.</p>'}
        </section>

        <details class="block fold" id="evidence">
          <summary><h2>{_icon("layers")} Evidence store
            <span class="muted">{len(store.evidences)} rows</span></h2>
            <span class="twist">{_icon("chevron")}</span></summary>
          <table>
            <thead><tr><th>Evidence id</th><th>Source</th><th>Claim</th><th>Conf.</th></tr></thead>
            <tbody>{evidence_rows}</tbody>
          </table>
        </details>
        """,
    )


_DECISION_LABEL = {
    "covered": "Covered",
    "not_covered": "Not covered",
    "undetermined": "Undetermined",
}

_ROUTE_LABEL = {
    "automatic": "Automatic",
    "human_review": "Human review",
    "fraud_review": "Fraud review",
}


def _tone(decision: str) -> str:
    return {
        "covered": "ok",
        "not_covered": "warn",
        "undetermined": "review",
    }.get(decision, "review")


def _verdict_icon(decision: str) -> str:
    return {
        "covered": "check",
        "not_covered": "cross",
        "undetermined": "clock",
    }.get(decision, "clock")


def _source_icon(source: str) -> str:
    return {
        "form": "clipboard",
        "text": "message",
        "audio": "mic",
        "document": "doc",
        "image": "photo",
        "contract": "doc",
    }.get(source, "layers")


def _eur(value: float | None) -> str:
    if value is None:
        return "none"
    return f"{value:,.0f} EUR".replace(",", " ")


def _amount_label(key: str) -> str:
    """`estimate_eur` reads as `Estimate`, not as a database column."""
    label = key.replace("_eur", "").replace("_", " ").strip()
    return label[:1].upper() + label[1:] if label else key


def _amounts(amounts: dict) -> str:
    if not amounts:
        return ""
    parts = "".join(
        f'<div class="amount"><span class="label">{html.escape(_amount_label(key))}</span>'
        f'<span class="value">{_eur(value)}</span></div>'
        for key, value in amounts.items()
    )
    return parts


# Stroke icons, drawn for this portal. One visual language: 1.6px stroke, round
# caps, no fills, so a verdict, a clause and a fraud signal read as one family.
_ICONS = {
    "shield": '<path d="M12 3 5 6v5c0 4.4 2.9 8.4 7 10 4.1-1.6 7-5.6 7-10V6l-7-3Z"/>'
    '<path d="m9 12 2.2 2.2L15.5 10"/>',
    "check": '<path d="m5 13 4.5 4.5L19 7"/>',
    "cross": '<path d="M6 6 18 18M18 6 6 18"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "route": '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="18" r="2.5"/>'
    '<path d="M8.5 6H15a3 3 0 0 1 0 6H9a3 3 0 0 0 0 6h6.5"/>',
    "fraud": '<path d="M12 4 3.5 19h17L12 4Z"/><path d="M12 10v4M12 16.5v.5"/>',
    "euro": '<path d="M18.5 6.5A7 7 0 0 0 6.8 9M18.5 17.5A7 7 0 0 1 6.8 15"/>'
    '<path d="M4 11h9M4 14h8"/>',
    "gauge": '<path d="M4 16a8 8 0 1 1 16 0"/><path d="m12 16 4-5"/><path d="M4 20h16"/>',
    "doc": '<path d="M7 3h7l4 4v14H7V3Z"/><path d="M14 3v4h4M10 12h5M10 16h5"/>',
    "layers": '<path d="m12 3 8 4.5-8 4.5-8-4.5L12 3Z"/><path d="m4 12 8 4.5 8-4.5M4 16.5 12 21l8-4.5"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l2.8-2.8a4 4 0 0 0-5.7-5.7L11.5 6.8"/>'
    '<path d="M14 10a4 4 0 0 0-5.7 0l-2.8 2.8a4 4 0 0 0 5.7 5.7l1.3-1.3"/>',
    "flag": '<path d="M6 21V4"/><path d="M6 5h11l-2.5 4L17 13H6"/>',
    "scale": '<path d="M12 4v16M7 20h10M5 8h14"/><path d="m5 8-3 6a3.5 3.5 0 0 0 7 0L6 8M19 8l-3 6a3.5 3.5 0 0 0 7 0l-3-6"/>',
    "clipboard": '<rect x="6" y="5" width="12" height="16" rx="2"/>'
    '<path d="M9 5a3 3 0 0 1 6 0M9.5 12h5M9.5 16h3"/>',
    "message": '<path d="M4 5h16v11H9l-5 4V5Z"/><path d="M8 9h8M8 12.5h5"/>',
    "mic": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/>',
    "photo": '<rect x="3.5" y="5" width="17" height="14" rx="2"/>'
    '<circle cx="8.5" cy="10" r="1.6"/><path d="m4.5 17 5-5 4 4 3-3 3.5 3.5"/>',
    "chevron": '<path d="m9 5 7 7-7 7"/>',
    "back": '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    "lock": '<rect x="5" y="10.5" width="14" height="10" rx="2"/>'
    '<path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>',
    "alert": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V13M12 16v.5"/>',
}


def _icon(name: str) -> str:
    body = _ICONS.get(name, _ICONS["layers"])
    return (
        f'<svg class="ic ic-{name}" viewBox="0 0 24 24" fill="none" '
        f'stroke="currentColor" stroke-width="1.6" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true">{body}</svg>'
    )


def _page(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>
  :root {{
    --paper: #ffffff;
    --wash: #f5f6f4;
    --line: #e3e6e1;
    --ink: #151a17;
    --muted: #5f6a63;
    --accent: #1d4ed8;
    --ok: #0f7a4d;
    --ok-wash: #e8f4ec;
    --warn: #a04a12;
    --warn-wash: #faeee4;
    --review: #1d4ed8;
    --review-wash: #e9eefc;
    --radius: 14px;
  }}
  * {{ box-sizing: border-box; }}
  html {{ scroll-behavior: smooth; }}
  body {{ margin: 0; background: var(--paper); color: var(--ink);
    font: 16px/1.5 "Avenir Next", "Segoe UI", system-ui, -apple-system, sans-serif;
    -webkit-font-smoothing: antialiased; }}
  .wrap {{ max-width: 1040px; margin: 0 auto; padding: 0 28px 72px; }}
  a {{ color: inherit; }}
  :focus-visible {{ outline: 2px solid var(--accent); outline-offset: 3px; border-radius: 6px; }}
  .ic {{ width: 20px; height: 20px; flex: none; }}

  /* Brand bar: the only place the shield appears small. */
  .brand {{ display: flex; align-items: center; gap: 12px; padding: 22px 0 20px;
    border-bottom: 1px solid var(--line); margin-bottom: 40px; }}
  .brand .mark {{ display: grid; place-items: center; width: 38px; height: 38px;
    border-radius: 11px; background: var(--ink); color: #fff; }}
  .brand .mark .ic {{ width: 22px; height: 22px; }}
  .brand .name {{ font-weight: 650; font-size: 19px; letter-spacing: -0.02em; }}
  .brand .tag {{ color: var(--muted); font-size: 14px; }}
  .brand .readonly {{ margin-left: auto; display: inline-flex; align-items: center;
    gap: 7px; color: var(--muted); font-size: 13px; }}
  .brand .readonly .ic {{ width: 16px; height: 16px; }}

  h1 {{ font-size: 40px; line-height: 1.1; letter-spacing: -0.035em; font-weight: 650;
    margin: 0 0 10px; }}
  .masthead {{ margin-bottom: 30px; }}
  .lead {{ color: var(--muted); margin: 0; max-width: 62ch; }}
  h2 {{ display: flex; align-items: center; gap: 10px; font-size: 17px; font-weight: 650;
    letter-spacing: -0.01em; margin: 0 0 14px; }}
  h2 .ic {{ color: var(--muted); }}
  h2 .muted {{ font-weight: 400; font-size: 14px; }}
  .muted {{ color: var(--muted); }}
  .mono {{ font-family: ui-monospace, "Cascadia Mono", Consolas, monospace; font-size: 0.88em; }}
  .strong {{ font-weight: 650; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; font-weight: 600;
    white-space: nowrap; }}
  .quiet {{ color: var(--muted); }}
  .footnote {{ display: flex; align-items: center; gap: 8px; color: var(--muted);
    font-size: 13px; margin: 22px 0 0; }}
  .footnote .ic {{ width: 15px; height: 15px; }}

  /* Verdict seals: the one loud element, everything else stays quiet. */
  .seal {{ display: grid; place-items: center; width: 44px; height: 44px;
    border-radius: 50%; flex: none; }}
  .seal.ok {{ background: var(--ok-wash); color: var(--ok); }}
  .seal.warn {{ background: var(--warn-wash); color: var(--warn); }}
  .seal.review {{ background: var(--review-wash); color: var(--review); }}
  .seal.sm {{ width: 34px; height: 34px; }}
  .seal.sm .ic {{ width: 17px; height: 17px; }}
  .seal.xl {{ width: 84px; height: 84px; box-shadow: inset 0 0 0 1px currentColor; }}
  .seal.xl .ic {{ width: 40px; height: 40px; stroke-width: 1.4; }}

  /* Queue */
  .tallies {{ display: flex; gap: 34px; flex-wrap: wrap; padding-bottom: 26px; }}
  .tally {{ display: flex; align-items: center; gap: 10px; }}
  .tally-num {{ font-size: 26px; font-weight: 650; letter-spacing: -0.03em;
    font-variant-numeric: tabular-nums; }}
  .tally-label {{ color: var(--muted); font-size: 14px; }}
  .dossier {{ border-top: 1px solid var(--line); }}
  .rows {{ display: flex; flex-direction: column; }}
  .row {{ display: grid; grid-template-columns: 44px minmax(190px, 1.4fr) 1fr 0.7fr 120px 20px;
    gap: 18px; align-items: center; padding: 18px 6px; text-decoration: none;
    border-bottom: 1px solid var(--line); transition: background .15s ease; }}
  .row:hover {{ background: var(--wash); }}
  .who {{ display: flex; flex-direction: column; gap: 3px; min-width: 0; }}
  .who .id {{ font-size: 15px; font-weight: 600; }}
  .who .sub {{ color: var(--muted); font-size: 13px; }}
  .cell {{ display: inline-flex; align-items: center; gap: 9px; color: var(--muted);
    font-size: 14px; }}
  .cell .ic {{ width: 18px; height: 18px; }}
  .cell.risk-high, .cell.risk-medium {{ color: var(--warn); }}
  .go {{ color: var(--muted); display: grid; place-items: center; }}
  .go .ic {{ width: 16px; height: 16px; }}
  .row:hover .go {{ color: var(--ink); }}

  /* Claim */
  .crumb {{ display: flex; align-items: center; gap: 10px; font-size: 14px;
    margin-bottom: 30px; }}
  .crumb a {{ display: inline-flex; align-items: center; gap: 7px; text-decoration: none;
    color: var(--muted); }}
  .crumb a:hover {{ color: var(--ink); }}
  .crumb .ic {{ width: 16px; height: 16px; }}
  .verdict {{ display: flex; align-items: center; gap: 24px; margin-bottom: 34px; }}
  .verdict h1 {{ margin-bottom: 6px; }}
  .metrics {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 20px;
    padding: 22px 0; border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); }}
  .metric {{ display: grid; grid-template-columns: 20px 1fr; column-gap: 10px;
    row-gap: 4px; align-items: center; }}
  .metric .ic {{ color: var(--muted); grid-row: span 2; }}
  .label {{ font-size: 13px; color: var(--muted); }}
  .value {{ font-size: 19px; font-weight: 600; letter-spacing: -0.015em; }}
  .trace {{ display: flex; flex-wrap: wrap; gap: 12px; margin: 26px 0 38px; }}
  .trace-step {{ display: inline-flex; align-items: center; gap: 9px; padding: 10px 16px;
    border: 1px solid var(--line); border-radius: 999px; text-decoration: none;
    transition: border-color .15s ease, background .15s ease; }}
  .trace-step:hover {{ border-color: var(--ink); background: var(--wash); }}
  .trace-step .ic {{ width: 17px; height: 17px; color: var(--muted); }}
  .trace-num {{ font-weight: 650; font-variant-numeric: tabular-nums; }}
  .trace-label {{ color: var(--muted); font-size: 14px; }}
  .block {{ padding: 26px 0; border-top: 1px solid var(--line); }}
  .explanation {{ font-size: 17px; max-width: 68ch; margin: 0 0 12px; }}
  .incident {{ color: var(--muted); max-width: 68ch; margin: 0; }}
  .amounts {{ display: flex; flex-wrap: wrap; gap: 30px; margin-top: 22px; }}
  .amount {{ display: flex; flex-direction: column; gap: 3px; }}
  ul {{ margin: 0; padding: 0; list-style: none; }}
  ul.links {{ display: flex; gap: 10px; flex-wrap: wrap; }}
  .cite {{ display: inline-flex; align-items: center; gap: 8px; padding: 8px 13px;
    border: 1px solid var(--line); border-radius: 9px; text-decoration: none;
    color: var(--accent); }}
  .cite:hover {{ background: var(--review-wash); }}
  .cite .ic {{ width: 15px; height: 15px; }}
  ul.signals {{ display: flex; flex-direction: column; gap: 12px; }}
  ul.signals li {{ display: flex; gap: 11px; align-items: flex-start; max-width: 70ch; }}
  ul.signals .ic {{ color: var(--warn); margin-top: 2px; width: 18px; height: 18px; }}
  ul.signals li.quiet .ic {{ color: var(--ok); }}
  .clause {{ border: 1px solid var(--line); border-radius: var(--radius); margin-bottom: 10px;
    overflow: hidden; }}
  .clause summary {{ display: flex; align-items: center; gap: 11px; padding: 14px 18px;
    cursor: pointer; list-style: none; }}
  .clause summary::-webkit-details-marker {{ display: none; }}
  .clause summary:hover {{ background: var(--wash); }}
  .clause summary .ic {{ color: var(--muted); width: 18px; height: 18px; }}
  .clause-title {{ color: var(--muted); font-size: 14px; }}
  .twist {{ margin-left: auto; display: grid; place-items: center; color: var(--muted); }}
  .twist .ic {{ width: 15px; height: 15px; transform: rotate(90deg); transition: transform .18s ease; }}
  details[open] > summary .twist .ic {{ transform: rotate(-90deg); }}
  .clause-body {{ padding: 0 18px 18px 47px; }}
  .clause-body p {{ margin: 0 0 8px; max-width: 70ch; }}
  .why {{ color: var(--muted); font-size: 13px; }}
  .fold summary {{ display: flex; align-items: center; cursor: pointer; list-style: none; }}
  .fold summary::-webkit-details-marker {{ display: none; }}
  .fold summary h2 {{ margin: 0; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 14px; margin-top: 20px; }}
  th {{ text-align: left; color: var(--muted); font-weight: 500; font-size: 13px;
    padding: 0 12px 10px; border-bottom: 1px solid var(--line); }}
  td {{ padding: 12px; border-bottom: 1px solid var(--wash); vertical-align: top; }}
  tr:target td {{ background: var(--review-wash); }}
  .source {{ display: inline-flex; align-items: center; gap: 7px; color: var(--muted);
    white-space: nowrap; }}
  .source .ic {{ width: 16px; height: 16px; }}
  .chip {{ display: inline-block; padding: 3px 9px; border-radius: 7px; font-size: 12px;
    background: var(--wash); color: var(--muted); margin-right: 6px; }}
  .alert {{ display: flex; gap: 13px; background: var(--warn-wash); color: var(--warn);
    border-radius: var(--radius); padding: 16px 20px; margin-bottom: 20px; }}
  .alert ul {{ margin-top: 8px; display: flex; flex-direction: column; gap: 5px; }}
  .alert .ic {{ margin-top: 2px; }}

  @media (max-width: 860px) {{
    .row {{ grid-template-columns: 40px 1fr 100px 16px; gap: 12px; }}
    .row .cell {{ display: none; }}
    .metrics {{ grid-template-columns: repeat(2, 1fr); }}
    h1 {{ font-size: 32px; }}
    .verdict {{ gap: 18px; }}
    .seal.xl {{ width: 64px; height: 64px; }}
    .seal.xl .ic {{ width: 30px; height: 30px; }}
  }}
  @media (max-width: 560px) {{
    .wrap {{ padding: 0 18px 56px; }}
    .tallies {{ gap: 20px; }}
    .amounts {{ gap: 20px; }}
    .brand .tag {{ display: none; }}
  }}
  @media (prefers-reduced-motion: reduce) {{
    html {{ scroll-behavior: auto; }}
    * {{ transition: none !important; }}
  }}
</style>
</head>
<body><div class="wrap">
  <div class="brand">
    <span class="mark">{_icon("shield")}</span>
    <span class="name">VeriClaim</span>
    <span class="tag">Claim review</span>
    <span class="readonly">{_icon("lock")} Read only</span>
  </div>
  {body}
</div>
<script>
  // A citation points at a row inside a folded section. Open the fold so the
  // judge lands on the fact, not on a closed drawer.
  function revealTarget() {{
    const id = decodeURIComponent(location.hash.slice(1));
    if (!id) return;
    const el = document.getElementById(id);
    if (!el) return;
    let node = el;
    while (node) {{
      if (node.tagName === "DETAILS") node.open = true;
      node = node.parentElement;
    }}
    el.scrollIntoView({{ block: "center" }});
  }}
  window.addEventListener("hashchange", revealTarget);
  revealTarget();
</script>
</body>
</html>"""
