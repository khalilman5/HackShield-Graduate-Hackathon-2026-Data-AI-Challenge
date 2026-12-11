# Comment VeriClaim fonctionne, étape par étape

Écrit pour un lecteur qui n'a pas vu le code. Chaque chiffre ci-dessous provient
d'une exécution réelle, pas de la mémoire. Pour le reproduire :

```powershell
cd C:\Users\zines\projects\HackShield
$env:PYTHONPATH="."
.venv/Scripts/python.exe scripts/trace.py CLM-SYN-003
```

## La version en une phrase

Il n'y a **aucun modèle d'IA**. C'est un programme Python fixe qui lit des fichiers
par correspondance de motifs, compare les nombres qu'il trouve et suit un arbre de
décision dont les règles sont écrites à la main et imprimées dans la sortie.

C'est un choix délibéré, pas un raccourci. Voici pourquoi, et ce que cela coûte.

## Pourquoi aucun modèle

| Question d'un juge | Ce qu'un modèle nous donnerait | Ce que nous avons |
| --- | --- | --- |
| Pouvez-vous reproduire le résultat ? | non, la sortie varie avec la température | oui, même entrée, même sortie, toujours |
| Pourquoi cette décision ? | « le modèle a décidé » | une raison imprimée à chaque étape |
| Combien coûte un e-mail ? | une facture de tokens et une clé d'API | 0 EUR, aucune clé, aucun réseau |
| Peut-il tourner hors ligne sur l'ordinateur du lieu ? | nécessite Internet | oui |
| Un auditeur peut-il vérifier une citation ? | difficile, le texte est généré | oui, les identifiants sont recherchés dans le store |

Le compromis : un vrai LLM lirait bien mieux que la correspondance de motifs des
e-mails français mal formés et des PDF scannés. C'est la limite honnête, et c'est
la première chose à ajouter après le hackathon.

## Ce que « agent » signifie ici

Pas un bot séparé, pas une session de chat. Chaque agent est un petit fichier avec
un seul travail qui lit certains fichiers et renvoie des lignes de preuve. Le
coordinateur est du code qui les appelle dans un ordre fixe. `ARCHITECTURE.md`
exige exactement cela : le plan ne doit pas être choisi par un modèle.

```text
coordinator (orchestrator.py)
   |
   +-- form    reads claim.json fields
   +-- text    reads .txt / .md repair documents
   +-- audio   reads a supplied transcript
   |
   +-- pdf     (placeholder, hands bytes to the text parsers)
   +-- image   (placeholder, reads text inside SVGs)
```

## Une exécution réelle, étape par étape : CLM-SYN-003

C'est le cas de fraude. Il déclare 9800 EUR alors que le devis de réparation
indique 1850 EUR, et le devis est daté avant le sinistre.

### Étape 0, lire le dossier

```
claim_id        : CLM-SYN-003
incident date   : 2026-11-25
incident type   : collision
declared amount : 9800.0 EUR
attachments     : damage-left-side.svg, repair-estimate.txt
```

### Étape 1, résoudre la police

```
policy_id    : POL-SYN-AUTO-003
coverage     : ['collision_damage']
deductible   : 750.0 EUR
valid        : 2026-06-01 to 2026-12-31
```

### Étape 2, valider

Les fichiers existent, les types sont pris en charge, une police est trouvée.
Résultat `ok = True`. Si un fichier manquait, l'exécution s'arrêterait ici avec
`invalid_input` et ne devinerait jamais.

### Étape 3, les spécialistes lisent leurs propres fichiers

```
form agent   -> 5 rows
text agent   -> 3 rows   (amount, date, zone)
pdf agent    -> 0 rows   (no .pdf in this dossier)
image agent  -> 1 row    (left side damage)
```

### Étape 4, l'EvidenceStore

Neuf lignes, chacune avec un identifiant, un type de source et une confiance.
Exemple :

```
ev-pdf-estimate-amount   pdf   conf=0.99
    Le devis de reparation indique un montant de 1850 EUR TTC.
```

### Étape 5, l'auditeur de cohérence

Il compare les lignes stockées entre elles, jamais les fichiers bruts :

