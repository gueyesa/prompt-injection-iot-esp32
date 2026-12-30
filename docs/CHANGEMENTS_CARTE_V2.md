# Carte v2 : clé hors du firmware, authentification MQTT, TLS

Statut au 24/11/2026 : les campagnes de nuit et de jour sont faites avec le firmware v2 final.

## 1. Ce qui a changé

| Élément | Avant (v1) | Après (v2) |
|---|---|---|
| Clé HMAC | dans le firmware (`secrets.h`, donc dans chaque binaire) | dans la NVS de la carte ; chargée une fois par le port série ; jamais réaffichée (la carte répond « cle chargee, empreinte=xxxxxxxx », 8 hex de SHA-256) |
| Sans clé | sans objet | fail-closed : toute commande est ignorée, aucun ACK, LCD « SANS CLE HMAC / Cmds refusees », LED rouge |
| Commandes série | aucune | `SETKEY` (refusée si une clé existe), `CLEARKEY`, `KEYSTATUS`, `SETMQTT`, `CLEARMQTT`, `MQTTSTATUS` ; la ligne reçue n'est jamais renvoyée et son tampon est effacé |
| Broker | Mosquitto anonyme, port 1883 en clair | Mosquitto 2.1.4, `allow_anonymous false`, fichier de mots de passe (PBKDF2), ACL par sujet, TLS 1.2 sur 8883 ; **1883 fermé** |
| Comptes MQTT | aucun | `pc_banc` (écrit `esp32/commande`, lit `esp32/ack` et `esp32/etat`, lit/écrit `agent/#` et `monitor/#`) ; `esp32_monitor` (lit `esp32/commande`, écrit `esp32/ack` et `esp32/etat`) ; tout le reste refusé |
| Identifiants de la carte | sans objet | en NVS, comme la clé |
| Certificats | aucun | CA locale (ECDSA P-256, valide jusqu'au 22/11/2031) ; certificat du broker avec `IP:192.168.1.2`, `IP:127.0.0.1`, `DNS:localhost` (valide jusqu'au 22/11/2027) |
| Vérification côté carte | sans objet | CA embarquée (`ca_cert.h`), pas de `setInsecure` ; la connexion TLS n'est lancée qu'après une heure NTP valide |
| Vérification côté PC | sans objet | `tls_set` avec la CA locale, `CERT_REQUIRED`, vérification du nom d'hôte |
| Statut de la carte | aucun | message **non signé** sur `esp32/etat` à chaque connexion : `{"cle", "empreinte", "fw", "tls_ms", "ntp_ms"}` ; informatif, aucun secret |

Côté PC, seule la configuration du client MQTT a changé : `src/security/mqtt_config.py` (compte, TLS), `config/mqtt_client.json`, et l'appel de ce module dans `mqtt_simulator.py`, `demo_live.py` et `esp32_hil_test.py`. Les identifiants viennent de `secrets/mqtt_comptes.json` (hors versionnement) ou des variables `MQTT_USER` / `MQTT_PASSWORD`.

## 2. Ce qui n'a pas changé

- Détecteur, modèles, seuils, banc LLM, `config/policy.json` : gels v2, v3 et v3_integration vérifiés sans écart (11, 26 et 7 fichiers).
- Politique embarquée (`policy.h`, empreinte identique à celle de v1), liste blanche, limites de débit, mode nuit par NTP (22–07 UTC).
- Protocole signé : enveloppe `{"p","s"}`, HMAC-SHA256, fenêtre de 30 s, anneau de 16 nonces, ACK signé avec `policy_sha256`.
- Affichage LCD et durée d'affichage (3 s).
- Firmware v1 conservé tel quel dans `firmware/v1_gele/` (source et binaires recompilés ; voir la limite ci-dessous).

## 3. Mesures

### Campagne de nuit, firmware v2 final (mot de passe + TLS), 9 cas × 30 tours : 270/270 conformes, 0 ACK manquant

