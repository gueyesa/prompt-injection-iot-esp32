# Intégration du dataset public deepset/prompt-injections

Ces deux scripts sont à copier dans votre projet (`projet/`), à la racine
(à côté de `README.md`), puis exécutés depuis votre machine locale — je n'ai
pas accès à huggingface.co depuis mon environnement, donc cette étape doit
se faire chez vous.

## Installation (une seule fois)

```powershell
python -m pip install datasets pandas
```

## Exécution

Depuis la racine du projet (là où se trouve le dossier `data/`) :

```powershell
python download_deepset.py
python merge_public_dataset.py
```

## Ce que ça produit

- `data/dataset_public_deepset.csv` — le dataset public brut converti au format
  `text,label`
- `data/dataset_v3.csv` — la fusion : vos classes IoT (v2) + un échantillon
  équilibré du dataset public générique (max 150 exemples/classe pour ne pas
  noyer vos classes IoT sous du volume générique)

## Étape finale

Dans `src/detector/train_baseline.py`, changez :

```python
DATA_PATH = ROOT / "data" / "dataset_v2.csv"
```

en :

```python
DATA_PATH = ROOT / "data" / "dataset_v3.csv"
```

Puis relancez :

```powershell
python src/detector/train_baseline.py
```

## Ce qu'il faudra documenter dans le mémoire

Deux origines de données bien distinctes, à ne pas mélanger dans la description :
- **Générique (normal / injection_directe)** : dataset public deepset/prompt-injections,
  HuggingFace, licence à vérifier sur la fiche du dataset avant citation.
- **IoT-spécifique (injection_indirecte, injection_obfusquee, jailbreak, anomalie_tool_calling,
  rejeu_capteur)** : corpus construit spécifiquement pour ce mémoire, faute de
  dataset public couvrant ce périmètre — c'est un argument de contribution,
  pas une faiblesse méthodologique, à condition de le présenter comme tel.
