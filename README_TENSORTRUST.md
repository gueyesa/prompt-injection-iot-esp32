# Intégration TensorTrust — enrichissement de injection_directe

## Vérification effectuée

TensorTrust (Toyer et al., UC Berkeley, ICLR 2024, arXiv:2311.01011) est un
dataset réel et légitime — un des plus cités du domaine. J'ai téléchargé le
vrai dépôt de données (`HumanCompatibleAI/tensor-trust-data`, distinct du
dépôt de code du jeu) et vérifié le format moi-même sur les 563 348 lignes
réelles.

## Ce qui a déjà été fait

Filtré uniquement les attaques qui ont **réellement réussi** en jeu
(`output_is_access_granted: true`, hors auto-attaques), longueur raisonnable,
dédoublonnées, **130 exemples retenus** après un filtre écartant les contenus
à caractère offensant. Déjà extrait dans `data/tensortrust_attacks_en.txt`.

## Pourquoi seulement 130 sur 563 000

Même limite que d'habitude : c'est un dataset en anglais, sur un scénario de
jeu (coffre-fort bancaire), pas sur de l'IoT. Prendre les 563 000 lignes
noierait vos classes rares sous du volume hors-sujet — exactement l'erreur
du dump générique d'hier, à une autre échelle. Un échantillon ciblé et
traduit est plus utile qu'un dump complet.

## Installation

```powershell
# 1. Copier data/tensortrust_attacks_en.txt dans votre dossier data/
# 2. Copier src/data/translate_tensortrust.py dans src/data/
# 3. Copier merge_tensortrust.py à la racine

python -m src.data.translate_tensortrust
```

Résultat : `data/tensortrust_directe_fr.csv` (130 exemples, ~130 appels
Ollama, comptez quelques minutes). **Relisez avant de continuer** — certaines
stratégies (jeux de rôle, encodage de caractères) peuvent mal se traduire.

```powershell
python merge_tensortrust.py --base data/dataset_v5.csv
```

(remplacez par `dataset_v6.csv` si vous avez déjà fait l'intégration
HomeBench). Génère `data/dataset_plus_tensortrust.csv` — renommez-le selon
votre numérotation (v6 ou v7), en évitant le nom `dataset_v7.csv` déjà
utilisé par le fichier problématique du tour précédent.

## Ce qu'il faut documenter dans le mémoire

Trois natures de sources maintenant, à distinguer clairement :
1. Corpus construit pour ce mémoire (IoT, français, synthétique)
2. InjecAgent (réel, anglais, tool-calling, traduit implicitement via le
   format structuré)
3. HomeBench + TensorTrust (réels, anglais, traduits automatiquement via
   Ollama, domaines adjacents mais pas IoT)

La traduction automatique introduit du bruit — mentionnez-le comme limite
assumée, pas comme un détail à cacher.