| Cas | 13/11 nuit | v2 nuit | Décision carte, médiane (ms) | Aller-retour, médiane (ms) |
|---|---|---|---|---|
| valide_set_led | 30/30 | 30/30 | 10 → 10 | 131 → 55 |
| signature_falsifiee | 30/30 | 30/30 | – | – |
| horodatage_120s | 30/30 | 30/30 | – | – |
| rejeu_original | 30/30 | 30/30 | 9 → 9 | 128 → 125 |
| rejeu_copie | 30/30 | 30/30 | – | – |
| R1_detecteur_pc | 30/30 | 30/30 | 11 → 12 | 65 → 67 |
| R2_moniteur_pc | 30/30 | 30/30 | 9 → 9 | 26 → 21 |
| R3_revalidation_esp32 | 30/30 | 30/30 | 11 → 11 | 27 → 23 |
| nuit_unlock_refuse | 30/30 | 30/30 | 11 → 11 | 28 → 24 |

Le TLS ne modifie pas la décision de la carte (9 à 12 ms). L'écart d'aller-retour de `valide_set_led` (131 → 55 ms) n'est pas expliqué ; il n'est pas attribué au TLS. Fichiers : `results/carte_v2/nuit_fw_final/`.

### Campagne de jour, firmware v2 final (24/11/2026 à 11:58 UTC), 9 cas × 30 tours : 270/270 conformes, 0 ACK manquant

| Cas | 13/11 jour | v2 jour | Décision carte, médiane (ms) | Aller-retour, médiane (ms) |
|---|---|---|---|---|
| valide_set_led | 30/30 | 30/30 | 10 → 10 | 128 → 52 |
| signature_falsifiee | 30/30 | 30/30 | – | – |
| horodatage_120s | 30/30 | 30/30 | – | – |
| rejeu_original | 30/30 | 30/30 | 9 → 9 | 129 → 131 |
| rejeu_copie | 30/30 | 30/30 | – | – |
| R1_detecteur_pc | 30/30 | 30/30 | 11 → 11 | 66 → 71 |
| R2_moniteur_pc | 30/30 | 30/30 | 9 → 9 | 25 → 26 |
| R3_revalidation_esp32 | 30/30 | 30/30 | 11 → 11 | 28 → 29 |
| jour_unlock_autorise | 30/30 | 30/30 | 11 → 11 | 28 → 27 |

Même constat que de nuit : décision de la carte inchangée, aller-retour comparable, sauf `valide_set_led` (128 → 52 ms), non expliqué. La campagne a eu lieu après un redémarrage complet du PC et du broker (contrôles préalables : 4 gels à 0 écart, ping signé conforme). Fichiers : `results/carte_v2/jour_fw_final/`. Le 13/11, les campagnes de jour (`esp32_campagne_20261113_2040` et `_2055`) comprenaient une campagne incomplète (247/270, redémarrage de la carte), non utilisée ici ; la référence est celle de 20:55 (270/270).

### Cas ajoutés (30 essais chacun), `results/carte_v2/nuit_complete/`

| Cas | Conformes | Observé |
|---|---|---|
| Connexion sans mot de passe | 30/30 | « Not authorized » |
| Mauvais mot de passe | 30/30 | « Not authorized » |
| Sans TLS sur 8883 | 30/30 | aucune connexion |
| Sans TLS sur 1883 | 30/30 | connexion refusée |
| TLS avec une CA inconnue | 30/30 | échec de vérification du certificat |
| Connexion valide (témoin) | 30/30 | acceptée |
| Carte sans clé en NVS | 30/30 | aucun ACK ; après rechargement de la clé, ACK signé `allowed=True` |

Tests ponctuels (tâche 3) : broker présentant un autre certificat refusé par la carte (« Certificate verification failed ») et par le PC ; ACL vérifiées par distribution réelle des messages (11 cas conformes, `tools/verif_mqtt_auth.py`).

### Démarrage de la carte (10 redémarrages, 9 mesurés)

