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

Aucune cle API, aucun compte et aucun acces reseau ne sont necessaires. La chaine
est entierement locale et deterministe.

## Executer

```powershell
# les quatre cas notes
.venv/Scripts/python.exe scripts/run_cases.py

# un dossier, avec sortie EvidenceStore et decision
.venv/Scripts/python.exe -m app.cli data/synthetic-dataset/claims.json --claim-id CLM-SYN-001 `
    --out results/example-evidence-store.json --decision results/example-decision.json

# metriques sur les cas notes et sur les cas de validation
.venv/Scripts/python.exe scripts/evaluate.py

# portail de revue local, sur http://127.0.0.1:8000
.venv/Scripts/python.exe -m uvicorn app.web:app --port 8000

# tests
.venv/Scripts/python.exe -m pytest
```

## Resultats

| Jeu | Cas | Decision | Routage | Risque fraude | Montant | Citations valides |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cas notes | 4 | 100% | 100% | 100% | n/a | 100% |
| Validation | 10 | 100% | 100% | 100% | 100% | 100% |

![Portail de revue](results/screenshot-claim-001.png)

Le portail affiche le verdict, la route, le montant eligible, chaque clause citee
avec la raison de sa recuperation, chaque signal de fraude avec son poids, et
toutes les lignes de l'EvidenceStore avec leur identifiant. Il est en lecture
seule : aucun envoi de lettre, aucune ecriture de decision.

| Cas note | Decision | Routage | Risque | Montant eligible |
| --- | --- | --- | --- | ---: |
| `CLM-SYN-001` | `covered` | `automatic` | bas | 1550 EUR |
| `CLM-SYN-002` | `undetermined` | `human_review` | inconnu | aucun |
| `CLM-SYN-003` | `undetermined` | `fraud_review` | eleve | aucun |
| `CLM-SYN-004` | `not_covered` | `automatic` | bas | aucun |

Latence moyenne : **2 a 3 ms** par dossier. Cout : **0 EUR**, aucun appel a un
modele d'inference.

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
| PDF | `app/agents/document.py` | collaborateur |
| Image | `app/agents/image.py` | collaborateur |
| Contrat | `app/agents/contract.py` | equipe STAR |
| Fraude | `app/agents/fraud.py` | equipe STAR |
| Coherence | `app/agents/consistency.py` | equipe STAR |
| Arbitre | `app/agents/arbiter.py` | equipe STAR |

L'agent PDF importe les parseurs de `text.py`, ce qui garde une seule source pour
les expressions regulieres du devis. Les deux lecteurs produisent les memes
`evidence_id`, donc l'auditeur et l'arbitre ne savent pas lequel a ecrit la preuve.

## Limites assumees

- **Images** : l'agent image lit le texte des SVG synthetiques. Il ne lit pas de
  photos raster. Un modele de vision est un bonus mesure, pas une dependance.
- **PDF** : seuls les devis texte sont lus. Aucun OCR, donc aucun scan.
- **Audio** : aucun modele de transcription n'est inclus. L'agent accepte un
  transcript fourni et refuse d'inventer. Voir `audio.transcribe`.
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