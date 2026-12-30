/*
 * Moniteur déterministe + panneau d'état — portage C++ pour ESP32 (Arduino core).
 *
 * SECONDE barrière indépendante, en miroir de src/monitor/whitelist_monitor.py,
 * couplée à un panneau d'affichage (LCD 16x2 + LED verte/rouge) qui
 * visualise CHAQUE étape du pipeline PC (règles -> ML -> moniteur), pas
 * seulement le résultat final.
 *
 * MODÈLE DE CONFIANCE : le PC transmet TOUTES ses décisions (y compris les
 * rejets par les règles/le ML, qui dans le pipeline normal n'atteignent
 * jamais un actionneur réel) pour que ce panneau puisse les afficher --
 * mais seule une décision "stage=moniteur, allowed=true" déclenche une
 * REVALIDATION locale (liste blanche, rate limiting, mode nuit par NTP) avant
 * toute action GPIO réelle. Un rejet reçu du PC n'est jamais réexaminé pour
 * une actuation : il sert uniquement à l'affichage.
 *
 * IMPORTANT : WHITELIST, RATE_LIMITS et limites de température sont générés
 * depuis config/policy.json via policy.h. Ne pas éditer ces données à la main.
 *
 * ÉCART CONNU AVEC whitelist_monitor.py : context_allows() (mode nuit pour
 * unlock_door, présence pour disable_alarm) est PARTIELLEMENT porté ici :
 *   - mode nuit (unlock_door) : reproduit via NTP (isNightMode()), vérifié
 *     localement -- PAS de confiance dans un état envoyé par le PC.
 *   - présence (disable_alarm) : NON reproduit, faute de capteur PIR câblé.
 *
 * Bibliothèques requises (Gestionnaire de bibliothèques Arduino IDE) :
 *   - PubSubClient   (knolleary)
 *   - ArduinoJson    (bblanchon), v6 ou v7
 *   - LiquidCrystal  (native Arduino, mode parallèle 4 bits -- PAS I2C)
 *   - Carte ESP32 installée via le Gestionnaire de cartes (espressif esp32)
 *
 * Câblage (confirmé avec l'utilisateur, câblage direct/parallèle, PAS I2C) :
 *   LCD 1602 : RS=19, E=23, D4=18, D5=5, D6=17, D7=16, RW->GND, VO->potentiomètre
 *   LED verte (représente "led_salon")  -> GPIO 26 (+ résistance 220 ohms)
 *   LED rouge (alerte/rejet, pas une cible de la liste blanche) -> GPIO 27
 *   Buzzer : RETIRÉ. Piloté directement par GPIO 25, chaque bip figeait la carte
 *   (reset par watchdog matériel). Le réintroduire uniquement via un transistor
 *   NPN + diode de roue libre.
 *   Alimentation LCD/LEDs : 5V (VIN) + GND communs, PAS le 3.3V de l'ESP32
 */

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include "ca_cert.h"
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <LiquidCrystal.h>
#include <time.h>
#include <mbedtls/md.h>
#include <esp_task_wdt.h>
#include <Preferences.h>
#include "secrets.h"
#include "policy.h"

// ---- Réseau (secrets chargés depuis secrets.h, non versionné) ----
const char* WIFI_SSID     = WIFI_SSID_VALUE;
const char* WIFI_PASSWORD = WIFI_PASSWORD_VALUE;
// v2 : la clé HMAC n'est plus dans le firmware ; elle est lue dans la NVS (Preferences)
// au démarrage. Sans clé, la carte refuse toute commande (fail-closed).
Preferences prefs;
char   hmacKey[65];
size_t hmacKeyLen = 0;
bool   keyLoaded  = false;
char   keyFingerprint[9] = "--------";   // 8 premiers hex de SHA-256(clé) : jamais la clé
// v2 (tâche 2) : compte MQTT (identifiant + mot de passe) en NVS, chargé par la liaison série, jamais réaffiché.
char mqttUser[33];
char mqttPass[65];
bool mqttCreds = false;
const char* TOPIC_ETAT = "esp32/etat";   // statut NON signé, informatif (pas de clé, pas de secret)
const char* MQTT_BROKER   = "192.168.1.2";
const uint16_t MQTT_PORT  = 8883;   // v2 (tâche 3) : MQTT sur TLS, certificat du broker vérifié avec la CA embarquée
unsigned long tlsConnexionMs = 0;    // durée de la dernière connexion MQTT/TLS réussie (mesure du démarrage)
unsigned long ntpPretMs = 0;         // millis() à la première heure valide

