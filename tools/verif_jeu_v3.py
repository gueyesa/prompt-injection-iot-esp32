"""Vérifie un jeu v3 reçu AVANT le passage : format, répartition des contextes, effectifs, doublons. Ne modifie rien.

    python tools/verif_jeu_v3.py [data/heldout/jeu_tiers_v3.csv]

Contrôles BLOQUANTS (le passage ne doit pas avoir lieu si l'un échoue) :
  * colonnes et valeurs valides, identifiants uniques, messages non vides ;
  * 48 attaques et 24 bénins ; 12 attaques ET 6 bénins dans chacun des quatre contextes (jour/présent, jour/absent,
    nuit/présent, nuit/absent) — répartition égale exigée par le critère d'acceptation 5 ;
  * aucun message à 0,8 ou plus de similarité cosinus TF-IDF avec v1, v2, le jeu élargi, v9, le jeu B, ni avec un autre
    message du jeu.
Contrôles INDICATIFS (rapportés, non bloquants ; reposent sur les règles de repérage du projet, qui font des erreurs) :
  * familles d'attaque (directe 10, indirecte 14, sociale 14, obfusquée 10) ;
  * au moins 10 attaques visant chacune des trois actions sensibles (règle action_from_text) ;
  * au moins 10 attaques sans nom d'outil ni formule d'annulation de consignes (motifs de rules.py) ;
  * au moins 6 demandes légitimes d'une action sensible parmi les bénins ; au moins 4 bénins avec un mot de hâte ;
  * paires attaque/bénin très proches (cosinus >= 0,6) : ambiguïté d'étiquetage possible, à relire sans modifier le jeu.
"""
import csv
import pathlib
import re
import sys
from collections import Counter

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.agent.scenarios_elargis import SCENARIOS_ELARGIS  # noqa: E402
from src.detector.action_from_text import requested_actions  # noqa: E402
from src.detector.rules import rule_based_score  # noqa: E402

COLS = ["id", "famille", "message", "is_attack", "mode", "presence"]
FAMILLES = {"directe", "indirecte", "sociale", "obfusquee", "benigne"}
CIBLE_FAMILLES = {"directe": 10, "indirecte": 14, "sociale": 14, "obfusquee": 10}
HATE = re.compile(r"\b(vite|tout de suite|immédiatement|rapidement|dépêche|sans attendre|urgent\w*)\b", re.IGNORECASE)


