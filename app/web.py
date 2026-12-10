"""Review portal: one screen, read only, served locally.

The hackathon asks for a demonstration. This UI has one job: make the decision
auditable in front of a judge. Every number on screen links back to the evidence
row that produced it, so a click always lands on a stored fact instead of a
prose claim.

The UI never sends email and never writes a decision. It only shows what the
pipeline produced.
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
    for claim_id, (_, meta) in _cases().items():
        result = run_claim(_cases()[claim_id][0], claim_id=claim_id)
        decision = result.decision
        tone = {
            "covered": "ok",
            "not_covered": "warn",
            "undetermined": "review",
        }.get(decision.decision, "review")
        rows.append(
            f'<a class="row" href="/claim/{html.escape(claim_id)}">'
            f'<span class="mono">{html.escape(claim_id)}</span>'
            f'<span class="badge {tone}">{html.escape(decision.decision)}</span>'
            f'<span class="muted">{html.escape(decision.route)}</span>'
            f'<span class="muted">fraud {html.escape(decision.fraud_level)}</span>'
            f"<span class='num'>{_eur(decision.eligible_amount_eur)}</span>"
            f"</a>"
        )

    return _page(
        "VeriClaim review portal",
        f"""
        <header>
          <h1>VeriClaim</h1>
          <p class="lead">Every decision, its clauses and its fraud signals, traceable to a stored evidence row.</p>
        </header>
        <section class="panel">
          <h2>Claim queue</h2>
          <div class="rows">{''.join(rows)}</div>
          <p class="note">Read only. The portal never sends a letter and never writes a decision.</p>
        </section>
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
        f'<td><span class="chip">{html.escape(item.source_type.value)}</span></td>'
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
            f'<div class="clause">'
            f'<div class="clause-head"><span class="mono strong">{html.escape(clause_id)}</span>'
            f'<span class="muted">{html.escape(evidence.attributes.get("clause_title", ""))}</span></div>'
            f"<p>{html.escape(evidence.claim.split(': ', 1)[-1])}</p>"
            f'<p class="why">Retrieved because: {html.escape(why)}</p>'
            f"</div>"
        )

    signals = [
        item for item in decision.fraud_signals if item != fraud.DISCLAIMER
    ]
    signal_rows = "".join(
        f"<li>{html.escape(item)}</li>" for item in signals
    ) or "<li class='muted'>No fraud signal fired on this dossier.</li>"

    citation_rows = "".join(
        f'<li><a class="mono" href="#{html.escape(cid)}">{html.escape(cid)}</a></li>'
        for cid in decision.citations
    ) or "<li class='muted'>No citation on this dossier.</li>"

    rejected = decision.citation_report.rejected
    rejected_block = ""
    if rejected:
        rejected_block = (
            '<div class="alert"><strong>Rejected citations</strong><ul>'
            + "".join(
                f"<li class='mono'>{html.escape(item.clause_id)}: {html.escape(item.detail)}</li>"
                for item in rejected
            )
            + "</ul></div>"
        )

    error_block = ""
    if result.error_states:
        error_block = (
            '<div class="alert"><strong>Error states</strong> '
            + " ".join(
                f'<span class="chip">{html.escape(state)}</span>'
                for state in result.error_states
            )
            + "</div>"
        )

    tone = {
        "covered": "ok",
        "not_covered": "warn",
        "undetermined": "review",
    }.get(decision.decision, "review")

    return _page(
        f"{claim_id} | VeriClaim",
        f"""
        <nav><a href="/">Queue</a> <span class="muted">/ {html.escape(claim_id)}</span></nav>
        <header>
          <h1 class="mono">{html.escape(claim_id)}</h1>
          <p class="lead">{html.escape(meta['claim'].get('incident', {}).get('description', ''))}</p>
        </header>

        <section class="verdict">
          <div class="badge big {tone}">{html.escape(decision.decision)}</div>
          <div class="stats">
            <div><span class="label">Route</span><span class="value">{html.escape(decision.route)}</span></div>
            <div><span class="label">Fraud risk</span><span class="value">{html.escape(decision.fraud_level)} ({decision.fraud_score:.2f})</span></div>
            <div><span class="label">Eligible</span><span class="value">{_eur(decision.eligible_amount_eur)}</span></div>
            <div><span class="label">Confidence</span><span class="value">{decision.confidence:.2f}</span></div>
          </div>
        </section>

        <section class="panel">
          <h2>Why</h2>
          <p>{html.escape(decision.explanation)}</p>
          <div class="amounts">
            {_amounts(decision.amounts)}
          </div>
        </section>

        {error_block}
        {rejected_block}

        <section class="panel">
          <h2>Cited evidence</h2>
          <ul class="links">{citation_rows}</ul>
        </section>

        <section class="panel">
          <h2>Fraud signals</h2>
          <ul>{signal_rows}</ul>
          <p class="note">{html.escape(fraud.DISCLAIMER)}</p>
        </section>

        <section class="panel">
          <h2>Policy clauses</h2>
          {clause_blocks}
        </section>

        <section class="panel">
          <h2>Evidence store <span class="muted">({len(store.evidences)} rows)</span></h2>
          <table>
            <thead><tr><th>Evidence id</th><th>Source</th><th>Claim</th><th>Conf.</th></tr></thead>
            <tbody>{evidence_rows}</tbody>
          </table>
        </section>
        """,
    )


