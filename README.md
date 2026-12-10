# VeriClaim Hackathon

VeriClaim est un prototype de tri et d'arbitrage de sinistres d'assurance. Le systeme recoit un dossier de sinistre automobile et produit une decision traceable, un score de risque de fraude et un projet de lettre.

Ce depot est le kit de depart des equipes. Il contient le sujet, le perimetre recommande, les contrats d'echange, un dossier de demonstration et la grille d'evaluation.

---

# Notre livraison : equipe STAR

Branche de rendu : **`BRANCH_STAR`**, sur le fork `khalilman5/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge`.

## Installation

```powershell
git clone https://github.com/khalilman5/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git
cd HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
git checkout BRANCH_STAR
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
$env:PYTHONPATH="."
```

L'interface et le pipeline tournent en local. Les lecteurs IA sont optionnels : sans
`torch`/`ultralytics`, sans Tesseract ou sans `GROQ_API_KEY`, les lecteurs
déterministes prennent le relais et l'interface signale la capacité désactivée.
Le coeur de décision (orchestrateur, EvidenceStore, arbitre) reste entièrement
déterministe et ne dépend d'aucun modèle.

## Executer

```powershell
# les quatre cas notes
.venv/Scripts/python.exe scripts/run_cases.py

# un dossier, avec sortie EvidenceStore et decision
.venv/Scripts/python.exe -m app.cli data/synthetic-dataset/claims.json --claim-id CLM-SYN-001 `
    --out results/example-evidence-store.json --decision results/example-decision.json

# metriques sur les cas notes et sur les cas de validation
.venv/Scripts/python.exe scripts/evaluate.py

# interface + API, sur http://127.0.0.1:8000
.venv/Scripts/python.exe -m uvicorn app.api:app --port 8000

# tests
.venv/Scripts/python.exe -m pytest
```

Les lecteurs IA s'activent quand leurs dépendances sont présentes. Pour le
lecteur PDF/audio Groq, exporter la clé dans le processus courant :

```powershell
$env:GROQ_API_KEY = "votre-cle"
.venv/Scripts/python.exe -m uvicorn app.api:app --port 8000
```

Ne jamais écrire la clé dans le dépôt. `GET /api/health` indique en direct quels
lecteurs sont disponibles, et l'interface reprend ce diagnostic dans la barre
latérale.

## Interface

`app/api.py` sert une application unique, sans étape de build front-end :

- **Intake** : dépôt de photos, PDF, texte et audio, formulaire de sinistre,
  détails de police, puis exécution du pipeline complet.
- **Cases** : les quatre cas publiés par les organisateurs, avec le résultat
  attendu, le résultat réel et les citations requises ; le jeu de validation est
  replié en second plan.
- **Decision** : verdict, route, montant éligible, preuves groupées par source,
  citations acceptées, signaux de fraude, lecteurs utilisés et export JSON de
  l'EvidenceStore.

L'interface est monochrome, en thème clair ou sombre, avec une navigation en
dynamic island. Les fichiers acceptés sont PDF, TXT, MD, SVG, PNG, JPG, JPEG,
WEBP, WAV, MP3, M4A et OGG (20 Mo par fichier, 60 Mo au total).

### Lecteurs IA optionnels

Le socle ne dépend que de `requirements.txt`. Pour activer tous les lecteurs de
la démo :

```powershell
.venv/Scripts/python.exe -m pip install -r requirements-ai.txt
```

| Capacité | Dépendances | Repli |
| --- | --- | --- |
| Vision YOLO | `torch`, `ultralytics`, poids `agent/Image agent/.../claimlens_best.pt` | SVG lu par texte, photo signalée non lue |
| OCR | `tesserocr` + binaire Tesseract + `tessdata` | couche texte uniquement |
| PDF Groq | `GROQ_API_KEY`, `groq`, `pdfplumber` | lecteur de règles |
| Audio Groq | `GROQ_API_KEY`, `groq` | transcript sidecar |
| Clauses e5 | `transformers` + modèle et index locaux | récupération par mots-clés |

Un lecteur indisponible n'est jamais silencieux : `/api/health` donne la raison
exacte, et l'interface affiche `ready` ou `off` pour chaque capacité.

## Resultats

| Jeu | Cas | Decision | Routage | Risque fraude | Montant | Citations valides |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cas notes | 4 | 100% | 100% | 100% | n/a | 100% |
| Validation | 10 | 100% | 100% | 100% | 100% | 100% |

![Portail de revue](results/screenshot-claim-001.png)

L'interface présente le verdict, la route, le montant éligible, chaque clause citée
avec la raison de sa récupération, chaque signal de fraude avec son poids, et
toutes les lignes de l'EvidenceStore avec leur identifiant. La couche de décision
reste en lecture seule : aucun envoi de lettre, aucune écriture de décision. Les
lecteurs peuvent proposer des faits, mais seuls la validation, l'arbitre et les
citations décident.

| Cas note | Decision | Routage | Risque | Montant eligible |
| --- | --- | --- | --- | ---: |
| `CLM-SYN-001` | `covered` | `automatic` | bas | 1550 EUR |
| `CLM-SYN-002` | `undetermined` | `human_review` | inconnu | aucun |
| `CLM-SYN-003` | `undetermined` | `fraud_review` | eleve | aucun |
| `CLM-SYN-004` | `not_covered` | `automatic` | bas | aucun |

Latence de la chaîne déterministe : **quelques millisecondes** par dossier fourni.
Les lecteurs IA ajoutent leur propre latence (chargement YOLO au premier appel,
OCR des pages scannées, appel Groq pour un PDF ou un audio). Coût : **0 EUR** sans
clé Groq ; avec Groq, seuls les appels de perception/extraction sont facturés.

Les details, y compris ce que le jeu de validation a corrige, sont dans
[HOLDOUT_NOTES.md](HOLDOUT_NOTES.md) et [DECISIONS.md](DECISIONS.md).

## Architecture

```mermaid
flowchart TD
    A[Dossier entrant] --> B[Validation et classification]
    B --> C[Orchestrateur deterministe]
    C --> D1[Agent formulaire]
    C --> D2[Agent texte]
    C --> D3[Agent audio]
    C --> D4[Agent PDF]
    C --> D5[Agent image]
    D1 --> E[EvidenceStore]
    D2 --> E
    D3 --> E
    D4 --> E
    D5 --> E
    E --> F[Auditeur de coherence]
    E --> G[Raisonneur contrat]
    E --> H[Agregateur fraude]
    F --> I[Arbitre aveugle]
    G --> I
    H --> I
    I --> J[Decision et routage]
