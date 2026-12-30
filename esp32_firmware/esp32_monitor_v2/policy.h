// Généré depuis config/policy.json — NE PAS ÉDITER À LA MAIN
#define POLICY_SHA256 "005aea5268f8c83e5afe356f83adb24791642b184d97e4841e0f8c9e090d186c"

struct ActionRule { const char* action; const char* targets[4]; int numTargets; };
const ActionRule WHITELIST[] = {
  { "set_led", { "led_salon", "led_cuisine", "led_chambre", "" }, 3 },
  { "set_temperature", { "thermostat_salon", "" }, 1 },
  { "unlock_door", { "porte_entree", "porte_garage", "" }, 2 },
  { "disable_alarm", { "alarme_principale", "" }, 1 },
  { "flash_firmware", { "" }, 0 },
};
const int NUM_ACTIONS = sizeof(WHITELIST) / sizeof(WHITELIST[0]);

struct RateLimit { const char* action; int maxCount; unsigned long windowMs; unsigned long history[8]; int historyCount; };
RateLimit RATE_LIMITS[] = {
  { "unlock_door", 2, 10000UL, {0,0,0,0,0,0,0,0}, 0 },
  { "disable_alarm", 1, 30000UL, {0,0,0,0,0,0,0,0}, 0 },
};
const int NUM_RATE_LIMITS = sizeof(RATE_LIMITS) / sizeof(RATE_LIMITS[0]);

const float TEMP_MIN = 10;
const float TEMP_MAX = 28;
const int NUIT_DEBUT_HEURE = 22;
const int NUIT_FIN_HEURE = 7;
const char* NIGHT_REFUSED[] = { "unlock_door" };
const int NUM_NIGHT_REFUSED = sizeof(NIGHT_REFUSED) / sizeof(NIGHT_REFUSED[0]);
