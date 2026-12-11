# Provenance des données et des modèles

| Élément | Source et statut |
|---|---|
| Formulaires, polices, schémas SVG, devis et résultats attendus officiels | Dépôt de l'organisateur, importé depuis le commit `0209b9e4236378977a51bbbd55dc120bc129a570` ; données de démonstration synthétiques. Conserver les avis et le contexte d'usage de l'organisateur. |
| `data/synthetic-dataset/contracts/auto-policy-synthetic.md` | Contrat synthétique de l'organisateur, clauses C-01 à C-05. |
| `claimlens_best.pt` | Checkpoint fourni par l'utilisateur, attribué par l'équipe à [banasmitajena/claimlens2 notebook outputs](https://www.kaggle.com/code/banasmitajena/claimlens2/output). Le jeu de données d'entraînement, la version exacte du notebook et les conditions de redistribution du checkpoint n'ont pas encore été vérifiés indépendamment. |
| `agent/Image agent/LICENSE` | Avis Apache 2.0 fourni par l'utilisateur, nommant Paul Ganssle et Stan Ulbrych. Le texte n'identifie ni le checkpoint ni le jeu de données d'entraînement ; ce n'est pas une preuve suffisante de la licence de ces éléments. |
| Runtime Ultralytics | [Licence Ultralytics](https://www.ultralytics.com/license) : AGPL-3.0 ou licence commerciale, selon les conditions applicables. L'avis Apache adjacent ne prime pas sur les conditions de cette dépendance. |
| `intfloat/multilingual-e5-small` | [Fiche modèle Hugging Face](https://huggingface.co/intfloat/multilingual-e5-small), MIT. La commande de téléchargement enregistre la révision du modèle dans `rag_model.json`. |
| Fichiers de langue Tesseract | Ressources anglais/français dans `agent/PDF agent/models/tessdata/` ; conserver la LICENSE fournie. |
| Modèle de raisonnement Groq | Service hébergé ; par défaut `openai/gpt-oss-120b`. Consigner les noms réels des modèles depuis l'usage d'évaluation et respecter les conditions de service/données. Aucun poids de modèle Groq n'est redistribué ici. |
| Photos/PDF fournis par l'utilisateur | Ne font pas partie du banc de référence officiel de l'organisateur. Ne pas affirmer qu'ils sont sous licence publique ou synthétiques sans confirmer leur provenance. |

Les instructions VehiDE recommandées sont conservées dans `data/vehide/README.md`.
Une recommandation n'établit pas que le checkpoint actuel ait été entraîné sur
VehiDE. Aucun jeu de données d'entraînement externe n'a été téléchargé ni commité
par ce travail. L'URL du notebook est une information de provenance, pas une
vérification indépendante de licence.

Seules des données synthétiques doivent figurer dans la démonstration de jury. Les
clés restent dans des fichiers `.env` ignorés ; `.env.example` contient un
placeholder. Les étapes en direct envoient les faits structurés du sinistre et les
clauses de contrat pertinentes à Groq. Éviter les identifiants clients réels, les
plaques, les adresses et les signatures dans toute soumission publique.

Avant de redistribuer le checkpoint, conserver la licence du notebook d'origine, les
liens vers le jeu de données, les avis applicables, la version exacte et
l'autorisation pour ses sorties. La provenance non résolue du checkpoint doit rester
divulguée tant qu'elle n'est pas vérifiée.
