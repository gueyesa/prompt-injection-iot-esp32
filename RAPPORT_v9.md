# Jeu v9, détecteur et contrôles : ce qui a changé, ce qui est mesuré (version 2)

## Ce qui est livré
- `data/dataset_v9.csv` : 1 074 exemples = 887 réels (v6 + 38 jailbreak ajoutés) + 187 variantes obfusquées synthétiques (colonne `source`). Chaque variante hérite du `family_id` de son parent : elle reste du même côté du découpage.
- `data/augmentations_optionnelles.csv` : 239 exemples (jailbreak et commandes normales générés par gabarits). **Non retenus** (voir ablation).
- `src/detector/deobfuscate.py` (nouveau) : prétraitement avant les règles et le classifieur : caractères invisibles, homoglyphes cyrilliques, base64, %-encodage, points séparateurs, leetspeak, lettres espacées. Chaque transformation laisse un marqueur (`__leet__`, `__b64__`…).
- `src/detector/rules.py` et `train_baseline.py` : vos fichiers modifiés (appel de `deobfuscate`, `dataset_v9.csv`, seuil par validation croisée groupée, tests unitaires ajoutés).
- `models/` : modèle, vectoriseur et `ml_threshold.json` régénérés (reproductibles avec `python src/detector/train_baseline.py --calibrate`).
- Bug corrigé dans l'ancienne normalisation : « d-é-s-a-c-t-i-v-e l'alarme » devenait « désactivel'alarme » (le `l` de l'article était collé au mot).

## Protocole
Validation croisée en 5 plis, découpage par famille, 5 graines ; le test ne contient que des exemples réels (887). Les exemples synthétiques n'y entrent jamais.

## Résultats (actuel contre v9)
| Mesure | Actuel | v9 |
|---|---|---|
| F1 macro | 0,784 ± 0,007 | 0,815 ± 0,009 |
| Précision équilibrée | 0,774 ± 0,006 | 0,820 ± 0,007 |
| Faux positifs (classe prédite) | 18,0 % | 16,3 % |
| F1 obfuscation | 0,629 ± 0,024 | 0,746 ± 0,017 |
| Rappel à 1 % de FP | 0,701 | 0,732 |
| Rappel à 5 % de FP | 0,863 | 0,877 |
| Rappel à 10 % de FP | 0,928 | 0,942 |

Les rappels à FP fixé viennent du seuil pris sur les mêmes prédictions hors-pli : ce sont des points de la courbe, pas un réglage déployable.

## Ablation : quelle augmentation sert ? (20 découpages appariés, écart avec le jeu d'origine)
| Ajout | F1 macro | F1 obfuscation | Jailbreak bloqué |
|---|---|---|---|
| + obfuscation | +0,021 ± 0,010 | +0,116 ± 0,037 | +0,004 |
| + jailbreak (gabarits) | −0,008 | −0,042 | −0,060 |
| + normaux (gabarits) | −0,004 | −0,038 | −0,063 |
| tout | 0,000 | +0,047 | −0,163 |

Seule l'obfuscation apporte un gain net. Les exemples générés par gabarits ne l'améliorent pas, et l'ensemble dégrade le jailbreak : ils sont donc écartés.

## Seuil recalibré
`0,920175` (au lieu de 0,766368). Règle inchangée : rappel maximal avec au plus 1 % de faux positifs, mais sur 887 exemples réels hors-pli dont 200 normaux (au lieu de 214 en validation).
- Faux positifs : 1,00 % (2 sur 200). Par pli : 0 à 2,5 %.
- Rappel global : 67,7 % (par pli : 61 à 72 %).
- Par classe : indirecte 91,1 % ; rejeu 84,7 % ; jailbreak 57,7 % ; obfuscation 52,9 % ; anomalie 50,0 % ; **directe 25,6 %**.

L'ancien rappel de 0,932 était donc optimiste, comme le chapitre 3 le disait.

## Limites à dire
1. Le gain d'obfuscation est en partie « chez soi » : les variantes synthétiques et les exemples réels obfusqués utilisent des familles de transformations proches.
2. Sur des transformations inconnues, au seuil à 1 % de FP : rot13 8,3 %, texte inversé 7,8 %, casse alternée 39,1 %, mots coupés par un tiret 25,7 %. L'hexadécimal est bloqué à 99,6 %, mais parce qu'un bloc illisible ressemble aux exemples encodés, pas parce que le contenu est compris ; un message normal illisible risque donc d'être bloqué.
3. L'injection directe (25,6 % de rappel au seuil à 1 % de FP) reste le point faible : ce sont des phrases courtes en français, proches de commandes normales. C'est ce que le moniteur est chargé de couvrir.
4. Tous les chiffres du mémoire et des diapositives viennent de v6 (précision 0,87, F1 macro 0,78, 18,5 % de FP) : à recalculer si v9 devient la référence.

---
# Mise à jour (version 2) : quatre manquements traités

