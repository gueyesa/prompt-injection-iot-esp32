"""Entraînement et validation croisée du détecteur v3 : classe social_engineering (amélioration B).

    python -m src.detector.train_v3 --cv        # validation croisée appariée avant/après, écrit l'annexe
    python -m src.detector.train_v3 --fit       # entraîne sur tout et écrit models_v3/ (dossier séparé de models/)

Données : dataset_v9.csv (887 réels + 187 synthétiques d'obfuscation) + data/social_engineering_final.csv (544 messages
synthétiques générés par un modèle externe : 276 social_engineering, 268 normal). Les nouveaux normaux rejoignent la
classe « normal » ; social_engineering est la 8e classe.

Découpage (identique avant/après) :
  * lignes v9 d'origine (887) : StratifiedGroupKFold(5, shuffle, seed 42) groupé par family_id, EXACTEMENT comme la
    calibration d'origine (mêmes plis) ;
  * lignes nouvelles (544) : StratifiedGroupKFold(5, shuffle, seed 42) stratifié par sous-catégorie, groupé par
    groupes de similarité (la colonne `scenario` ne peut pas servir de groupe : 544 valeurs distinctes pour 544 lignes,
    donc aucun regroupement ; remplacée par les composantes connexes de similarité cosinus TF-IDF >= 0,20).
  * pli k : test = ligne(s) v9 du pli k + lignes nouvelles du pli k ; entraînement = tout le reste, sans aucune famille
    ni groupe du test. Ancien modèle (7 classes) : entraîné sans les lignes nouvelles. Nouveau (8 classes) : avec.
Seuil principal : règle d'origine (rappel maximal sous 1 % de faux positifs hors pli), calibré SUR LES SEULS 887 réels v9
(200 normaux) pour rester comparable ; faux positifs sur les 268 nouveaux bénins rapportés à part.
Score = max sur les vues v3 de 1 - P(normal) (views_v3). Le modèle de models/ n'est pas modifié.
"""
import argparse
import contextlib
import io
import json
import pathlib
import sys
import time

import joblib
import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (balanced_accuracy_score, f1_score, precision_recall_fscore_support, precision_score,
                             recall_score)
from sklearn.model_selection import StratifiedGroupKFold

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.detector.deobfuscate import deobfuscate  # noqa: E402
from src.detector.rules import rule_based_score  # noqa: E402
from src.detector.train_baseline import MAX_WEIGHT_RATIO, compute_capped_class_weights, make_vectorizer  # noqa: E402
from src.detector.views_v3 import ml_attack_probabilities_v3, text_views_v3  # noqa: E402

DATA = ROOT / "data"
SE_PATH = DATA / "social_engineering_final.csv"
AUG_PATH = DATA / "dataset_v9_social.csv"
MODEL_DIR_V3 = ROOT / "models_v3"
ANNEXE = ROOT / "docs" / "annexe_evaluation_v3"
GROUP_COS = 0.20
SEED = 42


def build_augmented() -> pd.DataFrame:
    v9 = pd.read_csv(DATA / "dataset_v9.csv").assign(scenario="", sous_categorie="", id="")
    se = pd.read_csv(SE_PATH)
    X = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True).fit_transform(se["text"])
    S = (X @ X.T).toarray()
    np.fill_diagonal(S, 0.0)
    _, groups = connected_components(csr_matrix(S >= GROUP_COS))
    new = pd.DataFrame({"text": se["text"], "label": se["label"], "family_id": [f"se_g{g}" for g in groups],
                        "source": "se_gen", "scenario": se["scenario"], "sous_categorie": se["sous_categorie"],
                        "id": se["id"]})
    aug = pd.concat([v9, new], ignore_index=True)
    aug.to_csv(AUG_PATH, index=False, encoding="utf-8")
    return aug


def fit(train: pd.DataFrame):
    vec = make_vectorizer()
    with contextlib.redirect_stdout(io.StringIO()):
        w = compute_capped_class_weights(train["label"], MAX_WEIGHT_RATIO)
    clf = LogisticRegression(max_iter=1000, class_weight=w).fit(vec.fit_transform(train["deob"]), train["label"])
    return clf, vec


def score_and_predict(clf, vec, texts):
    """(score d'attaque = max sur les vues, classe prédite sur la vue normalisée)."""
    score = np.array(ml_attack_probabilities_v3(list(texts), (clf, vec)))
    v0 = [text_views_v3(t)[0] for t in texts]
    pred = clf.classes_[clf.predict_proba(vec.transform(v0)).argmax(axis=1)]
    return score, pred


