"""
Construit dataset_v6.csv : dataset_v5 + instructions "normal" de HomeBench
traduites en français (voir translate_homebench.py).

Usage (depuis la racine du projet, après avoir généré homebench_normal_fr.csv) :
    python merge_v6.py
"""

import pandas as pd
import pathlib

ROOT = pathlib.Path(".")
DATA_DIR = ROOT / "data"

V5_PATH = DATA_DIR / "dataset_v5.csv"
HOMEBENCH_PATH = DATA_DIR / "homebench_normal_fr.csv"
OUT_PATH = DATA_DIR / "dataset_v6.csv"


def main():
    v5_df = pd.read_csv(V5_PATH)
    hb_df = pd.read_csv(HOMEBENCH_PATH)

    print(f"[i] Dataset v5 : {len(v5_df)} exemples")
    print(f"[i] HomeBench traduit (normal) : {len(hb_df)} exemples")

    combined = pd.concat([v5_df[["text", "label", "family_id"]],
                           hb_df[["text", "label", "family_id"]]], ignore_index=True)
    before = len(combined)
    combined = combined.drop_duplicates(subset="text").reset_index(drop=True)
    combined = combined.sample(frac=1, random_state=42).reset_index(drop=True)

    combined.to_csv(OUT_PATH, index=False)
    print(f"\n[i] {before} exemples fusionnés -> {len(combined)} après dédoublonnage")
    print(f"[i] Dataset final v6 -> {OUT_PATH}\n")
    print(combined["label"].value_counts().to_string())
    print("\n[i] Pensez à mettre à jour DATA_PATH dans src/detector/train_baseline.py vers dataset_v6.csv")


if __name__ == "__main__":
    main()