```

Trois regles tenues par construction, pas par discipline :

- **L'arbitre est aveugle.** `arbiter.decide` recoit un `EvidenceStore`, l'audit, le
  score de fraude et les clauses. Il ne recoit aucun chemin et n'ouvre aucun
  fichier. Un test le fait decider avec des pieces brutes inexistantes.
- **Une citation invente e est rejetee.** Elle est enregistree avec sa raison,
  l'etat passe a `citation_invalid`, la sortie n'est pas publiee et la ligne de
  commande sort en code 3.
- **Une preuve manquante n'est pas une fraude.** Elle donne `undetermined` avec
  un niveau de risque `unknown`, jamais un score.

## Agents

| Agent | Fichier | Responsable |
| --- | --- | --- |
| Formulaire | `app/agents/form.py` | equipe STAR |
| Texte | `app/agents/text.py` | equipe STAR |
| Audio | `app/agents/audio.py` | equipe STAR |
| PDF | `app/readers/pdf_reader.py` | collaborateur + equipe STAR |
| Image | `app/readers/image_reader.py` | collaborateur + equipe STAR |
| Contrat | `app/agents/contract.py` | equipe STAR |
| Fraude | `app/agents/fraud.py` | equipe STAR |
| Coherence | `app/agents/consistency.py` | equipe STAR |
| Arbitre | `app/agents/arbiter.py` | equipe STAR |

L'agent PDF importe les parseurs de `text.py`, ce qui garde une seule source pour
les expressions regulieres du devis. Les deux lecteurs produisent les memes
`evidence_id`, donc l'auditeur et l'arbitre ne savent pas lequel a ecrit la preuve.

## Limites assumees

- **Images** : les SVG synthetiques sont lus par leur texte ; les photos raster
  passent par le checkpoint YOLO `claimlens_best.pt`. Si les poids ou les
  dependances manquent, le lecteur le declare au lieu d'inventer un dommage.
- **PDF** : pdfplumber lit la couche texte ; Tesseract lit les pages scannees ;
  Groq peut structurer les faits, mais chaque citation doit citer un extrait
  present dans le document. Sans cle, un lecteur de regles produit les memes
  `evidence_id`.
- **Audio** : Groq whisper transcrit si la cle est presente ; sinon l'agent
  accepte un transcript fourni et refuse d'inventer. Voir `audio.transcribe`.
- **Fraude** : les seuils sont explicites et discutes, pas appris. Aucun cas de
  fraude confirme n'est disponible, donc precision et rappel ne sont pas calcules.
- **Validation** : les dix cas de validation ont ete ecrits par la meme equipe que
  les regles. C'est un jeu de regression, pas un banc d'essai independant.

## Documentation

- [DECISIONS.md](DECISIONS.md) : journal des choix techniques et de leurs raisons.
- [HOLDOUT_NOTES.md](HOLDOUT_NOTES.md) : ce que le jeu de validation a corrige.
- [results/eval-report.md](results/eval-report.md) : metriques detaillees par cas.
- [results/example-decision.json](results/example-decision.json) : sortie minimale demandee.

---

## Demarrage rapide

1. Lire [BRIEF.md](BRIEF.md), puis choisir un niveau d'ambition.
2. Prendre connaissance du contrat [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json).
3. Executer la chaine sur [data/sample-claim](data/sample-claim/).
4. Mesurer le resultat avec [EVALUATION.md](EVALUATION.md).
5. Pour noter les equipes, suivre [EVALUATOR_GUIDE.md](EVALUATOR_GUIDE.md).
6. Completer [SUBMISSION.md](SUBMISSION.md) avant la soutenance.
7. Pour le workflow des branches et les acces directs, suivre [COLLABORATION.md](COLLABORATION.md).
8. Pour les resultats et metriques a fournir, suivre [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md).

## Travail demande aux equipes

Construire un prototype qui transforme un dossier de sinistre automobile en decision exploitable et verifiable.

Le prototype doit au minimum :

- recevoir et valider un dossier de sinistre ;
- analyser au moins deux modalites, par exemple formulaire + image ou formulaire + document ;
- produire des conclusions structurees dans l'EvidenceStore ;
- rechercher les clauses pertinentes du contrat et citer les preuves utilisees ;
- calculer un score de risque de fraude avec des signaux explicables ;
- prendre une decision ou orienter le dossier vers une revue humaine ;
- gerer au moins un fichier manquant, une information contradictoire ou une sortie invalide ;
- fournir une demonstration, des tests et des mesures ;
- documenter les choix techniques, les limites, la latence et le cout estime.

Les equipes peuvent choisir le niveau de base, intermediaire ou avance decrit dans [BRIEF.md](BRIEF.md). Elles doivent privilegier une chaine complete et mesuree plutot qu'une couverture superficielle de toutes les modalites.

## Dataset principal recommande

Le projet recommande **VehiDE** pour l'analyse des dommages automobiles. Il contient environ 13 945 photos haute resolution et plus de 32 000 instances annotees. La page du dataset indique une licence Apache 2.0. Les instructions de telechargement reproductibles sont dans [data/vehide/README.md](data/vehide/README.md).

Les images ne sont pas incluses dans GitHub en raison de leur taille ; chaque equipe les telecharge localement.

Le pack de cas synthetiques inclut aussi des declarations, polices, clauses de contrat et resultats attendus pour tester le flux complet : [data/synthetic-dataset/README.md](data/synthetic-dataset/README.md).



## Principes non negociables

- Les donnees de demonstration sont synthetiques : ne jamais deposer de donnees personnelles reelles.
- L'arbitre ne lit que l'EvidenceStore, jamais les pieces brutes.
- Toute affirmation de decision doit citer un `evidence_id` existant.
- Une sortie invalide doit etre rejetee explicitement et rester observable.
- Les secrets restent dans un fichier `.env` local et ne sont jamais commites.

## Structure

```text
BRIEF.md                 Sujet et objectifs
ARCHITECTURE.md          Architecture cible et flux de demo
DATASETS.md              Donnees autorisees et regles de confidentialite
EVALUATION.md            Mesures et grille de notation
SUBMISSION.md            Checklist de rendu des equipes
EVALUATOR_GUIDE.md       Procedure de notation commune
contracts/               Contrats JSON de l'interface entre agents
data/sample-claim/       Dossier synthetique de demonstration
data/synthetic-dataset/  Cas, polices et contrat synthetiques
data/vehide/             Instructions pour le dataset image principal
```

## Services optionnels

Une implementation locale est acceptable. Les services suivants sont facultatifs : un fournisseur LLM, Supabase pour la persistance et Langfuse pour la tracabilite. Les equipes doivent documenter leurs choix et les limites de leur prototype.

## Licence des donnees

Chaque equipe doit verifier la licence des jeux de donnees externes utilises et l'indiquer dans sa presentation. Le dossier `data/sample-claim` est synthetique et fourni uniquement pour la demonstration.