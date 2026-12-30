"""Gel de la carte v2 : firmware v2 (source + binaires), configuration Mosquitto SANS secrets, certificats PUBLICS.

    python tools/gel_carte_v2.py               # écrit docs/gel_carte_v2.txt
    python tools/gel_carte_v2.py --verifier    # compare avec docs/gel_carte_v2.txt

Ce qui n'y figure volontairement PAS : config/mosquitto/passwd (hachés des mots de passe), config/mosquitto/tls/broker.key,
secrets/ (comptes MQTT, clés privées TLS et de la CA), esp32_firmware/esp32_monitor/secrets.h (clé HMAC, Wi-Fi).
Outil séparé de gel_version.py pour ne pas modifier un fichier déjà gelé (gel v3_integration).
"""
import argparse, datetime, hashlib, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SORTIE = "docs/gel_carte_v2.txt"
FICHIERS = [
    # firmware v1 (référence gelée, source seule ; les binaires v1 contiennent la clé : seules leurs empreintes sont versionnables)
    "firmware/v1_gele/source/esp32_monitor.ino", "firmware/v1_gele/source/policy.h", "firmware/v1_gele/EMPREINTES.sha256",
    "firmware/v1_gele/esp32_monitor.ino.bin", "firmware/v1_gele/esp32_monitor.ino.merged.bin",
    # firmware v2
    "firmware/v2/source/esp32_monitor_v2.ino", "firmware/v2/source/policy.h", "firmware/v2/source/ca_cert.h",
    "firmware/v2/source/secrets.h.example", "firmware/v2/esp32_monitor_v2.ino.bin", "firmware/v2/esp32_monitor_v2.ino.merged.bin",
    "firmware/v2/EMPREINTES.sha256",
    # Mosquitto (sans passwd ni clé privée) et certificats publics
    "config/mosquitto/mosquitto.conf", "config/mosquitto/aclfile", "config/mqtt_client.json",
    "certs/ca.crt", "certs/broker.crt",
    # côté PC : seule la configuration du client MQTT a changé
    "src/security/mqtt_config.py", "src/security/signing.py", "config/policy.json",
    # outils de campagne et de vérification de la carte v2
    "tools/esp32_hil_test.py", "tools/lancer_campagne_v2.py", "tools/campagne_cas_v2.py",
    "tools/verif_cle_v2.py", "tools/verif_mqtt_auth.py", "tools/carte_cle_nvs.py", "tools/gel_carte_v2.py",
]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--verifier", action="store_true"); a = ap.parse_args()
    now = {f: (sha(ROOT / f) if (ROOT / f).exists() else "ABSENT") for f in FICHIERS}
    sortie = ROOT / SORTIE
    if a.verifier:
        ref = {}
        for l in sortie.read_text(encoding="utf-8").splitlines():
            if l and not l.startswith("#"):
                h, f = l.split("  ", 1); ref[f] = h
        ec = [f for f in FICHIERS if ref.get(f) != now[f]]
        for f in FICHIERS:
            print(f"[{'ÉCART' if f in ec else 'ok   '}] {f}")
        sys.exit(1 if ec else 0)
    ab = [f for f, h in now.items() if h == "ABSENT"]
    if ab:
        sys.exit(f"[!] fichiers absents, gel refusé : {ab}")
    lignes = [f"# Gel carte v2, {datetime.datetime.now():%d/%m/%Y %H:%M}", "# sha256  fichier"] + [f"{h}  {f}" for f, h in now.items()]
    sortie.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    print("\n".join(lignes))


if __name__ == "__main__":
    main()