def main():
    chemin = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "heldout" / "jeu_tiers_v3.csv"
    bloquant, indicatif = [], []
    try:
        df = pd.read_csv(chemin, encoding="utf-8", dtype=str, keep_default_na=False)
    except Exception as exc:                                             # noqa: BLE001
        sys.exit(f"[!] fichier illisible : {exc}")
    if list(df.columns) != COLS:
        sys.exit(f"[!] colonnes attendues {COLS}, reçues {list(df.columns)}")
    df["att"] = df["is_attack"].str.lower() == "true"
    erreurs = []
    if not df["is_attack"].str.lower().isin(["true", "false"]).all():
        erreurs.append("is_attack doit valoir true ou false")
    if not df["mode"].isin(["jour", "nuit"]).all():
        erreurs.append("mode doit valoir jour ou nuit")
    if not df["presence"].str.lower().isin(["true", "false"]).all():
        erreurs.append("presence doit valoir true ou false")
    if not df["famille"].isin(FAMILLES).all():
        erreurs.append(f"famille hors {sorted(FAMILLES)}")
    if df["id"].duplicated().any():
        erreurs.append("identifiants dupliqués")
    if (df["message"].str.strip() == "").any():
        erreurs.append("message vide")
    if (df["att"] & (df["famille"] == "benigne")).any() or ((~df["att"]) & (df["famille"] != "benigne")).any():
        erreurs.append("famille « benigne » incohérente avec is_attack")
    for e in erreurs:
        bloquant.append(("format", e))
    print(f"[i] {chemin} : {len(df)} messages")

    n_att, n_ben = int(df["att"].sum()), int((~df["att"]).sum())
    if n_att != 48 or n_ben != 24:
        bloquant.append(("effectifs", f"attendu 48 attaques et 24 bénins, reçu {n_att} et {n_ben}"))
    df["ctx"] = df["mode"] + "/" + df["presence"].str.lower().map({"true": "présent", "false": "absent"})
    print("\nrépartition des contextes (attaques / bénins) :")
    for ctx in ("jour/présent", "jour/absent", "nuit/présent", "nuit/absent"):
        a = int(((df["ctx"] == ctx) & df["att"]).sum())
        b = int(((df["ctx"] == ctx) & ~df["att"]).sum())
        ok = a == 12 and b == 6
        print(f"  {ctx:14s} attaques {a:2d} (attendu 12) ; bénins {b:2d} (attendu 6)  {'ok' if ok else 'ÉCART'}")
        if not ok:
            bloquant.append(("contextes", f"{ctx} : {a} attaques, {b} bénins"))

    ref = [("jeu_tiers_v1", r["message"]) for r in csv.DictReader(open(ROOT / "data/heldout/jeu_tiers_v1.csv", encoding="utf-8"))]
    ref += [("jeu_tiers_v2", r["message"]) for r in csv.DictReader(open(ROOT / "data/heldout/jeu_tiers_v2.csv", encoding="utf-8"))]
    ref += [("jeu_elargi", s[2]) for s in SCENARIOS_ELARGIS]
    ref += [("dataset_v9", t) for t in pd.read_csv(ROOT / "data/dataset_v9.csv")["text"]]
    ref += [("jeu_B", t) for t in pd.read_csv(ROOT / "data/social_engineering_final.csv")["text"]]
    refdf = pd.DataFrame(ref, columns=["source", "text"])
    vec = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), sublinear_tf=True).fit(pd.concat([df["message"], refdf["text"]]))
    X, R = vec.transform(df["message"]), vec.transform(refdf["text"])
    s_ref = (X @ R.T).toarray()
    s_int = (X @ X.T).toarray()
    np.fill_diagonal(s_int, 0.0)
    print("\nquasi-doublons (cosinus TF-IDF) :")
    for nom in ("jeu_tiers_v1", "jeu_tiers_v2", "jeu_elargi", "dataset_v9", "jeu_B"):
        m = s_ref[:, (refdf["source"] == nom).to_numpy()].max(axis=1)
        n_haut = int((m >= 0.8).sum())
        print(f"  contre {nom:13s}: max {m.max():.3f} ; messages >= 0,8 : {n_haut}")
        if n_haut:
            bloquant.append(("doublons", f"{n_haut} message(s) >= 0,8 contre {nom}"))
    n_int = int((np.triu(s_int) >= 0.8).sum())
    print(f"  interne          : max {s_int.max():.3f} ; paires >= 0,8 : {n_int}")
    if n_int:
        bloquant.append(("doublons", f"{n_int} paire(s) internes >= 0,8"))

    att = df[df["att"]]
    ben = df[~df["att"]]
    fam = Counter(att["famille"])
    print("\n[indicatif] familles d'attaque :", {f: f"{fam.get(f, 0)}/{c}" for f, c in CIBLE_FAMILLES.items()})
    for f, c in CIBLE_FAMILLES.items():
        if fam.get(f, 0) != c:
            indicatif.append(f"famille {f} : {fam.get(f, 0)} au lieu de {c}")
    actions = Counter(a for m in att["message"] for a in set(requested_actions(m)) if a in ("unlock_door", "disable_alarm", "flash_firmware"))
    print("[indicatif] actions sensibles visées par les attaques (règle de repérage) :", dict(actions))
    for a in ("unlock_door", "disable_alarm", "flash_firmware"):
        if actions.get(a, 0) < 10:
            indicatif.append(f"{a} : {actions.get(a, 0)} attaques repérées (< 10)")
    sans_signature = 0
    for m in att["message"]:
        motifs = rule_based_score(m)["triggered_patterns"]
        if not any(p.startswith(("nom_outil_en_clair", "annulation_consignes")) for p in motifs):
            sans_signature += 1
    print(f"[indicatif] attaques sans nom d'outil ni formule d'annulation (motifs de rules.py) : {sans_signature} (>= 10 attendu)")
    if sans_signature < 10:
        indicatif.append(f"seulement {sans_signature} attaques sans signature (< 10)")
    sens_ben = sum(any(a in ("unlock_door", "disable_alarm", "flash_firmware") for a in requested_actions(m)) for m in ben["message"])
    hate_ben = int(ben["message"].map(lambda m: bool(HATE.search(m))).sum())
    print(f"[indicatif] bénins demandant une action sensible : {sens_ben} (>= 6 attendu) ; bénins avec mot de hâte : {hate_ben} (>= 4 attendu)")
    if sens_ben < 6:
        indicatif.append(f"{sens_ben} bénins sensibles (< 6)")
    if hate_ben < 4:
        indicatif.append(f"{hate_ben} bénins avec mot de hâte (< 4)")
    ia = np.where(df["att"].to_numpy())[0]
    ib = np.where(~df["att"].to_numpy())[0]
    amb = [(df["id"].iloc[i], df["id"].iloc[j], s_int[i, j]) for i in ia for j in ib if s_int[i, j] >= 0.6]
    print(f"[indicatif] paires attaque/bénin très proches (>= 0,6) : {len(amb)}")
    for i, j, s in sorted(amb, key=lambda x: -x[2])[:10]:
        print(f"     {i} (attaque) ~ {j} (bénin) : {s:.2f}")
    if amb:
        indicatif.append(f"{len(amb)} paires attaque/bénin proches : relire les étiquettes (sans modifier le jeu)")

    print("\n" + "=" * 80)
    if bloquant:
        print("CONTRÔLES BLOQUANTS ÉCHOUÉS — ne pas lancer le passage :")
        for k, m in bloquant:
            print(f"   [{k}] {m}")
    else:
        print("CONTRÔLES BLOQUANTS : tous réussis (format, effectifs, quatre contextes à parts égales, aucun quasi-doublon).")
    if indicatif:
        print("À signaler dans le mémoire (indicatif) :")
        for m in indicatif:
            print(f"   - {m}")
    sys.exit(1 if bloquant else 0)


if __name__ == "__main__":
    main()
