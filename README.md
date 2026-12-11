<h1 align="center">VeriClaim</h1>

<p align="center">
  <a href="docs/demo/vericlaim-demo.mp4">
    <img src="docs/demo/poster.png" alt="Démonstration de VeriClaim" width="840">
  </a>
  <br>
  <sub>demo</sub>
</p>

<p align="center">
  Un dossier de sinistre automobile entre.<br>
  Une décision traçable, citée et vérifiable en sort.
</p>

VeriClaim lit les pièces d'un dossier, en extrait des preuves typées, les confronte au contrat et à leur cohérence, puis rend une décision ou oriente vers une revue humaine. Chaque conclusion cite la preuve qui la soutient.

Pour les dossiers importés sur le web, un modèle NLI local mesure la conformité aux clauses et les contradictions entre preuves. L’auditeur Python valide les analyses et l’arbitre Python applique les règles de décision et calcule le montant éligible. Groq reste disponible pour l’extraction de certaines pièces.

## Lancer

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe "Raisonneur contrat/contract_reasoner.py" --download-model
$env:PYTHONPATH="."
.venv/Scripts/python.exe -m uvicorn app.api:app --port 8000
```

Ouvrir <http://127.0.0.1:8000>. `app/api.py` sert l'interface et l'API ; aucune étape de build.

Pour les lecteurs de perception (YOLO, OCR, Groq) :

```powershell
.venv/Scripts/python.exe -m pip install -r requirements-ai.txt
$env:GROQ_API_KEY = "votre-clé"   # jamais écrite dans le dépôt
```

Les lecteurs déterministes peuvent prendre le relais pour l’extraction. Les quatre étapes de raisonnement fonctionnent hors ligne après le téléchargement des modèles. `/api/health` indique les capacités disponibles.

## Résultats

Pipeline déterministe, sans appel de modèle, sur les jeux fournis :

| Jeu | Cas | Décision | Routage | Risque | Citations |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cas publiés | 4 | 100 % | 100 % | 100 % | 100 % |
| Validation | 10 | 100 % | 100 % | 100 % | 100 % |

Latence moyenne : **3,2 ms** par dossier. Les lecteurs IA ajoutent leur propre latence, uniquement lorsque `GROQ_API_KEY` est présente.

| Cas publié | Décision | Routage | Risque | Montant éligible |
| --- | --- | --- | --- | ---: |
| `CLM-SYN-001` | `covered` | `automatic` | bas | 1 550 EUR |
| `CLM-SYN-002` | `undetermined` | `human_review` | inconnu | aucun |
| `CLM-SYN-003` | `undetermined` | `fraud_review` | élevé | aucun |
| `CLM-SYN-004` | `not_covered` | `automatic` | bas | aucun |

Détail par cas : [results/eval-report.md](results/eval-report.md).

## Ce que le système garantit

1. **L'arbitre est aveugle.** Il reçoit un `EvidenceStore`, l'audit, le score de fraude et les clauses, jamais un fichier.
2. **Une citation inventée est rejetée.** Elle est journalisée avec sa raison, l'état passe à `citation_invalid` et la sortie n'est pas publiée.
3. **Une preuve manquante n'est pas une fraude.** Elle donne `undetermined` et un risque `unknown`.

## Limites

- Les jeux fournis sont **synthétiques** : aucun cas de fraude confirmé, donc précision et rappel de la fraude ne sont pas calculés.
- La validation a été écrite par la même équipe que les règles : c'est une régression, pas un banc d'essai indépendant.
- Le lecteur PDF gère les devis texte et scannés ; les mises en page très dégradées restent hors périmètre.
- Sans poids YOLO ni dépendances, le lecteur photo déclare l'image non lue plutôt que d'inventer un dommage.

## Documentation

- [SUBMISSION.md](SUBMISSION.md) — livraison et points d'entrée.
- [HOW_IT_WORKS.md](HOW_IT_WORKS.md) — la chaîne, étape par étape.
- [DECISIONS.md](DECISIONS.md) — choix techniques et raisons.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — architecture détaillée.
- [docs/EVALUATION.md](docs/EVALUATION.md) — protocole de mesure.
- [HOLDOUT_NOTES.md](HOLDOUT_NOTES.md) — ce que la validation a corrigé.

## Tests

```powershell
.venv/Scripts/python.exe -m pytest
```

La suite couvre l'API, les lecteurs, l'extraction, la décision, les citations et l'interface.

## Licence et données

Les fichiers de démonstration sont synthétiques ; ne jamais déposer de données personnelles réelles. Les secrets restent dans un `.env` local et ne sont jamais committés.
