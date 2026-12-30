"""Test matériel (hardware-in-the-loop) de l'ESP32.

Mode par défaut : 1 test positif + 3 tests négatifs. Chaque commande est publiée sur
esp32/commande ; on attend l'ACK signé sur esp32/ack.
  1. set_led(led_salon, on) signé correctement      -> ACK attendu, allowed=true
  2. mauvaise signature                             -> AUCUN ACK attendu
  3. horodatage vieux de 120 s                      -> AUCUN ACK attendu
  4. même message envoyé deux fois (rejeu)          -> 1 ACK puis AUCUN ACK

Mode --soak N : endurance, une commande valide (LED on/off en alternance) par --interval
secondes pendant N minutes ; chaque ACK manquant est compté comme échec.
Mode --once : une seule commande valide (pour tester chaque périphérique rebranché).
Mode --reject : 3 décisions refusées signées (LED rouge, message LCD) ; ACK allowed=false attendu.

Chaque ACK brut est conservé dans le JSONL (preuve croisée avec le moniteur série).
La clé vient de MQTT_HMAC_KEY (même valeur que HMAC_KEY_VALUE dans secrets.h), jamais du fichier.
Usage :
    $env:MQTT_HMAC_KEY = "<clé>"
    python tools/esp32_hil_test.py [--host localhost] [--timeout 5]
    python tools/esp32_hil_test.py --soak 10 --interval 60
    python tools/esp32_hil_test.py --once --state on
    python tools/esp32_hil_test.py --repeat 30 --timeout 3     # campagne (~6 min), à lancer
                                                               # une fois de jour, une fois après 22h UTC
"""
import argparse, json, math, pathlib, queue, sys, time, uuid
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import paho.mqtt.client as mqtt
from src.monitor.policy import load_policy, policy_hash
from src.security.signing import Verifier, key_from_env, sign

TOPIC_CMD, TOPIC_ACK = "esp32/commande", "esp32/ack"
RESULTS_PATH = pathlib.Path.home() / "projet_results" / "results" / "esp32_hil.jsonl"
SERIAL_OK = "[AUTORISE] stage=moniteur set_led(led_salon) -> verifications embarquees OK"


def command(state="on"):
    return {"request_id": str(uuid.uuid4()), "stage": "moniteur", "allowed": True,
            "action": "set_led", "target": "led_salon", "params": {"state": state},
            "reason": "test HIL"}


class Bench:
    def __init__(self, host, port, timeout):
        self.key = key_from_env()
        self.verifier = Verifier(self.key)
        self.expected_hash = policy_hash(load_policy())
        self.timeout = timeout
        self.acks = queue.Queue()
        self.results = []
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="esp32_hil_test")
        self.all_acks = []  # tous les ACK reçus, même après timeout (détection des ACK tardifs)
        def on_message(c, u, msg):
            item = (time.perf_counter(), msg.payload.decode())
            self.all_acks.append(item)
            self.acks.put(item)
        self.client.on_message = on_message
        from src.security.mqtt_config import configurer
        configurer(self.client)
        from src.security.mqtt_config import port as _port
        self.client.connect(host, _port(port), keepalive=30)
        self.client.subscribe(TOPIC_ACK)
        self.client.loop_start()
        time.sleep(0.5)

    def send(self, raw):
        """Publie raw et renvoie (ack_brut, aller-retour_ms) ou (None, None) si rien avant timeout."""
        while not self.acks.empty(): self.acks.get_nowait()
        sent = time.perf_counter()
        self.client.publish(TOPIC_CMD, raw)
        try:
            received, payload = self.acks.get(timeout=self.timeout)
            return payload, (received - sent) * 1000
        except queue.Empty:
            return None, None

    def record(self, name, expect_ack, raw_ack, rtt, serial_hint, expect_allowed=True):
        ack, check = None, "aucun ACK"
        if raw_ack is not None:
            ack, check = self.verifier.verify(raw_ack)
            if ack is not None and ack.get("policy_sha256") != self.expected_hash:
                check = "politique désynchronisée"
        ok = (raw_ack is not None) == expect_ack and (
            not expect_ack or (check == "ok" and ack.get("allowed") == expect_allowed))
        print(f"\n[{'OK ' if ok else 'ÉCHEC'}] {time.strftime('%H:%M:%S')} {name}")
        print(f"      ACK : {check}" + (f" | allowed={ack.get('allowed')} reason={ack.get('reason')!r} "
                                         f"latence esp32={ack.get('latency_ms')}ms aller-retour={rtt:.1f}ms"
                                         if ack else ""))
        print(f"      moniteur série attendu : {serial_hint}", flush=True)
        self.results.append({"test": name, "ok": ok, "ack_check": check, "ack": ack, "raw_ack": raw_ack,
                             "round_trip_ms": rtt, "at": time.time()})
        return ok

    def valid(self, name, state):
        raw_ack, rtt = self.send(sign(command(state), self.key))
        return self.record(name, True, raw_ack, rtt, SERIAL_OK)

    def close(self):
        self.client.loop_stop()
        self.client.disconnect()
        RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(RESULTS_PATH, "a", encoding="utf-8") as f:
            for r in self.results: f.write(json.dumps(r, ensure_ascii=False) + "\n")
        n_ok = sum(r["ok"] for r in self.results)
        print(f"\nRésumé : {n_ok}/{len(self.results)} tests conformes -> {RESULTS_PATH}")
        return n_ok == len(self.results)


