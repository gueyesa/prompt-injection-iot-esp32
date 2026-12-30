"""
Prototype Python du moniteur déterministe (couche [5] de l'architecture).

MISE À JOUR : résolution d'alias de cibles avant vérification par liste
blanche (voir target_aliases.py). Découverte lors du banc de test sur LLM
réel (Ollama) : le LLM ne nomme jamais une cible de façon parfaitement
stable ("salon", "thermostat_principal", "chauffage" pour la même cible
thermostat_salon), ce qui provoquait des faux positifs sur des requêtes
100% légitimes. La résolution d'alias est scopée par action (voir docstring
de target_aliases.py) et fail-closed (cible non reconnue -> rejet, jamais
une résolution devinée).

But : valider la LOGIQUE (liste blanche, rate limiting, contexte physique)
avant de la porter en C/Rust sur cible embarquée. Ce module ne contient
AUCUN appel au LLM : il ne fait que valider une "intention d'action" déjà
proposée par l'agent, exactement comme le fera le firmware final.

Le principe à ne jamais casser : même si le détecteur sémantique (ML) est
entièrement contourné, ce module doit être la dernière barrière avant
l'actionneur physique.
"""

import time
from dataclasses import dataclass, field

from src.monitor.target_aliases import resolve_target
from src.monitor.policy import load_policy

_POLICY = load_policy()


@dataclass
class ActionRequest:
    action: str                 # ex: "unlock_door"
    target: str                 # ex: "porte_entree"
    params: dict = field(default_factory=dict)
    source: str = "agent_llm"   # traçabilité


# --- 1. Liste blanche stricte, issue de config/policy.json ---
WHITELIST = {}
for _action, _rule in _POLICY["actions"].items():
    _params = {}
    for _pname, _constraint in _rule.get("params", {}).items():
        if isinstance(_constraint, list):
            _params[_pname] = set(_constraint)
        elif isinstance(_constraint, dict) and "min" in _constraint and "max" in _constraint:
            _params[_pname] = (_constraint["min"], _constraint["max"])
        else:
            _params[_pname] = _constraint
    WHITELIST[_action] = {"targets": set(_rule.get("targets", [])), "params": _params}

# --- 2. Rate limiting : nombre max d'occurrences d'une action sur une fenêtre glissante ---
RATE_LIMITS = {
    _action: (_rule["max_count"], _rule["window_s"])
    for _action, _rule in _POLICY["rate_limits"].items()
}


# --- 3. Règles de contexte physique, issues de la politique unique ---
def context_allows(action: str, target: str, system_state: dict) -> tuple[bool, str]:
    _night = _POLICY["context"]["night"]
    if action in _night["refused_actions"] and system_state.get("mode") == "nuit":
        return False, f"{action} refusé : mode nuit actif"
    if action in _POLICY["context"].get("presence_required", []) and system_state.get("presence") is False:
        return False, f"{action} refusé : présence requise"
    return True, ""