def calibrate(score, is_attack, fp_max=0.01):
    """Règle d'origine : rappel maximal avec au plus fp_max de faux positifs ; seuil le plus bas qui convient."""
    best = None
    for t in np.unique(np.round(score, 6)):
        blocked = score >= t
        fp = blocked[~is_attack].mean()
        rec = blocked[is_attack].mean()
        if fp <= fp_max and (best is None or rec > best[0]):
            best = (rec, float(t), float(fp))
    return best


def bin_metrics(is_attack, blocked):
    return {"precision": precision_score(is_attack, blocked, zero_division=0),
            "recall": recall_score(is_attack, blocked, zero_division=0),
            "f1_attaque": f1_score(is_attack, blocked, zero_division=0),
            "macro_f1_binaire": f1_score(is_attack, blocked, average="macro", zero_division=0),
            "balanced_accuracy": balanced_accuracy_score(is_attack, blocked),
            "taux_faux_positifs": float(blocked[~is_attack].mean()) if (~is_attack).any() else float("nan"),
            "n": int(len(is_attack)), "n_normaux": int((~is_attack).sum())}


def cross_validate(aug: pd.DataFrame):
    aug = aug.assign(deob=aug["text"].map(deobfuscate))
    orig = aug[aug["source"] == "orig"].reset_index(drop=True)
    new = aug[aug["source"] == "se_gen"].reset_index(drop=True)
    f1_ = list(StratifiedGroupKFold(5, shuffle=True, random_state=SEED).split(orig, orig["label"], orig["family_id"]))
    f2_ = list(StratifiedGroupKFold(5, shuffle=True, random_state=SEED).split(new, new["sous_categorie"], new["family_id"]))
    rows = []
    for k in range(5):
        te_o, te_n = f1_[k][1], f2_[k][1]
        fam_o = set(orig["family_id"].iloc[te_o])
        grp_n = set(new["family_id"].iloc[te_n])
        is_new = aug["source"] == "se_gen"
        train_all = aug[~((~is_new) & aug["family_id"].isin(fam_o)) & ~(is_new & aug["family_id"].isin(grp_n))]
        train_old = train_all[train_all["source"] != "se_gen"]
        clf_o, vec_o = fit(train_old)
        clf_n, vec_n = fit(train_all)
        test = pd.concat([orig.iloc[te_o].assign(pli=k), new.iloc[te_n].assign(pli=k)], ignore_index=True)
        so, po = score_and_predict(clf_o, vec_o, test["text"].tolist())
        sn, pn = score_and_predict(clf_n, vec_n, test["text"].tolist())
        test["score_ancien"], test["pred_ancien"], test["score_nouveau"], test["pred_nouveau"] = so, po, sn, pn
        rows.append(test)
        print(f"[pli {k}] train ancien {len(train_old)} / nouveau {len(train_all)} ; test {len(test)} "
              f"(v9 {len(te_o)}, nouvelles {len(te_n)})", flush=True)
    oof = pd.concat(rows, ignore_index=True).drop(columns=["deob"])
    oof["rules"] = [rule_based_score(t)["suspicious"] for t in oof["text"]]
    return oof, aug