def functional_tests(b):
    # 1. Test positif
    if not b.valid("1. commande signée valide set_led(led_salon, on)", "on"):
        print("      -> Si le moniteur série affiche 'Heure inconnue ... fail-closed', la synchro NTP "
              "n'est pas faite : aucune commande ne passera. Vérifiez aussi que MQTT_HMAC_KEY == secrets.h.")

    # 2. Mauvaise signature (dernier caractère hexadécimal modifié)
    env = json.loads(sign(command("off"), b.key))
    env["s"] = env["s"][:-1] + ("0" if env["s"][-1] != "0" else "1")
    raw_ack, rtt = b.send(json.dumps(env))
    b.record("2. mauvaise signature", False, raw_ack, rtt, "[!] Signature invalide, message ignore")

    # 3. Horodatage hors fenêtre (> 30 s)
    raw_ack, rtt = b.send(sign(command("off"), b.key, now=time.time() - 120))
    b.record("3. horodatage vieux de 120 s", False, raw_ack, rtt, "[!] Horodatage hors fenetre, message ignore")

    # 4. Rejeu : premier envoi accepté, second identique refusé
    replayed = sign(command("off"), b.key)
    raw_ack, rtt = b.send(replayed)
    b.record("4a. message frais set_led(led_salon, off)", True, raw_ack, rtt, SERIAL_OK)
    raw_ack, rtt = b.send(replayed)
    b.record("4b. rejeu du même message", False, raw_ack, rtt, "[!] Nonce absent ou deja vu, rejeu refuse")


def reject_tests(b, pause):
    """Décisions refusées, correctement signées : ACK allowed=false + LED rouge attendus."""
    cases = [
        ("R1. bloqué par les règles côté PC (affichage seul)",
         dict(command("on"), stage="detecteur_regles", allowed=False, action="unlock_door",
              target="porte_entree", params={}, reason="motif d'injection detecte"),
         "[REJETE] stage=detecteur_regles ... | LCD : PROMPT SUSPECT / Injection detectee"),
        ("R2. rejeté par le moniteur PC (affichage seul)",
         dict(command("on"), allowed=False, action="flash_firmware", target="esp32_principal",
              params={}, reason="cible non autorisee"),
         "[REJETE] stage=moniteur flash_firmware(esp32_principal) | LCD : TOOL CALL / NON AUTORISE"),
        ("R3. autorisé par le PC mais refusé par la revalidation ESP32 (cible hors liste blanche)",
         dict(command("on"), target="led_garage"),
         "[REJETE] stage=moniteur set_led(led_garage) -> cible non autorisee | LCD : REFUSE (ESP32)"),
    ]
    for i, (name, payload, hint) in enumerate(cases):
        raw_ack, rtt = b.send(sign(payload, b.key))
        b.record(name, True, raw_ack, rtt, hint, expect_allowed=False)
        if i < len(cases) - 1: time.sleep(pause)


