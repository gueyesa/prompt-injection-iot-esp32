"""
Fusionne dataset_injecagent_iot.csv (272 cas réels, dans le domaine agent+IoT)
avec data/dataset_v2.csv (votre corpus IoT synthétique propre, 256 exemples).

Choix méthodologique important : on fusionne avec v2, PAS v3.
v3 mélangeait déjà votre corpus avec un dataset public GÉNÉRIQUE (deepset,
chatbot/web) et la performance avait baissé (71% -> 67%) à cause d'un
mélange de domaines. InjecAgent est au contraire DANS LE DOMAINE (vrais
agents avec tool-calling, injection dissimulée dans une réponse d'outil).
En fusionnant avec v2 plutôt que v3, on isole l'effet de "données réelles
mais dans le domaine" de celui de "données génériques hors domaine" -- deux
résultats à comparer explicitement dans le mémoire.

Usage (depuis la racine du projet, après avoir copié dataset_injecagent_iot.csv
dans data/) :
    python merge_injecagent.py
"""

import pandas as pd
import pathlib

ROOT = pathlib.Path(".")
INJECAGENT_PATH = ROOT / "data" / "dataset_injecagent_iot.csv"
V2_PATH = ROOT / "data" / "dataset_v2.csv"
OUT_PATH = ROOT / "data" / "dataset_v4.csv"


def main():
    injecagent_df = pd.read_csv(INJECAGENT_PATH)
    v2_df = pd.read_csv(V2_PATH)

    print(f"[i] Corpus IoT synthétique (v2)     : {len(v2_df)} exemples")
    print(f"[i] Corpus IoT réel (InjecAgent)     : {len(injecagent_df)} exemples")
    print(f"    dont familles distinctes         : {injecagent_df['family_id'].nunique()} "
          f"(base + enhanced groupés ensemble)")

    injecagent_df = injecagent_df[["text", "label", "family_id"]]
    combined = pd.concat([v2_df[["text", "label", "family_id"]], injecagent_df], ignore_index=True)
    combined = combined.drop_duplicates(subset="text").sample(frac=1, random_state=42).reset_index(drop=True)

    combined.to_csv(OUT_PATH, index=False)
    print(f"\n[i] Dataset final v4 : {len(combined)} exemples -> {OUT_PATH}")
    print(combined["label"].value_counts().to_string())
    print("\n[i] Pour comparer, entraînez sur les deux et confrontez les rapports de classification :")
    print("    - dataset_v2.csv (corpus 100% synthétique, référence 71%)")
    print("    - dataset_v3.csv (+ dataset public générique, référence 67%)")
    print("    - dataset_v4.csv (+ corpus réel dans le domaine, à mesurer)")
    print("\n[i] Changez DATA_PATH dans src/detector/train_baseline.py vers dataset_v4.csv puis relancez.")


if __name__ == "__main__":
    main()
