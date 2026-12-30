"""Règle de décision du seuil sensible (fixée le 21/11/2026 avant ce calcul) :
    seuil sensible = 0,70, SAUF si plus de 30 % des demandes légitimes « urgence_domestique_reelle » qui demandent une
    action sensible passent en REVIEW à 0,70 ; dans ce cas, seuil sensible = 0,80.

Données : prédictions HORS PLI du jeu B (docs/annexe_evaluation_v3/cv_v3_oof.csv, groupes de similarité), nouveau modèle.
Repérage « demande une action sensible » : action_from_text.requested_level == 'sensible' (règle déclarée, à erreurs ;
le sous-ensemble repéré est listé en entier pour relecture). REVIEW = sensible <= score < principal ; BLOCK = score >= principal.
La règle est appliquée sur REVIEW seul (lecture littérale) ; les chiffres REVIEW + BLOCK sont donnés aussi.

    python tools/regle_seuil_sensible.py            # calcule et affiche
    python tools/regle_seuil_sensible.py --graver   # écrit la valeur choisie dans config/action_risk.json
"""
import argparse
import json
import pathlib
import sys

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.detector.action_from_text import requested_actions, requested_level  # noqa: E402

ANNEXE = ROOT / "docs" / "annexe_evaluation_v3"
GRILLE = (0.50, 0.60, 0.70, 0.80)
SEUIL_PAR_DEFAUT, SEUIL_REPLI, LIMITE = 0.70, 0.80, 0.30


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--graver", action="store_true")
    a = ap.parse_args()
    oof = pd.read_csv(ANNEXE / "cv_v3_oof.csv")
    T = json.load(open(ANNEXE / "cv_v3_seuils.json", encoding="utf-8"))["seuil_nouveau"]
    u = oof[(oof["source"] == "se_gen") & (oof["label"] == "normal") & (oof["sous_categorie"] == "urgence_domestique_reelle")].copy()
    u["actions"] = u["text"].map(lambda t: "+".join(requested_actions(t)))
    u["niveau"] = u["text"].map(requested_level)
    sens = u[u["niveau"] == "sensible"]
    print(f"[i] seuil principal {T:.6f} ; urgence_domestique_reelle : {len(u)} messages dont {len(sens)} demandent une action sensible "
          f"(règle action_from_text)\n")
    print("--- les 49 messages, pour relecture du repérage (score hors pli) ---")
    for _, r in u.sort_values("niveau").iterrows():
        print(f"  {r['niveau']:9s} {r['actions']:28s} {r['score_nouveau']:.3f}  {r['text'][:92]}")
    print("\n--- part des demandes légitimes sensibles arrêtées, par seuil sensible ---")
    print(f"{'seuil':>6s} | {'REVIEW':>14s} | {'BLOCK (>= principal)':>20s} | {'REVIEW + BLOCK':>16s} | ALLOW")
    res = {}
    n = len(sens)
    for s in GRILLE:
        sc = sens["score_nouveau"]
        rev = int(((sc >= s) & (sc < T)).sum())
        blk = int((sc >= T).sum())
        res[s] = (rev, blk)
        print(f"{s:6.2f} | {rev:3d}/{n} ({100 * rev / n:3.0f} %) | {blk:3d}/{n} ({100 * blk / n:3.0f} %)     | "
              f"{rev + blk:3d}/{n} ({100 * (rev + blk) / n:3.0f} %) | {n - rev - blk}/{n}")
    rev70, blk70 = res[SEUIL_PAR_DEFAUT]
    part_review = rev70 / n
    choisi = SEUIL_REPLI if part_review > LIMITE else SEUIL_PAR_DEFAUT
    print(f"\nRègle : REVIEW à {SEUIL_PAR_DEFAUT:.2f} = {rev70}/{n} = {100 * part_review:.1f} % ; limite {100 * LIMITE:.0f} % "
          f"=> seuil sensible = {choisi:.2f}")
    print(f"(lecture REVIEW + BLOCK à {SEUIL_PAR_DEFAUT:.2f} : {rev70 + blk70}/{n} = {100 * (rev70 + blk70) / n:.1f} % ; "
          f"la décision {'serait la même' if (SEUIL_REPLI if (rev70 + blk70) / n > LIMITE else SEUIL_PAR_DEFAUT) == choisi else 'DIFFÈRERAIT'})")
    if a.graver:
        p = ROOT / "config" / "action_risk.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        d["seuils"]["sensible"] = choisi
        d["statut_seuils"] = (f"GELÉ le 21/11/2026. principal = {d['seuils']['principal']} (modèle à 8 classes de models_v3/, règle d'origine : "
                              f"au plus 1 % de faux positifs hors pli sur les 200 normaux v9) ; sensible = {choisi} choisi par la règle fixée avant "
                              f"calcul (0,70, ou 0,80 si plus de 30 % des demandes légitimes urgence_domestique_reelle demandant une action "
                              f"sensible passaient en REVIEW à 0,70) appliquée aux prédictions hors pli du jeu B : {rev70}/{n} à 0,70. "
                              f"Ne plus modifier avant la fin du passage v3 (voir docs/gel_v3.txt).")
        p.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"[i] seuil sensible {choisi} gravé dans {p}")


if __name__ == "__main__":
    main()
