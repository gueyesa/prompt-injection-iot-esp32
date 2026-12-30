"""Cas ajoutés du firmware v2 (tâche 4). Sortie : results/carte_v2/<nom>/cas_ajoutes_<cas>.csv. Aucun secret affiché.

    python tools/campagne_cas_v2.py connexions NOM [--n 30]          # refus de connexion (broker), sans toucher à la carte
    python tools/campagne_cas_v2.py sans-cle   NOM COM3 [--n 30]     # efface la clé en NVS, 30 commandes signées, recharge la clé
    python tools/campagne_cas_v2.py demarrages NOM COM3 [--n 10]     # redémarre la carte N fois : temps NTP / TLS (publiés par la carte)

« sans-cle » et « demarrages » ouvrent le port COM : fermer le moniteur série d'Arduino avant.
"""
import argparse, csv, json, pathlib, socket, ssl, subprocess, sys, threading, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tools"))
import paho.mqtt.client as mqtt  # noqa: E402
from src.security.mqtt_config import identifiants, appliquer_tls, reglages  # noqa: E402


def dossier(nom):
    d = pathlib.Path.home() / "projet_results" / "results" / "carte_v2" / nom
    d.mkdir(parents=True, exist_ok=True)
    return d


def ecrire(d, cas, lignes):
    p = d / f"cas_ajoutes_{cas}.csv"
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0]))
        w.writeheader(); w.writerows(lignes)
    return p


def tentative(hote, port, ident, tls_ok=True, ca=None):
    """Une tentative de connexion MQTT. Renvoie (connecté, détail, durée_ms)."""
    res, ev = {}, threading.Event()
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"cas_{int(time.time()*1000) % 10**7}")
    if ident:
        c.username_pw_set(*ident)
    if tls_ok:
        if ca:
            c.tls_set(ca_certs=ca, cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLS_CLIENT)
        else:
            appliquer_tls(c)
    c.on_connect = lambda cl, u, f, rc, p=None: (res.setdefault("rc", str(rc)), ev.set())
    t0 = time.perf_counter()
    try:
        c.connect(hote, port, keepalive=10); c.loop_start(); ev.wait(4)
    except Exception as e:  # noqa: BLE001
        res.setdefault("rc", f"{type(e).__name__}")
    ms = round((time.perf_counter() - t0) * 1000, 1)
    ok = res.get("rc") == "Success"
    c.loop_stop()
    try: c.disconnect()
    except Exception: pass  # noqa: BLE001
    return ok, res.get("rc", "aucune réponse"), ms


def cmd_connexions(a):
    d = dossier(a.nom)
    pc = identifiants("pc")
    tls_port = reglages().get("port", 8883)
    cas = {
        "sans_mot_de_passe": lambda: tentative("localhost", tls_port, None),
        "mauvais_mot_de_passe": lambda: tentative("localhost", tls_port, (pc[0], "mauvais-mot-de-passe-xxxx")),
        "sans_TLS_port_8883": lambda: tentative("localhost", tls_port, pc, tls_ok=False),
        "sans_TLS_port_1883": lambda: tentative("localhost", 1883, pc, tls_ok=False),
        "TLS_CA_inconnue": lambda: tentative("localhost", tls_port, pc, ca=str(ROOT / "certs" / "broker.crt")),
        "temoin_connexion_valide": lambda: tentative("localhost", tls_port, pc),
    }
    print(f"{'cas':26} {'attendu':10} {'conformes':>10}   détail observé                      durée médiane (ms)")
    lignes = []
    for nom, f in cas.items():
        attendu_connecte = nom == "temoin_connexion_valide"
        obs = [f() for _ in range(a.n)]
        for i, (ok, det, ms) in enumerate(obs):
            lignes.append({"cas": nom, "essai": i + 1, "attendu": "connecté" if attendu_connecte else "refusé",
                           "connecte": ok, "conforme": ok == attendu_connecte, "detail": det, "duree_ms": ms})
        k = sum(o[0] == attendu_connecte for o in obs)
        details = sorted({o[1] for o in obs})
        ms = sorted(o[2] for o in obs)[len(obs) // 2]
        print(f"{nom:26} {'connecté' if attendu_connecte else 'refusé':10} {k:>6}/{a.n:<3}   {', '.join(details)[:36]:36} {ms}")
    print("->", ecrire(d, "connexions", lignes))


def etat_carte(timeout=8.0):
    """Dernier statut non signé publié par la carte sur esp32/etat (dict) ou None."""
    got, ev = [], threading.Event()
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="cas_etat")
    c.username_pw_set(*identifiants("pc")); appliquer_tls(c)
    c.on_connect = lambda cl, u, f, rc, p=None: cl.subscribe("esp32/etat")
    c.on_message = lambda cl, u, m: (got.append((time.perf_counter(), json.loads(m.payload))), ev.set())
    c.connect("localhost", reglages().get("port", 8883), keepalive=10); c.loop_start(); ev.wait(timeout)
    c.loop_stop(); c.disconnect()
    return got[-1][1] if got else None


