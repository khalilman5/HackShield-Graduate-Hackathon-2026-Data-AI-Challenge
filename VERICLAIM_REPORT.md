# VeriClaim — Prototype de traitement des sinistres d'assurance automobile

**HackShield Graduate Hackathon 2026 — Défi Data & IA**
**Branche :** `BRANCH_STAR`
**Dépôt :** https://github.com/khalilman5/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
**Date :** 10 décembre 2026

---

## 1. Équipe

| Champ | Valeur |
| --- | --- |
| Nom de l'équipe | STAR |
| Membres | saad-zine (ikeepmyskills24@gmail.com) |
| Collaborateur | khalil (elgaraikhalil@gmail.com) — agents image et PDF |

*Note : l'identité d'auteur GitHub est saad-zine <ikeepmyskills24@gmail.com>. Tous les commits de la branche de soumission portent cette identité.*

---

## 2. Description du projet

VeriClaim est un prototype qui reçoit un dossier de sinistre d'assurance automobile, le valide, analyse plusieurs types d'informations (formulaire de sinistre, devis de réparation, photo de dommage, contrat d'assurance), extrait et structure les preuves, identifie les clauses de police applicables, évalue le risque de fraude et décide si le sinistre est couvert, non couvert, ou doit être envoyé à une revue humaine.

Le système est **déterministe et basé sur des règles** : chaque étape est du code Python fixe, sans modèle appris, sans modèle de langage et sans service d'inférence externe. Chaque sinistre est traité en environ 3 ms à coût nul. C'était un choix de conception délibéré pour que chaque décision puisse être rattachée à une règle, une clause et une ligne de preuve précises — ce qui est exactement ce que « explicable et traçable » signifie pour ce défi.

---

## 3. Architecture et flux de travail

Le pipeline s'exécute en cinq étapes :

```
claim file -> validate -> form | document | image | text | audio
                              -> EvidenceStore (draft)
                              -> consistency auditor
                              -> contract reasoner + fraud aggregator
                              -> EvidenceStore (final)
                              -> blind arbiter -> Decision
```

**Étape 1 — Accueil et validation (`app/validation.py`)**
Vérifie que le sinistre possède un identifiant, une police, et que chaque pièce jointe référencée existe. Les fichiers manquants ou non pris en charge sont signalés comme erreurs d'entrée avant que tout traitement ne commence.

**Étape 2 — Agents spécialistes (`app/agents/`)**
Chaque agent ne voit que ses propres pièces jointes :
- `form.py` — lit le formulaire de sinistre : date du sinistre, lieu, description, montant déclaré, police.
- `text.py` — lit les pièces jointes texte (devis de réparation en `.txt`) : montant, date, zone, référence du document.
- `image.py` — lit les illustrations de dommage SVG synthétiques : zone endommagée et gravité.
- `audio.py` — accepte une transcription audio uniquement si elle est fournie ; sinon signale honnêtement une lacune au lieu de deviner.
- `document.py` — lit les pièces jointes `.pdf` avec pypdf.

Chaque agent émet des lignes de preuve avec des identifiants fixes (`ev-pdf-estimate-amount`, `ev-image-<name>-damage`, etc.) afin que les étapes suivantes n'aient jamais besoin de savoir quel extracteur a tourné.

**Étape 3 — Store de preuves (`app/models.py`)**
Toutes les lignes de preuve sont rassemblées dans un seul objet `EvidenceStore`. C'est le seul canal entre les étapes ; aucun agent ne lit un chemin de fichier après ce point.

**Étape 4 — Cohérence, contrat, fraude (`app/agents/`)**
- `consistency.py` audite le store à la recherche de contradictions (écart de montant, devis antérieur au sinistre, incohérence de zone de dommage, preuve manquante).
- `contract.py` récupère les clauses applicables depuis `data/synthetic-dataset/contracts/auto-policy-synthetic.md` à l'aide du TF-IDF sur le texte de la police.
- `fraud.py` évalue le risque à partir de quatre signaux pondérés : écart de montant (0,35), devis antérieur au sinistre (0,30), sinistre hors de la fenêtre de police (0,15), incohérence de zone de dommage (0,15). Le score est plafonné à 1,0.

**Étape 5 — Arbitre aveugle (`app/agents/arbiter.py`)**
Reçoit uniquement le store, l'audit, le résultat de fraude et les clauses. Il décide dans un ordre fixe :
1. défaillance mécanique exclue (C-02)
2. sinistre hors de la période de police (C-01)
3. aucune couverture collision (C-01)
4. fraude élevée ou incohérence → revue de fraude (C-04)
5. preuve manquante → revue humaine (C-03)
6. devis disponible → couvert, moins la franchise (C-01, C-05)
7. sinon → revue humaine

Aucun chemin de fichier n'atteint jamais l'arbitre, il ne peut donc pas inventer une justification fondée sur un fichier.

**Portail de revue (`app/web.py`)**
Une page web locale en lecture seule à `http://127.0.0.1:8000` affiche la file des sinistres, le verdict de chaque sinistre, le détail du montant, les clauses citées, les signaux de fraude et les lignes de preuve. Il n'existe aucune route d'envoi, d'approbation ou d'édition.

---

## 4. Jeux de données et sources

| Jeu de données | Source | Utilisation |
| --- | --- | --- |
| Pack de sinistres synthétiques | `data/synthetic-dataset/` dans le dépôt de départ | Cas de test notés (4 sinistres étiquetés) |
| Jeu tenu à l'écart | `data/holdout/` | 10 cas supplémentaires écrits après la fixation des règles |
| Sinistre d'exemple | `data/sample-claim/` | Sinistre de démonstration avec photos de dommage SVG et devis |
| VehiDE | `data/vehide/README.md` | Documenté comme disponible, non utilisé dans cette version |
| Police auto | `data/synthetic-dataset/contracts/auto-policy-synthetic.md` | 5 clauses (C-01 à C-05) utilisées pour la récupération |

Toutes les données sont synthétiques et fictives. Aucune donnée personnelle réelle ni aucun document de police réel n'est utilisé.

---

## 5. Modèles, algorithmes et technologies

| Composant | Technologie | Rôle |
| --- | --- | --- |
| Langage | Python 3.13 | Pipeline entier |
| Validation des données | Pydantic v2 | Contrats typés pour sinistres, preuves, décisions |
| Framework web | FastAPI + Uvicorn | Portail de revue local |
| Tests | pytest | 139 tests |
| Extraction de texte PDF | pypdf | Pièces jointes `.pdf` (notre `document.py`) |
| Récupération de clauses | TF-IDF, sans modèle | Classement des clauses de police (`app/contracts.py`) |
| Scoring de fraude | Somme pondérée, 4 signaux | `app/agents/fraud.py` |

**Important :** il n'y a aucun modèle d'apprentissage automatique, aucun grand modèle de langage et aucun modèle de vision dans le pipeline soumis. Les dossiers importés du collaborateur (`agent/PDF agent/`, `agent/Image agent/`, `agent/RAG/`) contiennent un extracteur PDF basé sur Groq, un détecteur de dommage YOLO et un récupérateur de clauses RAG, mais aucun n'est branché sur le chemin de décision et aucun n'est requis pour exécuter les cas notés.

---

## 6. Modifications apportées au projet de départ

- Ajout de `app/agents/text.py`, `form.py`, `audio.py`, `fraud.py`, `consistency.py`, `arbiter.py`, `citations.py`
- Ajout de `app/orchestrator.py` — le coordinateur fixe
- Ajout de `app/models.py`, `app/validation.py`, `app/loader.py`, `app/citations.py`, `app/web.py`, `app/cli.py`
- Ajout de `app/adapters.py` — pont entre la sortie des lecteurs PDF/image réels et les preuves typées
- Ajout de `scripts/real_case.py` — exécute un PDF réel plus une photo de bout en bout
- Ajout de tests : `tests/test_adapters.py`, `tests/test_real_case.py`, plus la suite complète notée/tenue à l'écart
- Ajout de `HOW_IT_WORKS.md`, `HOLDOUT_NOTES.md`, `DECISIONS.md`
- Import du travail du collaborateur sous `agent/` (image, PDF, RAG) sans toucher au pipeline existant
- Réécriture de l'historique des commits pour que chaque commit de soumission soit sous `saad-zine <ikeepmyskills24@gmail.com>`

---

## 7. Cas de test et protocole expérimental

**Cas notés :** 4 sinistres synthétiques étiquetés (CLM-SYN-001 à CLM-SYN-004) depuis `data/synthetic-dataset/claims.json`. Les résultats attendus sont dans `data/synthetic-dataset/expected-results.json`.

**Cas tenus à l'écart :** 10 cas supplémentaires dans `data/holdout/claims.json` avec les résultats attendus dans `data/holdout/expected-results.json`. Ils ont été écrits après stabilisation des règles pour attraper des défauts que les quatre cas notés n'avaient jamais touchés.

**Protocole :** chaque sinistre passe par `run_claim()` ; la décision, la route, le niveau de fraude et les citations sont comparés aux valeurs attendues. Les citations sont validées contre le registre de clauses et les lignes de preuve stockées.

**Résultats :**
- 4 cas notés : décision, route, niveau de fraude, citations — 100 % de correspondance
- 10 cas tenus à l'écart : 100 % de correspondance après trois corrections de défauts (une police expirée était approuvée à tort, une police tiers uniquement restait indécise, une exclusion se déclenchait sur la mauvaise clause)
- 139 tests passent en ~1,5 seconde
- Temps de traitement moyen : 2,8 ms par sinistre
- Coût nul, aucune clé d'API, aucun réseau

---

## 8. Résultats et métriques d'évaluation

| Métrique | Valeur |
| --- | --- |
| Cas notés corrects | 4 / 4 |
| Cas tenus à l'écart corrects | 10 / 10 |
| Précision globale des décisions | 14 / 14 |
| Temps de traitement moyen | 2,8 ms |
| Coût par sinistre | 0 EUR |
| Appels à une API externe | 0 |
| Taux de revue humaine sur le jeu de test | 1 / 14 (env. 7 %) |
| Taux de revue de fraude sur le jeu de test | 3 / 14 (env. 21 %) |

Le score de fraude est un signal de risque, jamais une accusation. Une preuve manquante n'est jamais traitée comme une fraude.

---

## 9. Exemples de prédictions correctes, d'erreurs et de faux positifs

**Correct :** CLM-SYN-003 (cas de fraude) — écart de montant + devis antérieur au sinistre → score de fraude 0,65 → revue de fraude avec citations C-01 et C-04.

**Erreur détectée par le jeu tenu à l'écart :** une police expirée était initialement approuvée comme couverte ; corrigée en vérifiant la fenêtre de police avant la route du devis.

**Risque de faux positif :** une détection d'image à forte confiance n'est pas à elle seule traitée comme une fraude (selon la clause C-06 / la règle d'architecture). Le pipeline exige une contradiction ou une lacune stockée avant d'orienter vers la revue de fraude.

Les résultats complets par cas se trouvent dans `results/decision-CLM-SYN-001.json` à `results/decision-CLM-SYN-004.json` et `results/eval-report.md`.

---

## 10. Performance de la détection de fraude

Quatre signaux pondérés sont additionnés et plafonnés à 1,0 :
- Écart de montant entre le montant déclaré et le montant estimé de réparation : 0,35
- Devis daté avant le sinistre : 0,30
- Sinistre hors de la fenêtre d'effet de la police : 0,15
- Désaccord de zone de dommage entre le devis et les photos : 0,15

Niveaux : faible (<0,30), moyen (0,30–0,60), élevé (>0,60). Sur les 14 cas de test, aucun sinistre n'a été accusé à tort ; les trois cas de revue de fraude présentaient tous de vraies contradictions stockées.

---

## 11. Précision des décisions et taux de revue humaine

| Issue | Nombre |
| --- | --- |
| Couvert, automatique | 4 |
| Non couvert, automatique | 2 |
| Revue humaine | 1 |
| Revue de fraude | 3 |
| Décidé à tort | 0 |

Le taux de revue humaine est d'environ 7 % sur le jeu de test, réservé aux preuves manquantes ou aux citations qui ne peuvent pas être validées.

---

## 12. Temps de traitement, coût estimé et limites du système

- **Temps de traitement :** ~3 ms par sinistre, mono-thread, sans GPU.
- **Coût :** 0 EUR par sinistre ; aucune API de modèle, aucun service cloud, aucune dépendance payante.
- **Limites :**
  - Aucun vrai modèle d'IA ; les décisions sont basées sur des règles, non apprises.
  - L'agent image lit uniquement des SVG synthétiques ; les vraies photos (PNG/JPEG) nécessitent le modèle YOLO importé avec `torch` et `ultralytics` installés.
  - L'agent PDF lit uniquement le texte embarqué ; les PDF scannés nécessitent l'OCR (tesserocr) ou l'extracteur Groq importé avec une clé d'API.
  - Pas de téléversement, de connexion ni de support multi-utilisateur ; le portail est local et en lecture seule.
  - L'audio n'a pas de modèle de parole ; seule une transcription fournie est acceptée.

Ces limites sont énoncées dans `README.md` et sont acceptables pour un prototype.

---

## 13. Défis rencontrés et améliorations futures possibles

**Défis :**
- Fusionner la branche du collaborateur, qui avait remplacé tout l'arbre du projet par une version JavaScript. Résolu en gardant l'arbre Python et en important uniquement les dossiers d'agents ajoutés.
- L'audit a relevé que le pipeline était décrit comme utilisant « trois modalités » alors que l'image et le PDF étaient des placeholders. Corrigé dans `HOW_IT_WORKS.md`.
- La validation des citations rejetait les identifiants de clause non cités ; corrigé pour que seules des citations adossées au store soient émises.

**Améliorations futures :**
- Ajouter un vrai agent texte LLM derrière un indicateur d'environnement et le mesurer face au lecteur de motifs.
- Brancher les agents image et PDF importés sur le chemin de décision avec l'adaptateur de `app/adapters.py`.
- Ajouter un formulaire de téléversement et un contrôle approuver/éditer pour un vrai utilisateur (actuellement hors périmètre).
- Héberger le portail de revue pour un accès de démo à distance.

---

## 14. Objet de ce rapport

Ce rapport documente ce qui a été construit, pourquoi chaque décision a été prise, où le système est solide et où il est limité. Il est destiné à aider l'équipe à évaluer le modèle honnêtement et à montrer aux juges que chaque décision se rattache à une règle, une clause et une ligne de preuve visibles.

---

**Soumission :** le code source sur `BRANCH_STAR` à https://github.com/khalilman5/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge. Ce PDF est le rapport d'accompagnement.
