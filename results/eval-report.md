# Rapport d'évaluation

Tous les cas sont synthétiques et exécutés hors ligne.

## Cas étiquetés

| Mesure | Valeur |
| --- | ---: |
| Cas | 4 |
| Exactitude de décision | 100% |
| Exactitude de routage | 100% |
| Exactitude du risque | 100% |
| Citations requises présentes | 100% |
| Taux de citations valides | 100% |
| Taux de revue humaine | 50% |
| Latence moyenne | 7.25 ms |
| Latence p95 | 13.02 ms |

| Cas | Décision | Routage | Risque | Éligible | Confiance |
| --- | --- | --- | --- | ---: | ---: |
| CLM-SYN-001 | covered | automatic | low | 1550 EUR | 0.95 |
| CLM-SYN-002 | undetermined | human_review | unknown | aucun | 0.80 |
| CLM-SYN-003 | undetermined | fraud_review | high | aucun | 0.90 |
| CLM-SYN-004 | not_covered | automatic | low | aucun | 0.80 |

## Cas de validation

| Mesure | Valeur |
| --- | ---: |
| Cas | 10 |
| Exactitude de décision | 100% |
| Exactitude de routage | 100% |
| Exactitude du risque | 100% |
| Exactitude du montant éligible | 100% (10 étiquetés) |
| Citations requises présentes | 100% |
| Taux de citations valides | 100% |
| Taux de revue humaine | 30% |
| Latence moyenne | 3.24 ms |
| Latence p95 | 4.11 ms |

| Cas | Décision | Routage | Risque | Éligible | Confiance |
| --- | --- | --- | --- | ---: | ---: |
| CLM-HOL-001 | covered | automatic | low | 1550 EUR | 0.95 |
| CLM-HOL-002 | covered | automatic | low | 700 EUR | 0.95 |
| CLM-HOL-003 | not_covered | automatic | low | aucun | 0.90 |
| CLM-HOL-004 | undetermined | human_review | unknown | aucun | 0.80 |
| CLM-HOL-005 | covered | automatic | low | 1350 EUR | 0.95 |
| CLM-HOL-006 | undetermined | fraud_review | medium | aucun | 0.90 |
| CLM-HOL-007 | not_covered | automatic | low | aucun | 0.95 |
| CLM-HOL-008 | undetermined | fraud_review | medium | aucun | 0.90 |
| CLM-HOL-009 | covered | automatic | low | 340 EUR | 0.95 |
| CLM-HOL-010 | not_covered | automatic | low | aucun | 0.95 |

## Poids des signaux de fraude

| Signal | Poids |
| --- | ---: |
| amount_mismatch | 0.35 |
| estimate_predates_incident | 0.30 |
| incident_outside_policy_window | 0.15 |
| damage_zone_mismatch | 0.15 |

## Non mesuré

- aucun sinistre réel : tous les cas sont synthétiques
- aucun taux de faux positifs ou faux négatifs de fraude : le jeu de validation n'a pas de fraude confirmée
- aucun coût ni nombre de jetons de modèle : le pipeline n'appelle aucun modèle
- le lecteur PDF lit texte et scans, mais une mise en page très dégradée reste hors périmètre
- le lecteur image dépend du checkpoint YOLO fourni ; sans poids, il lit le texte SVG au lieu d'inventer un dommage
