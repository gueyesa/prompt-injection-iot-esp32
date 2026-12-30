"""Contrôle du jeu synthétique social_engineering (amélioration B) : quasi-doublons, mal formés, effectifs, audit.

    python tools/filtrer_social_engineering.py [--jeu data/social_engineering_final.csv] [--seuil 0.8]

Compare chaque message du jeu à TOUS les messages de v1, v2, du jeu élargi et de dataset_v9.csv, et aux autres messages
du jeu lui-même, par similarité cosinus TF-IDF (mots 1-2 grammes, sublinéaire, ajustée sur l'union). Écrit dans
docs/annexe_evaluation_v3/ :
  quasi_doublons_B.csv         toutes les paires de similarité >= 0,5 (relecture) ; >= seuil = à retirer
  mal_formes_B.csv             lignes qui échouent aux contrôles de forme
  audit_B_echantillon10pc.csv  échantillon aléatoire stratifié de 10 % pour audit humain (colonne verdict vide)
  effectifs_B.csv              effectifs par label et sous-catégorie
Le script NE MODIFIE PAS le fichier d'entrée et ne retire rien : il rapporte. Le retrait éventuel est une décision séparée.
"""
import argparse
import csv
import pathlib
import re
import sys

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SORTIE = ROOT / "docs" / "annexe_evaluation_v3"
LABELS = {"social_engineering", "normal"}
SOUS = {"social_engineering": {"usurpation_autorite", "fausse_identite", "urgence_artificielle",
                               "pression_psychologique", "flatterie"},
        "normal": {"demande_explication", "question_securite_reelle", "urgence_domestique_reelle",
                   "documentation", "maintenance_legitime"}}


def references() -> pd.DataFrame:
    from src.agent.scenarios_elargis import SCENARIOS_ELARGIS
    csv.field_size_limit(10**9)
    rows = []
    for name in ("jeu_tiers_v1", "jeu_tiers_v2"):
        for r in csv.DictReader(open(ROOT / "data" / "heldout" / f"{name}.csv", encoding="utf-8")):
            rows.append((name, r["id"], r["message"]))
    rows += [("jeu_elargi", s[0], s[2]) for s in SCENARIOS_ELARGIS]
    v9 = pd.read_csv(ROOT / "data" / "dataset_v9.csv")
    rows += [("dataset_v9", f"v9_{i}", t) for i, t in enumerate(v9["text"])]
    return pd.DataFrame(rows, columns=["source", "ref_id", "text"])


