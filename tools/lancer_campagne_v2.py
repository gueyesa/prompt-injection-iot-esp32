"""Campagne 9 cas x N tours du 13/11, rejouée avec le firmware v2 (clé en NVS, mot de passe MQTT, TLS).

Même outil, mêmes cas, mêmes paramètres que le 13/11 (tools/esp32_hil_test.py --repeat 30 --timeout 3) ; seuls changent :
la clé HMAC lue en mémoire (jamais affichée), le compte et le TLS (src/security/mqtt_config.py), et le dossier de sortie
(results/carte_v2/<nom>/ : n'écrase ni ne mélange rien).

    python tools/lancer_campagne_v2.py NOM [--tours 30]
La campagne « nuit » doit être lancée entre 22:00 et 07:00 UTC, la campagne « jour » entre 07:00 et 22:00 UTC (horloge du PC).
"""
import argparse, os, pathlib, sys, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tools"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("nom")
    ap.add_argument("--tours", type=int, default=30)
    a = ap.parse_args()
    import demo_live as dl
    dl.charger_cle()                       # pose MQTT_HMAC_KEY en mémoire, sans l'afficher
    import esp32_hil_test as h
    sortie = pathlib.Path.home() / "projet_results" / "results" / "carte_v2" / a.nom
    sortie.mkdir(parents=True, exist_ok=True)
    h.RESULTS_PATH = sortie / "esp32_hil.jsonl"
    heure = time.gmtime().tm_hour
    print(f"[i] campagne '{a.nom}' à {time.strftime('%H:%M:%S')} UTC (mode nuit de la carte : 22-07 UTC) -> {sortie}")
    sys.argv = ["esp32_hil_test.py", "--repeat", str(a.tours), "--timeout", "3"]
    h.main()


if __name__ == "__main__":
    main()