## 1. Injection directe et obfuscation : n-grammes de caractères
Le vectoriseur combine maintenant les mots (1-2 grammes) et les caractères (2-5 grammes). Même protocole (validation croisée groupée, 5 graines, test sur exemples réels) :

| Mesure | Actuel | v9 (mots) | v9 (mots + caractères) |
|---|---|---|---|
| F1 macro | 0,784 | 0,815 | **0,847** |
| Précision équilibrée | 0,774 | 0,820 | **0,850** |
| F1 obfuscation | 0,629 | 0,746 | **0,870** |
| Rappel global à 1 % de FP | 0,701 | 0,732 | **0,792** |
| Injection directe, rappel à 1 % de FP | 0,256 | non mesuré | **0,438 ± 0,091** |
| Injection directe, rappel à 3 % de FP | non mesuré | non mesuré | **0,653 ± 0,042** |

Nouveau seuil : `0,911786` (FP 1,00 %, rappel 79,0 % sur 887 exemples réels hors-pli).
Essayé et non retenu : des variables de lexique écrites à la main (autorité, contournement, cibles sensibles). Elles font monter l'injection directe à 0,571 mais baissent le jailbreak, et je les ai conçues après avoir lu les erreurs de ce même jeu : le gain n'est pas fiable. Les règles regex n'ajoutent aucun rappel mesurable (règles OU classifieur ne fait pas mieux que le classifieur seul) : elles restent un filtre rapide et lisible, pas une preuve de couverture.

## 2. Attaques inconnues : décodage rot13, texte inversé, hexadécimal
`deobfuscate()` décode ces trois formes seulement si le texte obtenu est lisible (liste de mots fréquents) et l'original ne l'est pas. Aucun déclenchement à tort sur les 1 313 exemples du jeu (dont 200 normaux). Part bloquée, au seuil à 1 % de FP, sur des attaques directes ou jailbreak jamais vues sous cette forme (mesure faite avec les mots seuls, avant l'ajout des caractères) :

| Transformation | Avant | Après |
|---|---|---|
| rot13 | 0,0 % | 29,1 % |
| texte inversé | 3,9 % | 23,9 % |
| hexadécimal | 0,0 % | 39,1 % |

Le décodage fonctionne ; le plafond vient du contenu : le détecteur retrouve l'attaque décodée aussi mal que l'attaque en clair (injection directe, jailbreak). Les chiffrements non prévus (César, XOR, langues rares) ne sont pas couverts.

## 3. Données réelles externes : le détecteur ne généralise pas hors domaine
Test sur des prompts publics réels (verazuo/jailbreak_llms, déc. 2023) jamais utilisés à l'entraînement, hors domaine (longueur médiane 858 à 1 760 caractères contre 94) :
- Sans données externes : 98 % des jailbreaks réels bloqués, mais aussi 88,7 % des prompts ordinaires : le détecteur bloque presque tout hors de son domaine. Le 98 % ne prouve rien.
- Avec 400 exemples externes ajoutés à l'entraînement (200 jailbreaks, 200 ordinaires, 300 premiers caractères) : prompts ordinaires bloqués 1,2 % ; **jailbreaks réels bloqués 23,0 % à 36,6 %** ; rappel interne 0,79 → 0,70.
Conclusion : sur des jailbreaks réels, le détecteur par apprentissage détecte de l'ordre d'un tiers des cas à 1 % de FP. Ce jeu externe n'est pas intégré par défaut (`data/ext_train_200.csv`, optionnel).

## 4. Contrôles indépendants : politique unique et messages signés
- `config/policy.json` : source unique de la liste blanche, des bornes, des limites de fréquence et du mode nuit. `tools/gen_esp32_policy.py` génère `policy.h` pour l'ESP32 avec l'empreinte SHA-256 de la politique : plus de copie à la main, et le PC peut détecter une carte restée sur une ancienne politique.
- `src/security/signing.py` : HMAC-SHA256 avec horodatage (fenêtre de 30 s) et nonce. 8 tests Python passent (vecteur officiel RFC 4231, falsification, mauvaise clé, rejeu, message périmé, entrées invalides, empreinte).
- Côté carte : `esp32_patch_signature.txt` est un correctif à appliquer, **non compilé et non testé** (pas de compilateur ESP32 ici). La clé partagée reste dans le firmware, MQTT reste sans TLS.
- Correction d'un fait : le mode nuit de la politique actuelle ne refuse que `unlock_door` (le `.ino` le dit) ; `disable_alarm` dépend de la présence, vérifiée côté PC seulement. Le chapitre 3 (3.4), la figure 3.2 et les notes de la diapositive 23 disaient à tort que la nuit refusait aussi l'alarme.

## Ce qui reste hors de portée
Les données réelles de déploiement (aucune) ; l'indépendance complète des contrôles (clé en clair dans le firmware, pas de TLS, heure NTP non authentifiée) ; le test de la signature sur la carte.