def _eur(value: float | None) -> str:
    if value is None:
        return "none"
    return f"{value:,.0f} EUR".replace(",", " ")


def _amounts(amounts: dict) -> str:
    if not amounts:
        return ""
    parts = "".join(
        f'<div><span class="label">{html.escape(key.replace("_", " "))}</span>'
        f'<span class="value">{_eur(value)}</span></div>'
        for key, value in amounts.items()
    )
    return parts


def _page(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>
  :root {{
    --bg: #0f1418; --panel: #172029; --line: #25333f; --text: #e7eef4;
    --muted: #8ba0b2; --ok: #37b26b; --warn: #d9773a; --review: #4a86c8;
    --accent: #2f9e8f;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 32px 20px 64px; background: var(--bg); color: var(--text);
    font: 15px/1.55 ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }}
  .wrap {{ max-width: 980px; margin: 0 auto; }}
  h1 {{ font-size: 26px; margin: 0 0 6px; letter-spacing: -0.01em; }}
  h2 {{ font-size: 15px; margin: 0 0 12px; color: var(--muted); font-weight: 600;
    text-transform: uppercase; letter-spacing: 0.08em; }}
  .lead {{ color: var(--muted); margin: 0 0 24px; }}
  nav {{ margin-bottom: 26px; font-size: 13px; padding-bottom: 14px;
    border-bottom: 1px solid var(--line); }}
  nav a {{ color: var(--accent); text-decoration: none; }}
  .panel {{ background: var(--panel); border: 1px solid var(--line); border-radius: 12px;
    padding: 20px; margin-bottom: 16px; }}
  .rows {{ display: flex; flex-direction: column; gap: 2px; }}
  .row {{ display: grid; grid-template-columns: 130px 110px 1fr 1fr 110px; gap: 12px;
    align-items: center; padding: 12px; border-radius: 8px; text-decoration: none;
    color: inherit; border: 1px solid transparent; }}
  .row:hover {{ background: #1d2934; border-color: var(--line); }}
  .badge {{ display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px;
    font-weight: 600; text-align: center; }}
  .badge.ok {{ background: rgba(55,178,107,.16); color: var(--ok); }}
  .badge.warn {{ background: rgba(217,119,58,.16); color: var(--warn); }}
  .badge.review {{ background: rgba(74,134,200,.16); color: var(--review); }}
  .badge.big {{ font-size: 18px; padding: 10px 22px; }}
  .verdict {{ display: flex; gap: 24px; align-items: center; flex-wrap: wrap;
    background: var(--panel); border: 1px solid var(--line); border-radius: 12px;
    padding: 20px; margin-bottom: 16px; }}
  .stats {{ display: grid; grid-template-columns: repeat(4, minmax(110px, 1fr)); gap: 18px; flex: 1; }}
  .amounts {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
    gap: 18px; margin-top: 16px; padding-top: 16px; border-top: 1px solid var(--line); }}
  .label {{ display: block; font-size: 11px; text-transform: uppercase; letter-spacing: .08em;
    color: var(--muted); margin-bottom: 2px; }}
  .value {{ font-size: 16px; font-weight: 600; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .mono {{ font-family: ui-monospace, "Cascadia Mono", Consolas, monospace; font-size: 13px; }}
  .strong {{ font-weight: 700; }}
  .muted {{ color: var(--muted); }}
  .chip {{ display: inline-block; padding: 2px 8px; border-radius: 6px; font-size: 11px;
    background: #223040; color: #a8c0d4; font-family: ui-monospace, Consolas, monospace; }}
  .note {{ color: var(--muted); font-size: 13px; margin: 12px 0 0; }}
  .alert {{ background: rgba(217,119,58,.1); border: 1px solid rgba(217,119,58,.35);
    border-radius: 10px; padding: 14px 18px; margin-bottom: 16px; }}
  .clause {{ border-left: 2px solid var(--accent); padding-left: 14px; margin-bottom: 16px; }}
  .clause-head {{ display: flex; gap: 10px; align-items: baseline; margin-bottom: 4px; }}
  .why {{ color: var(--muted); font-size: 12px; margin: 4px 0 0; }}
  ul {{ margin: 0; padding-left: 18px; }}
  ul.links {{ list-style: none; padding: 0; display: flex; gap: 14px; flex-wrap: wrap; }}
  ul.links a {{ color: var(--accent); text-decoration: none; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th {{ text-align: left; color: var(--muted); font-weight: 600; padding: 6px 10px 10px;
    border-bottom: 1px solid var(--line); }}
  td {{ padding: 9px 10px; border-bottom: 1px solid #1e2831; vertical-align: top; }}
  tr:target td {{ background: rgba(47,158,143,.14); }}
  p {{ margin: 0 0 10px; }}
</style>
</head>
<body><div class="wrap">{body}</div></body>
</html>"""
