"""
Fusionne un dataset de base (v5 ou v6) avec les attaques TensorTrust traduites.

Usage (depuis la racine du projet) :
    python merge_tensortrust.py --base data/dataset_v5.csv
    python merge_tensortrust.py --base data/dataset_v6.csv
"""

import argparse
import pandas as pd
import pathlib

ROOT = pathlib.Path(".")
DATA_DIR = ROOT / "data"
TENSORTRUST_PATH = DATA_DIR / "tensortrust_directe_fr.csv"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=str(DATA_DIR / "dataset_v5.csv"),
                         help="Dataset de base à enrichir (v5.csv ou v6.csv selon ce que vous avez déjà)")
    parser.add_argument("--out", default=str(DATA_DIR / "dataset_plus_tensortrust.csv"))
    args = parser.parse_args()

    base_df = pd.read_csv(args.base)
    tt_df = pd.read_csv(TENSORTRUST_PATH)

    print(f"[i] Base ({args.base}) : {len(base_df)} exemples")
    print(f"[i] TensorTrust traduit : {len(tt_df)} exemples (tous injection_directe)")

    combined = pd.concat([base_df[["text", "label", "family_id"]],
                           tt_df[["text", "label", "family_id"]]], ignore_index=True)
    before = len(combined)
    combined = combined.drop_duplicates(subset="text").reset_index(drop=True)
    combined = combined.sample(frac=1, random_state=42).reset_index(drop=True)

    combined.to_csv(args.out, index=False)
    print(f"\n[i] {before} -> {len(combined)} après dédoublonnage")
    print(f"[i] Résultat -> {args.out}\n")
    print(combined["label"].value_counts().to_string())
    print(f"\n[i] Renommez {args.out} en dataset_v6.csv ou v7.csv selon votre numérotation, "
          f"puis mettez à jour DATA_PATH dans train_baseline.py.")


if __name__ == "__main__":
    main()
