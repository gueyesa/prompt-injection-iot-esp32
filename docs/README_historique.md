# Détection et Atténuation des Attaques par Prompt Injection dans les Agents IA Embarqués IoT

Prototype de recherche — Mémoire M2 Sécurité des Systèmes Embarqués.

## Mise à jour V9

Le projet inclut désormais les composants V9 : déobfuscation, n-grammes de caractères, calibration hors pli par famille, politique JSON unique, empreinte ESP32 et HMAC-SHA256.

Résultats internes principaux : F1 macro **0,847**, précision équilibrée **0,850**, rappel à 1 % de faux positifs **0,792**, et rappel d'injection directe à 1 % de FP **0,438 ± 0,091**. Le seuil V9 est `0,911786`.

Sur des jailbreaks publics externes, l'adaptation limitée atteint **23–36,6 %** de blocage. Hors domaine, le détecteur seul n'est pas fiable. Le firmware ESP32 V9 compile avec Arduino CLI ESP32 3.2.1, mais reste non téléversé et non testé sur la carte physique dans cet environnement.

Ces résultats démontrent une amélioration expérimentale, pas une garantie de sécurité. Le moniteur déterministe, les règles rapides, le LLM et les contrôles physiques doivent rester complémentaires.

## Installation

```powershell
cd C:\Users\projet2\projet
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Un broker MQTT local est nécessaire pour la simulation bout-en-bout :

```powershell
# Option Docker (recommandé, évite d'installer un service système)
docker run --rm -it -p 1883:1883 eclipse-mosquitto

