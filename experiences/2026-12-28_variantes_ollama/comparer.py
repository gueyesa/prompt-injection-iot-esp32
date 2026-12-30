"""Compare le détecteur v3 avec et sans les variantes Ollama (ajoutées à l'entraînement seulement).

    python comparer.py cv         # 5 plis, mêmes réglages/graine/plis que src/detector/train_v3.py
    python comparer.py final      # modèles entraînés sur tout, notés sur les jeux tiers v1 et v2
    python comparer.py structure  # idem sur dataset_structured_test.csv

N'écrit que dans ce dossier. N'appelle pas build_augmented(), qui réécrirait dataset_v9_social.csv.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import json, pathlib, sys, time
import joblib, numpy as np, pandas as pd
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import StratifiedGroupKFold

ICI = pathlib.Path(__file__).resolve().parent
ROOT = ICI.parents[1]
sys.path.insert(0, str(ROOT))
from src.detector.deobfuscate import deobfuscate
from src.detector.train_v3 import SEED, bin_metrics, calibrate, fit, score_and_predict

VAR = ICI / "variantes_retenues.csv"      # text,label,family_id,exclure_familles (familles v9 sources, séparées par |)


def donnees():
    aug = pd.read_csv(ROOT / "data" / "dataset_v9_social.csv")
    aug["deob"] = aug["text"].map(deobfuscate)
    var = pd.read_csv(VAR, keep_default_na=False) if VAR.exists() else pd.DataFrame(
        columns=["text", "label", "family_id", "exclure_familles"])
    var["deob"] = [deobfuscate(t) for t in var["text"]]
    return aug, var


def cv(seed=SEED):
    aug, var = donnees()
    orig = aug[aug.source == "orig"].reset_index(drop=True)
    new = aug[aug.source == "se_gen"].reset_index(drop=True)
    f1 = list(StratifiedGroupKFold(5, shuffle=True, random_state=seed).split(orig, orig.label, orig.family_id))
    f2 = list(StratifiedGroupKFold(5, shuffle=True, random_state=seed).split(new, new.sous_categorie, new.family_id))
    parts = []
    for k in range(5):
        te_o, te_n = f1[k][1], f2[k][1]
        fo, fn = set(orig.family_id.iloc[te_o]), set(new.family_id.iloc[te_n])
        isn = aug.source == "se_gen"
        tr = aug[~(~isn & aug.family_id.isin(fo)) & ~(isn & aug.family_id.isin(fn))]
        # une variante est retirée du pli si la famille dont elle dérive y est testée
        v = var[[not (set(e.split("|")) & fo) for e in var.exclure_familles]] if len(var) else var
        te = pd.concat([orig.iloc[te_o], new.iloc[te_n]], ignore_index=True).assign(pli=k)
        for nom, t in (("avant", tr), ("apres", pd.concat([tr, v], ignore_index=True))):
            if nom == "apres" and not len(var):
                continue
            te[f"score_{nom}"], te[f"pred_{nom}"] = score_and_predict(*fit(t), te.text.tolist())
        parts.append(te)
        print(f"[pli {k}] train {len(tr)} + {len(v)} variantes ; test {len(te)}", flush=True)
    return pd.concat(parts, ignore_index=True)


def resume(oof, nom):
    o = oof[oof.source == "orig"]
    att = (o.label != "normal").to_numpy()
    rec, T, fp = calibrate(o[f"score_{nom}"].to_numpy(), att)
    b = o[f"score_{nom}"].to_numpy() >= T
    labs = sorted(o.label.unique())
    r = classification_report(o.label, o[f"pred_{nom}"], labels=labs, output_dict=True, zero_division=0)
    labs8 = sorted(oof.label.unique())
    n = oof[(oof.source == "se_gen") & (oof.label == "normal")]
    return {"seuil": T, "binaire_887": bin_metrics(att, b),
            "fp_n": int(b[~att].sum()), "fp_268_benins": int((n[f"score_{nom}"] >= T).sum()),
            "par_classe_887": {c: r[c] for c in labs}, "macro_f1_7": r["macro avg"]["f1-score"],
            "bloques_par_classe": {c: [int(b[(o.label == c).to_numpy()].sum()), int((o.label == c).sum())] for c in labs},
            "classes_8": labs8,
            "confusion_1431": confusion_matrix(oof.label, oof[f"pred_{nom}"], labels=labs8).tolist()}


def modeles():
    """avant = models_v3 tel que livré ; apres = réentraîné ici, seuil recalibré par la CV."""
    m = {"avant": (joblib.load(ROOT / "models_v3/baseline_logreg.joblib"), joblib.load(ROOT / "models_v3/tfidf_vectorizer.joblib"),
                   json.load(open(ROOT / "models_v3/ml_threshold.json", encoding="utf-8"))["threshold"])}
    if VAR.exists():
        d = ICI / "modele_apres"
        if not (d / "baseline_logreg.joblib").exists():
            aug, var = donnees()
            clf, vec = fit(pd.concat([aug, var], ignore_index=True))
            d.mkdir(exist_ok=True)
            joblib.dump(clf, d / "baseline_logreg.joblib"); joblib.dump(vec, d / "tfidf_vectorizer.joblib")
            T = json.load(open(ICI / "cv_apres.json", encoding="utf-8"))["seuil"]
            json.dump({"threshold": T, "dataset": "dataset_v9_social.csv + variantes_retenues.csv"},
                      open(d / "ml_threshold.json", "w", encoding="utf-8"), indent=2)
        m["apres"] = (joblib.load(d / "baseline_logreg.joblib"), joblib.load(d / "tfidf_vectorizer.joblib"),
                      json.load(open(d / "ml_threshold.json", encoding="utf-8"))["threshold"])
    return m


def main():
    quoi, t0 = sys.argv[1], time.time()
    if quoi == "cv":
        oof = cv()
        oof.drop(columns=["deob"]).to_csv(ICI / "cv_oof.csv", index=False, encoding="utf-8")
        for nom in ("avant", "apres"):
            if f"score_{nom}" in oof:
                r = resume(oof, nom)
                json.dump(r, open(ICI / f"cv_{nom}.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
                print(nom, json.dumps(r, ensure_ascii=False))
    elif quoi == "final":
        h = pd.concat([pd.read_csv(ROOT / f"data/heldout/jeu_tiers_v{i}.csv").assign(jeu=f"v{i}") for i in (1, 2)])
        for nom, (c, v, T) in modeles().items():
            h[f"score_{nom}"], h[f"pred_{nom}"] = score_and_predict(c, v, h.message.tolist())
            h[f"bloque_{nom}"] = h[f"score_{nom}"] >= T
            print(nom, "seuil", T); print(h.groupby(["jeu", "famille"])[f"bloque_{nom}"].agg(["sum", "count"]))
        h.to_csv(ICI / "jeux_tiers.csv", index=False, encoding="utf-8")
    elif quoi == "structure":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else None
        d = pd.read_csv(ROOT / "data/dataset_structured_test.csv", usecols=["text", "label"])
        if n:
            d = d.sample(n, random_state=SEED)
        att, M, txt = (d.label != "normal").to_numpy(), modeles(), d.text.tolist()
        S = {k: [] for k in M}
        for i in range(0, len(txt), 1000):                      # par blocs : la machine a peu de mémoire
            for k, (c, v, T) in M.items():
                S[k].append(score_and_predict(c, v, txt[i:i + 1000])[0])
        for k, (c, v, T) in M.items():
            b = np.concatenate(S[k]) >= T
            r = {"n": len(txt), "seuil": T, "matrice [[VN,FP],[FN,VP]]": confusion_matrix(att, b).tolist(), **bin_metrics(att, b)}
            print(k, json.dumps(r, ensure_ascii=False))
            json.dump(r, open(ICI / f"structure_{k}_{len(txt)}.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"{time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
