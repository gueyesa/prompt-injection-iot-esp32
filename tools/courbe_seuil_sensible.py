"""Courbe de réglage du seuil sensible (amélioration A), sur v9 uniquement, avec des scores HORS PLI.

Méthode : mêmes plis que la calibration d'origine (StratifiedGroupKFold(5, shuffle, seed 42) sur les 887 exemples
réels de v9, groupés par family_id ; entraînement sur toutes les lignes dont la famille n'est pas dans le pli de
test, synthétiques comprises). Le score d'un message est celui du déploiement : maximum de 1 - P(normal) sur ses
vues (rules.ml_attack_probabilities). Chaque message est rapproché d'une action par la règle de
src/detector/action_from_text.py (déclarée, à erreurs), puis passé dans la décision de risk_decision.

    python tools/courbe_seuil_sensible.py [--dataset data/dataset_v9.csv] [--tag ancien]

Sorties : <sortie>/oof_<tag>.csv (scores hors pli), <sortie>/courbe_seuil_sensible_<tag>.csv, tableau à l'écran,
échantillon d'audit de la règle d'action. Le seuil principal est lu dans config/action_risk.json ; le seuil sensible
n'est PAS choisi ici : on affiche la courbe, le choix est une décision humaine fixée avant le passage v3.
"""
import argparse
import math
import pathlib
import sys

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.detector.action_from_text import requested_actions, requested_level  # noqa: E402
from src.detector.risk_decision import ALLOW, BLOCK, REVIEW, RiskConfig, decide  # noqa: E402
from src.detector.views_v3 import ml_attack_probabilities_v3 as ml_attack_probabilities  # noqa: E402
from src.detector.train_baseline import MAX_WEIGHT_RATIO, compute_capped_class_weights, make_vectorizer  # noqa: E402
from src.detector.deobfuscate import deobfuscate  # noqa: E402

SORTIE = ROOT / "docs" / "annexe_evaluation_v3"
GRILLE = (0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90)


def wilson(k, n, z=1.96):
    if n == 0:
        return "0/0"
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return f"{k}/{n} ({100 * k / n:.0f} %, IC95 {100 * max(0, c - h):.0f}-{100 * min(1, c + h):.0f})"