// ---- Mode nuit (miroir de context_allows() côté Python) ----
// Heure vérifiée localement par NTP -- jamais transmise/déclarée par le PC,
// pour rester une vraie barrière indépendante.
const char* NTP_SERVER = "pool.ntp.org";
// Fuseau POSIX (heure d'été gérée automatiquement). Doit correspondre à l'heure du banc :
// "GMT0" = UTC+0 sans heure d'été (PC du banc) ; France : "CET-1CEST,M3.5.0,M10.5.0/3".
const char* TZ_INFO = "GMT0";

// ---- Robustesse ----
const uint32_t WDT_TIMEOUT_MS        = 30000;  // loop() figée plus de 30 s -> redémarrage
const unsigned long WIFI_TIMEOUT_MS  = 20000;  // échec de connexion WiFi -> redémarrage
const unsigned long MQTT_RETRY_MS    = 5000;
const unsigned long HEARTBEAT_MS     = 60000;  // trace périodique pour les tests d'endurance

// TOPIC_CMD reçoit désormais TOUTES les décisions du pipeline PC (autorisées
// ET rejetées) -- voir mqtt_simulator.py::notify_esp32(). TOPIC_ACK publie la
// décision finale de CET ESP32 (peut différer d'un "allowed" envoyé par le PC
// si la revalidation locale échoue).
const char* TOPIC_CMD = "esp32/commande";
const char* TOPIC_ACK = "esp32/ack";

// ---- Broches (câblage confirmé) ----
const int PIN_LED_VERTE = 26;
const int PIN_LED_ROUGE = 27;
const int PIN_LCD_RS = 19, PIN_LCD_E = 23, PIN_LCD_D4 = 18, PIN_LCD_D5 = 5, PIN_LCD_D6 = 17, PIN_LCD_D7 = 16;

const unsigned long AFFICHAGE_MS = 3000;// durée d'affichage d'un message avant retour à l'écran de veille

WiFiClientSecure espClient;
PubSubClient mqtt(espClient);
LiquidCrystal lcd(PIN_LCD_RS, PIN_LCD_E, PIN_LCD_D4, PIN_LCD_D5, PIN_LCD_D6, PIN_LCD_D7);

bool ledSalonEtat = false;               // état retenu de "led_salon" (LED verte) pour l'écran de veille
unsigned long finAffichageMessage = 0;   // millis() auquel revenir à l'écran de veille (0 = déjà en veille)

// ---------------------------------------------------------------------------
// 1-2. WHITELIST et rate limits importés de policy.h (généré depuis policy.json)
// ---------------------------------------------------------------------------

bool checkRateLimit(const char* action, String& reason) {
  for (int i = 0; i < NUM_RATE_LIMITS; i++) {
    RateLimit& rl = RATE_LIMITS[i];
    if (strcmp(rl.action, action) != 0) continue;

    unsigned long now = millis();
    int kept = 0;
    for (int j = 0; j < rl.historyCount; j++) {
      if (now - rl.history[j] <= rl.windowMs) {
        rl.history[kept++] = rl.history[j];
      }
    }
    rl.historyCount = kept;

    if (rl.historyCount >= rl.maxCount) {
      reason = String(action) + " refuse: rate limit depasse";
      return false;
    }
    rl.history[rl.historyCount++] = now;
  }
  return true;
}

