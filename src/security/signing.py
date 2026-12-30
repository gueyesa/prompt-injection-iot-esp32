"""Signature des messages MQTT : HMAC-SHA256 + horodatage + nonce.
Enveloppe : {"p": "<charge utile JSON, chaîne>", "s": "<hex>"} ; la signature porte sur la CHAÎNE p telle
qu'envoyée, donc l'ESP32 n'a pas à canoniser du JSON. Fenêtre de fraîcheur et mémoire de nonces
contre le rejeu. La clé partagée ne doit JAMAIS être dans le dépôt : variable d'environnement."""
import hashlib, hmac, json, os, secrets, time
from collections import OrderedDict

MAX_SKEW_S = 30

def sign(payload: dict, key: bytes, now=None) -> str:
    body = dict(payload, ts=int(now if now is not None else time.time()), nonce=secrets.token_hex(8))
    p = json.dumps(body, separators=(",", ":"), ensure_ascii=False, sort_keys=True)
    return json.dumps({"p": p, "s": hmac.new(key, p.encode("utf-8"), hashlib.sha256).hexdigest()})

class Verifier:
    def __init__(self, key: bytes, max_skew_s=MAX_SKEW_S, memory=256):
        self.key, self.skew, self.seen, self.memory = key, max_skew_s, OrderedDict(), memory
    def verify(self, message: str, now=None):
        """Retourne (payload|None, raison). Échec fermé : toute anomalie refuse."""
        try:
            env = json.loads(message); p, s = env["p"], env["s"]
        except Exception:
            return None, "enveloppe invalide"
        good = hmac.new(self.key, p.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(good, str(s)):
            return None, "signature invalide"
        try:
            body = json.loads(p)
        except Exception:
            return None, "charge utile invalide"
        t = time.time() if now is None else now
        if abs(t - body.get("ts", -1e18)) > self.skew:
            return None, "horodatage hors fenêtre"
        n = body.get("nonce")
        if not n or n in self.seen:
            return None, "nonce déjà vu (rejeu)"
        self.seen[n] = t
        while len(self.seen) > self.memory: self.seen.popitem(last=False)
        return body, "ok"

def key_from_env(var="MQTT_HMAC_KEY") -> bytes:
    k = os.environ.get(var)
    if not k: raise RuntimeError(f"{var} absente : refus de démarrer sans clé")
    return k.encode("utf-8")
