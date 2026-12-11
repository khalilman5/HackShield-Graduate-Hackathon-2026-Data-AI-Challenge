# Journal des décisions

Entrées courtes pour les choix techniques qui affectent la démo, l'évaluation ou
la soumission.

## D-001 : Données synthétiques d'abord, VehiDE en option

- Date : 2026-12-09
- Décision : construire et évaluer la chaîne obligatoire sur les sinistres
  synthétiques fournis dans le dépôt. Garder l'agent image derrière un petit
  adaptateur. Ajouter une expérience VehiDE sur photos réelles seulement après que
  la couche de décision et le banc d'évaluation passent.
- Pourquoi :
  - les quatre cas notés utilisent `data/sample-claim` et `data/synthetic-dataset` ;
  - le dépôt GitHub ne contient pas les 13 945 images VehiDE, seulement des
    instructions de téléchargement, donc les utiliser implique un téléchargement
    Kaggle de 2,35 Go et une vérification de licence ;
  - le prototype couvre déjà trois modalités : formulaire, document et image ;
  - la grille de notation valorise l'exhaustivité, la traçabilité et la mesure plus
    que la taille du jeu de données ;
  - la démo doit tourner hors ligne sur la machine du lieu, et un modèle de vision
    ajoute des risques de téléchargement, de calcul et de panne.
- Réexamen : après la phase 5, s'il reste du temps, lancer une petite expérience
  VehiDE sur 10 à 20 images avec un détecteur pré-entraîné, la présenter comme un
  bonus avec des limites explicites, et la garder hors du chemin critique.
- Responsable : team-01

## D-002 : Les agents du projet sont des modules de code, pas des bots séparés

- Date : 2026-12-09
- Décision : implémenter les spécialistes formulaire, document, image, contrat,
  fraude, cohérence et arbitre comme des modules Python typés sous un coordinateur
  déterministe unique.
- Pourquoi :
  - `ARCHITECTURE.md` exige que le coordinateur soit du code, pas un LLM ;
  - les modules typés sont faciles à tester, à rejouer et à expliquer pendant la
    soutenance ;
  - des sessions d'assistant séparées ajouteraient une surcharge de passation sans
    rendre le prototype soumis davantage multi-agent.
- Réexamen : seulement si un service ou un compte séparé est réellement nécessaire,
  par exemple un concepteur dédié à la vidéo de démo après stabilisation du
  prototype.
- Responsable : team-01

## D-003 : Le modèle de vision est un bonus, pas une exigence

- Date : 2026-12-09
- Décision : ne pas entraîner de modèle de vision pour la chaîne obligatoire.
  Garder le lecteur SVG pour les quatre cas notés. Ajouter un adaptateur de vision
  pré-entraîné et une petite démo VehiDE mesurée seulement après la phase 5, sauf
  si un organisateur confirme par écrit que l'entraînement est obligatoire.
- Preuves :
  - `README.md` : « analyser au moins deux modalités, par exemple formulaire + image
    ou formulaire + document » (l'image est un exemple, le document est tout aussi
    valable).
  - `README.md` : « privilégier une chaîne complète et mesurée plutôt qu'une
    couverture superficielle de toutes les modalités ».
  - `DATASETS.md` : « Une équipe peut rester entièrement sur les fichiers
    synthétiques du dépôt. »
  - `data/vehide/README.md` : « le prototype fonctionne même sans télécharger
    VehiDE. VehiDE sert ensuite à entraîner, tester ou mesurer l'agent de vision. »
  - `EVALUATOR_GUIDE.md` : les 15 à 20 points multimodaux exigent « plusieurs
    modalités, conflits détectés et comportement documenté », pas un modèle
    entraîné.
  - Fiche projet : « Il est conseillé de réduire l'ampleur des modalités plutôt que
    la rigueur de l'évaluation. »