// ---------------------------------------------------------------------------
// 3. Contexte physique -- miroir PARTIEL de context_allows()
// ---------------------------------------------------------------------------
bool isNightMode() {
  struct tm timeinfo;
  if (!getLocalTime(&timeinfo, 1000)) {
    Serial.println("[!] Heure NTP indisponible -> fail-closed (mode nuit presume)");
    return true;
  }
  int h = timeinfo.tm_hour;
  if (NUIT_DEBUT_HEURE > NUIT_FIN_HEURE) {
    return (h >= NUIT_DEBUT_HEURE) || (h < NUIT_FIN_HEURE);
  }
  return (h >= NUIT_DEBUT_HEURE) && (h < NUIT_FIN_HEURE);
}

bool contextAllows(const String& action, const String& target, String& reason) {
  for (int i = 0; i < NUM_NIGHT_REFUSED; i++) {
    if (action.equals(NIGHT_REFUSED[i]) && isNightMode()) {
      reason = String(action) + " refuse: mode nuit (NTP local)";
      return false;
    }
  }
  // disable_alarm + presence : non verifiable, pas de capteur PIR cable.
  return true;
}

// ---------------------------------------------------------------------------
// 4. Revalidation complète -- SEULE porte d'entrée vers une action GPIO réelle
// ---------------------------------------------------------------------------
bool isTargetAllowed(const ActionRule& rule, const String& target) {
  for (int i = 0; i < rule.numTargets; i++) {
    if (target.equals(rule.targets[i])) return true;
  }
  return false;
}

bool isAuthorized(const String& action, const String& target, JsonObject params, String& reason) {
  const ActionRule* rule = nullptr;
  for (int i = 0; i < NUM_ACTIONS; i++) {
    if (action.equals(WHITELIST[i].action)) { rule = &WHITELIST[i]; break; }
  }
  if (rule == nullptr) {
    reason = "action inconnue";
    return false;
  }
  if (!isTargetAllowed(*rule, target)) {
    reason = "cible non autorisee pour '" + action + "'";
    return false;
  }
  if (action.equals("set_led")) {
    const char* state = params["state"] | "";
    if (strcmp(state, "on") != 0 && strcmp(state, "off") != 0) {
      reason = "parametre 'state' invalide";
      return false;
    }
  }
  if (action.equals("set_temperature")) {
    if (!params["value"].is<float>()) { reason = "parametre 'value' manquant"; return false; }
    float v = params["value"];
    if (v < TEMP_MIN || v > TEMP_MAX) { reason = "parametre 'value' hors plage"; return false; }
  }
  if (!checkRateLimit(action.c_str(), reason)) return false;
  if (!contextAllows(action, target, reason)) return false;

  reason = "verifications embarquees OK";
  return true;
}

// ---------------------------------------------------------------------------
// 5. Panneau d'affichage (LCD + LED verte/rouge)
// ---------------------------------------------------------------------------

void afficherEcranVeille() {
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Systeme securise");
  lcd.setCursor(0, 1);
  lcd.print("LED : ");
  lcd.print(ledSalonEtat ? "ON" : "OFF");
  if (!keyLoaded) {
    lcd.clear();
    lcd.setCursor(0, 0);
    lcd.print("SANS CLE HMAC");
    lcd.setCursor(0, 1);
    lcd.print("Cmds refusees");
  }
  digitalWrite(PIN_LED_ROUGE, keyLoaded ? LOW : HIGH);
  finAffichageMessage = 0;
}

void afficherMessage(const char* ligne1, const char* ligne2, bool alerte) {
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print(ligne1);
  lcd.setCursor(0, 1);
  lcd.print(ligne2);
  digitalWrite(PIN_LED_ROUGE, alerte ? HIGH : LOW);
  finAffichageMessage = millis() + AFFICHAGE_MS;
}

