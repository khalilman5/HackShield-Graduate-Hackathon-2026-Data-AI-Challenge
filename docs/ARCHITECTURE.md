# Implémentation et contrôles de décision

## Flux

```mermaid
flowchart TD
  A[Validated form and attachments] --> B[Image detector and PDF extraction/OCR]
  B --> ES[Typed EvidenceStore]
  P[Matching policy record] --> ES
  ES --> R[Shared E5 and BM25 contract retrieval]
  R --> CR[Contract Reasoner]
  R --> FA[Fraud Agent]
  ES --> CR
  ES --> FA
  CR --> AU[Coherence auditor]
  FA --> AU
  AU --> AR[Blind arbiter]
  AR --> G[Deterministic settlement and review guards]
  G --> OUT[Validated merged EvidenceStore]
  OUT --> L[Language-aware PDF letter and report]
```

L'accueil synthétique substitue les étiquettes SVG et le devis texte de
l'organisateur à l'extraction média réelle. Il utilise ensuite les mêmes fonctions
d'analyse. Ses résultats ne doivent pas être présentés comme une précision YOLO ou
OCR.

## Comportement déterministe versus comportement de modèle

Python valide les champs de formulaire, les schémas JSON, les valeurs de statut
autorisées, les références d'identifiant, les dates de police, la correspondance de
police et l'arithmétique monétaire. Les passages de contrat conservent les citations
sources et les références de ligne ; le RAG vérifie les décalages dans le texte
source et le CR vérifie le hash du document indexé. Les embeddings E5 plus BM25 et
la fusion de rangs réciproque sélectionnent les passages. Groq fournit le
raisonnement de couverture, les signaux de fraude, les constats de cohérence,
l'arbitrage et la prose de la lettre. Les sorties de modèle sont probabilistes,
même à température zéro.

L'arbitre reçoit des faits ES structurés et des analyses préalables. Il n'a aucun
outil pour ouvrir des pièces jointes, et son contexte supprime les chemins sources
des preuves. Un test unitaire vérifie cette frontière d'aveuglement. Il reçoit bien
les faits textuels du sinistre déjà extraits dans l'ES ; l'aveuglement ne signifie
pas ignorer le sinistre.

## Contrats et citations

Le cœur persisté suit `EvidenceStore/evidence-store.schema.json`, copié du contrat
de l'organisateur. Les extensions contiennent `contract_reasoning` et
`final_decision`. FA est fusionné dans `fraud` ; l'auditeur dans `consistency`. Des
vues de compatibilité privées prennent en charge les fonctions d'agent existantes
sans modifier le schéma persisté. Les `evidence_ids` référencent des observations ;
les `clause_ids` référencent des passages de contrat canoniques. Les identifiants
C-01 à C-05 d'origine sont exposés dans la liste finale `required_citations`.

Les validateurs rejettent les preuves/clauses inconnues et les statuts invalides.
L'existence d'une citation est vérifiée automatiquement ; savoir si un passage
soutient réellement une conclusion nécessite encore une évaluation sémantique.
L'existence seule n'est pas la justesse.

## Comportement de revue et d'échec

Les pièces jointes manquantes ou illisibles sont enregistrées comme
`processing_errors`. Si une analyse échoue, le pipeline préserve les étapes
terminées et enregistre un repli déterministe vers la revue humaine marqué
`pipeline_status: failed_requires_human_review`. Il lève l'erreur et ne génère pas
de lettre de succès. L'évaluation conserve cette erreur et l'ES partiel, plutôt que
de le compter comme une décision réussie. Les erreurs survenant avant toute preuve
utilisable sont rejetées explicitement.

Les constats non résolus du CR, de la FA ou de l'auditeur empêchent les décisions
automatiques. Un score de fraude élevé n'est pas une preuve de fraude et ne peut à
lui seul justifier un rejet. Une suspicion étayée oriente vers une investigation.
Le rejet exige l'exclusion étayée du CR.

Avant qu'une approbation ne soit enregistrée, les contrôles de règlement exigent une
police correspondante unique, des dates en vigueur, une couverture collision, un
devis de réparation cohérent avec le formulaire, une franchise non négative et C-05
cité. Les montants utilisent une arithmétique décimale :
`max(0, repair_amount_eur - deductible_eur)`. Des entrées manquantes ou
contradictoires forcent la revue. Cette implémentation du règlement prend
intentionnellement en charge le produit collision fourni ; d'autres produits
exigent des règles explicites supplémentaires.

## Limites opérationnelles

La page web d'accueil valide les soumissions ; le traitement complet est
actuellement une CLI. La revue humaine est une recommandation, pas un portail de
gestion de dossiers doté en personnel. Aucun paiement ni aucune notification n'est
exécuté. Les étapes s'exécutent séquentiellement ; l'exécution parallèle, une file
de tâches persistante et un verrouillage distribué ne sont pas implémentés. Le
quota Groq peut interrompre une exécution ; `GROQ_REQUEST_INTERVAL_SECONDS` permet
de cadencer les requêtes séquentielles. L'exécuteur d'évaluation fournit une reprise
explicite pour les fixtures locales inchangées.

La confiance est l'évaluation évidentielle non calibrée du CR, étiquetée comme
telle dans la sortie finale. Les scores de fraude sont aussi non calibrés. Ni l'un
ni l'autre n'est une probabilité de paiement ou de fraude. Une confiance d'agent
source à zéro peut signifier « non scoré » ; voir ses `confidence_details`, et non
une probabilité inférée que la preuve soit fausse.