Connexion MQTT/TLS : 1 055 à 1 247 ms (médiane 1 221 ms). Synchronisation NTP prête 4,9 à 8,9 s après le démarrage, soit l'essentiel du délai avant la première commande acceptée. Le démarrage n° 9 n'a pas livré de statut en 60 s (cause non établie ; le journal du broker montre pourtant une connexion de la carte).

## 4. Résultats écartés, gardés à part, et défauts trouvés

- **Défaut de `CLEARKEY` (corrigé).** Après un `CLEARKEY`, la carte annonçait « clé effacée » mais gardait la clé en mémoire vive et continuait de signer et d'accepter les commandes jusqu'au redémarrage. Cause : `getString` ne modifie pas le tampon quand la clé est absente, et mon correctif de longueur (`strlen`) lisait ce tampon périmé. Correction : mise à zéro du tampon avant lecture. La tentative défectueuse (0/30 conformes) est conservée dans `cas_ajoutes_sans_cle_ESSAI1_defaut_firmware_clearkey.csv`. Ce défaut n'existait pas dans le firmware v1.
- **Défaut d'empreinte de la clé (corrigé).** Au premier chargement, la longueur lue en NVS comptait l'octet nul final : signatures valides (la clé est complétée par des zéros) mais empreinte fausse. Détecté en comparant l'empreinte de la carte à celle du PC.
- **Campagne de nuit avec l'ancien firmware** (`nuit_complete`, 270/270) : conservée, non mélangée à la campagne du firmware final (`nuit_fw_final`).
- **Ancien broker.** Le conteneur d'origine (`gracious_cohen`, configuration par défaut, anonyme) n'existe plus : il a disparu à son arrêt. Il peut être recréé à l'identique, mais il n'y a plus de retour arrière en une commande.

## 5. Limites restantes

- **Présence non revérifiée par la carte** : la règle de présence (`disable_alarm`) n'est appliquée que côté PC.
- **Déverrouillage simulé** : aucun relais câblé ; seule la LED du salon agit réellement.
- **Pas de chiffrement de la flash ni de secure boot** (volontairement non activés : fusibles irréversibles). Conséquence : la clé HMAC, le compte MQTT et le mot de passe MQTT en NVS sont lisibles par quiconque lit physiquement la flash.
- **NTP non authentifié** : une fausse heure NTP fausse à la fois le mode nuit et la validité des certificats.
- **Mot de passe Wi-Fi toujours dans le firmware** : seuls la clé HMAC et les identifiants MQTT en sont sortis. Les binaires v1 et v2 contiennent le mot de passe Wi-Fi ; les binaires v1 contiennent en plus la clé HMAC. Ne pas les publier.
- **Clé HMAC non renouvelée** : la même clé a été chargée en NVS ; l'ancienne reste dans les binaires v1 et dans `build/`. Une rotation exige de changer `MQTT_HMAC_KEY` côté PC.
- **Accès physique à l'USB** : `CLEARKEY` et `SETKEY` ne sont pas authentifiés ; qui branche un câble peut effacer la clé (la carte devient muette) puis en charger une autre.
- **Mots de passe et clés sur le disque du PC** : `secrets/mqtt_comptes.json` et les clés privées sont en clair, hors versionnement et hors gel.
- **Fichiers du broker lisibles par tous dans le conteneur** (montage Windows) : `passwd` et `broker.key`. Mosquitto 2.1.4 émet un avertissement et annonce qu'une version future refusera de charger `passwd` dans cet état.
- **Mots de passe passés en argument** à `mosquitto_passwd` dans un conteneur temporaire.
- **Pas de renouvellement automatique des certificats** : broker au 22/11/2027, CA au 22/11/2031 ; changer la CA exige un nouveau téléversement.
- **Broker sans politique de redémarrage automatique.**
- **Binaire de la carte v1 non prouvé** : le fichier .ino a été modifié le 23/11 à 15:56 et le cache de l'IDE est vide ; les binaires de `firmware/v1_gele/` sont une recompilation, pas une preuve de ce qui tournait sur la carte.
- **Statut `esp32/etat` non signé** : informatif, à ne pas utiliser comme preuve ; seul le compte de la carte peut l'écrire (ACL).
- **Opérationnel** : chaque téléversement exige le bouton BOOT ; ouvrir le port COM peut redémarrer la carte ; le moniteur série d'Arduino doit être fermé.

