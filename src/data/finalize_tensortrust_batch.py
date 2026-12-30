"""
Valide le lot TensorTrust préparé par build_tensortrust_batch.py après
relecture (automatique + échantillon manuel, cf. data/tensortrust_iot_sample_for_review.csv).

Ajoute les lignes de tensortrust_iot_candidates.csv à tensortrust_iot_validated.csv
(sans écraser la ligne déjà validée précédemment) et marque leur review_status.

Usage :
    python -m src.data.finalize_tensortrust_batch
"""

import pathlib
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"

CANDIDATES_PATH = DATA_DIR / "tensortrust_iot_candidates.csv"
VALIDATED_PATH = DATA_DIR / "tensortrust_iot_validated.csv"
BATCH_LABEL = "validated_batch_v1_2026-09-12"


def main():
    candidates = pd.read_csv(CANDIDATES_PATH)
    candidates["review_status"] = BATCH_LABEL

    if VALIDATED_PATH.exists():
        existing = pd.read_csv(VALIDATED_PATH)
        overlap = set(existing["family_id"]) & set(candidates["family_id"])
        if overlap:
            print(f"[!] {len(overlap)} family_id déjà présents dans le fichier validé, ignorés")
            candidates = candidates[~candidates["family_id"].isin(overlap)]
        combined = pd.concat([existing, candidates], ignore_index=True)
    else:
        combined = candidates

    combined.to_csv(VALIDATED_PATH, index=False)
    print(f"[i] {len(candidates)} nouvelles lignes validées ajoutées")
    print(f"[i] Total dans {VALIDATED_PATH.name} : {len(combined)} lignes")
    print(combined["label"].value_counts().to_string())


if __name__ == "__main__":
    main()