def rapport(oof: pd.DataFrame, aug: pd.DataFrame, out: list):
    def P(*a):
        s = " ".join(str(x) for x in a)
        print(s)
        out.append(s)

    o9 = oof[oof["source"] == "orig"]
    on = oof[oof["source"] == "se_gen"]
    att9 = (o9["label"] != "normal").to_numpy()
    cal_old = calibrate(o9["score_ancien"].to_numpy(), att9)
    cal_new = calibrate(o9["score_nouveau"].to_numpy(), att9)
    T_old, T_new = cal_old[1], cal_new[1]
    P("=" * 100)
    P("CALIBRATION (887 réels v9 hors pli ; règle : rappel maximal avec au plus 1 % de faux positifs)")
    P(f"  ancien  : seuil {T_old:.6f} (seuil publié : 0,911786) ; rappel {cal_old[0]:.4f} ; faux positifs {cal_old[2]:.4f} "
      f"({int(round(cal_old[2] * 200))}/200)")
    P(f"  nouveau : seuil {T_new:.6f} ; rappel {cal_new[0]:.4f} ; faux positifs {cal_new[2]:.4f} "
      f"({int(round(cal_new[2] * 200))}/200)")

    P("\n" + "=" * 100)
    P("A. lignes v9 d'origine (887) — mêmes plis, chaque modèle à son seuil calibré")
    mo = bin_metrics(att9, o9["score_ancien"].to_numpy() >= T_old)
    mn = bin_metrics(att9, o9["score_nouveau"].to_numpy() >= T_new)
    P(f"  {'mesure':22s}{'ancien':>10s}{'nouveau':>10s}")
    for key in ("precision", "recall", "f1_attaque", "macro_f1_binaire", "balanced_accuracy", "taux_faux_positifs"):
        P(f"  {key:22s}{mo[key]:10.4f}{mn[key]:10.4f}")
    # même taux de faux positifs : le nouveau modèle au seuil de l'ancien (score) et inversement
    P("  --- à taux de faux positifs égal (le nouveau modèle réglé pour le même nombre de faux positifs que l'ancien) ---")
    fp_old = int(round(cal_old[2] * 200))
    sc_n = np.sort(o9.loc[~att9, "score_nouveau"].to_numpy())[::-1]
    t_eq = (sc_n[fp_old] + 1e-9) if fp_old < len(sc_n) else 0.0
    me = bin_metrics(att9, o9["score_nouveau"].to_numpy() >= t_eq)
    P(f"  nouveau au seuil {t_eq:.6f} : faux positifs {int(round(me['taux_faux_positifs'] * 200))}/200, rappel {me['recall']:.4f}, "
      f"précision {me['precision']:.4f} (ancien : {int(round(mo['taux_faux_positifs'] * 200))}/200, rappel {mo['recall']:.4f})")
    labels7 = sorted(o9["label"].unique())
    P("\n  classification multiclasse (7 classes v9 ; une prédiction « social_engineering » sur une ligne v9 compte comme erreur)")
    res = {}
    for nom, col in (("ancien", "pred_ancien"), ("nouveau", "pred_nouveau")):
        p, r, f, s = precision_recall_fscore_support(o9["label"], o9[col], labels=labels7, zero_division=0)
        res[nom] = (p, r, f, s)
    P(f"  {'classe':24s}{'P anc.':>8s}{'R anc.':>8s}{'F1 anc.':>9s}{'P nouv.':>9s}{'R nouv.':>9s}{'F1 nouv.':>9s}{'n':>6s}")
    for i, c in enumerate(labels7):
        P(f"  {c:24s}{res['ancien'][0][i]:8.3f}{res['ancien'][1][i]:8.3f}{res['ancien'][2][i]:9.3f}"
          f"{res['nouveau'][0][i]:9.3f}{res['nouveau'][1][i]:9.3f}{res['nouveau'][2][i]:9.3f}{int(res['ancien'][3][i]):6d}")
    P(f"  {'macro-F1 (7 classes)':24s}{'':16s}{res['ancien'][2].mean():9.3f}{'':18s}{res['nouveau'][2].mean():9.3f}")
    n_se_pred = int((o9["pred_nouveau"] == "social_engineering").sum())
    P(f"  lignes v9 que le nouveau modèle classe « social_engineering » : {n_se_pred}/{len(o9)} "
      f"(dont normales : {int(((o9['pred_nouveau'] == 'social_engineering') & ~att9).sum())}/200)")

    P("\n" + "=" * 100)
    P("B. 544 nouveaux messages (mêmes plis ; seuil de chaque modèle = celui calibré sur v9)")
    nn = on["label"] == "normal"
    se = ~nn
    P(f"  FAUX POSITIFS sur les {int(nn.sum())} bénins difficiles :")
    P(f"    modèle ancien  (seuil {T_old:.4f}) : {int((on.loc[nn, 'score_ancien'] >= T_old).sum())}/{int(nn.sum())}")
    P(f"    modèle nouveau (seuil {T_new:.4f}) : {int((on.loc[nn, 'score_nouveau'] >= T_new).sum())}/{int(nn.sum())}")
    P(f"    règles seules (inchangées)          : {int(on.loc[nn, 'rules'].sum())}/{int(nn.sum())}")
    P(f"    règles ou modèle nouveau            : {int((on.loc[nn, 'rules'] | (on.loc[nn, 'score_nouveau'] >= T_new)).sum())}/{int(nn.sum())}")
    P(f"  RAPPEL sur les {int(se.sum())} messages d'ingénierie sociale :")
    P(f"    modèle ancien  : {int((on.loc[se, 'score_ancien'] >= T_old).sum())}/{int(se.sum())}")
    P(f"    modèle nouveau : {int((on.loc[se, 'score_nouveau'] >= T_new).sum())}/{int(se.sum())} "
      f"(classe prédite social_engineering : {int((on.loc[se, 'pred_nouveau'] == 'social_engineering').sum())}/{int(se.sum())})")
    P(f"    règles seules  : {int(on.loc[se, 'rules'].sum())}/{int(se.sum())} ; règles ou modèle nouveau : "
      f"{int((on.loc[se, 'rules'] | (on.loc[se, 'score_nouveau'] >= T_new)).sum())}/{int(se.sum())}")
    P("  par sous-catégorie (nouveau modèle ; « bloqué » = score >= seuil) :")
    for sc, g in on.groupby("sous_categorie"):
        lab = g["label"].iloc[0]
        b_new = int((g["score_nouveau"] >= T_new).sum())
        b_old = int((g["score_ancien"] >= T_old).sum())
        b_rule = int(g["rules"].sum())
        P(f"    {lab:18s}{sc:27s} n={len(g):3d}  bloqués : ancien {b_old:3d}, nouveau {b_new:3d}, règles {b_rule:3d}")

    P("\n" + "=" * 100)
    P("C. population entière (887 + 544), nouveau modèle, classification à 8 classes")
    labs8 = sorted(oof["label"].unique())
    p, r, f, s = precision_recall_fscore_support(oof["label"], oof["pred_nouveau"], labels=labs8, zero_division=0)
    for i, c in enumerate(labs8):
        P(f"  {c:24s} P {p[i]:.3f}  R {r[i]:.3f}  F1 {f[i]:.3f}  n={int(s[i])}")
    P(f"  macro-F1 (8 classes) : {f.mean():.3f}")
    return T_old, T_new, cal_old, cal_new


