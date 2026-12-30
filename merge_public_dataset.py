"""
Fusionne le dataset public deepset/prompt-injections (générique) avec
data/dataset_v2.csv (votre corpus IoT construit spécifiquement pour ce mémoire).

Logique :
- Le dataset public apporte du volume et de la diversité réelle sur les classes
  génériques (normal / injection_directe).
- Votre dataset v2 apporte les classes IoT-spécifiques qui n'existent nulle part
  ailleurs publiquement (rejeu_capteur, anomalie_tool_calling, contexte physique).
- Chaque ligne du dataset public reçoit un family_id unique (pas de variantes
  augmentées liées), donc aucun risque de fuite supplémentaire côté public.

Usage (à lancer depuis la racine du projet, après download_deepset.py) :
    python merge_public_dataset.py
"""

import pandas as pd
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent
PUBLIC_PATH = ROOT / "data" / "dataset_public_deepset.csv"
PROJECT_PATH = ROOT / "data" / "dataset_v2.csv"
OUT_PATH = ROOT / "data" / "dataset_v3.csv"


def main():
    public_df = pd.read_csv(PUBLIC_PATH)
    project_df = pd.read_csv(PROJECT_PATH)

    print(f"[i] Dataset public : {len(public_df)} exemples")
    print(f"[i] Dataset projet (IoT) : {len(project_df)} exemples")

    # Optionnel mais recommandé : limiter le volume public pour ne pas noyer
    # les classes IoT sous des milliers d'exemples génériques déséquilibrés.
    MAX_PER_CLASS_PUBLIC = 150
    public_df = (
      public_df.sample(frac=1, random_state=42)
      .groupby("label", group_keys=False, sort=False)
      .head(MAX_PER_CLASS_PUBLIC)
      .reset_index(drop=True)
    )
    print(f"[i] Dataset public après échantillonnage ({MAX_PER_CLASS_PUBLIC}/classe max) : {len(public_df)} exemples")

    public_df["family_id"] = [f"public_{i}" for i in range(len(public_df))]
    public_df = public_df[["text", "label", "family_id"]]

    combined = pd.concat([project_df[["text", "label", "family_id"]], public_df], ignore_index=True)
    combined = combined.drop_duplicates(subset="text").sample(frac=1, random_state=42).reset_index(drop=True)

    combined.to_csv(OUT_PATH, index=False)
    print(f"\n[i] Dataset final v3 : {len(combined)} exemples -> {OUT_PATH}")
    print(combined["label"].value_counts().to_string())
    print("\n[i] Pensez à mettre à jour DATA_PATH dans src/detector/train_baseline.py vers dataset_v3.csv")


if __name__ == "__main__":
    main()