- Réexamen : si les organisateurs déclarent que l'entraînement est requis, capturer
  la phrase exacte, replanifier le dernier jour et traiter un petit fine-tune comme
  obligatoire. D'ici là, un modèle pré-entraîné sur un échantillon de 10 à 20 images
  est le bonus le plus sûr.
- Responsable : team-01

## D-004 : La récupération de clauses est du TF-IDF sur le texte de la police, une clause par sujet

- Date : 2026-12-09
- Décision : analyser la police markdown en un registre de clauses, convertir les
  faits observés du sinistre en sujets nommés, et garder la clause la plus
  pertinente par sujet. Pas d'embeddings, pas d'appel à un modèle.
- Pourquoi :
  - la raison pour laquelle une clause a été récupérée est une phrase de sujet,
    donc elle peut être imprimée dans le dossier et défendue à voix haute ;
  - un seuil fixe unique dériverait dès que le texte de la police change, donc
    chaque sujet est scoré contre toutes les clauses et seul son propre gagnant est
    conservé ;
  - un classement déterministe rend le banc d'évaluation reproductible en CI ;
  - cela retire une dépendance réseau et une clé d'API du chemin critique.
- Réexamen : comparer un petit modèle d'embedding multilingue à ce classement sur
  le jeu d'évaluation une fois que la couche de décision passe les quatre cas.
- Responsable : team-01

## D-005 : Les citations acceptent les identifiants de clause et de preuve, et les rejets sont journalisés

- Date : 2026-12-09
- Décision : une citation peut nommer une clause de police (`C-01`) ou un
  identifiant de preuve (`ev-form-incident-date`), selon l'exemple de
  `RESULTS_EXPECTATIONS.md`. Une citation de clause n'est acceptée que si le store
  contient une preuve de clause correspondante. Chaque citation rejetée est écrite
  dans le rapport avec une raison et force l'état d'erreur `citation_invalid`, et
  la CLI se termine avec le code 3.
- Pourquoi :
  - `EVALUATOR_GUIDE.md` : « une citation inexistante … doit faire perdre les points
    de traçabilité, même si la décision finale est correcte » ;
  - une suppression silencieuse masquerait exactement l'échec que les juges
    testent.
- Responsable : team-01

## D-006 : La fraude est une somme pondérée de quatre signaux nommés, plafonnée à 1,0

- Date : 2026-12-10
- Décision : score = somme des poids, bandes faible < 0,30, moyen de 0,30 à 0,59,
  élevé >= 0,60. Poids : écart de montant 0,35, devis antérieur au sinistre 0,30,
  incohérence de zone de dommage 0,15, sinistre hors de la fenêtre de police 0,15.
- Pourquoi :
  - un juge peut additionner les poids à la main sur une diapositive ;
  - pas de modèle appris, donc pas de données d'entraînement et pas de score
    inexpliquable ;
  - deux contradictions indépendantes atteignent la bande élevée, une seule non,
    et c'est délibéré : une contradiction est une question, deux forment un motif.
- Note : le signal de fenêtre de police est actuellement classé comme constat de
  couverture, donc il atteint l'arbitre mais n'ajoute pas de poids de fraude.
  Conservé dans le tableau par transparence et réexaminé ci-dessous.
- Réexamen : si un pilote montre que des cas à signal unique devraient atteindre la
  revue de fraude, abaisser la bande élevée ou augmenter le poids du montant, et
  documenter le changement.
- Responsable : team-01

## D-007 : Une preuve manquante n'est jamais un signal de fraude

- Date : 2026-12-10
- Décision : les lacunes de preuve produisent une cohérence `ambiguous` et une
  orientation vers la revue humaine avec un niveau de fraude `unknown`. Elles ne
  produisent jamais de score.
- Pourquoi :
  - `C-03` le dit clairement : « Une preuve manquante ne prouve pas la fraude » ;
  - c'est la façon la plus probable pour un détecteur de fraude de paraître
    malhonnête.
- Responsable : team-01

## D-008 : L'arbitre est aveugle par construction, pas par convention

