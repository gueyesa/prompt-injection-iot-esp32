"""Gestion de la clé HMAC dans la NVS de la carte (firmware v2). Port série : COM uniquement ici.

Usage (la clé n'est JAMAIS affichée ; elle est lue en mémoire dans secrets.h du firmware v1 ou dans MQTT_HMAC_KEY) :
    python tools/carte_cle_nvs.py charger COM3     # chargement unique (refusé si une clé existe déjà)
    python tools/carte_cle_nvs.py effacer COM3     # efface la clé (la carte refuse alors toute commande)
    python tools/carte_cle_nvs.py statut  COM3     # état et empreinte tronquée

Ouvrir le port COM redémarre la carte (DTR/RTS) ; le script attend la fin du démarrage. Fermer le moniteur série
d'Arduino avant (un seul programme peut tenir le port).
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def lire_cle() -> str:
    k = os.environ.get("MQTT_HMAC_KEY")
    if k:
        return k
    txt = (ROOT / "esp32_firmware" / "esp32_monitor" / "secrets.h").read_text(encoding="utf-8", errors="ignore")
    m = re.search(r'HMAC_KEY_VALUE[^"\n]*"([^"]+)"', txt)
    if not m:
        sys.exit("[!] clé introuvable (ni MQTT_HMAC_KEY ni secrets.h) ; contenu non affiché")
    return m.group(1)


def lire_jusqua(ser, motifs, delai):
    """Lit les lignes jusqu'à un des motifs ; renvoie (lignes, motif trouvé)."""
    fin, lignes = time.time() + delai, []
    while time.time() < fin:
        brut = ser.readline()
        if not brut:
            continue
        ligne = brut.decode("utf-8", errors="replace").strip()
        if not ligne.startswith("["):
            continue  # ignore le bruit (démarrage ROM, etc.)
        lignes.append(ligne)
        for m in motifs:
            if m in ligne:
                return lignes, m
    return lignes, None


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("charger", "effacer", "statut", "mqtt-charger", "mqtt-effacer", "mqtt-statut"):
        sys.exit(__doc__)
    action, port = sys.argv[1], sys.argv[2]
    import serial  # pyserial

    ser = serial.Serial()
    ser.port, ser.baudrate, ser.timeout = port, 115200, 0.5
    ser.dtr = ser.rts = False  # limite le redémarrage à l'ouverture
    ser.open()
    try:
        # laisse la carte finir de démarrer (si elle a redémarré), puis vide le tampon
        lignes, _ = lire_jusqua(ser, ["Firmware v2"], 8)
        time.sleep(1.5)
        ser.reset_input_buffer()
        if action == "charger":
            cle = lire_cle()
            attendu = hashlib.sha256(cle.encode()).hexdigest()[:8]
            ser.write(f"SETKEY {cle}\n".encode())
            del cle
            lignes, m = lire_jusqua(ser, ["cle chargee", "cle deja presente", "cle refusee", "ecriture NVS echouee"], 6)
            for l in lignes:
                print("carte >", l)
            if m == "cle chargee":
                ok = f"empreinte={attendu}" in " ".join(lignes)
                print(f"[{'ok' if ok else 'ÉCART'}] empreinte attendue {attendu}, "
                      f"{'identique' if ok else 'DIFFÉRENTE'} à celle de la carte")
                sys.exit(0 if ok else 1)
            sys.exit(2)
        if action.startswith("mqtt-"):
            if action == "mqtt-charger":
                from src.security.mqtt_config import identifiants
                u, p = identifiants("carte")
                ser.write(f"SETMQTT {u} {p}\n".encode())
                del p
                lignes, m = lire_jusqua(ser, ["compte MQTT charge", "SETMQTT", "ecriture NVS echouee"], 6)
            else:
                ser.write(b"CLEARMQTT\n" if action == "mqtt-effacer" else b"MQTTSTATUS\n")
                lignes, m = lire_jusqua(ser, ["compte MQTT"], 4)
            for l in lignes:
                print("carte >", l)
            sys.exit(0 if m and "SETMQTT" not in m and "echouee" not in m else 2)
        ser.write(b"CLEARKEY\n" if action == "effacer" else b"KEYSTATUS\n")
        lignes, _ = lire_jusqua(ser, ["cle effacee", "empreinte="], 4)
        for l in lignes:
            print("carte >", l)
    finally:
        ser.close()


if __name__ == "__main__":
    main()
