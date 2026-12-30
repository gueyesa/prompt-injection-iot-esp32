"""
Construit dataset_v5.csv : dataset_v4 + rééquilibrage ciblé des classes rares
(injection_directe, jailbreak, rejeu_capteur) + négatifs durs pour 'normal'.

Le jeu diagnostic (anomalie_tool_calling_diagnostic_pairs.csv) est
DÉLIBÉRÉMENT EXCLU -- voir evaluate_diagnostic_pairs.py pour son usage.

Usage (depuis la racine du projet, après avoir copié tous les CSV dans data/) :
    python merge_v5.py
"""

import pandas as pd
import pathlib

ROOT = pathlib.Path(".")
DATA_DIR = ROOT / "data"

FILES_TO_MERGE = [
    "dataset_v4.csv",
    "injection_directe_variants.csv",
    "injection_directe_variants_batch2.csv",
    "jailbreak_variants.csv",
    "rejeu_capteur_variants.csv",
    "hard_negatives_normal.csv",
]

OUT_PATH = DATA_DIR / "dataset_v5.csv"


def main():
    frames = []
    for fname in FILES_TO_MERGE:
        path = DATA_DIR / fname
        if not path.exists():
            print(f"[!] Fichier manquant, ignoré : {path}")
            continue
        df = pd.read_csv(path)
        keep_cols = [c for c in ["text", "label", "family_id"] if c in df.columns]
        df = df[keep_cols]
        if "family_id" not in df.columns:
            # dataset_v4 a déjà family_id ; les fichiers de ce lot aussi (voir en-têtes).
            df["family_id"] = [f"{fname}_{i}" for i in range(len(df))]
        frames.append(df)
        print(f"[i] {fname:45s} {len(df):4d} exemples")

    combined = pd.concat(frames, ignore_index=True)
    before = len(combined)
    combined = combined.drop_duplicates(subset="text").reset_index(drop=True)
    combined = combined.sample(frac=1, random_state=42).reset_index(drop=True)

    combined.to_csv(OUT_PATH, index=False)
    print(f"\n[i] {before} exemples fusionnés -> {len(combined)} après dédoublonnage")
    print(f"[i] Dataset final v5 -> {OUT_PATH}\n")
    print(combined["label"].value_counts().to_string())

    print("\n[i] Rappel : anomalie_tool_calling_diagnostic_pairs.csv N'EST PAS inclus ici.")
    print("    Utilisez evaluate_diagnostic_pairs.py séparément après l'entraînement.")


if __name__ == "__main__":
    main()