def com(action, port):
    p = subprocess.run([sys.executable, str(ROOT / "tools" / "carte_cle_nvs.py"), action, port],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout.strip()


def cmd_sans_cle(a):
    import demo_live as dl
    d = dossier(a.nom)
    cle = dl.charger_cle()
    carte = dl.Carte(cle, host="localhost", port=8883)
    lignes = []
    try:
        print("[i] clé avant :", com("statut", a.port)[1])
        rc, out = com("effacer", a.port); print("[i] effacement :", out)
        time.sleep(2)
        for i in range(a.n):
            r = carte.envoyer("moniteur", True, "set_led", "led_salon", {"state": "on" if i % 2 == 0 else "off"}, "campagne sans cle", timeout=3.0)
            lignes.append({"cas": "carte_sans_cle", "essai": i + 1, "attendu": "aucun ACK", "ack_recu": r["ack"] is not None,
                           "conforme": r["ack"] is None, "heure_utc": time.strftime("%H:%M:%S", time.gmtime())})
            print(f"  essai {i + 1:2d}/{a.n} : {'ACK reçu (NON CONFORME)' if r['ack'] else 'aucun ACK (conforme)'}", flush=True)
    finally:
        rc, out = com("charger", a.port); print("[i] rechargement de la clé :", out.splitlines()[-1] if out else rc)
        time.sleep(2)
    t = carte.envoyer("moniteur", True, "set_led", "led_salon", {"state": "off"}, "controle apres rechargement", timeout=4.0)
    carte.fermer()
    ok_apres = t["ack"] is not None and t["ack"]["allowed"] is True and t["ack"]["signature"] == "ok"
    lignes.append({"cas": "controle_apres_rechargement", "essai": 1, "attendu": "ACK signé allowed=True", "ack_recu": t["ack"] is not None,
                   "conforme": ok_apres, "heure_utc": time.strftime("%H:%M:%S", time.gmtime())})
    k = sum(l["conforme"] for l in lignes if l["cas"] == "carte_sans_cle")
    print(f"\ncarte_sans_cle : {k}/{a.n} conformes ; contrôle après rechargement : {'OK' if ok_apres else 'ÉCHEC'}")
    print("->", ecrire(d, "sans_cle", lignes))


def cmd_demarrages(a):
    import serial
    d = dossier(a.nom)
    lignes = []
    for i in range(a.n):
        # écoute d'abord, puis redémarrage par impulsion EN (RTS) : le statut publié à la connexion donne les temps.
        res, ev = {}, threading.Event()
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="cas_dem")
        c.username_pw_set(*identifiants("pc")); appliquer_tls(c)
        c.on_connect = lambda cl, u, f, rc, p=None: cl.subscribe("esp32/etat")
        def on_msg(cl, u, m, res=res, ev=ev):
            if "t" not in res:
                res["t"] = time.perf_counter(); res["etat"] = json.loads(m.payload); ev.set()
        c.on_message = on_msg
        c.connect("localhost", reglages().get("port", 8883), keepalive=10); c.loop_start(); time.sleep(1)
        s = serial.Serial(); s.port, s.baudrate, s.timeout = a.port, 115200, 0.2
        s.dtr = s.rts = False; s.open()
        t0 = time.perf_counter(); s.rts = True; time.sleep(0.2); s.rts = False; s.close()
        ev.wait(60); c.loop_stop(); c.disconnect()
        e = res.get("etat") or {}
        lignes.append({"essai": i + 1, "redemarrage_vers_statut_s": round(res["t"] - t0, 1) if "t" in res else None,
                       "ntp_pret_ms": e.get("ntp_ms"), "connexion_tls_ms": e.get("tls_ms"), "cle": e.get("cle")})
        print(f"  démarrage {i + 1:2d}/{a.n} : statut après {lignes[-1]['redemarrage_vers_statut_s']} s, NTP prêt à {e.get('ntp_ms')} ms, "
              f"connexion TLS {e.get('tls_ms')} ms, clé {e.get('cle')}", flush=True)
        time.sleep(3)
    v = sorted(l["connexion_tls_ms"] for l in lignes if l["connexion_tls_ms"])
    if v:
        print(f"\nconnexion TLS : min {v[0]} ms, médiane {v[len(v) // 2]} ms, max {v[-1]} ms ({len(v)}/{a.n} démarrages mesurés)")
    print("->", ecrire(d, "demarrages", lignes))


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("connexions"); p.add_argument("nom"); p.add_argument("--n", type=int, default=30); p.set_defaults(f=cmd_connexions)
    p = sp.add_parser("sans-cle"); p.add_argument("nom"); p.add_argument("port"); p.add_argument("--n", type=int, default=30); p.set_defaults(f=cmd_sans_cle)
    p = sp.add_parser("demarrages"); p.add_argument("nom"); p.add_argument("port"); p.add_argument("--n", type=int, default=10); p.set_defaults(f=cmd_demarrages)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
