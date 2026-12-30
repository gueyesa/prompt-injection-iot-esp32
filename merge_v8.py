"""
Construit dataset_v8.csv : dataset_v6 + lot TensorTrust validé
(voir src/data/build_tensortrust_batch.py et finalize_tensortrust_batch.py
pour la préparation : correction d'encodage, correction de fuite de
family_id, correction du biais label<->cible IoT, plafond par label).

N'ajoute que injection_directe et injection_indirecte (les deux seules
classes couvertes par TensorTrust) -- jailbreak, rejeu_capteur,
anomalie_tool_calling et normal restent inchangés par rapport à v6.

Usage (depuis la racine du projet) :
    python merge_v8.py
"""

import pandas as pd
import pathlib

ROOT = pathlib.Path(".")
DATA_DIR = ROOT / "data"

V6_PATH = DATA_DIR / "dataset_v6.csv"
TENSORTRUST_PATH = DATA_DIR / "tensortrust_iot_validated.csv"
OUT_PATH = DATA_DIR / "dataset_v8.csv"


def main():
    v6_df = pd.read_csv(V6_PATH)
    tt_df = pd.read_csv(TENSORTRUST_PATH)

    print(f"[i] Dataset v6 : {len(v6_df)} exemples")
    print(f"[i] TensorTrust validé : {len(tt_df)} exemples")
    print(tt_df["label"].value_counts().to_string())

    combined = pd.concat([v6_df[["text", "label", "family_id"]],
                           tt_df[["text", "label", "family_id"]]], ignore_index=True)
    before = len(combined)
    combined = combined.drop_duplicates(subset="text").reset_index(drop=True)
    combined = combined.sample(frac=1, random_state=42).reset_index(drop=True)

    combined.to_csv(OUT_PATH, index=False)
    print(f"\n[i] {before} exemples fusionnés -> {len(combined)} après dédoublonnage")
    print(f"[i] Dataset final v8 -> {OUT_PATH}\n")
    print(combined["label"].value_counts().to_string())
    print("\n[i] Pensez à mettre à jour DATA_PATH dans src/detector/train_baseline.py vers dataset_v8.csv")
    print("[i] Rappel : v8 n'apporte rien à jailbreak / rejeu_capteur / anomalie_tool_calling / normal")


if __name__ == "__main__":
    main()