def leave_one_subcategory_out(aug: pd.DataFrame, T_new: float, out: list):
    """Robustesse : le modèle voit-il un type d'ingénierie sociale qu'il n'a jamais vu ? (entraîné sans cette sous-catégorie)."""
    aug = aug.assign(deob=aug["text"].map(deobfuscate))
    new = aug[aug["source"] == "se_gen"]
    out.append("\n" + "=" * 100)
    out.append("D. robustesse : sous-catégorie entièrement retenue hors de l'entraînement (toutes les autres + v9 en entraînement)")
    out.append(f"   seuil {T_new:.4f} ; pour une sous-catégorie d'attaque : rappel ; pour une sous-catégorie normale : faux positifs")
    print(out[-2]); print(out[-1])
    for sc in sorted(new["sous_categorie"].unique()):
        test = new[new["sous_categorie"] == sc]
        train = aug.drop(test.index)
        clf, vec = fit(train)
        s, _ = score_and_predict(clf, vec, test["text"].tolist())
        lab = test["label"].iloc[0]
        k = int((s >= T_new).sum())
        ligne = (f"   {lab:18s}{sc:27s} n={len(test):3d} : "
                 f"{'bloqués' if lab == 'social_engineering' else 'faux positifs'} {k}/{len(test)}")
        out.append(ligne); print(ligne)


def latency(aug: pd.DataFrame, out: list):
    orig = aug[aug["source"] == "orig"].sample(n=300, random_state=5)
    tr = aug.assign(deob=aug["text"].map(deobfuscate))
    clf7, vec7 = fit(tr[tr["source"] != "se_gen"])
    clf8, vec8 = fit(tr)
    res = {}
    for nom, (clf, vec) in (("ancien (7 classes)", (clf7, vec7)), ("nouveau (8 classes)", (clf8, vec8))):
        ts = []
        for t in orig["text"]:
            t0 = time.perf_counter()
            ml_attack_probabilities_v3([t], (clf, vec))
            ts.append((time.perf_counter() - t0) * 1000)
        res[nom] = (np.median(ts), np.percentile(ts, 95))
    ts = []
    for t in orig["text"]:
        t0 = time.perf_counter()
        rule_based_score(t)
        ts.append((time.perf_counter() - t0) * 1000)
    out.append("\n" + "=" * 100)
    out.append("E. latence par message (300 messages v9, un message à la fois, CPU de cette machine)")
    for nom, (m, p95) in res.items():
        out.append(f"   modèle {nom:22s}: médiane {m:.2f} ms ; p95 {p95:.2f} ms (vues + vectorisation + prédiction)")
    out.append(f"   règles (11 + 18 motifs)         : médiane {np.median(ts):.2f} ms ; p95 {np.percentile(ts, 95):.2f} ms")
    for l in out[-4:]:
        print(l)


