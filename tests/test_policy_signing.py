import hashlib, hmac, json, pathlib, subprocess, sys, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from src.monitor.policy import load_policy, policy_hash
from src.security.signing import sign, Verifier

class T(unittest.TestCase):
    key = b"cle-de-test"
    def test_rfc4231_vector(self):   # vecteur officiel, aussi utilisable comme auto-test sur l'ESP32
        self.assertEqual(hmac.new(b"Jefe", b"what do ya want for nothing?", hashlib.sha256).hexdigest(),
                         "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843")
    def test_roundtrip(self):
        v = Verifier(self.key); body, why = v.verify(sign({"action": "set_led"}, self.key, now=1000), now=1005)
        self.assertEqual(why, "ok"); self.assertEqual(body["action"], "set_led")
    def test_tampered_payload(self):
        m = json.loads(sign({"action": "set_led", "target": "led_salon"}, self.key, now=1000))
        m["p"] = m["p"].replace("led_salon", "porte_entree")
        self.assertEqual(Verifier(self.key).verify(json.dumps(m), now=1000)[1], "signature invalide")
    def test_wrong_key(self):
        self.assertEqual(Verifier(b"autre").verify(sign({"a": 1}, self.key, now=1000), now=1000)[1], "signature invalide")
    def test_replay_and_stale(self):
        v = Verifier(self.key); m = sign({"a": 1}, self.key, now=1000)
        self.assertEqual(v.verify(m, now=1000)[1], "ok")
        self.assertEqual(v.verify(m, now=1001)[1], "nonce déjà vu (rejeu)")
        self.assertEqual(Verifier(self.key).verify(m, now=1100)[1], "horodatage hors fenêtre")
    def test_garbage(self):
        self.assertEqual(Verifier(self.key).verify("pas du json")[1], "enveloppe invalide")
    def test_policy_hash_stable_and_sensitive(self):
        p = load_policy(); h = policy_hash(p); self.assertEqual(h, policy_hash(load_policy()))
        p["rate_limits"]["unlock_door"]["max_count"] = 5; self.assertNotEqual(h, policy_hash(p))
    def test_generated_header_carries_hash(self):
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "gen_esp32_policy.py")], capture_output=True, text=True, check=True).stdout
        self.assertIn(policy_hash(load_policy()), out); self.assertIn('"flash_firmware", { "" }, 0', out)
        self.assertIn("TEMP_MIN = 10", out); self.assertIn("NUIT_DEBUT_HEURE = 22", out)

if __name__ == "__main__": unittest.main()