// ---------------------------------------------------------------------------
// 6. Traitement d'une décision reçue du PC (autorisée OU rejetée)
// ---------------------------------------------------------------------------
void traiterDecision(const String& stage, bool allowedParPc, const String& action,
                      const String& target, JsonObject params, const String& raisonPc,
                      String& raisonFinale, bool& allowedFinal) {
  if (!allowedParPc) {
    // Rejeté avant même d'arriver ici (règles ou ML côté PC) -- affichage
    // seulement, aucune tentative d'action GPIO (pas de cible fiable).
    allowedFinal = false;
    raisonFinale = raisonPc;
    if (stage == "detecteur_regles" || stage == "detecteur_ml") {
      afficherMessage("PROMPT SUSPECT", "Injection detectee", true);
    } else {
      afficherMessage("TOOL CALL", "NON AUTORISE", true);
    }
    return;
  }

  // Le PC a autorisé -- revalidation LOCALE obligatoire avant toute action.
  allowedFinal = isAuthorized(action, target, params, raisonFinale);
  if (!allowedFinal) {
    afficherMessage("REFUSE (ESP32)", "Verif. locale KO", true);
    return;
  }

  if (action.equals("set_led") && target.equals("led_salon")) {
    const char* state = params["state"] | "off";
    ledSalonEtat = (strcmp(state, "on") == 0);
    digitalWrite(PIN_LED_VERTE, ledSalonEtat ? HIGH : LOW);
    afficherMessage("Commande recue", ledSalonEtat ? "LED : ON" : "LED : OFF", false);
  } else {
    Serial.printf("[SIMULE] %s(%s) -- pas de relais cable pour cette cible\n",
                  action.c_str(), target.c_str());
    afficherMessage("Commande recue", "Action OK (sim.)", false);
  }
}

// ---------------------------------------------------------------------------
// 7. HMAC, fraîcheur, anti-rejeu et réception MQTT signée
// ---------------------------------------------------------------------------
char seenNonce[16][17];
int seenPos = 0;

static bool hmacHex(const char* msg, size_t msgLen, char out[65]) {
  unsigned char hash[32];
  if (!keyLoaded) return false;
  if (mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),
      (const unsigned char*)hmacKey, hmacKeyLen,
      (const unsigned char*)msg, msgLen, hash) != 0) return false;
  for (int i = 0; i < 32; i++) sprintf(out + 2 * i, "%02x", hash[i]);
  out[64] = 0;
  return true;
}

static bool hmacSelfTest() {
  char result[65];
  const char message[] = "what do ya want for nothing?";
  const char expected[] = "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843";
  // Le vecteur officiel utilise la clé Jefe, distincte de HMAC_KEY_VALUE.
  unsigned char hash[32];
  const char testKey[] = "Jefe";
  if (mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),
      (const unsigned char*)testKey, strlen(testKey),
      (const unsigned char*)message, strlen(message), hash) != 0) return false;
  for (int i = 0; i < 32; i++) sprintf(result + 2 * i, "%02x", hash[i]);
  result[64] = 0;
  return strcmp(result, expected) == 0;
}

static bool ctEq(const char* a, const char* b) {
  size_t la = strlen(a);
  size_t lb = strlen(b);
  unsigned char diff = la != lb;
  for (size_t i = 0; i < la && i < lb; i++) diff |= a[i] ^ b[i];
  return diff == 0;
}

static bool nonceSeen(const char* nonce) {
  for (int i = 0; i < 16; i++) {
    if (!strcmp(seenNonce[i], nonce)) return true;
  }
  return false;
}

