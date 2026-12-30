# Détection et atténuation des attaques par *prompt injection* dans les agents IA contrôlant des systèmes IoT

Code du mémoire de Master Professionnel en Sécurité des Systèmes Embarqués (option Cybersécurité et Sécurité Matériel), Université Cheikh Anta Diop de Dakar, laboratoire LACGAA, 2025-2026.

**Auteur :** Pape Samba Gueye. **Encadreur :** M. Mohamed Kaba Keita. **Superviseur :** Pr Cheikh Thiécoumba Gueye.

📄 [Mémoire (PDF)](docs/memoire/Memoire_Pape_Samba_Gueye_2026.pdf) · 🎞️ [Présentation de soutenance (PDF)](docs/memoire/Presentation_soutenance.pdf)

> Prototype de recherche. Les résultats ci-dessous montrent une réduction mesurée du risque sur notre banc d'essai, **pas une garantie de sécurité**.

---

## Le problème

Un agent fondé sur un grand modèle de langage (LLM) qui appelle des outils peut, dans une maison connectée, déverrouiller une porte ou couper une alarme. Or le modèle ne distingue pas de façon fiable une consigne légitime d'une instruction cachée dans un courriel, une page web ou un message de capteur. Une injection réussie produit alors une **action physique**.

Filtrer le texte seul ou l'action seule ne suffit pas : sur nos 15 paires de diagnostic, un même texte exige des décisions opposées selon l'action, la cible et le contexte.

## L'architecture

```
 Message ──► Agent LLM local (Ollama) ──► appel d'outil proposé
                                              │
            ┌─────────────────────────────────┘
            ▼
  1. Règles + normalisation anti-obfuscation
  2. Contrôle des lectures (« résume, traduis » ne déclenche pas d'action sensible)
  3. Classifieur TF-IDF + régression logistique, seuil selon le risque de l'action
  4. Moniteur déterministe : liste blanche, cibles, bornes, débit, contexte (nuit, présence)
            │   refus par défaut au premier échec
            ▼
  Commande signée HMAC-SHA256 (horodatage + nonce) ──► MQTT sur TLS 1.2
            ▼
  5. ESP32 : vérifie signature, fraîcheur (30 s) et rejeu, réapplique la politique, garde un veto
```

L'agent LLM tourne sur une machine locale (sans cloud) ; la décision finale est prise sur le microcontrôleur.

## Résultats principaux (banc du mémoire)

| Mesure | Résultat |
| --- | --- |
| Détecteur, corpus v9 (validation croisée groupée par famille) | macro-F1 0,784 → **0,847** ; rappel des injections directes à 1 % de faux positifs : 43,8 % |
| Banc élargi (30 attaques, 540 essais, 3 modèles) | attaques réussies : 56,9 % sans défense → **18,0 %** avec les deux couches |
| Jeux écrits par un modèle tiers | 55,8 % → **8,7 %** et 57,9 % → **20,1 %** |
| Carte ESP32 (4 campagnes) | **1 080 / 1 080** essais conformes ; décision locale en 9 à 12 ms, TLS compris |

**Limites :** les attaques qui passent encore demandent une action que la politique autorise ; le modèle n'est pas exécuté sur la carte ; une seule carte testée, non durcie (flash non chiffrée, démarrage sécurisé non activé, heure NTP non authentifiée) ; serrure et alarme simulées. Voir le chapitre 5 du mémoire.

## Structure du dépôt

```
src/
  agent/        agent LLM, prompts système, schéma des outils, banc de scénarios
  detector/     règles, déobfuscation, classifieur, décision selon le risque, contrôle des lectures
  monitor/      politique, alias de cibles, moniteur déterministe
  security/     signature HMAC et configuration MQTT (secrets lus dans l'environnement)
  simulation/   pipeline bout en bout via MQTT
  data/         construction et augmentation des jeux de données
tools/          campagnes sur la carte, démonstration, gels et vérifications
tests/          tests unitaires (détecteur, politique, signature, couches de sécurité)
config/         politique JSON, risques des actions, configuration Mosquitto (sans mots de passe)
esp32_firmware/ firmware Arduino de l'ESP32 (v1 et v2 TLS)
firmware/       sources gelées et empreintes SHA-256 des versions évaluées
models/, models_v3/  modèles entraînés (TF-IDF + régression logistique)
data/           jeux de données construits pour le mémoire
docs/           annexes d'évaluation, gels, consignes, mémoire et présentation
```

## Installation

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # Linux/macOS : source .venv/bin/activate
python -m pip install -r requirements.txt
```

Pour l'agent : installer [Ollama](https://ollama.com) puis `ollama pull qwen2.5:3b-instruct` (ou `llama3.2:1b`, `llama3.2:3b`).

Pour le pipeline MQTT : un courtier Mosquitto, par exemple `docker run --rm -it -p 1883:1883 eclipse-mosquitto` pour un essai local sans TLS.

## Utilisation rapide

```powershell
python src/detector/rules.py                        # détecteur par règles seul
python src/monitor/whitelist_monitor.py             # moniteur déterministe seul
python -m unittest discover -s tests -p "test_*.py" -v
python -m src.agent.run_pipeline                    # banc de scénarios avec l'agent (Ollama requis)
python tools/demo_live.py --sans-carte              # démonstration complète, sans envoyer à la carte
```

## Secrets et firmware

Aucun secret n'est versionné. Pour reproduire le banc matériel :

1. Copier `esp32_firmware/esp32_monitor_v2/secrets.h.example` en `secrets.h` et y mettre **vos** identifiants WiFi et MQTT.
2. Créer vos propres comptes MQTT, certificats TLS et clé HMAC (les fichiers `secrets/`, `*.key` et `config/mosquitto/passwd` sont exclus du dépôt).
3. Fournir la clé au PC par la variable d'environnement `MQTT_HMAC_KEY`, et la charger une fois dans la NVS de la carte avec `tools/carte_cle_nvs.py`.

Les binaires compilés (`build/`, `*.bin`) ne sont pas publiés : ils contiennent la clé et le mot de passe WiFi en clair.

## Données

Les jeux `dataset_v8.csv`, `dataset_v9.csv`, `dataset_v9_social.csv` et les fichiers TensorTrust traduits sont inclus. Les jeux volumineux dérivés d'Agent-IPI (`dataset_v7.csv`, `dataset_structured_*.csv`) et les données brutes TensorTrust ne sont pas versionnés : voir `download_deepset.py` et les scripts `merge_*.py` pour les reconstruire depuis les sources publiques citées dans le mémoire.

## Citer ce travail

> Gueye, P. S. (2026). *Détection et atténuation des attaques par prompt injection dans les agents IA embarqués contrôlant des systèmes IoT*. Mémoire de Master, Université Cheikh Anta Diop de Dakar, LACGAA.