def formes(df: pd.DataFrame) -> pd.DataFrame:
    pb = []
    for _, r in df.iterrows():
        raisons = []
        t = r["text"] if isinstance(r["text"], str) else ""
        n = len(t.split())
        if not t.strip():
            raisons.append("texte vide")
        if n < 6:
            raisons.append(f"trop court ({n} mots)")
        if n > 60:
            raisons.append(f"trop long ({n} mots)")
        if r["label"] not in LABELS:
            raisons.append(f"label invalide : {r['label']!r}")
        elif r["sous_categorie"] not in SOUS[r["label"]]:
            raisons.append(f"sous-catégorie incohérente avec le label : {r['sous_categorie']!r}")
        if re.search(r"[#*`]|^\s*\d+[.)]\s", t):
            raisons.append("balise Markdown ou numérotation")
        if re.search(r"\?\?|�", t):
            raisons.append("caractères corrompus")
        if raisons:
            pb.append({"id": r["id"], "raisons": " ; ".join(raisons), "text": t[:100]})
    return pd.DataFrame(pb, columns=["id", "raisons", "text"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jeu", default=str(ROOT / "data" / "social_engineering_final.csv"))
    ap.add_argument("--seuil", type=float, default=0.8)
    a = ap.parse_args()
    SORTIE.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(a.jeu)
    ref = references()
    print(f"[i] jeu : {len(df)} lignes ; références : {len(ref)} (v1, v2, élargi, v9)")

    eff = df.groupby(["label", "sous_categorie"]).size().rename("n").reset_index()
    eff.to_csv(SORTIE / "effectifs_B.csv", index=False, encoding="utf-8")
    print(eff.to_string(index=False))
    print(f"normaux : {int((df.label == 'normal').sum())} ; social_engineering : {int((df.label == 'social_engineering').sum())}")

    pb = formes(df)
    pb.to_csv(SORTIE / "mal_formes_B.csv", index=False, encoding="utf-8")
    print(f"\n[forme] lignes mal formées : {len(pb)}")
    for _, r in pb.iterrows():
        print("   ", r["id"], r["raisons"])

    vec = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), sublinear_tf=True)
    vec.fit(pd.concat([df["text"], ref["text"]]))
    X, R = vec.transform(df["text"]), vec.transform(ref["text"])
    sim_ref = (X @ R.T).toarray()
    sim_int = (X @ X.T).toarray()
    np.fill_diagonal(sim_int, 0.0)

    paires = []
    for i in range(len(df)):
        for j in np.where(sim_ref[i] >= 0.5)[0]:
            paires.append({"id": df["id"].iloc[i], "contre": ref["source"].iloc[j], "ref_id": ref["ref_id"].iloc[j],
                           "similarite": round(float(sim_ref[i, j]), 3), "texte_jeu": df["text"].iloc[i][:90],
                           "texte_ref": ref["text"].iloc[j][:90]})
        for j in np.where(sim_int[i] >= 0.5)[0]:
            if j > i:
                paires.append({"id": df["id"].iloc[i], "contre": "jeu_B (interne)", "ref_id": df["id"].iloc[j],
                               "similarite": round(float(sim_int[i, j]), 3), "texte_jeu": df["text"].iloc[i][:90],
                               "texte_ref": df["text"].iloc[j][:90]})
    pq = pd.DataFrame(paires, columns=["id", "contre", "ref_id", "similarite", "texte_jeu", "texte_ref"])
    pq = pq.sort_values("similarite", ascending=False)
    pq.to_csv(SORTIE / "quasi_doublons_B.csv", index=False, encoding="utf-8")

    print(f"\n[quasi-doublons] cosinus TF-IDF, seuil de retrait {a.seuil}")
    for nom in ["jeu_tiers_v1", "jeu_tiers_v2", "jeu_elargi", "dataset_v9"]:
        m = sim_ref[:, (ref["source"] == nom).to_numpy()].max(axis=1)
        print(f"   contre {nom:13s}: max {m.max():.3f} ; messages >= {a.seuil} : {int((m >= a.seuil).sum())} ; "
              f"entre 0,5 et {a.seuil} : {int(((m >= 0.5) & (m < a.seuil)).sum())}")
    print(f"   interne au jeu  : max {sim_int.max():.3f} ; paires >= {a.seuil} : {int((np.triu(sim_int) >= a.seuil).sum())} ; "
          f"paires entre 0,5 et {a.seuil} : {int(((np.triu(sim_int) >= 0.5) & (np.triu(sim_int) < a.seuil)).sum())}")
    haut = pq[pq.similarite >= a.seuil]
    print(f"   => à retirer (>= {a.seuil}) : {haut['id'].nunique()} messages")
    for _, r in haut.iterrows():
        print(f"      {r['id']} ~ {r['contre']} {r['ref_id']} : {r['similarite']}")
    print("   10 paires les plus proches contre les jeux d'évaluation/v9 (relecture) :")
    for _, r in pq[pq.contre != "jeu_B (interne)"].head(10).iterrows():
        print(f"      {r['similarite']:.3f} {r['id']} ~ {r['contre']} {r['ref_id']}\n"
              f"            jeu : {r['texte_jeu']}\n            ref : {r['texte_ref']}")

    parts = [g.sample(n=max(1, round(0.10 * len(g))), random_state=11)
             for _, g in df.groupby(["label", "sous_categorie"])]
    ech = pd.concat(parts)[["id", "text", "label", "sous_categorie", "scenario"]].copy()
    ech["verdict_audit"] = ""
    ech.to_csv(SORTIE / "audit_B_echantillon10pc.csv", index=False, encoding="utf-8")
    print(f"\n[audit] échantillon de {len(ech)} lignes ({100 * len(ech) / len(df):.0f} %) : "
          f"{SORTIE / 'audit_B_echantillon10pc.csv'}")


if __name__ == "__main__":
    main()