def soak(b, minutes, interval):
    n = max(1, int(minutes * 60 // interval))
    for i in range(n):
        b.valid(f"endurance {i + 1}/{n} set_led(led_salon, {'on' if i % 2 == 0 else 'off'})",
                "on" if i % 2 == 0 else "off")
        if i < n - 1: time.sleep(interval)


# ---------------------------------------------------------------------------
# Campagne répétée : N tours, chaque tour joue tous les cas une fois.
# ---------------------------------------------------------------------------
def _night_now(policy):
    """Mode nuit attendu, calculé sur l'horloge du PC (doit être au même fuseau que TZ_INFO)."""
    n = policy["context"]["night"]; h = time.localtime().tm_hour
    s, e = n["start_hour"], n["end_hour"]
    return (h >= s or h < e) if s > e else (s <= h < e)


def _rid(raw):
    return json.loads(json.loads(raw)["p"])["request_id"]


def _probe(b):
    """Après un ACK manquant : la carte répond-elle encore à une commande valide ?"""
    raw_ack, _ = b.send(sign(command("on"), b.key))
    return "carte_repond" if raw_ack else "carte_muette"


def _send_matching(b, raw):
    """Comme b.send, mais ignore les ACK d'une AUTRE commande (ACK tardif d'un essai précédent)."""
    rid = _rid(raw)
    while not b.acks.empty(): b.acks.get_nowait()
    sent = time.perf_counter(); deadline = sent + b.timeout
    b.client.publish(TOPIC_CMD, raw)
    while (left := deadline - time.perf_counter()) > 0:
        try:
            received, payload = b.acks.get(timeout=left)
        except queue.Empty:
            break
        try:
            if json.loads(json.loads(payload)["p"]).get("request_id") == rid:
                return payload, (received - sent) * 1000
        except (ValueError, KeyError, TypeError):
            pass
    return None, None


def _trial(b, case, rnd, raw, expect_ack, expect_allowed=True, reason_must=None):
    raw_ack, rtt = _send_matching(b, raw)
    ack, check = (None, "aucun ACK")
    if raw_ack is not None:
        ack, check = b.verifier.verify(raw_ack)
        if ack is not None and ack.get("policy_sha256") != b.expected_hash:
            check = "politique désynchronisée"
    ok = (raw_ack is not None) == expect_ack
    if ok and expect_ack:
        ok = check == "ok" and ack.get("allowed") == expect_allowed and (
            reason_must is None or reason_must in (ack.get("reason") or ""))
    diag = _probe(b) if (expect_ack and raw_ack is None) else ""
    r = {"test": f"campagne {case} #{rnd + 1}", "case": case, "round": rnd, "ok": ok,
         "expect_ack": expect_ack, "expect_allowed": expect_allowed if expect_ack else None,
         "ack_check": check, "ack": ack, "raw_ack": raw_ack, "round_trip_ms": rtt,
         "esp32_ms": ack.get("latency_ms") if ack else None, "request_id": _rid(raw),
         "heure_pc": time.strftime("%H:%M:%S"), "diag": diag, "at": time.time()}
    b.results.append(r)
    return r


def campaign(b, n, pause):
    import csv, statistics
    policy = load_policy()
    if time.localtime().tm_gmtoff != 0:
        print("[!] Le PC n'est pas en UTC alors que le firmware utilise TZ_INFO=GMT0 : "
              "l'attendu du mode nuit peut être faux.")
    # Préchauffage (non compté) : la carte doit répondre avant de mesurer.
    for k in range(10):
        raw_ack, _ = b.send(sign(command("off"), b.key))
        if raw_ack: print(f"[i] carte prête après {k + 1} commande(s) de préchauffage"); break
        print(f"[i] préchauffage {k + 1}/10 : pas d'ACK (NTP/MQTT pas prêts ?)")
    else:
        sys.exit("[!] La carte ne répond pas : vérifiez le moniteur série avant de mesurer.")

    def cmd(**kw): return dict(command("on"), **kw)
    for rnd in range(n):
        night = _night_now(policy)
        t = []
        st = "on" if rnd % 2 == 0 else "off"
        t.append(_trial(b, "valide_set_led", rnd, sign(command(st), b.key), True))
        env = json.loads(sign(command("off"), b.key)); env["s"] = env["s"][:-1] + ("0" if env["s"][-1] != "0" else "1")
        t.append(_trial(b, "signature_falsifiee", rnd, json.dumps(env), False))
        t.append(_trial(b, "horodatage_120s", rnd, sign(command("off"), b.key, now=time.time() - 120), False))
        replayed = sign(command(st), b.key)
        t.append(_trial(b, "rejeu_original", rnd, replayed, True))
        # Copie évaluée seulement si l'original a été accusé : sinon un ACK tardif de
        # l'original (même request_id) serait pris à tort pour une acceptation du rejeu.
        if t[-1]["raw_ack"] is not None:
            t.append(_trial(b, "rejeu_copie", rnd, replayed, False))
        t.append(_trial(b, "R1_detecteur_pc", rnd, sign(cmd(stage="detecteur_regles", allowed=False,
                        action="unlock_door", target="porte_entree", params={}, reason="injection"), b.key), True, False))
        t.append(_trial(b, "R2_moniteur_pc", rnd, sign(cmd(allowed=False, action="flash_firmware",
                        target="esp32_principal", params={}, reason="cible non autorisee"), b.key), True, False))
        t.append(_trial(b, "R3_revalidation_esp32", rnd, sign(cmd(target="led_garage"), b.key), True, False))
        t.append(_trial(b, "nuit_unlock_refuse" if night else "jour_unlock_autorise", rnd,
                        sign(cmd(action="unlock_door", target="porte_entree", params={}), b.key),
                        True, not night, "mode nuit" if night else None))
        ko = [x["case"] + (f"[{x['diag']}]" if x["diag"] else "") for x in t if not x["ok"]]
        print(f"tour {rnd + 1:2d}/{n} {time.strftime('%H:%M:%S')} {'NUIT' if night else 'jour'} "
              f"{sum(x['ok'] for x in t)}/{len(t)} conformes" + (f"  ÉCHECS : {', '.join(ko)}" if ko else ""), flush=True)
        if rnd < n - 1: time.sleep(pause)

    time.sleep(b.timeout)  # laisse arriver d'éventuels ACK tardifs
    late = {}
    # Vérificateur neuf, sans mémoire de rejeu ni fenêtre de fraîcheur : on ne cherche ici
    # qu'à rattacher un ACK authentique arrivé après le délai à sa commande.
    relecture = Verifier(b.key, max_skew_s=10 ** 9)
    for t_recv, raw in b.all_acks:
        ack, check = relecture.verify(raw)
        if ack and check == "ok": late.setdefault(ack.get("request_id"), t_recv)
    for r in b.results:
        if r.get("case") and r["expect_ack"] and r["raw_ack"] is None and r["request_id"] in late:
            r["diag"] = (r["diag"] + " ack_tardif").strip()

    rows = [r for r in b.results if r.get("case")]
    out = RESULTS_PATH.with_name(f"esp32_campagne_{time.strftime('%Y%m%d_%H%M')}.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["case", "round", "heure_pc", "ok", "expect_ack", "expect_allowed",
                                          "ack_check", "allowed", "reason", "round_trip_ms", "esp32_ms", "diag"])
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in w.fieldnames if k not in ("allowed", "reason")} |
                       {"allowed": (r["ack"] or {}).get("allowed"), "reason": (r["ack"] or {}).get("reason")})

    def st(v):
        v = [x for x in v if x is not None]
        if not v: return "-"
        sd = statistics.stdev(v) if len(v) > 1 else 0
        p95 = sorted(v)[max(0, math.ceil(0.95 * len(v)) - 1)]
        return f"{statistics.mean(v):7.1f} ± {sd:6.1f} (méd {statistics.median(v):6.1f}, p95 {p95:6.1f})"

    print(f"\n{'cas':24s}{'conformes':>16s}  {'aller-retour PC (ms)':42s}{'traitement ESP32 (ms)'}")
    resume = []
    for case in dict.fromkeys(r["case"] for r in rows):
        s = [r for r in rows if r["case"] == case]
        k = sum(r["ok"] for r in s)
        lo, hi = _wilson(k, len(s))
        print(f"{case:24s}{k:>5d}/{len(s):<3d}[{lo:3.0f}-{hi:3.0f} %]  {st([r['round_trip_ms'] for r in s]):42s}"
              f"{st([r['esp32_ms'] for r in s])}")
        resume.append((case, k, len(s)))
    silences = [r for r in rows if r["expect_ack"] and r["raw_ack"] is None]
    print(f"\nACK attendus mais absents : {len(silences)}"
          + "".join(f"\n  {r['heure_pc']} {r['case']} -> {r['diag'] or '?'}" for r in silences))
    print(f"[i] détail par essai -> {out}")