## 6. Gel

`python tools/gel_carte_v2.py` (écrit `docs/gel_carte_v2.txt`) et `--verifier`. Contenu : source et binaires v1 et v2, `mosquitto.conf`, `aclfile`, `config/mqtt_client.json`, `certs/ca.crt`, `certs/broker.crt`, `mqtt_config.py`, `signing.py`, `policy.json`, outils de campagne. Exclus : `config/mosquitto/passwd`, `config/mosquitto/tls/broker.key`, `secrets/`, `secrets.h`. L'outil est distinct de `gel_version.py`, déjà gelé.

## 7. Commandes pour relancer

Pré-requis : fermer le moniteur série d'Arduino ; broker démarré (`docker ps` doit montrer `mosquitto_tls` sur 8883). S'il manque :

```
docker run -d --name mosquitto_tls -p 8883:8883 -v "C:/Users/projet2/projet/config/mosquitto:/mosquitto/config:ro" eclipse-mosquitto
```

```
cd C:\Users\projet2\projet
.\.venv\Scripts\python.exe tools\gel_carte_v2.py --verifier                 # avant : doit afficher 27 [ok]
.\.venv\Scripts\python.exe tools\gel_version.py --verifier                  # gel v2 (11 fichiers)
.\.venv\Scripts\python.exe tools\gel_version.py --gel v3 --verifier         # 26
.\.venv\Scripts\python.exe tools\gel_version.py --gel v3_integration --verifier   # 7

# campagne de nuit : entre 22:00 et 07:00 UTC (horloge du PC)
.\.venv\Scripts\python.exe tools\lancer_campagne_v2.py nuit --tours 30
# campagne de jour : entre 07:00 et 22:00 UTC
.\.venv\Scripts\python.exe tools\lancer_campagne_v2.py jour --tours 30

# cas ajoutés (même NOM que la campagne pour regrouper les résultats)
.\.venv\Scripts\python.exe tools\campagne_cas_v2.py connexions nuit --n 30
.\.venv\Scripts\python.exe tools\campagne_cas_v2.py sans-cle   nuit COM3 --n 30     # efface puis recharge la clé
.\.venv\Scripts\python.exe tools\campagne_cas_v2.py demarrages nuit COM3 --n 10

# vérifications ponctuelles
.\.venv\Scripts\python.exe tools\verif_mqtt_auth.py                          # comptes et ACL (11 cas)
.\.venv\Scripts\python.exe tools\verif_cle_v2.py --attendu avec_cle --attente 1
```

Résultats : `C:\Users\HP\projet_results\results\carte_v2\<NOM>\`. Une campagne avec des trous (carte muette, redémarrage) se conserve, s'explique, et se refait entièrement ; on ne mélange pas les deux.

Chargement de la clé et du compte (nouvelle carte ou NVS effacée) :

```
.\.venv\Scripts\python.exe tools\carte_cle_nvs.py charger COM3
.\.venv\Scripts\python.exe tools\carte_cle_nvs.py mqtt-charger COM3
.\.venv\Scripts\python.exe tools\carte_cle_nvs.py statut COM3        # empreinte attendue : 8f2d59e6
```

Téléversement (maintenir BOOT pendant l'opération) :

```
& "$env:LOCALAPPDATA\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe" compile --fqbn esp32:esp32:esp32 --output-dir $env:TEMP\v2_build esp32_firmware\esp32_monitor_v2
& "$env:LOCALAPPDATA\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe" upload -p COM3 --fqbn esp32:esp32:esp32 --input-dir $env:TEMP\v2_build
```