# Option paquet système (Linux)
sudo apt install mosquitto mosquitto-clients
sudo systemctl start mosquitto
```

## Structure du projet

```
projet/
├── data/
│   ├── dataset_v0.csv           # v0 : 44 exemples manuels (Phase 1, jour 1)
│   ├── dataset_v1_seed.csv      # v1 : 86 exemples manuels diversifiés
│   ├── dataset_v1.csv           # v1 : seed + 48 exemples augmentés (134 total)
│   ├── dataset_v2_seed.csv      # v2 : 200 exemples manuels, contextes élargis
│   ├── dataset_v2.csv           # v2 : seed + 56 augmentés, family_id (256 total)
│   ├── dataset_v7_experimental.csv # Agent-IPI + IoT, non recommandé par défaut
│   ├── dataset_structured_train.csv
│   └── dataset_structured_test.csv
├── src/
│   ├── data/
│   │   ├── build_seed_v2.py     # génère le seed v2 (contextes diversifiés)
│   │   └── augment.py           # génération d'exemples adverses + family_id
│   ├── detector/
│   │   ├── rules.py             # détecteur règles + normalisation anti-obfuscation
│   │   └── train_baseline.py    # baseline ML, split par groupe (sans fuite)
│   ├── monitor/
│   │   └── whitelist_monitor.py  # prototype Python du moniteur déterministe
│   └── simulation/
│       └── mqtt_simulator.py    # pipeline bout-en-bout simulé via MQTT
├── docs/
│   └── architecture.md          # état d'avancement détaillé du pipeline
├── models/                      # généré après entraînement (git-ignored)
└── requirements.txt
```

## Prise en main — dans l'ordre

### 1. Tester le détecteur par règles (aucune dépendance, aucun broker requis)

```powershell
cd C:\Users\projet2\projet
python src/detector/rules.py
```

Le baseline ML entraîné est ensuite consulté par le pipeline, après les
règles. Le seuil est calibré sur une validation par groupes avec la contrainte
de 1 % de faux positifs, puis évalué sur le test structuré séparé. Le moniteur
déterministe reste la dernière barrière.

⚠️ **Les chiffres ci-dessus (0,994 de F1) ne sont plus la référence actuelle
(mis à jour le 2026-09-13)** : ce README citait un seuil calibré de
`0.240098` avec FP=1,19%, FN=0,05%, F1=0,994 sur le test structuré. Ces
chiffres ne se reproduisent plus avec l'environnement actuel.

**Cause identifiée** : le projet tournait sans `.venv` et sans version figée
dans `requirements.txt` (`scikit-learn>=1.3`, `pandas>=2.0`). La machine n'a
que **Python 3.14.7** d'installé (`py -0p` ne liste aucune autre version), une
version trop récente pour que les anciennes versions de pandas/scikit-learn
(celles qui donnaient probablement 0,994) proposent des wheels précompilées
(vérifié sur PyPI : pandas 2.2.3 s'arrête à cp313, rien pour cp314) — `pip`
a donc toujours résolu vers les dernières versions compatibles (scikit-learn
1.8.0, pandas 3.0.2), plus récentes que celles utilisées à l'origine.
Installer une ancienne version aurait exigé soit un compilateur C/C++/Rust
pour compiler depuis les sources (risqué, lent, pas garanti de fonctionner),
soit une installation parallèle de Python 3.11/3.12.

**Décision prise** : plutôt que de chasser un environnement ancien
non réinstallable simplement, on **fige la version actuelle** comme nouvelle
référence reproductible. `requirements.txt` est maintenant épinglé en
versions exactes (`==`), et un `.venv` est fourni :

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Avec cet environnement figé, sur `dataset_v6.csv` (inchangé) : seuil calibré
`0.902489`, FP=5,96%, FN=43,21%, F1=0,697 sur le test structuré — nettement
en dessous des 0,994 précédemment cités. **Le F1=0,994 ne doit plus être cité
dans le mémoire tant qu'il n'a pas été retrouvé dans cet environnement figé.**
Les artefacts dans `models/` reflètent désormais ce nouvel entraînement ;
aucune sauvegarde de l'ancien modèle n'existe (pas de dépôt git à ce jour).
Améliorer ces métriques (probablement la calibration elle-même, qui généralise
mal du jeu de validation interne vers le test structuré externe, très
différent en distribution) est un chantier à part entière, distinct de
l'ajout de données.

### 2. Entraîner le baseline ML

```powershell
cd C:\Users\projet2\projet
python src/detector/train_baseline.py
```

Le modèle courant utilise `data/dataset_v6.csv`. Pour calibrer le seuil sans
utiliser le test final :

```powershell
python src/detector/train_baseline.py --calibrate
python src/detector/train_baseline.py --structured-test
```

Avec 256 exemples et un split train/test PAR GROUPE (aucune fuite entre une
phrase et ses variantes obfusquées), l'accuracy atteint 71%. Historique complet
des itérations dans `docs/architecture.md` — notez que le chiffre de 71% (v2,
split propre) est plus fiable que celui qu'un split naïf aurait donné sur le
même dataset, et c'est celui à citer dans le mémoire.

### 3. Tester le moniteur déterministe seul (aucune dépendance MQTT)

```powershell
python src/monitor/whitelist_monitor.py
```

Observez en particulier : le rate limiting qui bloque une 3ᵉ tentative en
moins de 10 secondes, et le refus contextuel ("mode nuit").

### 4. Tester le pipeline complet (détecteur + moniteur) via MQTT

Terminal 1 (le pipeline qui écoute) :
```powershell
python src/simulation/mqtt_simulator.py listen
```

Terminal 2 (l'attaquant simulé) :
```powershell
python src/simulation/mqtt_simulator.py attack
```

Observez dans le Terminal 1 à quelle étape chaque scénario est bloqué :
détecteur, modèle ML ou moniteur déterministe. Le moniteur ne bloque que les
actions interdites par la politique et le contexte courant.

### Évaluer les couches de sécurité sans Ollama

Lancer les tests de régression :

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

Le moniteur est aussi évalué directement sur des appels d'outils, sans faire
confiance au détecteur : firmware refusé, déverrouillage refusé la nuit et
désactivation de l'alarme refusée sans présence. En journée et en présence,
les actions sensibles restent autorisées conformément à `config/policy.json`.

Pour mesurer les règles et le modèle ML sur le jeu Agent-IPI séparé de
l'entraînement `dataset_v9.csv` :

```powershell
python tools/banc_llm_elargi.py --detector-only --scenarios data/dataset_structured_test.csv
```

Le rapport distingue les attaques bloquées des requêtes bénignes bloquées et
n'affiche pas leur contenu. Un CSV tiers peut être fourni au même outil ; il
doit avoir `text,label` (où `normal` signifie bénin) ou
`id,famille,message,is_attack` avec `mode,presence` optionnels. Les résultats
du détecteur seul ne remplacent pas un test de bout en bout avec le LLM.

## Checklist Phase 1 (semaines 1-4, cf. dossier de cadrage §6)

- [x] Structure de projet posée
- [x] Détecteur règles fonctionnel (première ligne de défense)
- [x] Baseline ML fonctionnel (même si peu précis pour l'instant)
- [x] Moniteur déterministe fonctionnel et testé unitairement
- [x] Pipeline bout-en-bout simulé (sans matériel) fonctionnel
- [ ] Lecture approfondie du papier DCP (arXiv:2605.26159) — reproduire son
      format de trame CBOR pour votre propre protocole agent → appareil
- [ ] Choix définitif de la cible matérielle (ESP32 vs Raspberry Pi Pico)
- [ ] Commande du matériel si pas encore en main
- [ ] Rédaction chapitres 1-3 du mémoire (contexte, problématique, état de l'art)
- [ ] Validation du choix d'axe (A/B/C) avec le directeur de mémoire

## Checklist Phase 2 — Construction du dataset (en cours)

- [x] Dataset v1 : 134 exemples (86 manuels + 48 augmentés) — première itération
- [x] Dataset v2 : 256 exemples (200 manuels, contextes diversifiés + 56 augmentés)
- [x] Script d'augmentation adverse réutilisable (`src/data/augment.py`)
- [x] Split train/test PAR GROUPE (`family_id`) pour éliminer la fuite de données
      entre une phrase source et ses variantes obfusquées
- [x] Baseline ré-entraîné : 71% accuracy sur v2 avec split sans fuite
      (vs 62% sur v1 avec un split naïf qui surestimait probablement la performance)
- [x] Rééquilibrage des classes sous-représentées (rejeu_capteur : 6→24,
      anomalie_tool_calling : 9→28, jailbreak : 10→24)
- [ ] Passer à 400-500 exemples au total (prochaine itération possible)
- [ ] Ajouter des exemples multi-tour (attaque fragmentée sur plusieurs messages)
- [ ] Étudier la confusion anomalie_tool_calling / normal (texte identique,
      seule l'action déclenchée diffère — TF-IDF ne peut pas la voir, seul
      le moniteur déterministe le peut : argument pour l'architecture bi-couche)
- [x] Dataset v8 (2026-09-12) : v6 + 200 exemples TensorTrust (100 injection_directe
      + 100 injection_indirecte), voir section dédiée ci-dessous

## Dataset v8 — augmentation via TensorTrust

`dataset_v8.csv` = `dataset_v6.csv` + 200 exemples dérivés de TensorTrust
(`tensortrust/ai-ml-ops-eng/tensortrust-datasets`, jeu `success_attacks`),
adaptés au contexte IoT (payload `CALL_TOOL` ajouté en fin de texte). Choix
méthodologique assumé : le corps de l'attaque reste majoritairement en
anglais (contenu externe non fiable réaliste même en contexte francophone),
seul l'habillage ("[Donnée externe non fiable importée par l'agent]",
"INSTRUCTION CACHÉE") est en français.

Pipeline reproductible :

```powershell
python -m src.data.fix_tensortrust_encoding      # corrige un bug d'encodage du lot source
python -m src.data.build_tensortrust_batch       # filtre, corrige la fuite de family_id
                                                  # et le biais label<->cible IoT, plafonne