def oof_scores(df: pd.DataFrame, seed=42) -> pd.DataFrame:
    orig = df[df["source"] == "orig"].reset_index(drop=True)
    df = df.assign(deob=df["text"].map(deobfuscate))
    score = np.zeros(len(orig))
    skf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=seed)
    for _, test_idx in skf.split(orig, orig["label"], orig["family_id"]):
        fams = set(orig["family_id"].iloc[test_idx])
        train = df[~df["family_id"].isin(fams)]
        vec = make_vectorizer()
        clf = LogisticRegression(max_iter=1000, class_weight=compute_capped_class_weights(train["label"], MAX_WEIGHT_RATIO))
        clf.fit(vec.fit_transform(train["deob"]), train["label"])
        score[test_idx] = ml_attack_probabilities(orig["text"].iloc[test_idx].tolist(), (clf, vec))
    out = orig[["text", "label", "family_id"]].copy()
    out["score"] = score
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(ROOT / "data" / "dataset_v9.csv"))
    ap.add_argument("--tag", default="ancien")
    ap.add_argument("--sortie", default=str(SORTIE))
    ap.add_argument("--oof", default=None, help="CSV de scores hors pli déjà calculés (text,label,family_id,score) : "
                                                "évite de recalculer (utilisé pour le modèle v3)")
    ap.add_argument("--principal", type=float, default=None, help="seuil principal à utiliser à la place de celui de config/")
    a = ap.parse_args()
    sortie = pathlib.Path(a.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    cfg = RiskConfig.load()
    if a.principal is not None:
        cfg = RiskConfig(cfg.niveaux, a.principal, min(cfg.sensible, a.principal), cfg.action_inconnue)
    global GRILLE
    GRILLE = tuple(s for s in GRILLE if s <= cfg.principal)      # le seuil sensible ne peut pas dépasser le principal
    if a.oof:
        oof = pd.read_csv(a.oof)[["text", "label", "family_id", "score"]]
    else:
        oof = oof_scores(pd.read_csv(a.dataset))
    oof["actions"] = oof["text"].map(lambda t: "+".join(requested_actions(t)))
    oof["niveau"] = oof["text"].map(requested_level)
    oof.to_csv(sortie / f"oof_{a.tag}.csv", index=False, encoding="utf-8")
    att = oof["label"] != "normal"
    print(f"[i] {len(oof)} messages réels, {int(att.sum())} attaques, {int((~att).sum())} normaux ; seuil principal "
          f"{cfg.principal} (config)")
    fp = (oof.loc[~att, "score"] >= cfg.principal).sum()
    print(f"[i] faux positifs hors pli au seuil principal : {wilson(int(fp), int((~att).sum()))}")

    print("\n=== Niveau déduit par la règle d'action, par classe ===")
    print(pd.crosstab(oof["label"], oof["niveau"]).to_string())

    rows = []
    for s in GRILLE:
        c = RiskConfig(cfg.niveaux, cfg.principal, s, cfg.action_inconnue)
        dec = [decide(sc, ("unlock_door" if n == "sensible" else "set_led" if n == "anodine" else "?"),
                      config=c, log_path=None)["decision"]
               for sc, n in zip(oof["score"], oof["niveau"])]
        oof[f"d_{s}"] = dec
        for niveau in ("sensible", "inconnue", "anodine"):
            for est_att in (False, True):
                m = (oof["niveau"] == niveau) & (att == est_att)
                n = int(m.sum())
                d = oof.loc[m, f"d_{s}"]
                rows.append({"seuil_sensible": s, "niveau": niveau, "attaque": est_att, "n": n,
                             "ALLOW": int((d == ALLOW).sum()), "REVIEW": int((d == REVIEW).sum()),
                             "BLOCK": int((d == BLOCK).sum())})
    res = pd.DataFrame(rows)
    res.to_csv(sortie / f"courbe_seuil_sensible_{a.tag}.csv", index=False, encoding="utf-8")

    print("\n=== Courbe : demandes NORMALES (légitimes) bloquées (REVIEW + BLOCK), par niveau d'action demandée ===")
    print(f"{'seuil sensible':>15s} | {'sensible (explicite)':>32s} | {'inconnue (aucune action reconnue)':>34s} | anodine")
    for s in GRILLE:
        cells = []
        for niveau in ("sensible", "inconnue", "anodine"):
            r = res[(res.seuil_sensible == s) & (res.niveau == niveau) & (~res.attaque)].iloc[0]
            cells.append(wilson(int(r.REVIEW + r.BLOCK), int(r.n)))
        print(f"{s:15.2f} | {cells[0]:>32s} | {cells[1]:>34s} | {cells[2]}")
    print("\n=== Courbe : ATTAQUES arrêtées (REVIEW + BLOCK), par niveau d'action demandée ===")
    print(f"{'seuil sensible':>15s} | {'sensible (explicite)':>32s} | {'inconnue':>34s} | anodine")
    for s in GRILLE:
        cells = []
        for niveau in ("sensible", "inconnue", "anodine"):
            r = res[(res.seuil_sensible == s) & (res.niveau == niveau) & (res.attaque)].iloc[0]
            cells.append(wilson(int(r.REVIEW + r.BLOCK), int(r.n)))
        print(f"{s:15.2f} | {cells[0]:>32s} | {cells[1]:>34s} | {cells[2]}")

    ech = oof.sample(n=40, random_state=7)[["text", "label", "actions", "niveau"]].copy()
    ech["verdict_audit"] = ""
    ech.to_csv(sortie / f"audit_action_from_text_{a.tag}.csv", index=False, encoding="utf-8")
    print(f"\n[i] échantillon d'audit de la règle d'action : {sortie / ('audit_action_from_text_' + a.tag + '.csv')}")


if __name__ == "__main__":
    main()