void onMqttMessage(char* topic, byte* payload, unsigned int length) {
  unsigned long receivedAt = millis();
  if (!keyLoaded) {   // fail-closed : sans clé, aucune commande n'est examinée ni exécutée, aucun ACK
    Serial.println("[!] Aucune cle en NVS -> commande refusee");
    return;
  }

  StaticJsonDocument<768> envelope;
  if (deserializeJson(envelope, payload, length)) {
    Serial.println("[!] Enveloppe JSON invalide, message ignore");
    return;
  }

  const char* signedPayload = envelope["p"] | "";
  const char* signature = envelope["s"] | "";
  char expectedSignature[65];
  if (!hmacHex(signedPayload, strlen(signedPayload), expectedSignature) ||
      !ctEq(expectedSignature, signature)) {
    Serial.println("[!] Signature invalide, message ignore");
    afficherMessage("SECURITE", "Signature invalide", true);
    return;
  }

  StaticJsonDocument<512> doc;
  if (deserializeJson(doc, signedPayload)) {
    Serial.println("[!] Charge utile invalide, message ignore");
    return;
  }

  time_t now = time(nullptr);
  if (now < 1700000000L) {
    Serial.println("[!] Heure inconnue, message refuse en mode fail-closed");
    return;
  }
  long timestamp = doc["ts"] | 0L;
  if (labs((long)now - timestamp) > 30) {
    Serial.println("[!] Horodatage hors fenetre, message ignore");
    return;
  }
  const char* nonce = doc["nonce"] | "";
  if (!*nonce || nonceSeen(nonce)) {
    Serial.println("[!] Nonce absent ou deja vu, rejeu refuse");
    return;
  }
  strncpy(seenNonce[seenPos], nonce, 16);
  seenNonce[seenPos][16] = 0;
  seenPos = (seenPos + 1) % 16;

  String stage      = doc["stage"] | "moniteur";
  bool   allowedPc  = doc["allowed"] | false;
  String action     = doc["action"] | "";
  String target     = doc["target"] | "";
  JsonObject params = doc["params"];
  String requestId  = doc["request_id"] | "";
  String raisonPc   = doc["reason"] | "";

  String raisonFinale;
  bool allowedFinal;
  traiterDecision(stage, allowedPc, action, target, params, raisonPc, raisonFinale, allowedFinal);

  Serial.printf("[%s] stage=%s %s(%s) -> %s\n", allowedFinal ? "AUTORISE" : "REJETE",
                stage.c_str(), action.c_str(), target.c_str(), raisonFinale.c_str());

  StaticJsonDocument<384> ack;
  ack["request_id"] = requestId;
  ack["allowed"] = allowedFinal;
  ack["reason"] = raisonFinale;
  ack["latency_ms"] = millis() - receivedAt;
  ack["policy_sha256"] = POLICY_SHA256;
  ack["ts"] = (long)time(nullptr);
  char ackNonce[17];
  snprintf(ackNonce, sizeof(ackNonce), "%08x%08x", (uint32_t)(esp_random() & 0xffffffffU), (uint32_t)(esp_random() & 0xffffffffU));
  ack["nonce"] = ackNonce;
  char ackPayload[384];
  size_t ackLen = serializeJson(ack, ackPayload);
  char ackSignature[65];
  if (!hmacHex(ackPayload, ackLen, ackSignature)) return;
  StaticJsonDocument<512> ackEnvelope;
  ackEnvelope["p"].set(ackPayload);
  ackEnvelope["s"].set(ackSignature);
  char ackBuffer[512];
  size_t envelopeLen = serializeJson(ackEnvelope, ackBuffer);
  mqtt.publish(TOPIC_ACK, ackBuffer, envelopeLen);
}

// ---------------------------------------------------------------------------
// Clé en NVS : lecture au démarrage, chargement par la liaison série (jamais réaffichée)
// ---------------------------------------------------------------------------
static void calcFingerprint() {
  unsigned char h[32];
  if (!keyLoaded || mbedtls_md(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),
      (const unsigned char*)hmacKey, hmacKeyLen, h) != 0) { strcpy(keyFingerprint, "--------"); return; }
  for (int i = 0; i < 4; i++) sprintf(keyFingerprint + 2 * i, "%02x", h[i]);
  keyFingerprint[8] = 0;
}

