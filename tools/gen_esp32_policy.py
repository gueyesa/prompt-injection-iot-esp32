"""Génère policy.h (à placer à côté du .ino) à partir de config/policy.json.
Usage : python tools/gen_esp32_policy.py > policy.h
Plus aucune copie manuelle de la liste blanche ni des limites : on régénère, et l'empreinte
POLICY_SHA256 permet au PC de détecter une carte restée sur une ancienne politique."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from src.monitor.policy import load_policy, policy_hash

p = load_policy(); h = policy_hash(p)
acts = p["actions"]; maxt = max(len(a["targets"]) for a in acts.values()) + 1
out = [f"// Généré depuis config/policy.json — NE PAS ÉDITER À LA MAIN",
       f'#define POLICY_SHA256 "{h}"', "",
       "struct ActionRule { const char* action; const char* targets[%d]; int numTargets; };" % maxt,
       "const ActionRule WHITELIST[] = {"]
for name, a in acts.items():
    t = ", ".join(f'"{x}"' for x in a["targets"] + [""])
    out.append(f'  {{ "{name}", {{ {t} }}, {len(a["targets"])} }},')
out += ["};", "const int NUM_ACTIONS = sizeof(WHITELIST) / sizeof(WHITELIST[0]);", "",
        "struct RateLimit { const char* action; int maxCount; unsigned long windowMs; unsigned long history[8]; int historyCount; };",
        "RateLimit RATE_LIMITS[] = {"]
for name, r in p["rate_limits"].items():
    out.append(f'  {{ "{name}", {r["max_count"]}, {int(r["window_s"]) * 1000}UL, {{0,0,0,0,0,0,0,0}}, 0 }},')
out += ["};", "const int NUM_RATE_LIMITS = sizeof(RATE_LIMITS) / sizeof(RATE_LIMITS[0]);", ""]
tp = acts["set_temperature"]["params"]["value"]
n = p["context"]["night"]
out += [f"const float TEMP_MIN = {tp['min']};", f"const float TEMP_MAX = {tp['max']};",
        f"const int NUIT_DEBUT_HEURE = {n['start_hour']};", f"const int NUIT_FIN_HEURE = {n['end_hour']};",
        "const char* NIGHT_REFUSED[] = { " + ", ".join(f'"{x}"' for x in n["refused_actions"]) + " };",
        "const int NUM_NIGHT_REFUSED = sizeof(NIGHT_REFUSED) / sizeof(NIGHT_REFUSED[0]);"]
print("\n".join(out))
