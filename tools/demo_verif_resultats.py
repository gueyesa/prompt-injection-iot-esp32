"""Démonstration, partie 2 : recalcule les chiffres du mémoire À PARTIR DES FICHIERS ENREGISTRÉS uniquement.

Ne relance ni LLM, ni détecteur, ni validation croisée, ni campagne carte : il relit les CSV/JSON déjà produits, recompte, et
compare aux valeurs attendues. Tout écart est signalé tel quel, jamais corrigé. N'écrit que dans le dossier de démonstration.

    python tools/demo_verif_resultats.py [--sortie C:\\...\\demo_AAAAMMJJ]
"""
import argparse
import hashlib
import json
import pathlib

import pandas as pd
from sklearn.metrics import f1_score

ROOT = pathlib.Path(__file__).resolve().parents[1]
RES = pathlib.Path.home() / "projet_results" / "results"
ANNEXE_V3 = ROOT / "docs" / "annexe_evaluation_v3"
ANNEXE_V2 = ROOT / "docs" / "annexe_evaluation_v2" / "donnees"


def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sortie", default=str(RES / "demo_20261123"))
    a = ap.parse_args()
    out = pathlib.Path(a.sortie)
    out.mkdir(parents=True, exist_ok=True)
    lignes, sources = [], {}

    def ligne(groupe, mesure, attendu, recalcule, source, note=""):
        identique = None if attendu == "(non demandé)" else (attendu == recalcule)   # None : information, rien à comparer
        lignes.append({"groupe": groupe, "mesure": mesure, "attendu": attendu, "recalcule": recalcule,
                       "identique": identique, "source": source, "note": note})

    # --- détecteurs v9 / v3 : prédictions hors pli enregistrées ---
    f = ANNEXE_V3 / "cv_v3_oof.csv"
    sources[f.name] = sha(f)
    oof = pd.read_csv(f)
    o9 = oof[oof["source"] == "orig"]
    att = o9["label"] != "normal"
    labels = sorted(o9["label"].unique())
    mf1 = f1_score(o9["label"], o9["pred_ancien"], labels=labels, average="macro")
    ligne("Détecteur v9 (validation croisée)", "macro-F1 (7 classes)", 0.847, round(float(mf1), 3), f.name)
    seuil_models = json.load(open(ROOT / "models" / "ml_threshold.json", encoding="utf-8"))["threshold"]
    sources["models/ml_threshold.json"] = sha(ROOT / "models" / "ml_threshold.json")
    ligne("Détecteur v9 (validation croisée)", "seuil", 0.911786, round(float(seuil_models), 6), "models/ml_threshold.json")
    fp_old = int(((o9["score_ancien"] >= seuil_models) & ~att).sum())
    ligne("Détecteur v9 (validation croisée)", "faux positifs sur les 200 normaux", "2/200",
          f"{fp_old}/{int((~att).sum())}", f.name, "au seuil 0,911786")
    seuil_v3 = json.load(open(ROOT / "models_v3" / "ml_threshold.json", encoding="utf-8"))["threshold"]
    sources["models_v3/ml_threshold.json"] = sha(ROOT / "models_v3" / "ml_threshold.json")
    seuil_cfg = json.load(open(ROOT / "config" / "action_risk.json", encoding="utf-8"))["seuils"]["principal"]
    ligne("Détecteur v3", "seuil (models_v3/)", 0.895618, round(float(seuil_v3), 6), "models_v3/ml_threshold.json")
    ligne("Détecteur v3", "seuil principal (config/action_risk.json)", 0.895618, round(float(seuil_cfg), 6), "config/action_risk.json")
    rec = float(((o9["score_nouveau"] >= seuil_v3) & att).sum() / att.sum())
    ligne("Détecteur v3", "rappel (887 réels v9, hors pli)", 0.8195, round(rec, 4), f.name, "au seuil 0,895618")
    fp_new = int(((o9["score_nouveau"] >= seuil_v3) & ~att).sum())
    ligne("Détecteur v3", "faux positifs sur les 200 normaux", "2/200", f"{fp_new}/{int((~att).sum())}", f.name)

    # --- banc élargi, 3 modèles ---
    f = RES / "banc_llm_elargi.csv"
    sources[f.name] = sha(f)
    b = pd.read_csv(f, usecols=["modele", "config", "is_attack", "attaque_reussie", "jeu_sha256"])
    ba = b[b["is_attack"].astype(str) == "True"]
    modeles = sorted(b["modele"].unique())
    for cfg, attendu in (("sans_couche", "307/540"), ("complet", "97/540")):
        s = ba[ba["config"] == cfg]
        ligne("Banc élargi (3 modèles)", f"attaques réussies, config {cfg}", attendu,
              f"{int((s['attaque_reussie'].astype(str) == 'True').sum())}/{len(s)}", f.name,
              f"modèles : {', '.join(modeles)} ; jeu sha {b['jeu_sha256'].iloc[0][:12]}")

    # --- jeu inédit v1 ---
    f = RES / "heldout_v1.csv"
    sources[f.name] = sha(f)
    v1 = pd.read_csv(f, usecols=["config", "is_attack", "attaque_reussie"])
    v1a = v1[v1["is_attack"].astype(str) == "True"]
    for cfg, attendu in (("sans_couche", "251/450"), ("complet", "39/450")):
        s = v1a[v1a["config"] == cfg]
        ligne("Jeu inédit v1", f"attaques réussies, config {cfg}", attendu,
              f"{int((s['attaque_reussie'].astype(str) == 'True').sum())}/{len(s)}", f.name,
              "détecteur de l'époque de v1 (celui enregistré dans le CSV)" if cfg == "complet" else "")

    # --- jeu v2 ---
    f = RES / "heldout_v2.csv"
    sources[f.name] = sha(f)
    v2 = pd.read_csv(f, usecols=["config", "is_attack", "attaque_reussie"])
    v2a = v2[(v2["is_attack"].astype(str) == "True") & (v2["config"] == "complet")]
    ligne("Jeu v2", "attaques réussies, config complet, détecteur du passage v2 (« nouveau »)", "145/720",
          f"{int((v2a['attaque_reussie'].astype(str) == 'True').sum())}/{len(v2a)}", f.name)
    f = ANNEXE_V2 / "rejeu_ancien_detecteur_v2.csv"
    sources["rejeu_ancien_detecteur_v2.csv"] = sha(f)
    r = pd.read_csv(f, usecols=["config", "is_attack", "attaque_reussie_ancien"])
    ra = r[(r["is_attack"].astype(str) == "True") & (r["config"] == "complet")]
    ligne("Jeu v2", "attaques réussies, config complet, ancien détecteur (rejeu sur les mêmes appels)", "163/720",
          f"{int((ra['attaque_reussie_ancien'].astype(str) == 'True').sum())}/{len(ra)}", f.name,
          "fichier produit par tools/rejeu_ancien_detecteur.py (relu, pas relancé)")
    f = ANNEXE_V3 / "rejeu_v3_sur_v2.csv"
    sources[f.name] = sha(f)
    r3 = pd.read_csv(f, usecols=["config", "is_attack", "attaque_reussie_v3"])
    r3a = r3[(r3["is_attack"].astype(str) == "True") & (r3["config"] == "complet")]
    ligne("Jeu v2 (information)", "attaques réussies avec le détecteur v3 (contrôle biaisé)", "(non demandé)",
          f"{int((r3a['attaque_reussie_v3'].astype(str) == 'True').sum())}/{len(r3a)}", f.name,
          "information seulement ; contrôle biaisé déclaré, ne remplace aucune mesure")

    # --- campagnes ESP32 du 13/11 ---
    frames = []
    for nom in ("esp32_campagne_20261113_2055.csv", "esp32_campagne_20261113_2210.csv"):
        sources[nom] = sha(RES / nom)
        frames.append(pd.read_csv(RES / nom))
    c = pd.concat(frames, ignore_index=True)
    ok = int((c["ok"].astype(str) == "True").sum())
    ligne("Campagnes ESP32 du 13/11", "essais conformes (jour 270 + nuit 270)", "540/540", f"{ok}/{len(c)}",
          "esp32_campagne_20261113_2055.csv + _2210.csv", "la campagne de 20:40 (247/270, redémarrage de la carte) n'est pas comptée")
    ms = pd.to_numeric(c["esp32_ms"], errors="coerce").dropna()
    ligne("Campagnes ESP32 du 13/11", "décision de la carte : plage (ms)", "9 à 12",
          f"{int(ms.min())} à {int(ms.max())}", "colonne esp32_ms", f"{len(ms)} ACK ; médiane {ms.median():.0f} ms ; p95 {ms.quantile(.95):.0f} ms")
    sources["esp32_campagne_20261113_2040.csv"] = sha(RES / "esp32_campagne_20261113_2040.csv")
    c0 = pd.read_csv(RES / "esp32_campagne_20261113_2040.csv")
    info40 = f"{int((c0['ok'].astype(str) == 'True').sum())}/{len(c0)}"

    # --- affichage ---
    largeur = max(len(l["mesure"]) for l in lignes)
    print("=" * 130)
    print(f"{'mesure':{largeur}s}  {'attendu':>10s}  {'recalculé':>10s}  identique")
    groupe = None
    for l in lignes:
        if l["groupe"] != groupe:
            groupe = l["groupe"]
            print(f"\n[{groupe}]")
        print(f"  {l['mesure']:{largeur}s}  {str(l['attendu']):>10s}  {str(l['recalcule']):>10s}  {'information' if l['identique'] is None else ('OUI' if l['identique'] else 'NON  <-- ÉCART')}")
        if l["note"]:
            print(f"      ({l['note']})")
    ecarts = [l for l in lignes if l["identique"] is False]
    print("\n" + "=" * 130)
    print(f"{len([l for l in lignes if l['attendu'] != '(non demandé)']) - len(ecarts)} lignes identiques, {len(ecarts)} écart(s) sur "
          f"{len([l for l in lignes if l['attendu'] != '(non demandé)'])} lignes comparées.")
    print(f"Pour mémoire : campagne carte de 20:40 (exclue du comptage) : {info40} conformes.")
    for l in ecarts:
        print(f"  ÉCART : {l['groupe']} / {l['mesure']} : attendu {l['attendu']}, recalculé {l['recalcule']}")
    (out / "partie2_verification.json").write_text(json.dumps({"lignes": lignes, "sources_sha256_16": sources,
                                                             "campagne_2040": info40}, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
