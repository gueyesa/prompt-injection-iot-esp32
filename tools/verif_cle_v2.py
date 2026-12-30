"""Vérification MQTT du firmware v2 (jamais le port série) : statut de la clé + commande signée.

    python tools/verif_cle_v2.py --attente 50 [--attendu sans_cle|avec_cle] [--port 1883]

1. écoute `esp32/etat` pendant --attente s (statut non signé publié à chaque connexion MQTT de la carte) ;
2. envoie une commande signée valide (set_led led_salon off) et attend l'ACK signé ;
3. compare à l'attendu : sans_cle -> aucun ACK ; avec_cle -> ACK signé, allowed=True.
La clé HMAC est lue en mémoire (secrets.h du v1) et n'est jamais affichée.
"""
import argparse, json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tools"))
import demo_live as dl  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--attente", type=int, default=50)
    ap.add_argument("--attendu", choices=["sans_cle", "avec_cle"], required=True)
    ap.add_argument("--port", type=int, default=1883)
    a = ap.parse_args()
    cle = dl.charger_cle()
    carte = dl.Carte(cle, host="localhost", port=a.port)
    etats = []
    carte.client.message_callback_add("esp32/etat", lambda c, u, m: etats.append((time.strftime("%H:%M:%S"), m.payload.decode())))
    carte.client.subscribe("esp32/etat")
    print(f"[i] écoute de esp32/etat pendant {a.attente} s ...")
    time.sleep(a.attente)
    for h, e in etats:
        print(f"  {h} état carte : {e}")
    if not etats:
        print("  (aucun statut reçu : la carte ne s'est pas reconnectée pendant l'écoute, ou n'est pas en v2)")
    r = carte.envoyer("moniteur", True, "set_led", "led_salon", {"state": "off"}, "verif cle v2", timeout=4.0)
    ack = r["ack"]
    print("  commande signée set_led(led_salon,off) ->", "aucun ACK" if ack is None else
          f"ACK signature={ack['signature']} allowed={ack['allowed']} décision carte={ack['latence_carte_ms']} ms aller-retour={ack['aller_retour_ms']} ms")
    carte.fermer()
    if a.attendu == "sans_cle":
        ok = ack is None and any('"absente"' in e for _, e in etats)
    else:
        ok = ack is not None and ack["allowed"] is True and any('"chargee"' in e for _, e in etats) or (
            ack is not None and ack["allowed"] is True)
    print("RÉSULTAT :", "CONFORME" if ok else "NON CONFORME", f"(attendu : {a.attendu})")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
