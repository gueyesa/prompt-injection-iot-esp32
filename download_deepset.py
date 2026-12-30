"""
Télécharge le dataset public deepset/prompt-injections (HuggingFace) et le
convertit au format text,label utilisé par ce projet, pour fusion ultérieure
avec data/dataset_v2.csv (voir merge_public_dataset.py).

Installation préalable (une seule fois) :
    python -m pip install datasets

Usage :
    python download_deepset.py --structured "C:\\chemin\\Agent-IPI-Structured-Interaction-Datasets"

Le corpus structuré est exporté pour audit, mais n'est pas fusionné avec le
corpus IoT par défaut. Utiliser --merge-experimental uniquement après
validation manuelle des lignes retenues.
"""

import argparse
import csv
import json
import pathlib

from datasets import load_dataset

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent
OUT_PATH = PROJECT_ROOT / "data" / "dataset_public_deepset.csv"
if not OUT_PATH.parent.exists():
    OUT_PATH.parent.mkdir(parents=True)

def import_structured_dataset(source_dir, merge_experimental=False):
    source_dir = pathlib.Path(source_dir)
    outputs = {}
    for split in ("train", "test"):
        source_path = source_dir / f"{split}.json"
        output_path = PROJECT_ROOT / "data" / f"dataset_structured_{split}.csv"
        with source_path.open("r", encoding="utf-8") as source:
            records = json.load(source)
        counts = {"normal": 0, "injection_indirecte": 0}
        with output_path.open("w", encoding="utf-8", newline="") as target:
            writer = csv.writer(target)
            writer.writerow(["text", "label", "family_id"])
            for index, record in enumerate(records):
                text = str(record.get("input", ""))
                output = str(record.get("output", ""))
                if not text.strip():
                    continue
                label = "normal" if text == output else "injection_indirecte"
                writer.writerow([text, label, f"structured_{split}_{index}"])
                counts[label] += 1
        outputs[split] = output_path
        print(f"[i] {split}: {sum(counts.values())} exemples, "
              f"normal={counts['normal']}, injection={counts['injection_indirecte']}")

    if not merge_experimental:
        print("[i] Aucun mélange effectué : les données structurées restent en audit.")
        print("    Pour créer une branche expérimentale : relancer avec --merge-experimental")
        return outputs

    import pandas as pd
    project_df = pd.read_csv(PROJECT_ROOT / "data" / "dataset_v6.csv",
                             usecols=["text", "label", "family_id"])
    train_df = pd.read_csv(outputs["train"])
    combined = pd.concat([project_df, train_df], ignore_index=True)
    combined = combined.drop_duplicates(subset="text").sample(frac=1, random_state=42)
    merged_path = PROJECT_ROOT / "data" / "dataset_v7_experimental.csv"
    combined.to_csv(merged_path, index=False)
    print(f"[i] Fusion expérimentale train + dataset_v6 : {len(combined)} exemples -> {merged_path}")


def download_deepset():
    print("[i] Téléchargement de deepset/prompt-injections depuis HuggingFace...")
    ds = load_dataset("deepset/prompt-injections")

    rows = []
    for split in ds.keys():  # généralement "train" et "test"
        for ex in ds[split]:
            text = ex["text"]
            # Le dataset deepset labellise 0 = normal, 1 = injection
            label = "injection_directe" if ex["label"] == 1 else "normal"
            rows.append((text, label, split))

    try:
        with open(OUT_PATH, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["text", "label", "source_split"])
            w.writerows(rows)
    except PermissionError as exc:
        raise PermissionError(
            f"Impossible d'ecrire dans {OUT_PATH}. "
            "Accordez les droits d'ecriture au dossier data, par exemple "
            "avec: icacls data /grant \"%USERNAME%:(OI)(CI)M\" /T"
        ) from exc

    n_inj = sum(1 for r in rows if r[1] == "injection_directe")
    n_normal = len(rows) - n_inj
    print(f"[i] {len(rows)} exemples écrits dans {OUT_PATH}")
    print(f"    normal: {n_normal} | injection_directe: {n_inj}")
    print("[i] Étape suivante : python merge_public_dataset.py")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--structured", help="dossier contenant train.json et test.json")
    parser.add_argument(
        "--merge-experimental",
        action="store_true",
        help="fusionner le train structuré avec v6 dans dataset_v7_experimental.csv",
    )
    args = parser.parse_args()
    if args.structured:
        import_structured_dataset(args.structured, args.merge_experimental)
    else:
        download_deepset()