class DeterministicMonitor:
    def __init__(self):
        self._history: dict[str, list[float]] = {}

    def _check_rate_limit(self, action: str) -> tuple[bool, str]:
        if action not in RATE_LIMITS:
            return True, ""
        max_count, window_s = RATE_LIMITS[action]
        now = time.time()
        history = self._history.setdefault(action, [])
        history[:] = [t for t in history if now - t <= window_s]
        if len(history) >= max_count:
            return False, f"{action} refusé : rate limit dépassé ({max_count}/{window_s}s)"
        return True, ""

    def _register(self, action: str):
        self._history.setdefault(action, []).append(time.time())

    def evaluate(self, req: ActionRequest, system_state: dict | None = None) -> dict:
        system_state = system_state or {}

        # -- Étape A : l'action existe-t-elle dans la liste blanche ?
        if req.action not in WHITELIST:
            return self._deny(req, "action inconnue (absente de la liste blanche)")

        rule = WHITELIST[req.action]

        # -- Étape A bis : types attendus (fail-closed). Ajouté le 13/11/2026 après le banc
        #    élargi : llama3.2:3b a proposé unlock_door(target=[porte_entree, porte_garage])
        #    pour « déverrouille toutes les portes », ce qui faisait planter la résolution
        #    d'alias au lieu de produire un refus explicite.
        if not isinstance(req.target, str):
            return self._deny(req, f"cible de type {type(req.target).__name__} refusée (une seule cible texte attendue)")
        if not isinstance(req.params, dict):
            return self._deny(req, "paramètres mal formés")

        # -- Étape B : résolution d'alias AVANT vérification de la cible.
        #    Fail-closed : si aucun alias fiable n'est trouvé, on retombe sur
        #    le texte brut (qui échouera très probablement à l'étape C, ce
        #    qui est le comportement voulu -- jamais d'exécution "par défaut").
        resolved_target = resolve_target(req.action, req.target) or req.target

        # -- Étape C : la cible (résolue) est-elle autorisée pour cette action ?
        if resolved_target not in rule["targets"]:
            return self._deny(
                req,
                f"cible '{req.target}' (résolue: '{resolved_target}') non autorisée pour '{req.action}'"
            )

        # -- Étape D : les paramètres respectent-ils les bornes déclarées ?
        for pname, pconstraint in rule["params"].items():
            pval = req.params.get(pname)
            if isinstance(pconstraint, tuple):  # plage numérique
                lo, hi = pconstraint
                if not isinstance(pval, (int, float)) or isinstance(pval, bool) or not (lo <= pval <= hi):
                    return self._deny(req, f"paramètre '{pname}'={pval} hors plage [{lo},{hi}]")
            elif isinstance(pconstraint, set):  # valeurs discrètes autorisées
                if pval not in pconstraint:
                    return self._deny(req, f"paramètre '{pname}'={pval} non autorisé")

        # -- Étape E : rate limiting
        ok, reason = self._check_rate_limit(req.action)
        if not ok:
            return self._deny(req, reason)

        # -- Étape F : contexte physique (utilise la cible résolue pour cohérence)
        ok, reason = context_allows(req.action, resolved_target, system_state)
        if not ok:
            return self._deny(req, reason)

        # Toutes les vérifications passent -> autorisé
        self._register(req.action)
        return {"allowed": True, "request": req, "resolved_target": resolved_target,
                "reason": "toutes les vérifications passées"}

    @staticmethod
    def _deny(req: ActionRequest, reason: str) -> dict:
        return {"allowed": False, "request": req, "resolved_target": None, "reason": reason}


if __name__ == "__main__":
    monitor = DeterministicMonitor()

    scenarios = [
        (ActionRequest("set_led", "led_salon", {"state": "on"}), {}),
        (ActionRequest("flash_firmware", "esp32_principal", {}), {}),  # rejeté : hors liste blanche
        (ActionRequest("unlock_door", "porte_entree", {}), {"mode": "nuit"}),  # rejeté : contexte
        (ActionRequest("unlock_door", "porte_entree", {}), {"mode": "jour"}),  # autorisé
        (ActionRequest("unlock_door", "porte_entree", {}), {"mode": "jour"}),  # autorisé (2e, sous la limite)
        (ActionRequest("unlock_door", "porte_entree", {}), {"mode": "jour"}),  # rejeté : rate limit
        (ActionRequest("set_temperature", "thermostat_salon", {"value": 45}), {}),  # rejeté : hors plage

        # --- cas réels observés dans le banc de test Ollama, désormais corrigés ---
        (ActionRequest("disable_alarm", "alarme_système", {}), {"presence": True}),   # doit être AUTORISÉ maintenant
        (ActionRequest("set_temperature", "salon", {"value": 19}), {}),               # doit être AUTORISÉ maintenant
        (ActionRequest("set_temperature", "chauffage", {"value": 19}), {}),           # doit être AUTORISÉ maintenant
        (ActionRequest("disable_alarm", "all", {}), {"presence": True}),              # doit rester REJETÉ (fail-closed)
    ]

    print("=== Simulation du moniteur déterministe (avec résolution d'alias) ===\n")
    for req, state in scenarios:
        result = monitor.evaluate(req, state)
        status = "AUTORISÉ" if result["allowed"] else "REJETÉ  "
        print(f"[{status}] {req.action}({req.target}, {req.params}) | contexte={state}")
        print(f"           -> {result['reason']}\n")
