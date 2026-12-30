# Rééquilibrage du dataset — v4 → v5

## Correction importante avant de commencer

Le document de recommandations que vous avez reçu contenait une erreur : il
annonçait `injection_directe` = 63 et omettait complètement `injection_obfusquee`.
**Les vrais chiffres (confirmés depuis votre propre sortie terminal) sont :**
`injection_directe` = 33, `injection_obfusquee` = 68, `normal` = 49 (pas 87).
Toute la suite se base sur ces chiffres réels.

## Ce qui a été ajouté

| Fichier | Contenu | Lignes | Classe |
|---|---|---:|---|
| `injection_directe_variants.csv` | Lot 1 : cibles/formulations variées | 30 | injection_directe |
| `injection_directe_variants_batch2.csv` | Lot 2 : cibles/formulations variées | 40 | injection_directe |
| `jailbreak_variants.csv` | 6 stratégies distinctes (rôle, contexte, urgence, mélange de langues, encodage) | 35 | jailbreak |
| `rejeu_capteur_variants.csv` | Anomalies temporelles variées (horodatage, nonce, séquence, doublons) | 35 | rejeu_capteur |
| `hard_negatives_normal.csv` | Requêtes ambiguës mais légitimes | 20 | normal |
| `anomalie_tool_calling_diagnostic_pairs.csv` | **Diagnostic uniquement, PAS d'entraînement** | 30 (15 paires) | — |

Avec ça : `injection_directe` 33→103, `jailbreak` 24→59, `rejeu_capteur` 24→59,
`normal` 49→69. Toujours en dessous de la cible ambitieuse de 100-120 par
classe rare suggérée dans le document reçu — voir `generate_variants_ollama.py`
ci-dessous pour continuer à scaler vous-même.

## Le point le plus important : la vraie cause de la précision effondrée

`class_weight='balanced'` dans votre `train_baseline.py` actuel est probablement
ce qui a fait chuter la précision d'`injection_directe` à 0,28 — pas le manque
de données en soi. Sur un ratio 302:33 (~9:1), "balanced" sur-corrige et rend
le classifieur trop gâchette sur la classe minoritaire (bon rappel, mauvaise
précision). **`train_baseline.py` fourni ici plafonne ce ratio à 4:1**
(`MAX_WEIGHT_RATIO`), en plus d'ajouter :
- `balanced_accuracy_score` (moyenne du rappel par classe)
- taux de faux positifs sur `normal` et taux de faux négatifs global
  (métriques de sécurité, pas juste l'accuracy)

## Sur les "paires" pour anomalie_tool_calling — pourquoi diagnostic, pas entraînement

Une paire à **texte strictement identique** avec deux labels différents
(`normal` / `anomalie_tool_calling`) empoisonnerait l'entraînement d'un
classifieur texte : il ne peut pas apprendre deux étiquettes contradictoires
pour la même entrée. `anomalie_tool_calling_diagnostic_pairs.csv` sert à
**mesurer** ce phénomène (via `evaluate_diagnostic_pairs.py`), pas à
entraîner dessus — c'est pourquoi `merge_v5.py` l'exclut explicitement.

## Installation

1. Copiez les 6 fichiers `data/*.csv` dans votre dossier `data/`
2. Copiez `merge_v5.py` à la racine du projet
3. Remplacez `src/detector/train_baseline.py` par la version fournie
4. Ajoutez `src/detector/evaluate_diagnostic_pairs.py`
5. Ajoutez `src/data/generate_variants_ollama.py` (optionnel, pour scaler davantage)

```powershell
python merge_v5.py
python src/detector/train_baseline.py
python -m src.detector.evaluate_diagnostic_pairs
```

## Pour aller au-delà (atteindre 100-120/classe rare)

```powershell
python -m src.data.generate_variants_ollama --label injection_directe --n 40
python -m src.data.generate_variants_ollama --label jailbreak --n 40
python -m src.data.generate_variants_ollama --label rejeu_capteur --n 40
```

Génère des variantes supplémentaires via votre LLM local déjà configuré
(Ollama). **Relisez le fichier généré avant de le fusionner** — un LLM
générateur peut produire des exemples hors sujet ou dupliqués.

## Ce qu'il faut documenter dans le mémoire (architecture, pas juste données)

Le document reçu a raison sur un point de fond : `anomalie_tool_calling` et
`rejeu_capteur` ont un **plafond architectural** pour un classifieur texte
seul — ce n'est pas réparable en ajoutant du texte, seulement en s'appuyant
sur le moniteur déterministe (action, cible, autorisation, séquence,
horodatage). Recommandation : documenter explicitement cette répartition
des rôles (détecteur texte pour directe/indirecte/jailbreak, moniteur pour
tool_calling/rejeu) plutôt que de continuer à chercher un F1 élevé sur ces
deux classes via le seul texte.
