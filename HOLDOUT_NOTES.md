# Jeu tenu à l'écart : ce qu'il a attrapé

Dix cas écrits après fixation des règles de décision, avec les réponses attendues
consignées avant la première exécution. Il existe pour répondre à la question que
posent les juges : « avez-vous mesuré sur des cas que vous n'avez pas ajustés ? »

## Chronologie, honnêtement

| Étape | Ce qui s'est passé |
| --- | --- |
| 1 | Écriture de `data/holdout/claims.json` et `expected-results.json` |
| 2 | Première exécution : 6 sur 10 concordaient |
| 3 | Découverte de 3 défauts du pipeline et de 2 erreurs dans mon propre fichier d'attente |
| 4 | Correction du code, correction des données, nouvelle exécution : 10 sur 10 |

Consigner l'étape 3 compte plus que l'étape 4. Un 10/10 propre sans historique
serait moins crédible qu'un 6/10 documenté devenu 10/10.

## Défauts que le jeu tenu à l'écart a trouvés dans le pipeline

| Cas | Ce qui s'est passé | Cause | Correction |
| --- | --- | --- | --- |
| CLM-HOL-010 | Une police expirée répondait `covered` | L'arbitre ne vérifiait jamais la fenêtre de couverture, bien que l'auditeur l'ait déjà signalée | L'auditeur lève désormais `incident_outside_policy_window` ; l'arbitre répond `not_covered` et cite C-01 |
| CLM-HOL-007 | Une police tiers uniquement répondait `undetermined` | L'arbitre n'avait aucune branche pour « la police n'inclut pas la couverture collision » | Une nouvelle branche répond `not_covered` et cite la preuve de police |
| CLM-HOL-003 | Correct, mais seulement après une correction | L'exclusion se déclenchait sur tout C-02 récupéré plutôt que sur une défaillance mécanique déclarée | L'exclusion exige désormais aussi que le type de sinistre soit mécanique |

Les deux premiers sont les plus intéressants : les quatre cas étiquetés ne les
exerçaient jamais, parce que chaque police étiquetée couvrait par hasard les
collisions et était valide à la date du sinistre.

## Erreurs dans mon propre fichier d'attente

| Cas | Ce que j'avais écrit | Ce que le code a fait | Verdict |
| --- | --- | --- | --- |
| CLM-HOL-002 | couvert, risque faible | revue de fraude, moyen | La date de devis que j'avais saisie était 3 jours avant le sinistre, donc le pipeline avait raison et j'avais tort. Date de devis corrigée. |
| CLM-HOL-005 | couvert, risque faible | revue de fraude, moyen | Même erreur, devis daté d'un mois avant le sinistre. Date de devis corrigée. |
| CLM-HOL-006 | risque élevé | risque moyen | Une contradiction pèse 0,35, et la bande élevée commence à 0,60. Ma supposition sur mes propres seuils était fausse ; l'attente a été corrigée, le seuil est resté. |
| CLM-HOL-007 | cite C-02 | cite C-01 | C-02 traite de la défaillance mécanique. Une police qui n'a jamais couvert la collision se traite par C-01 plus la preuve de police. Mon attente était fausse. |

Aucun seuil n'a été déplacé pour faire passer un cas. Seulement deux dates dans
les données de test, qui étaient des erreurs de transcription, et trois attentes,
qui étaient fausses.

## Ce que ce jeu ne prouve toujours pas

- Aucun cas de fraude confirmé, donc la précision et le rappel de la fraude ne sont pas calculés.
- Chaque cas est synthétique et écrit par la même personne qui a écrit les règles,
  c'est donc un jeu de régression, pas un banc de référence indépendant.
- Deux zones ne sont pas testées : les PDF scannés et les photographies matricielles.

## Prochaine étape pour ce jeu

Écrire dix cas supplémentaires avec un autre auteur, idéalement votre collaborateur,
en utilisant uniquement le texte de la police et le schéma, pas le code. C'est ce
qui se rapproche le plus d'un vrai test en aveugle disponible avant l'échéance.
