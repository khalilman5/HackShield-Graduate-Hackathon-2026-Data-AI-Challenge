# Script de présentation et de démonstration en sept minutes

## 0:00–0:45 — Problème et périmètre

« Un sinistre contient des déclarations, des preuves de dommage et des conditions de
police. VeriClaim les transforme en une recommandation traçable. Notre prototype
couvre les entrées image et PDF, la récupération de contrat, la revue de fraude et
un rapport dans la langue du demandeur. Il recommande une décision ; il n'exécute
pas de paiement. »

## 0:45–1:45 — Montrer l'entrée et les preuves

Ouvrir `data/synthetic-dataset/claims.json` sur CLM-SYN-001, sa police correspondante
et le devis. Expliquer que la fixture SVG étiquetée n'est pas un vrai test de
vision. Pour le détecteur réel, montrer un exemple de photo synthétique/licenciée
vérifié séparément et sa confiance/boîte de détection si disponible.

```powershell
python app/orchestrator.py --synthetic --claim-id CLM-SYN-001
```

Ouvrir `EvidenceStore/EvidenceStore.json`. Montrer les types de source, les
identifiants de preuve uniques, les énoncés et les attributs de source. Expliquer
que la confiance de source peut être non scorée.

## 1:45–2:45 — Expliquer la récupération et les conclusions des spécialistes

Montrer le schéma d'architecture. E5 plus BM25 récupèrent les passages de police une
seule fois pour CR et FA. Ouvrir C-01 et C-05 dans le contrat Markdown et faire
correspondre le texte cité et les références de ligne. Montrer le statut de
couverture du CR et les signaux expliqués de la FA. Expliquer qu'un document
manquant est une incertitude, pas un constat positif de fraude.

## 2:45–3:45 — Auditeur, arbitre et règlement

Montrer l'audit et la recommandation finale. L'arbitre ne voit que les faits ES, pas
les pièces jointes brutes. Démontrer qu'un identifiant de preuve cité se résout en
une observation réelle. Montrer le règlement : 1850 EUR de montant de réparation
moins 300 EUR de franchise de police égale 1550 EUR, si le résultat en direct est
approuvé. S'il demande une revue, expliquer la raison enregistrée ; ne pas présenter
l'étiquette attendue comme la sortie réelle. Ouvrir `output/pdf/lettre_de_sortie.pdf`
après une génération réussie.

## 3:45–4:45 — Cas dégradés et suspects

```powershell
python app/orchestrator.py --synthetic --claim-id CLM-SYN-002
python app/orchestrator.py --synthetic --claim-id CLM-SYN-003
```

Expliquer respectivement la preuve de réparation manquante et les contradictions de
date/montant. Utiliser les artefacts d'évaluation enregistrés quand le quota empêche
un appel en direct et préciser qu'il s'agit de sorties enregistrées. Montrer le test
de pièce jointe retirée et son erreur préservée. Un échec d'API/schéma doit rester
visible et bloquer le règlement automatique.

## 4:45–5:45 — Mesures

Ouvrir `results/evaluation.json` et `docs/RESULTS.md` lorsqu'ils sont générés.
Rapporter les décomptes de complétion réels avant la précision. Montrer les écarts
par cas, les temps, les tokens et les estimations de coût. Distinguer les 107
contrôles de régression locaux de la précision du modèle en direct. Ces cas publics
sont des données de développement, pas un banc de référence tenu à l'écart.

## 5:45–7:00 — Limites, provenance et questions

Énoncer la dépendance au quota, les scores non calibrés, le traitement séquentiel,
les règles de règlement collision limitées et l'absence d'un portail de revue
opérationnel. Citer les fixtures de l'organisateur, le modèle E5 et la source du
checkpoint ; divulguer toute licence de checkpoint non vérifiée. Expliquer la
prochaine étape d'évaluation : des cas tenus à l'écart annotés indépendamment et une
revue du soutien sémantique des citations.

Préparer les réponses : Qu'est-ce qui est déterministe ? Quels faits manquants
forcent une revue ? Comment une référence inventée est-elle rejetée ? Que signifie
un score de fraude ? Qu'a-t-on mesuré et que reste-t-il non mesuré ?

Avant la présentation, configurer `.env`, télécharger le modèle RAG, vérifier les
polices et le quota d'API, et garder les artefacts enregistrés disponibles. Ne jamais
afficher la clé d'API à l'écran.