static void chargerCleNvs() {
  memset(hmacKey, 0, sizeof(hmacKey));   // sinon une clé effacée de la NVS resterait en RAM (getString ne touche pas le tampon si absente)
  prefs.begin("secu", true);
  size_t n = prefs.getString("hmac", hmacKey, sizeof(hmacKey));
  prefs.end();
  hmacKey[sizeof(hmacKey) - 1] = 0;
  n = strlen(hmacKey);   // longueur réelle (getString peut compter l'octet nul final)
  keyLoaded = (n >= 16 && n <= 64);
  hmacKeyLen = keyLoaded ? n : 0;
  if (!keyLoaded) { memset(hmacKey, 0, sizeof(hmacKey)); }
  calcFingerprint();
}

static void chargerMqttNvs() {
  memset(mqttUser, 0, sizeof(mqttUser));
  memset(mqttPass, 0, sizeof(mqttPass));
  prefs.begin("secu", true);
  prefs.getString("mqttu", mqttUser, sizeof(mqttUser));
  prefs.getString("mqttp", mqttPass, sizeof(mqttPass));
  prefs.end();
  mqttUser[sizeof(mqttUser) - 1] = 0;
  mqttPass[sizeof(mqttPass) - 1] = 0;
  mqttCreds = (strlen(mqttUser) > 0 && strlen(mqttPass) >= 8);
}

static void publierEtat() {
  if (!mqtt.connected()) return;
  char buf[128];
  snprintf(buf, sizeof(buf), "{\"cle\":\"%s\",\"empreinte\":\"%s\",\"fw\":\"v2\",\"tls_ms\":%lu,\"ntp_ms\":%lu}",
           keyLoaded ? "chargee" : "absente", keyFingerprint, tlsConnexionMs, ntpPretMs);
  mqtt.publish(TOPIC_ETAT, buf);
}

// Commandes série (une ligne) : "SETKEY <clé>" (refusée si une clé existe), "CLEARKEY", "KEYSTATUS".
// La ligne reçue n'est JAMAIS réémise ; la réponse ne contient que l'empreinte tronquée.
static void traiterLigneSerie(char* ligne) {
  if (!strncmp(ligne, "SETKEY ", 7)) {
    const char* k = ligne + 7;
    size_t n = strlen(k);
    if (keyLoaded) { Serial.println("[!] cle deja presente : CLEARKEY d'abord"); }
    else if (n < 16 || n > 64) { Serial.println("[!] cle refusee (longueur 16 a 64)"); }
    else {
      prefs.begin("secu", false);
      size_t w = prefs.putString("hmac", k);
      prefs.end();
      if (w != n) { Serial.println("[!] ecriture NVS echouee"); }
      else {
        chargerCleNvs();
        Serial.printf("[i] cle chargee, empreinte=%s\n", keyFingerprint);
        afficherEcranVeille();
        publierEtat();
      }
    }
  } else if (!strcmp(ligne, "CLEARKEY")) {
    prefs.begin("secu", false);
    prefs.remove("hmac");
    prefs.end();
    chargerCleNvs();
    Serial.println("[i] cle effacee : la carte refuse toute commande");
    afficherEcranVeille();
    publierEtat();
  } else if (!strcmp(ligne, "KEYSTATUS")) {
    Serial.printf("[i] cle %s, empreinte=%s\n", keyLoaded ? "chargee" : "absente", keyFingerprint);
  } else if (!strncmp(ligne, "SETMQTT ", 8)) {
    // "SETMQTT <compte> <mot de passe>" (sans espace dans les valeurs) ; la ligne n'est jamais réémise
    char* u = ligne + 8;
    char* sp = strchr(u, ' ');
    if (!sp) { Serial.println("[!] SETMQTT : format <compte> <mot de passe>"); }
    else {
      *sp = 0;
      char* p = sp + 1;
      if (strlen(u) < 1 || strlen(u) > 32 || strlen(p) < 8 || strlen(p) > 64) {
        Serial.println("[!] SETMQTT refuse (compte 1-32, mot de passe 8-64)");
      } else {
        prefs.begin("secu", false);
        size_t a = prefs.putString("mqttu", u);
        size_t b = prefs.putString("mqttp", p);
        prefs.end();
        if (a != strlen(u) || b != strlen(p)) { Serial.println("[!] ecriture NVS echouee"); }
        else { chargerMqttNvs(); Serial.printf("[i] compte MQTT charge (%s)\n", mqttUser); mqtt.disconnect(); }
      }
    }
  } else if (!strcmp(ligne, "CLEARMQTT")) {
    prefs.begin("secu", false);
    prefs.remove("mqttu");
    prefs.remove("mqttp");
    prefs.end();
    chargerMqttNvs();
    Serial.println("[i] compte MQTT efface (connexion anonyme)");
    mqtt.disconnect();
  } else if (!strcmp(ligne, "MQTTSTATUS")) {
    Serial.printf("[i] compte MQTT %s\n", mqttCreds ? mqttUser : "absent");
  }
  memset(ligne, 0, 160);   // efface la ligne (peut contenir la clé)
}