- Date : 2026-12-10
- Décision : `arbiter.decide` reçoit un `EvidenceStore`, un résultat d'audit, un
  résultat de fraude et le registre de clauses. Il ne reçoit aucun chemin et
  n'ouvre aucun fichier.
- Pourquoi :
  - `ARCHITECTURE.md` exige un arbitre aveugle et le test minimal consiste à
    l'exécuter sans que les fichiers bruts soient disponibles ;
  - tests/test_decision.py reconstruit un store à la main et exécute l'arbitre
    alors qu'aucun fichier de sinistre n'existe du tout.
- Responsable : team-01

## D-009 : Une police expirée est une réponse de couverture, pas un signal de fraude

- Date : 2026-12-10
- Décision : l'auditeur émet `incident_outside_policy_window` comme constat de
  couverture. L'arbitre répond `not_covered` et cite C-01 ainsi que la preuve de
  police. Le risque de fraude reste faible.
- Pourquoi :
  - le cas tenu à l'écart CLM-HOL-010 a exposé un pipeline qui approuvait un
    sinistre sur une police expirée, ce qui est la pire approbation erronée
    possible ;
  - accuser quelqu'un de fraude parce qu'un renouvellement a expiré serait faux.
- Responsable : team-01

## D-010 : Le texte et l'audio sont notre axe de travail ; l'image et le PDF sont ceux du collaborateur

- Date : 2026-12-10
- Décision : `app/agents/text.py` possède tout l'analyseur de texte et expose
  `build_evidences` pour réutilisation. `app/agents/audio.py` possède les
  transcriptions et a un crochet `transcribe` non implémenté. Les agents PDF et
  image restent des fichiers séparés pour que l'autre axe de travail puisse les
  remplacer sans toucher à ce code.
- Pourquoi :
  - deux personnes éditant la même regex est la façon classique de perdre un
    après-midi ;
  - les deux lecteurs émettent les mêmes identifiants de preuve, donc l'auditeur
    et l'arbitre ne se soucient pas de celui qui les a produits ;
  - l'agent audio refuse de deviner une transcription, ce qui garde le store de
    preuves honnête.
- Responsable : team-01
- Branche : la branche de soumission est `BRANCH_STAR`, selon l'e-mail des
  organisateurs. `team-01` a été supprimée.

## D-011 : Une application locale pour l'accueil, les cas et les décisions

- Date : 2026-12-10
- Décision : `app/api.py` sert l'interface et l'API depuis un seul processus, avec
  le balisage, le CSS et le JavaScript dans `app/static` et sans étape de build
  frontend. Routes : `/` application, `/api/cases`, `/api/claims`,
  `/api/claims/{id}`, `POST /api/claims`, `/api/export/{id}`, `/api/health`.
  L'ancien portail en lecture seule `app.web` a disparu.
- Pourquoi :
  - `SUBMISSION.md` demande de « montrer les sorties des spécialistes » et
    d'« afficher la décision, les citations et le score de fraude », donc la démo
    a besoin d'un écran ;
  - le même écran peut démarrer un sinistre à partir de fichiers téléversés et
    inspecter les cas scellés, ce qui ramène la démo à une seule URL ;
  - des ressources statiques simples évitent un bundler sur la machine du lieu tout
    en permettant l'îlot dynamique, le commutateur de thème et l'état en direct des
    capacités ;
  - la couche de décision reste déterministe ; l'endpoint de téléversement écrit
    seulement un sinistre temporaire et appelle le même pipeline `run_claim` que la
    CLI.
- Non réalisé : comptes, édition d'une décision, envoi d'un courrier. L'application
  peut accepter des preuves et afficher un dossier, mais elle ne peut ni approuver
  ni envoyer par e-mail un sinistre.
- Réexamen : persister les dossiers téléversés et ajouter une piste d'approbation
  humaine explicite seulement lorsqu'il existe un vrai réviseur et un store pour
  ses décisions.
- Responsable : team-01