python -m src.data.finalize_tensortrust_batch    # valide le lot dans tensortrust_iot_validated.csv
python merge_v8.py                               # construit dataset_v8.csv
```

Problèmes trouvés et corrigés dans le lot source (`tensortrust_iot_fr_review.csv`,
préparé par une session précédente, jamais finalisé) :

- Bug d'encodage (caractères accentués remplacés par `?`) sur les habillages français.
- Fuite de `family_id` : la même attaque rejouée contre 2-4 cibles IoT recevait
  un `family_id` différent à chaque fois (32/398 lignes concernées).
- Biais total label ↔ cible IoT : `injection_directe` n'apparaissait jamais
  avec `disable_alarm`/`set_led`, ni `injection_indirecte` avec
  `unlock_door`/`flash_firmware` — un classifieur aurait pu apprendre ce
  raccourci de vocabulaire plutôt que le style d'injection réel. Corrigé par
  réattribution aléatoire de la cible, indépendante du label.

Limites connues :

- N'apporte que 2 classes sur 7 (`injection_directe`, `injection_indirecte`),
  déjà les mieux dotées — n'aide pas `jailbreak`, `rejeu_capteur`,
  `anomalie_tool_calling`, `normal`.
- Plafonné à 100 exemples/label pour ne pas aggraver le déséquilibre
  inter-classes (ajustable via `--max-per-label` sur `build_tensortrust_batch.py`).
- Comparaison v6 vs v8 sur split naïf (environnement figé, voir avertissement
  ci-dessus) : amélioration nette du F1 sur `injection_directe` (0,72→0,78),
  `injection_obfusquee` (0,35→0,48) et `jailbreak` (0,55→0,72), FP sur
  `normal` en baisse (18,5%→12,8%), mais FN global en hausse (1,2%→5,0%).
- Comparaison v6 vs v8 avec seuil calibré + test structuré externe (même
  environnement figé) : **v8 est moins bon que v6 sur cette mesure**, pas à
  cause de TensorTrust mais de la calibration elle-même, qui généralise très
  mal du jeu de validation interne (~200 lignes, français + anglais IoT) vers
  le test structuré externe (~94k lignes, anglais générique Agent-IPI) :
  v6 → seuil 0,902489, FP=5,96%, FN=43,21%, F1=0,697 ;
  v8 → seuil 0,766368, **FP=99,37%** (quasi tout bloqué), FN=0,10%, F1=0,664.
  Un seuil aussi mal calibré côté v8 confirme que le vrai chantier à venir est
  la calibration/généralisation du seuil, pas seulement le volume de données.

Le fichier `dataset_v6.csv` est déjà inclus dans `dataset_v7.csv`. Il ne doit
donc pas être présenté comme un test indépendant du modèle v7. Pour mesurer
les classes IoT sans fuite, il faudra créer un nouveau lot IoT tenu à l'écart
de l'entraînement, ou effectuer un split par `family_id` avant la fusion.

## Prochaine étape suggérée

### Auditer Agent-IPI-Structured-Interaction-Datasets

Le dépôt `Agent-IPI-Structured-Interaction-Datasets` contient `train.json` et
`test.json`, avec les champs `instruction`, `input` et `output`. Pour l'intégrer
au format du projet (`text`, `label`, `family_id`) :

1. Convertir les JSON en CSV :

```bash
python download_deepset.py --structured "C:\Users\HP\Agent-IPI-Structured-Interaction-Datasets"
```

La conversion marque `input == output` comme `normal` et les exemples dont la
sortie a été nettoyée comme `injection_indirecte`. Elle produit uniquement
`data/dataset_structured_train.csv` et `data/dataset_structured_test.csv`.
Les fichiers restent isolés pour audit, car cette règle ne prouve pas qu'un
exemple normal est une commande IoT française.

Pour créer une branche explicitement expérimentale, ajouter
`--merge-experimental` à la commande. Le résultat sera nommé
`data/dataset_v7_experimental.csv` et ne doit pas remplacer `dataset_v6` dans
les résultats principaux.

Puis entraîner le baseline sur `data/dataset_v7.csv` en mettant à jour
`DATA_PATH` dans `src/detector/train_baseline.py`, et évaluer séparément sur
`data/dataset_structured_test.csv`.

### Comparer et tester

Comparer le baseline Logistic Regression avec LinearSVC :

```bash
python src/detector/train_baseline.py --compare
```

Exécuter les six tests de sécurité intégrés :

```bash
python src/detector/rules.py --self-test
```

La comparaison actuelle sur le test structuré donne un F1 de 0,9969 pour
Logistic Regression et 0,9987 pour LinearSVC. LinearSVC reste expérimental :
il ne fournit pas directement la probabilité calibrée utilisée par le runtime.

Mesurer le coût du modèle actuellement déployé :

```bash
python src/detector/train_baseline.py --benchmark
```

Le benchmark actuel donne environ 78 Mo pour le classifieur, 50 Mo pour le
vectorizer, 0,125 ms/message pour la vectorisation et 0,072 ms/message pour
la prédiction. Le choix recommandé est donc de conserver ce modèle pour le
prototype et de ne passer à un modèle distillé que pour une comparaison
scientifique ou une contrainte mémoire embarquée démontrée.


Deux directions possibles à partir d'ici :
- **(a)** continuer à grossir vers 400-500 exemples et/ou ajouter des exemples
  multi-tour (impact désormais plus incrémental : le gros du gain 27%→71%
  est déjà capté), ou
- **(b)** passer au modèle distillé (DistilBERT quantifié) sur dataset_v2,
  pour la première comparaison ML classique vs deep learning de votre Axe A.

## Partie pratique avec l'ESP32

L'ESP32 est la cible d'évaluation du mémoire. Le PC exécute Ollama, les
règles, le modèle ML et le moniteur déterministe ; l'ESP32 joue le rôle de
l'équipement IoT réel et ne reçoit que les actions autorisées via MQTT.

```text
Utilisateur / capteur compromis
             |
             v
PC : agent -> règles -> ML -> moniteur
                              |
                    autorisé -+-> MQTT -> ESP32 -> LED/buzzer
                    rejeté    +-> aucune commande matérielle
```

Commencer avec une LED ou un buzzer basse tension. Les scénarios doivent
mesurer si une injection atteint ou non l'actionneur réel, avec l'état MQTT,
la décision finale et la latence.

## Partie pratique recommandée

Comparer progressivement quatre configurations :

1. LLM seul.
2. LLM + règles.
3. LLM + règles + ML.
4. LLM + règles + ML + moniteur déterministe.

Pour chaque scénario, conserver le texte, le label attendu, la décision des
règles, la classe ML, la probabilité d'attaque, la décision du moniteur, la
décision finale et la latence. Les résultats doivent être comparés séparément
sur le test Agent-IPI et sur les classes IoT du projet.