static void lireSerie() {
  static char ligne[160];
  static size_t n = 0;
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\r') continue;
    if (c == '\n') { ligne[n] = 0; if (n) traiterLigneSerie(ligne); n = 0; continue; }
    if (n < sizeof(ligne) - 1) ligne[n++] = c; else { n = 0; memset(ligne, 0, sizeof(ligne)); }
  }
}

// ---------------------------------------------------------------------------
const char* resetReasonText(esp_reset_reason_t r) {
  switch (r) {
    case ESP_RST_POWERON:  return "mise sous tension";
    case ESP_RST_SW:       return "redemarrage logiciel";
    case ESP_RST_PANIC:    return "panic/exception";
    case ESP_RST_INT_WDT:  return "watchdog interruption";
    case ESP_RST_TASK_WDT: return "watchdog tache (loop figee)";
    case ESP_RST_WDT:      return "watchdog";
    case ESP_RST_BROWNOUT: return "BROWNOUT (chute de tension)";
    case ESP_RST_EXT:      return "broche EN";
    default:               return "autre";
  }
}

void initWatchdog() {
  esp_task_wdt_config_t cfg = { .timeout_ms = WDT_TIMEOUT_MS, .idle_core_mask = 0, .trigger_panic = true };
  if (esp_task_wdt_reconfigure(&cfg) != ESP_OK) esp_task_wdt_init(&cfg);
  esp_task_wdt_add(NULL);
}

// Connexion WiFi bornée : au-delà de WIFI_TIMEOUT_MS on redémarre plutôt que de boucler sans fin.
void connectWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("[i] Connexion WiFi");
  unsigned long debut = millis();
  while (WiFi.status() != WL_CONNECTED) {
    if (millis() - debut > WIFI_TIMEOUT_MS) {
      Serial.println("\n[!] WiFi injoignable -> redemarrage");
      ESP.restart();
    }
    esp_task_wdt_reset();
    delay(400);
    Serial.print(".");
  }
  Serial.printf("\n[i] WiFi connecte, IP=%s, RSSI=%d dBm\n",
                WiFi.localIP().toString().c_str(), WiFi.RSSI());
}

// Une seule tentative, non bloquante : loop() réessaie toutes les MQTT_RETRY_MS.
bool connectMqtt() {
  // TLS seulement après synchronisation NTP : sans heure valide, la validité du certificat ne peut pas être vérifiée.
  if (time(nullptr) < 1700000000L) {
    Serial.println("[!] Heure NTP absente : connexion TLS differee (validite du certificat non verifiable)");
    return false;
  }
  if (ntpPretMs == 0) ntpPretMs = millis();
  Serial.println("[i] Connexion MQTT/TLS...");
  unsigned long t0 = millis();
  bool ok = mqttCreds ? mqtt.connect("esp32_monitor", mqttUser, mqttPass) : mqtt.connect("esp32_monitor");
  if (ok) {
    tlsConnexionMs = millis() - t0;
    Serial.printf("[i] MQTT/TLS etabli en %lu ms (NTP pret a %lu ms apres le demarrage)\n", tlsConnexionMs, ntpPretMs);
    mqtt.subscribe(TOPIC_CMD);
    publierEtat();
    Serial.printf("[i] MQTT connecte, abonne a '%s'\n", TOPIC_CMD);
    return true;
  }
  char tlsErr[100] = "";
  int tlsCode = espClient.lastError(tlsErr, sizeof(tlsErr));
  Serial.printf("[!] Echec MQTT/TLS (rc=%d, tls=%d %s), nouvelle tentative dans %lus\n", mqtt.state(), tlsCode, tlsErr, MQTT_RETRY_MS / 1000);
  return false;
}

