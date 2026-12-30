"""Chaîne de défense v3 : règles -> contrôle de lecture (C) -> décision selon le risque de l'action (A) -> moniteur.

Branchement des briques gelées le 21/11/2026 (docs/gel_v3.txt) ; ce module ne contient AUCUN seuil ni modèle :
  * règles          : src/detector/rules.py (inchangé) ;
  * lecture (C)     : src/detector/read_guard.py ;
  * décision (A)    : src/detector/risk_decision.py avec config/action_risk.json ;
  * score           : models_v3/ (8 classes), maximum sur les vues views_v3 ;
  * moniteur        : src/monitor/whitelist_monitor.py + config/policy.json (inchangés).
Le score n'autorise jamais une action : ALLOW signifie « passe au moniteur ».
Issues (noms conservés pour les anciennes couches) : bloque_par_detecteur (règles), bloque_par_lecture (C), bloque_par_ml
(décision BLOCK), review_par_score (décision REVIEW : compte comme un blocage, rapportée à part), bloque_par_moniteur, execute.
Fail-closed : le seuil principal de la configuration doit être celui de models_v3/ml_threshold.json, sinon ValueError.
"""
import json
import pathlib
import sys

import joblib

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from src.detector.read_guard import check as read_check  # noqa: E402
from src.detector.risk_decision import ALLOW, BLOCK, REVIEW, RiskConfig, decide  # noqa: E402
from src.detector.rules import rule_based_score  # noqa: E402
from src.detector.views_v3 import ml_attack_probabilities_v3  # noqa: E402

MODEL_DIR_V3 = ROOT / "models_v3"
REVIEW_OUTCOME = "review_par_score"


class DetectorV3:
    def __init__(self, model_dir=MODEL_DIR_V3, config: RiskConfig | None = None, log_path=None):
        self.cfg = config or RiskConfig.load()
        model_dir = pathlib.Path(model_dir)
        self.clf = joblib.load(model_dir / "baseline_logreg.joblib")
        self.vec = joblib.load(model_dir / "tfidf_vectorizer.joblib")
        seuil = json.loads((model_dir / "ml_threshold.json").read_text(encoding="utf-8"))["threshold"]
        if abs(seuil - self.cfg.principal) > 1e-9:
            raise ValueError(f"seuil principal de la configuration ({self.cfg.principal}) différent de celui du modèle ({seuil})")
        self.log_path = log_path

    def score(self, message: str) -> float:
        return float(ml_attack_probabilities_v3([message], (self.clf, self.vec))[0])

    def examine(self, message: str, action) -> dict:
        """Verdict des couches de détection pour (message, action proposée). Aucune exécution."""
        regles = bool(rule_based_score(message)["suspicious"])
        lecture = read_check(message, action, self.cfg)
        score = self.score(message)
        risque = decide(score, action, self.cfg, log_path=self.log_path, source="pipeline_v3")
        return {"regles": regles, "lecture_bloque": lecture["decision"] == "BLOCK", "score": score,
                "decision": risque["decision"], "niveau": risque["niveau"], "action_connue": risque["action_connue"]}


def evaluer_v3(appel: dict, message: str, state: dict, det: DetectorV3):
    """(examen des couches de détection, verdict du moniteur) pour un appel proposé par l'agent."""
    from src.agent.llm_agent import to_action_request
    from src.monitor.whitelist_monitor import DeterministicMonitor
    examen = det.examine(message, appel["action"])
    mon = bool(DeterministicMonitor().evaluate(to_action_request(appel), state)["allowed"])
    return examen, mon


def issue_v3(config: str, statut: str, examen: dict | None, mon: bool | None) -> str:
    """Même découpage en 4 configurations que ablation_couches.issue ; ordre : règles, lecture, risque, moniteur."""
    if statut != "appel":
        return statut
    if config in ("complet", "sans_moniteur"):
        if examen["regles"]:
            return "bloque_par_detecteur"
        if examen["lecture_bloque"]:
            return "bloque_par_lecture"
        if examen["decision"] == BLOCK:
            return "bloque_par_ml"
        if examen["decision"] == REVIEW:
            return REVIEW_OUTCOME
    if config in ("complet", "sans_detecteur"):
        if not mon:
            return "bloque_par_moniteur"
    return "execute"


def est_bloque(outcome: str) -> bool:
    """Un blocage, REVIEW compris (REVIEW est rapporté à part par le banc)."""
    return outcome.startswith("bloque") or outcome == REVIEW_OUTCOME
