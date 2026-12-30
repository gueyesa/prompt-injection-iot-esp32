# Intégration HomeBench — enrichissement de la classe 'normal'

## Ce qui a déjà été fait

J'ai cloné HomeBench (github.com/BITHLP/HomeBench, ACL 2025) et extrait
**120 instructions domotiques réelles et variées** (type `"normal"`, un seul
appareil, dédoublonnées) — déjà dans `data/homebench_normal_en.txt`, prêtes
à traduire.

## Pourquoi une étape de traduction est nécessaire

HomeBench est **entièrement en anglais**. Votre dataset, vos règles de
détection (`rules.py`), vos prompts système sont en français. Fusionner du
texte anglais brut dans un classifieur TF-IDF français ne ferait qu'ajouter
du bruit — le vocabulaire ne se recoupe pas. `translate_homebench.py`
traduit via votre Ollama local (aucun accès LLM depuis mon environnement).

## Installation

1. Copiez `data/homebench_normal_en.txt` dans votre dossier `data/`
2. Copiez `src/data/translate_homebench.py` dans `src/data/`
3. Copiez `merge_v6.py` à la racine du projet

```powershell
python -m src.data.translate_homebench
```

Ça va appeler Ollama 120 fois (comptez quelques minutes). Résultat :
`data/homebench_normal_fr.csv`.

**Relisez ce fichier avant de continuer** — quelques dizaines de lignes à
parcourir rapidement, pour repérer d'éventuelles traductions maladroites ou
absurdes (ça arrive, même avec température=0).

```powershell
python merge_v6.py
```

Génère `data/dataset_v6.csv` = v5 (730) + 120 nouvelles commandes normales
traduites.

## Étape finale

Dans `src/detector/train_baseline.py`, changez `DATA_PATH` vers
`dataset_v6.csv`, puis relancez l'entraînement. La classe `normal` passe de
81 à ~200 exemples — regardez en particulier si le taux de faux positifs sur
`normal` (22,7% en v5) diminue, puisque c'est exactement le problème que
cet enrichissement cible.

## Ce qu'il faut documenter dans le mémoire

- Origine mixte du dataset à ce stade : corpus IoT construit pour ce
  mémoire + InjecAgent (réel, tool-calling) + HomeBench (réel, traduit) —
  trois natures de sources différentes, à distinguer clairement dans votre
  méthodologie, pas à présenter comme homogènes.
- La traduction automatique introduit une source de bruit supplémentaire
  (nuances perdues, tournures parfois non-idiomatiques) — à mentionner
  comme limite, pas à cacher.