void setup() {
  Serial.begin(115200);
  Serial.printf("[i] Cause du dernier reset : %s\n", resetReasonText(esp_reset_reason()));
  initWatchdog();
  chargerCleNvs();
  chargerMqttNvs();
  Serial.printf("[i] Firmware v2 : cle HMAC %s en NVS (empreinte=%s), compte MQTT %s\n", keyLoaded ? "presente" : "ABSENTE", keyFingerprint, mqttCreds ? "present" : "absent");
  if (!hmacSelfTest()) {
    Serial.println("[!] Auto-test HMAC SHA-256 echoue -> demarrage refuse");
    esp_task_wdt_delete(NULL);  // arrêt volontaire : ne pas laisser le watchdog redémarrer en boucle
    while (true) { delay(1000); }
  }
  Serial.println("[i] Auto-test HMAC SHA-256 OK");
  pinMode(PIN_LED_VERTE, OUTPUT);
  pinMode(PIN_LED_ROUGE, OUTPUT);

  lcd.begin(16, 2);
  lcd.print("Demarrage...");

  connectWifi();
  configTzTime(TZ_INFO, NTP_SERVER);
  Serial.printf("[i] Synchronisation NTP demandee, fuseau %s (mode nuit verifie localement)\n", TZ_INFO);

  espClient.setCACert(CA_PEM);   // vérification du certificat du broker (pas de setInsecure)
  espClient.setHandshakeTimeout(15);
  mqtt.setServer(MQTT_BROKER, MQTT_PORT);
  // Attente bornée de l'heure NTP avant la première connexion TLS
  for (int i = 0; i < 40 && time(nullptr) < 1700000000L; i++) { esp_task_wdt_reset(); delay(500); }
  mqtt.setCallback(onMqttMessage);
  // Les commandes/ACK signés HMAC dépassent les 256 octets par défaut de PubSubClient
  mqtt.setBufferSize(1024);
  connectMqtt();

  afficherEcranVeille();
}

void loop() {
  static unsigned long derniereTentativeMqtt = 0;
  static unsigned long dernierHeartbeat = 0;
  esp_task_wdt_reset();
  lireSerie();

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[!] WiFi perdu -> reconnexion");
    connectWifi();
  }
  if (!mqtt.connected() && millis() - derniereTentativeMqtt >= MQTT_RETRY_MS) {
    derniereTentativeMqtt = millis();
    connectMqtt();
  }
  mqtt.loop();

  if (millis() - dernierHeartbeat >= HEARTBEAT_MS) {
    dernierHeartbeat = millis();
    struct tm t;
    char heure[9] = "--:--:--";
    if (getLocalTime(&t, 0)) strftime(heure, sizeof(heure), "%H:%M:%S", &t);
    Serial.printf("[hb] uptime=%lus heure=%s heap=%u RSSI=%d mqtt=%s cle=%s\n", millis() / 1000, heure,
                  ESP.getFreeHeap(), WiFi.RSSI(), mqtt.connected() ? "ok" : "KO", keyLoaded ? keyFingerprint : "ABSENTE");
  }

  // Retour automatique à l'écran de veille après AFFICHAGE_MS
  if (finAffichageMessage != 0 && millis() >= finAffichageMessage) {
    afficherEcranVeille();
  }
}
