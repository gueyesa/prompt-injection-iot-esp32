"""Vérifications de l'authentification MQTT et des ACL (tâche 2). Aucun secret affiché.

    python tools/verif_mqtt_auth.py [--hote localhost] [--port 1883]
"""
import argparse, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tools"))
import paho.mqtt.client as mqtt  # noqa: E402
from src.security.mqtt_config import identifiants, appliquer_tls, port as _port  # noqa: E402


def tenter(hote, port, ident, tls=None, delai=4.0):
    """Renvoie (connecté, code de retour ou erreur)."""
    res = {}
    ev = threading.Event()
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"verif_{int(time.time()*1000)%100000}")
    def on_connect(cl, u, f, rc, p=None):
        res["rc"] = str(rc); ev.set()
    c.on_connect = on_connect
    try:
        appliquer_tls(c)
        if ident:
            c.username_pw_set(*ident)
        c.connect(hote, _port(port), keepalive=10); c.loop_start()
        ev.wait(delai)
    except Exception as e:  # noqa: BLE001
        res.setdefault("rc", f"erreur {type(e).__name__}")
    ok = res.get("rc") == "Success"
    c.loop_stop()
    try: c.disconnect()
    except Exception: pass  # noqa: BLE001
    return ok, res.get("rc", "aucune réponse")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hote", default="localhost"); ap.add_argument("--port", type=int, default=1883)
    a = ap.parse_args()
    pc, carte = identifiants("pc"), identifiants("carte")
    mauvais = (pc[0], "mauvais-mot-de-passe-xxxx")
    lignes = []
    def cas(nom, attendu, ok_obs, detail):
        lignes.append((nom, attendu, detail, "CONFORME" if ok_obs else "NON CONFORME"))
    ok, rc = tenter(a.hote, a.port, pc);        cas("compte PC valide", "connexion acceptée", ok, rc)
    ok, rc = tenter(a.hote, a.port, carte);     cas("compte carte valide", "connexion acceptée", ok, rc)
    ok, rc = tenter(a.hote, a.port, None);      cas("sans identifiants", "refusée", not ok, rc)
    ok, rc = tenter(a.hote, a.port, mauvais);   cas("mauvais mot de passe", "refusée", not ok, rc)
    ok, rc = tenter(a.hote, a.port, ("inconnu", "xxxxxxxxxxxx")); cas("compte inconnu", "refusée", not ok, rc)
    # ACL : Mosquitto « accorde » tout abonnement mais ne distribue que ce que l'ACL autorise -> on teste la distribution réelle.
    def livraison(lecteur, sujet_abo, ecrivain, sujet_pub, charge):
        charge = charge + str(time.time()).encode()   # charge unique : on ne compte que NOTRE message
        recu = []
        l = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="vl%d" % (time.time() * 1000 % 100000))
        l.username_pw_set(*lecteur); appliquer_tls(l)
        l.on_connect = lambda cl, u, f, rc, p=None: cl.subscribe(sujet_abo)
        l.on_message = lambda cl, u, m: recu.append(m.topic) if m.payload == charge else None
        l.connect(a.hote, _port(a.port), keepalive=10); l.loop_start(); time.sleep(1)
        w = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="vw%d" % (time.time() * 1000 % 100000))
        w.username_pw_set(*ecrivain); appliquer_tls(w)
        w.connect(a.hote, _port(a.port), keepalive=10); w.loop_start(); time.sleep(0.5)
        w.publish(sujet_pub, charge); time.sleep(1.5)
        w.loop_stop(); w.disconnect(); l.loop_stop(); l.disconnect()
        return len(recu)
    bidon = b'{"test":"verif ACL, sans signature"}'
    n = livraison(pc, "esp32/ack", carte, "esp32/ack", bidon);        cas("carte écrit sur esp32/ack, PC lit", "distribué (droit normal)", n == 1, f"{n} message reçu")
    n = livraison(pc, "esp32/ack", pc, "esp32/ack", bidon);           cas("PC écrit sur esp32/ack (réservé à la carte)", "non distribué", n == 0, f"{n} message reçu")
    n = livraison(pc, "esp32/commande", pc, "esp32/commande", bidon); cas("PC lit esp32/commande", "non distribué", n == 0, f"{n} message reçu")
    n = livraison(pc, "#", pc, "esp32/commande", bidon);              cas("PC s'abonne à # (commandes)", "non distribué", n == 0, f"{n} message reçu")
    n = livraison(carte, "esp32/ack", carte, "esp32/ack", bidon);     cas("carte lit esp32/ack", "non distribué", n == 0, f"{n} message reçu")
    n = livraison(carte, "esp32/commande", carte, "esp32/commande", bidon); cas("carte écrit sur esp32/commande", "non distribué", n == 0, f"{n} message reçu")
    print(f"{'cas':50} {'attendu':22} {'observé':38} résultat")
    for n, e, d, r in lignes:
        print(f"{n:50} {e:22} {str(d)[:38]:38} {r}")
    sys.exit(0 if all(l[3] == "CONFORME" for l in lignes) else 1)


if __name__ == "__main__":
    main()