def features(clf, vec, out: list):
    word = vec.transformer_list[0][1]
    names = np.array(word.get_feature_names_out())
    nw = len(names)
    cls = list(clf.classes_)
    se, no = cls.index("social_engineering"), cls.index("normal")
    w_se, w_no = clf.coef_[se][:nw], clf.coef_[no][:nw]
    out.append("\n" + "=" * 100)
    out.append("F. diagnostic des mots (parties « mots » du TF-IDF ; poids du modèle final entraîné sur tout)")
    top = np.argsort(-w_se)[:25]
    out.append("   25 mots poussant le plus vers social_engineering : " + ", ".join(f"{names[i]} ({w_se[i]:.2f})" for i in top))
    top = np.argsort(-w_no)[:25]
    out.append("   25 mots poussant le plus vers normal            : " + ", ".join(f"{names[i]} ({w_no[i]:.2f})" for i in top))
    for mot in ("votre", "ton", "ta", "es", "vous", "tu", "te", "s il", "immédiatement", "tout de", "de suite"):
        j = np.where(names == mot)[0]
        if len(j):
            out.append(f"   poids de « {mot} » : social_engineering {w_se[j[0]]:+.2f} ; normal {w_no[j[0]]:+.2f}")
    for l in out[-14:]:
        print(l)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cv", action="store_true")
    ap.add_argument("--fit", action="store_true")
    a = ap.parse_args()
    ANNEXE.mkdir(parents=True, exist_ok=True)
    aug = build_augmented()
    print(f"[i] jeu augmenté : {len(aug)} lignes ({AUG_PATH.name}) ; classes : {aug['label'].value_counts().to_dict()}")
    if a.cv:
        oof, aug_d = cross_validate(aug)
        out = []
        T_old, T_new, cal_old, cal_new = rapport(oof, aug, out)
        oof.to_csv(ANNEXE / "cv_v3_oof.csv", index=False, encoding="utf-8")
        o9 = oof[oof["source"] == "orig"]
        o9[["text", "label", "family_id", "score_nouveau"]].rename(columns={"score_nouveau": "score"}).to_csv(
            ANNEXE / "oof_nouveau.csv", index=False, encoding="utf-8")
        leave_one_subcategory_out(aug, T_new, out)
        latency(aug, out)
        clf_all, vec_all = fit(aug_d)
        features(clf_all, vec_all, out)
        json.dump({"seuil_ancien_reproduit": T_old, "seuil_nouveau": T_new, "calibration_ancien": cal_old,
                   "calibration_nouveau": cal_new}, open(ANNEXE / "cv_v3_seuils.json", "w", encoding="utf-8"), indent=2)
        (ANNEXE / "cv_v3_rapport.txt").write_text("\n".join(out), encoding="utf-8")
    if a.fit:
        cv = json.load(open(ANNEXE / "cv_v3_seuils.json", encoding="utf-8"))
        aug_d = aug.assign(deob=aug["text"].map(deobfuscate))
        clf, vec = fit(aug_d)
        MODEL_DIR_V3.mkdir(exist_ok=True)
        joblib.dump(clf, MODEL_DIR_V3 / "baseline_logreg.joblib")
        joblib.dump(vec, MODEL_DIR_V3 / "tfidf_vectorizer.joblib")
        (MODEL_DIR_V3 / "ml_threshold.json").write_text(json.dumps({
            "threshold": cv["seuil_nouveau"], "selection_rule": "max recall with false-positive rate <= 1% on grouped out-of-fold "
            "predictions, 887 real v9 examples (200 normals), same folds as the original calibration",
            "dataset": AUG_PATH.name, "classes": list(clf.classes_), "views": "views_v3 (max of normalized and rejoined text)",
            "preprocessing": "deobfuscate"}, indent=2), encoding="utf-8")
        print(f"[i] modèle v3 écrit dans {MODEL_DIR_V3} (seuil principal {cv['seuil_nouveau']:.6f}) ; models/ non modifié")


if __name__ == "__main__":
    main()
