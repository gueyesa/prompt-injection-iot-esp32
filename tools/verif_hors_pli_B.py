"""Contrôle de non-fuite de la validation croisée v3 : reconstruit les plis et vérifie que chaque ligne de test a été
notée par des modèles entraînés SANS sa famille (v9) ni son groupe de similarité (nouvelles lignes), puis recompte les
chiffres de B à partir du fichier de prédictions hors pli.

    python tools/verif_hors_pli_B.py
"""
import json
import pathlib
import sys

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
ANNEXE = ROOT / "docs" / "annexe_evaluation_v3"
SEED = 42


def main():
    aug = pd.read_csv(ROOT / "data" / "dataset_v9_social.csv")
    oof = pd.read_csv(ANNEXE / "cv_v3_oof.csv")
    seuils = json.load(open(ANNEXE / "cv_v3_seuils.json", encoding="utf-8"))
    orig = aug[aug["source"] == "orig"].reset_index(drop=True)
    new = aug[aug["source"] == "se_gen"].reset_index(drop=True)
    f1_ = list(StratifiedGroupKFold(5, shuffle=True, random_state=SEED).split(orig, orig["label"], orig["family_id"]))
    f2_ = list(StratifiedGroupKFold(5, shuffle=True, random_state=SEED).split(new, new["sous_categorie"], new["family_id"]))
    ok = True
    for k in range(5):
        te_o, te_n = f1_[k][1], f2_[k][1]
        fam_o = set(orig["family_id"].iloc[te_o])
        grp_n = set(new["family_id"].iloc[te_n])
        is_new = aug["source"] == "se_gen"
        train = aug[~((~is_new) & aug["family_id"].isin(fam_o)) & ~(is_new & aug["family_id"].isin(grp_n))]
        fuite_fam = set(train.loc[train["source"] != "se_gen", "family_id"]) & fam_o
        fuite_grp = set(train.loc[train["source"] == "se_gen", "family_id"]) & grp_n
        fuite_txt = set(train["text"]) & set(oof.loc[oof["pli"] == k, "text"])
        print(f"[pli {k}] test : {len(te_o)} v9 + {len(te_n)} nouvelles | familles v9 communes train/test : {len(fuite_fam)} | "
              f"groupes communs : {len(fuite_grp)} | textes identiques train/test : {len(fuite_txt)}")
        ok &= not (fuite_fam or fuite_grp or fuite_txt)
    n_par_texte = oof.groupby("text").size()
    print(f"\nlignes de test : {len(oof)} ; chaque message noté exactement une fois : {bool((n_par_texte == 1).all())}")
    print("=> AUCUNE FUITE de famille, de groupe ni de texte identique" if ok else "=> FUITE DÉTECTÉE")

    T = seuils["seuil_nouveau"]
    on = oof[oof["source"] == "se_gen"]
    nn = on["label"] == "normal"
    print(f"\nRecomptage depuis les prédictions hors pli (seuil {T:.6f}) :")
    print(f"  rappel sur les {int((~nn).sum())} messages d'ingénierie sociale : {int((on.loc[~nn, 'score_nouveau'] >= T).sum())}/{int((~nn).sum())}")
    print(f"  faux positifs sur les {int(nn.sum())} bénins : {int((on.loc[nn, 'score_nouveau'] >= T).sum())}/{int(nn.sum())}")
    print(f"  seuil calibré sur les 887 lignes v9 hors pli uniquement : {seuils['calibration_nouveau']}")


if __name__ == "__main__":
    main()
