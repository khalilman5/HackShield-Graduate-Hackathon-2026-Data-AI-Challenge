# Protocole d'évaluation

## Reproduire

Après installation, téléchargement du modèle et configuration de la clé Groq,
lancer :

```powershell
python app/evaluate.py --letter --request-interval 40 --input-usd-per-million 0.33 --output-usd-per-million 0.71
```

Les tarifs ci-dessus sont les tarifs publics non cachés d'entrée/sortie en USD par
million de tokens pour `openai/gpt-oss-120b`, vérifiés le 10 décembre 2026 sur
[la page modèle de Groq](https://console.groq.com/docs/model/openai/gpt-oss-120b).
Vérifier les tarifs avant une autre exécution. Ces indicateurs supposent le même
modèle et les mêmes tarifs pour toutes les étapes ; des remplacements par étape
exigent une tarification distincte. La facturation peut différer avec la mise en
cache ou le niveau de service. Le calcul/stockage local et les requêtes échouées
non rapportées sont exclus. Un quota gratuit n'est pas une affirmation que
l'inférence a un coût nul.

Les quatre sinistres publics sont chargés depuis `data/synthetic-dataset/claims.json`,
avec leurs enregistrements de police réels et les pièces jointes SVG/texte
référencées. Les étiquettes cibles ne sont lues par l'évaluateur qu'après
l'inférence. Un cinquième cas retire la dernière pièce jointe du premier sinistre.
Résultats publics attendus :

| Cas | Décision | Route | Risque | Clauses essentielles |
|---|---|---|---|---|
| CLM-SYN-001 | covered ; 1850 - 300 = 1550 EUR | automatic | low | C-01, C-05 |
| CLM-SYN-002 | undetermined | human_review | unknown | C-03 |
| CLM-SYN-003 | undetermined | fraud_review | high | C-01, C-04 |
| CLM-SYN-004 | not_covered | automatic | low | C-02 |
| Pièce jointe retirée | pas de règlement automatique | revue humaine ou de fraude | non prescrit | citations fondées |

`results/evaluation.json` enregistre les issues par cas, les écarts, les temps par
étape, l'usage de tokens du fournisseur et les échecs. Chaque cas terminé possède
son propre ES fusionné. `results/example-decision.json` exporte la première décision
terminée ; le principal `EvidenceStore/EvidenceStore.json` est rafraîchi depuis
cette exécution terminée. Les exécutions échouées préservent des stores partiels.
Avec `--letter`, le premier cas terminé produit aussi
`output/pdf/lettre_de_sortie.pdf`.

`--resume` réutilise les analyses terminées des stores partiels du répertoire de
sortie. À n'utiliser qu'avec des fixtures, un contrat, des polices et une
configuration de modèle inchangés. Ses temps et coûts rapportés couvrent cette
invocation, pas les étapes antérieures. Archiver les rapports d'évaluation précédents
lors de la mesure du coût cumulé.

## Métriques et interprétation

L'exécuteur rapporte l'accord décision/route/risque, le rappel des clauses requises
par cas, les décomptes de confusion de couverture, le taux de revue, la
précision/rappel/F1 risque élevé contre autres, la distribution des scores, les
échecs d'étape, la moyenne du temps réel et le p95 par rang le plus proche. La
précision utilise les cas non perturbés terminés et expose ce dénominateur. Le taux
de complétion doit être lu parallèlement à la précision ; les échecs du fournisseur
ne doivent pas disparaître du rapport. Les catégories de risque ne sont pas des
étiquettes de fraude prouvée. La précision et le rappel indéfinis sont enregistrés
comme zéro avec une note.

Les cinq cas sont trop peu nombreux pour un p95 stable ou des affirmations de
déploiement. La latence inclut les chargements à froid, les nouvelles tentatives du
SDK et le cadencement délibéré du quota. Le chemin synthétique mesure l'accueil
d'étiquettes SVG/texte, pas la localisation photographique des dommages ni l'OCR de
documents scannés.

Avant toute affirmation finale de précision, garder des cas tenus à l'écart
synthétiques ou dûment licenciés, non utilisés pour l'édition des prompts. Annoter
les champs extraits, les étiquettes/boîtes de dommage, l'existence des citations et
leur soutien substantiel. Rapporter séparément la correspondance exacte des champs
ou la précision/rappel, les métriques de vision, les erreurs OCR, les décomptes de
schéma/nouvelles tentatives, les exemples de faux positifs et faux négatifs, et la
calibration. Ces étiquettes et mesures ne peuvent pas être fabriquées à partir des
quatre réponses visibles.

## Contrôles locaux automatisés

```powershell
python -m unittest discover -s app -p "test_*.py"
python -m unittest discover -s agent/RAG/tests -p "test_*.py"
python "Raisonneur contrat/contract_reasoner.py" --self-test
python "Fraud aggrigator/fraud_agent.py" --self-test
python "Auditeur de coherence/coherence_auditor.py" --self-test
python "Arbitre aveugle/blind_arbiter.py" --self-test
python "Letter de sortie/letter_generator.py" --self-test
```

Ces régressions utilisent des doublures contrôlées là où c'est nécessaire. Elles
testent les garde-fous de police et de franchise, le rejet de citations, les sorties
invalides, les étapes échouées, l'aveuglement, les pièces jointes manquantes,
l'accueil et la génération PDF. Elles ne mesurent pas la précision d'un LLM en
direct.
