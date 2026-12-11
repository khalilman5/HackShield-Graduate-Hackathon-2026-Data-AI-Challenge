# Soumission VeriClaim

## Périmètre et points d'entrée

Périmètre implémenté : deux vrais agents média (détection d'image et PDF/OCR), un
EvidenceStore typé, un RAG contractuel partagé, CR/FA, un audit de cohérence, un
arbitrage aveugle, des garde-fous déterministes de règlement des collisions et un
rapport PDF dans la langue du demandeur. Le pack synthétique officiel dispose d'un
chemin d'entrée SVG/texte étiqueté distinct.

Installation et commandes : [README.md](README.md).
Architecture et limites : [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
Protocole d'évaluation : [docs/EVALUATION.md](docs/EVALUATION.md).
Attribution des données/modèles : [docs/DATA_AND_MODELS.md](docs/DATA_AND_MODELS.md).
Présentation et démonstration : [docs/PRESENTATION.md](docs/PRESENTATION.md).
Résultats réels mesurés : `results/evaluation.json` ; lire les décomptes de
complétion et les erreurs.

## Liste de livraison

- [x] Manifeste de dépendances partagé et instructions d'installation pour le jury.
- [x] Schéma EvidenceStore officiel et validation automatique des références.
- [x] Agents image/PDF et intégration structurée dans l'ES.
- [x] RAG partagé, clauses citées canoniques et identifiants.
- [x] Score de fraude avec signaux cités ; la suspicion n'est pas une preuve.
- [x] Contrôles de régression sur entrées manquantes, règlement et sorties invalides.
- [x] Exécuteur d'évaluation officiel sur quatre cas et avec perturbations.
- [x] État d'échec préservé explicite et repli vers la revue humaine.
- [x] Choix techniques, protocole d'évaluation, limites et méthodologie de coût.
- [x] Script de présentation pour une démonstration de 5 à 8 minutes.
- [ ] Confirmer les résultats réels des quatre cas face aux étiquettes attendues ; inspecter le rapport enregistré plutôt que présumer un succès.
- [ ] Terminer une revue indépendante de la précision sur jeu tenu à l'écart et du soutien sémantique des citations.
- [ ] Confirmer les conditions de redistribution du checkpoint et du jeu de données à partir du notebook d'origine.
- [ ] Répéter la présentation avec le quota Groq disponible et un environnement neuf.
- [ ] Effectuer la revue finale du dépôt et de l'historique pour les données privées et les secrets avant publication.

Les éléments non cochés exigent une preuve réelle ou une action de l'équipe, pas
une affirmation dans la documentation. Ce prototype recommande des décisions et
des investigations ; il n'émet pas de paiement d'assurance, ne prouve pas une
fraude et ne contacte pas un client.
