"""Politique unique du moniteur : config/policy.json est la SEULE source de vérité.
Le PC la charge ici ; l'ESP32 reçoit une copie générée (tools/gen_esp32_policy.py -> policy.h).
L'empreinte SHA-256 de la politique canonique est comparée des deux côtés."""
import hashlib, json, pathlib

POLICY_PATH = pathlib.Path(__file__).resolve().parents[2] / "config" / "policy.json"

def load_policy(path=POLICY_PATH) -> dict:
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))

def policy_hash(policy: dict) -> str:
    canonical = json.dumps(policy, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