- **écart de montant :** le montant déclaré 9800 vaut 5,3 fois le devis 1850
- **date impossible :** le devis est daté 7 jours avant le sinistre

Le statut devient `inconsistent`.

### Étape 6, le raisonneur de contrat

Une correspondance de mots simple sur le texte de la police, une clause par fait
observé, et la raison est imprimée :

```
topic: collision_damage     because: the declared incident is a collision
topic: contradiction        because: the dossier contains a material contradiction
topic: deductible           because: a potentially covered claim carries a deductible

C-04  score=0.86  terms=declared, date, repair, estimate, fraud, review
C-01  score=0.59  terms=collision, damage, covered, declared, event
```

### Étape 7, l'agrégateur de fraude

```
+0.35  amount_mismatch
+0.30  estimate_predates_incident
score : 0.65   level : high
note  : a fraud score is a risk signal, not proof of fraud
```

Deux poids s'additionnent, c'est là tout le « modèle » : un tableau de nombres,
imprimé.

### Étape 8, l'arbitre aveugle

Il reçoit le store, l'audit, le résultat de fraude et la liste des clauses. Aucun
chemin de fichier, aucun dossier. Résultat :

```
decision        : undetermined
route           : fraud_review
eligible amount : none
confidence      : 0.90
```

### Étape 9, le validateur de citations

Chaque identifiant cité est recherché. Tous les cinq existent dans le store, donc
tous sont acceptés. Si l'un n'existait pas, la réponse serait rejetée et orientée
vers un humain.

### Étape 10, la sortie

Le JSON dans `results/example-decision.json`, avec décision, route, score de
fraude, signaux, montant éligible, citations et confiance.

## L'arbre de décision, en entier

```text
mechanical failure declared?          -> not_covered, cite C-02
incident outside the policy window?   -> not_covered, cite C-01
policy has no collision coverage?     -> not_covered, cite C-01
fraud score high or contradictions?   -> undetermined, fraud_review
an evidence gap?                      -> undetermined, human_review
estimate available and covered?       -> covered, estimate minus deductible
anything else                         -> undetermined, human_review
```

Sept branches, dans cet ordre. C'est tout le cerveau.

## À propos des agents image et PDF

Ils existent, mais ce sont des placeholders au sens qui vous importe.

| Agent | Ce qu'il fait vraiment maintenant | Qui le possède |
| --- | --- | --- |
| `image.py` | lit le texte visible dans les dessins SVG synthétiques. Refuse les PNG et JPEG avec `image_not_supported` | votre partenaire |
| `document.py` | lit uniquement les fichiers `.pdf`, rien d'autre | votre partenaire |

Concrètement : **le devis de votre sinistre typique est un fichier `.txt`, donc
c'est mon `text.py` qui produit les vrais nombres dans chaque cas noté.** L'agent
PDF reçoit une liste vide dans les quatre cas étiquetés. L'agent image lit un SVG
par cas pour que nous ayons une troisième modalité, mais il ne fait ni vision, ni
pixels, ni modèle.

Donc la réponse à « les avez-vous intégrés » : pas de vision, pas d'analyse PDF
réelle. Les deux fichiers sont laissés à votre partenaire pour les rendre réels, et
rien dans ma couche de décision ne dépend de la façon dont il s'y prend, tant qu'il
émet les mêmes identifiants de preuve :

- `ev-pdf-estimate-amount` avec `amount_eur`
- `ev-pdf-estimate-date` avec `estimate_date`
- `ev-pdf-estimate-zone` avec `zone`
- `ev-image-<slug>-damage` avec `zone` et `finding`

Ce contrat se trouve dans `app/agents/text.py` sous le nom `build_evidences`, pour
que votre partenaire puisse l'appeler au lieu de réécrire les regex.

## Ce que je changerais avec plus de temps

1. Brancher un vrai LLM pour l'agent texte uniquement, avec la même sortie de
   preuve, et le comparer au lecteur de motifs sur les dix cas tenus à l'écart.
   C'est une amélioration mesurable et défendable.
2. Laisser votre partenaire remplacer l'agent image et le mesurer sur de vraies
   photos.
3. Déplacer les poids de fraude hors du code vers un tableau versionné, pour qu'un
   réviseur puisse discuter les seuils sans modifier Python.