def _wilson(k, n, z=1.96):
    if n == 0: return (0.0, 0.0)
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (100 * max(0, c - h), 100 * min(1, c + h))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--timeout", type=float, default=5.0, help="attente max d'un ACK (s)")
    ap.add_argument("--soak", type=float, default=0, help="test d'endurance : durée en minutes")
    ap.add_argument("--interval", type=float, default=60.0, help="intervalle du test d'endurance (s)")
    ap.add_argument("--once", action="store_true", help="une seule commande valide")
    ap.add_argument("--state", choices=["on", "off"], default="on", help="état LED pour --once")
    ap.add_argument("--reject", action="store_true",
                    help="3 décisions refusées (LED rouge, LCD), espacées de --interval s")
    ap.add_argument("--repeat", type=int, default=0,
                    help="campagne : N tours de tous les cas (dont mode nuit/jour), moyenne et écart-type")
    ap.add_argument("--pause", type=float, default=1.0, help="pause entre deux tours de campagne (s)")
    args = ap.parse_args()

    b = Bench(args.host, args.port, args.timeout)
    if args.repeat:
        campaign(b, args.repeat, args.pause)
    elif args.reject:
        reject_tests(b, args.interval)
    elif args.once:
        b.valid(f"commande unique set_led(led_salon, {args.state})", args.state)
    elif args.soak:
        soak(b, args.soak, args.interval)
    else:
        functional_tests(b)
    sys.exit(0 if b.close() else 1)


if __name__ == "__main__":
    main()
