# Architecture du pipeline (état actuel du prototype)

```
Texte source (utilisateur / capteur MQTT / ESP32)
        │
        ▼
[1] Normalisation (rules.py::normalize)
        │   - suppression caractères invisibles (zero-width)
        │   - recomposition unicode NFKC (anti-homoglyphe, garde les accents)
        │   - recollage des lettres espacées ("i g n o r e" -> "ignore")
        ▼
[2] Détecteur — première ligne (rules.py::rule_based_score)
        │   - regex sur motifs de contournement connus
        │   - TODO Phase 3 : brancher train_baseline.py (TF-IDF + LogReg)
        │                    puis un modèle distillé quantifié
        ▼
   suspect ──────► BLOQUÉ (log + alerte), jamais transmis au moniteur
        │
        ▼ jugé sûr
[3] Agent LLM (SIMULÉ pour l'instant — cf. mqtt_simulator.py::run_attack_scenarios)
        │   propose une "intention d'action" (action, cible, paramètres)
        │   ne l'exécute JAMAIS lui-même
        ▼
[4] Moniteur déterministe (whitelist_monitor.py::DeterministicMonitor)
        │   A. action dans la liste blanche ?
        │   B. cible autorisée pour cette action ?
        │   C. paramètres dans les bornes déclarées ?
        │   D. rate limiting respecté ?
        │   E. contexte physique cohérent (mode nuit, présence...) ?
        ▼
   rejeté ──────► BLOQUÉ (log)
        │
        ▼ autorisé
[5] Actionneur IoT (ESP32 via MQTT — cible de l'évaluation pratique)
```

## Ce qui est fonctionnel aujourd'hui (Phase 1, jour 1)

| Composant | Fichier | État |
|---|---|---|
| Normalisation anti-obfuscation | `src/detector/rules.py` | ✅ fonctionnel, testé |
| Détecteur règles (1ère ligne) | `src/detector/rules.py` | ✅ fonctionnel, testé |
| Génération d'exemples adverses | `src/data/augment.py` | ✅ fonctionnel (spaced, leet, zero-width, homoglyphes, base64) |
| Baseline ML (TF-IDF + LogReg) | `src/detector/train_baseline.py` | ✅ 71% accuracy sur dataset_v2 (256 ex., split par groupe sans fuite) |
| Moniteur déterministe | `src/monitor/whitelist_monitor.py` | ✅ fonctionnel, testé (7 scénarios) |
| Pipeline bout-en-bout simulé (MQTT) | `src/simulation/mqtt_simulator.py` | ✅ fonctionnel, testé (5 scénarios) |
| Intégration ESP32 comme actionneur IoT | — | 🔜 évaluation pratique |
| Détecteur distillé quantifié | — | ❌ Phase 3 |
| Isolation matérielle (TrustZone) | — | ❌ Phase 5 |
| Signature HMAC des messages MQTT | — | ❌ Phase 5 |

## Historique des itérations du dataset

| Version | Taille | Split | Accuracy | Notes |
|---|---|---|---|---|
| v0 | 44 exemples (manuels) | aléatoire simple | 27% | Trop petit pour généraliser sur 7 classes |
| v1 | 134 exemples (86 manuels + 48 augmentés) | aléatoire simple | 62% | ⚠️ Risque de fuite : une phrase et sa variante augmentée pouvaient tomber des deux côtés du split |
| v2 | 256 exemples (200 manuels + 56 augmentés, contextes diversifiés) | **par groupe (family_id)** | **71%** | Aucune fuite : une phrase et toutes ses variantes restent groupées du même côté |

Le passage v1→v2 combine deux améliorations indépendantes : (1) un dataset presque
deux fois plus grand et mieux équilibré (24-68 exemples par classe au lieu de 6-57),
et (2) un split train/test méthodologiquement correct. Le chiffre de 71% est donc
plus petit que ce qu'un split naïf aurait pu laisser croire, mais il est réel —
c'est le chiffre à citer dans le mémoire, pas celui de v1.

Limite encore visible sur v2 : confusion entre `injection_obfusquee` et
`jailbreak`/`injection_directe` (partage de vocabulaire de base), et entre
`anomalie_tool_calling` et `normal` (cas où le texte source est identique et
seule l'action déclenchée diffère — logique, puisque TF-IDF ne voit que le texte,
pas l'action ; cf. le rôle du moniteur déterministe dans le pipeline).

## Preuve de concept déjà démontrée

Le test `mqtt_simulator.py attack` illustre les 3 propriétés centrales du mémoire :

1. **Défense en profondeur** : une injection directe est bloquée par le détecteur ;
   une injection indirecte (texte anodin en apparence) passe le détecteur mais
   est bloquée par le moniteur grâce au contexte physique.
2. **Le texte n'est pas le seul signal** : une action "flash_firmware" est
   rejetée uniquement parce qu'elle est hors liste blanche, indépendamment
   du texte source qui l'a déclenchée (anomalie de tool-calling).
3. **Le LLM ne décide jamais seul** : dans toute la simulation, aucune action
   n'atteint "l'actionneur" sans passer par le moniteur déterministe.

C'est la première brique de l'axe C (banc de test offensif/défensif). La
prochaine expérience doit remplacer l'actionneur simulé par l'ESP32 : le PC
exécute l'agent et les défenses, l'ESP32 reçoit uniquement les commandes
autorisées via MQTT et commande une LED ou un buzzer de démonstration. Une
tentative bloquée ne doit jamais atteindre l'ESP32.
