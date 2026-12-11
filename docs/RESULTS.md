# Résultats de développement mesurés

> Archive du premier passage avec appel de modèle (Groq), conservée telle quelle.
> Les résultats courants, pipeline déterministe, sont dans
> [results/eval-report.md](../results/eval-report.md).

Mesurés le 10 décembre 2026. Fixtures publiques de développement ; pas une précision
sur jeu tenu à l'écart.

| Cas | Statut d'exécution | Décision | Route | Risque | Contrôles attendus |
|---|---|---|---|---|---|
| CLM-SYN-001 | completed | undetermined | human_review | unknown | decision=false, route=false, fraud_risk=false, citations=false |
| CLM-SYN-002 | completed | undetermined | fraud_review | high | decision=true, route=false, fraud_risk=false, citations=true |
| CLM-SYN-003 | completed | undetermined | fraud_review | high | decision=true, route=true, fraud_risk=true, citations=false |
| CLM-SYN-004 | completed | undetermined | human_review | unknown | decision=false, route=false, fraud_risk=false, citations=true |
| CLM-SYN-001-missing-attachment | completed | undetermined | human_review | low | safe_review=true |

## Mesures

```json
{
  "attempted_cases": 5,
  "completed_cases": 5,
  "scored_cases": 4,
  "latency_scope": "Wall time of attempted runs, including failures; cold model loading included.",
  "mean_seconds": 79.74728,
  "p95_seconds": 126.0533,
  "confusion_matrix": {
    "covered -> undetermined": 1,
    "undetermined -> undetermined": 2,
    "not_covered -> undetermined": 1
  },
  "failures_by_stage": {},
  "not_measured": [
    "Held-out accuracy",
    "Vision/OCR extraction accuracy on organizer SVG/text fixtures",
    "Semantic citation support accuracy (requires human annotation)",
    "Score calibration"
  ],
  "split": "Public development fixtures; not a held-out benchmark.",
  "decision_accuracy": 0.5,
  "route_accuracy": 0.25,
  "fraud_risk_accuracy": 0.25,
  "citations_accuracy": 0.5,
  "review_rate": 1.0,
  "automatic_decision_precision": 0,
  "review_route_precision": 0.5,
  "false_positive_high_risk_cases": [
    "CLM-SYN-002"
  ],
  "false_negative_high_risk_cases": [],
  "citation_existence_rate": 1.0,
  "citation_existence_scope": "Completed stores passed the local reference validator; semantic support is not measured.",
  "fraud_score_distribution": [
    0,
    0.6,
    0.6,
    0.6
  ],
  "fraud_high_vs_other": {
    "tp": 1,
    "fp": 1,
    "fn": 0,
    "precision": 0.5,
    "recall": 1.0,
    "f1": 0.6666666666666666,
    "note": "Public labels are risk categories, not confirmed fraud labels; undefined ratios reported as zero."
  },
  "measured_provider_calls": 20,
  "estimated_successful_call_cost_usd": 0.036666,
  "cost_scope": "Recorded initial and resumed evaluation usage; uncached published GPT OSS 120B rates; excludes unreported failed calls, separate PDF retries and local compute."
}
```

## Interprétation et limites

107 contrôles de régression locaux ont réussi (32 application/soumission, 13 RAG,
14 CR, 13 FA, 12 auditeur, 13 arbitre et 10 lettre). Ce sont des contrôles
d'implémentation contrôlés, pas une précision en direct.

L'évaluation initiale a rencontré un HTTP 429 de Groq pendant les étapes
auditeur/arbitre. L'invocation reprise a réutilisé les sorties antérieures validées
et cadencé les requêtes. Ses latences incluent une attente délibérée de quota ; le
rapport initial est conservé séparément. Les coûts combinent les appels réussis
enregistrés des deux rapports, pas les nouvelles tentatives non rapportées.

L'ancienne version de l'exécuteur comptait une requête PDF échouée comme un cas
échoué même lorsque la décision fusionnée avait déjà été enregistrée. Le résumé
dérivé sépare ces issues et conserve le rapport original inchangé.

Le cas 001 a été envoyé en revue parce que la FA a demandé une vérification
indépendante des preuves synthétiques. C'est une revue erronée observée face à la
cible publique, non corrigée en substituant la réponse attendue. Vérifier les cas
restants et tous les écarts enregistrés dans le tableau.

Une nouvelle tentative PDF distincte est enregistrée dans results/pdf-generation.json
lorsqu'elle est tentée. Aucune étiquette de soutien sémantique des citations, aucune
partition tenue à l'écart, aucune probabilité de fraude calibrée ni aucun banc
d'extraction sur images réelles n'étaient disponibles. Aucune affirmation de ces
mesures n'est faite.

Tarifs : 0,33 USD par million de tokens d'entrée non cachés et 0,71 USD par million
de tokens de sortie pour GPT OSS 120B, vérifiés le 10 décembre 2026 sur
[Groq](https://console.groq.com/docs/model/openai/gpt-oss-120b). C'est une
estimation fondée sur des tarifs, pas un relevé de facturation.
