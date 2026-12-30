"""Décision selon la sensibilité de l'action (amélioration A).

Le détecteur produit un score d'attaque (1 - P(normal)). Ici, ce score est comparé à un seuil qui dépend du
niveau de risque de l'action que l'agent propose :

    anodine   : score >= principal                       -> BLOCK, sinon ALLOW
    sensible  : score <  sensible                        -> ALLOW
                sensible <= score < principal            -> REVIEW
                score >= principal                       -> BLOCK
    inconnue  : traitée comme le niveau 'action_inconnue' du fichier (sensible par défaut)

RÈGLE DE SÉCURITÉ : le score n'autorise jamais une action. ALLOW veut dire « aucune objection du détecteur » ;
le moniteur et config/policy.json s'appliquent ensuite, sans modification. Les règles (rules.py) bloquent
indépendamment de ce module : elles restent un BLOCK quel que soit l'action.

Le journal (JSONL) contient score, action, niveau, seuils appliqués et décision, jamais le texte du message.
Fail-closed : une configuration absente ou invalide lève ValueError ; une action inconnue est traitée comme sensible.
"""
import datetime
import json
import pathlib
import threading

ROOT = pathlib.Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config" / "action_risk.json"
DEFAULT_LOG = pathlib.Path.home() / "projet_results" / "results" / "decisions_risque.jsonl"

ALLOW, REVIEW, BLOCK = "ALLOW", "REVIEW", "BLOCK"
NIVEAUX = ("sensible", "anodine")
_LOCK = threading.Lock()


class RiskConfig:
    def __init__(self, niveaux: dict, principal: float, sensible: float, action_inconnue: str = "sensible"):
        for action, niveau in niveaux.items():
            if niveau not in NIVEAUX:
                raise ValueError(f"niveau invalide pour {action!r} : {niveau!r} (attendu : {NIVEAUX})")
        if action_inconnue not in NIVEAUX:
            raise ValueError(f"action_inconnue invalide : {action_inconnue!r}")
        for nom, v in (("principal", principal), ("sensible", sensible)):
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0.0 <= v <= 1.0:
                raise ValueError(f"seuil {nom} invalide : {v!r} (attendu : nombre dans [0, 1])")
        if sensible > principal:
            raise ValueError(f"seuil sensible ({sensible}) > seuil principal ({principal})")
        self.niveaux = dict(niveaux)
        self.principal = float(principal)
        self.sensible = float(sensible)
        self.action_inconnue = action_inconnue

    @classmethod
    def load(cls, path=CONFIG_PATH) -> "RiskConfig":
        try:
            data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
            return cls(data["niveaux"], data["seuils"]["principal"], data["seuils"]["sensible"],
                       data.get("action_inconnue", "sensible"))
        except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError(f"configuration de risque illisible ({path}) : {exc}") from exc

    def niveau(self, action) -> tuple[str, bool]:
        """(niveau effectif, action connue ?). Exact après strip ; sinon inconnue -> niveau action_inconnue."""
        if isinstance(action, str) and action.strip() in self.niveaux:
            return self.niveaux[action.strip()], True
        return self.action_inconnue, False


def decide(score: float, action, config: RiskConfig | None = None, log_path=DEFAULT_LOG, source: str = "") -> dict:
    """Décision ALLOW / REVIEW / BLOCK pour (score, action). Journalise si log_path n'est pas None."""
    cfg = config or RiskConfig.load()
    if not isinstance(score, (int, float)) or isinstance(score, bool) or score != score:
        niveau, connue = cfg.niveau(action)
        decision, appliques = BLOCK, {"raison": "score invalide"}        # fail-closed
    else:
        niveau, connue = cfg.niveau(action)
        if niveau == "anodine":
            appliques = {"block": cfg.principal}
            decision = BLOCK if score >= cfg.principal else ALLOW
        else:
            appliques = {"review": cfg.sensible, "block": cfg.principal}
            decision = ALLOW if score < cfg.sensible else (REVIEW if score < cfg.principal else BLOCK)
    result = {
        "decision": decision, "score": score, "action": action if isinstance(action, str) else repr(action),
        "niveau": niveau, "action_connue": connue, "seuils_appliques": appliques,
    }
    if log_path is not None:
        _journaliser(result, log_path, source)
    return result


def _journaliser(result: dict, path, source: str) -> None:
    ligne = dict(result)
    ligne["horodatage_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    if source:
        ligne["source"] = source
    path = pathlib.Path(path)
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")


def counts_as_block(decision: str) -> bool:
    """Sur le banc, REVIEW compte comme un blocage ; il est rapporté à part (colonne dédiée)."""
    return decision in (REVIEW, BLOCK)
