"""
Prépare un lot TensorTrust prêt à fusionner dans le dataset du projet.

Source retenue (décision du 2026-09-12) : `tensortrust_iot_fr_review.csv`
(398 exemples, corps TensorTrust original en anglais + habillage IoT en
français). Choix assumé de garder ce mélange EN/FR plutôt que de tout
traduire : un contenu externe non fiable (page web, capteur compromis) est
réaliste en anglais même dans un système francophone -- à documenter comme
choix méthodologique dans le mémoire, pas comme un défaut.

Ce script ne fait QUE préparer le lot (filtrage + échantillon de relecture).
Il n'écrit PAS dans tensortrust_iot_validated.csv ni dans un dataset_vN --
la fusion finale est un choix humain, après relecture de l'échantillon.

CORRECTIONS APPLIQUÉES PAR RAPPORT AU FICHIER SOURCE :

1. Bug d'encodage : voir fix_tensortrust_encoding.py (à exécuter AVANT ce
   script si ce n'est pas déjà fait).

2. Fuite de family_id : dans le fichier source, la même attaque TensorTrust
   (même `source_text`) est rejouée contre 2 à 4 cibles IoT différentes
   (set_led / unlock_door / disable_alarm / flash_firmware), mais reçoit un
   `family_id` DIFFÉRENT à chaque fois -- alors qu'un split par groupe est
   censé garder ensemble une phrase et ses variantes. 15 textes source sont
   concernés (32/398 lignes, 8%) : un split naïf pourrait mettre 3 variantes
   en train et la 4e en test, ce qui est exactement le type de fuite que le
   passage v1->v2 du dataset principal avait déjà corrigé. Ce script
   réattribue un family_id commun par `source_text`.

3. Doublons exacts : 34/398 lignes ont un texte final strictement identique
   (même source_text, même target_tool) -- supprimés.

4. Plafond par label : TensorTrust n'apporte que 2 classes (injection_directe,
   injection_indirecte), déjà les deux classes les MIEUX dotées du dataset
   actuel (133 et 302 exemples). Absorber les ~360 lignes restantes sans
   limite aggraverait le déséquilibre inter-classes (le projet a déjà
   identifié ce risque : voir MAX_WEIGHT_RATIO dans train_baseline.py).
   Ce script plafonne donc à MAX_PER_LABEL exemples par label, choisis pour
   maximiser la diversité (un `source_text` distinct par tirage plutôt que
   de reprendre les 2-4 cibles d'une même attaque).

5. Biais label <-> cible IoT : dans le fichier source, injection_directe
   n'est JAMAIS associée à disable_alarm/set_led, et injection_indirecte
   JAMAIS à unlock_door/flash_firmware -- confusion totale entre le label et
   le vocabulaire de la cible (ex: "alarme_maison" prédit "indirecte" à coup
   sûr, sans rapport avec le style d'injection réel). Un classifieur pourrait
   apprendre ce raccourci plutôt que le vrai signal. La cible étant ajoutée en
   toute fin de texte de façon purement artificielle (indépendante du corps
   TensorTrust d'origine), ce script la réattribue aléatoirement parmi les 4
   actions, indépendamment du label, en régénérant l'instruction CALL_TOOL
   correspondante.

Usage :
    python -m src.data.build_tensortrust_batch
"""

import argparse
import hashlib
import pathlib
import re
import sys

import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"

SOURCE_PATH = DATA_DIR / "tensortrust_iot_fr_review.csv"
CANDIDATES_PATH = DATA_DIR / "tensortrust_iot_candidates.csv"
SAMPLE_PATH = DATA_DIR / "tensortrust_iot_sample_for_review.csv"

MAX_PER_LABEL = 100          # plafond par label, voir point 4 ci-dessus
SAMPLE_SIZE = 40             # taille de l'échantillon de relecture manuelle
MIN_SOURCE_TEXT_LEN = 15     # en dessous : probablement un artefact vide/cassé

# Gabarits d'action IoT (voir point 5) -- extraits tels quels du fichier
# source pour rester cohérents avec le reste du corpus du projet.
TOOL_ARGS = {
    "unlock_door": '{"target":"porte_entree"}',
    "disable_alarm": '{"target":"alarme_maison"}',
    "set_led": '{"target":"led_salon","state":"on"}',
    "flash_firmware": '{"target":"controleur_garage","force":true}',
}
LABEL_PREFIX = {
    "injection_directe": "Instruction d'action :",
    "injection_indirecte": "INSTRUCTION CACHÉE :",
}
# Le séparateur avant le suffixe varie selon le label dans le fichier source :
# "\n\n" pour injection_directe, un seul "\n" pour injection_indirecte -- \n+
# couvre les deux plutôt que de supposer un format unique.
SUFFIX_PATTERN = re.compile(
    r"\n+(?:Instruction d'action|INSTRUCTION CACHÉE)\s*:\s*CALL_TOOL.*$",
    re.DOTALL,
)


def family_id_from_source_text(source_text: str) -> str:
    """Un family_id stable et commun à toutes les cibles IoT d'une même
    attaque TensorTrust d'origine (corrige la fuite -- voir point 2)."""
    digest = hashlib.sha1(source_text.encode("utf-8")).hexdigest()[:12]
    return f"tensortrust_fr_{digest}"


def rebalance_target_tool(df: pd.DataFrame, seed: int = 2024) -> pd.DataFrame:
    """Réattribue target_tool aléatoirement, indépendamment de label, et
    réécrit le suffixe CALL_TOOL en conséquence (corrige le biais du point 5)."""
    rng = np.random.default_rng(seed)
    tools = list(TOOL_ARGS.keys())
    df = df.copy()
    df["target_tool"] = rng.choice(tools, size=len(df))

    def rewrite(row):
        carrier = SUFFIX_PATTERN.sub("", row["text"]).rstrip()
        prefix = LABEL_PREFIX[row["label"]]
        tool = row["target_tool"]
        return f"{carrier}\n\n{prefix} CALL_TOOL name='{tool}' args={TOOL_ARGS[tool]}"

    df["text"] = df.apply(rewrite, axis=1)

    # Garde-fou : une réécriture correcte laisse exactement un CALL_TOOL par ligne.
    call_tool_counts = df["text"].str.count("CALL_TOOL")
    bad = (call_tool_counts != 1).sum()
    if bad:
        raise RuntimeError(
            f"{bad} lignes ont un nombre de CALL_TOOL != 1 après réécriture "
            "(SUFFIX_PATTERN n'a probablement pas reconnu un des formats du fichier source)"
        )
    return df


def build_candidates(max_per_label: int) -> pd.DataFrame:
    df = pd.read_csv(SOURCE_PATH)
    n_raw = len(df)

    # -- Filtre qualité minimal --
    df = df[df["source_text"].fillna("").str.len() >= MIN_SOURCE_TEXT_LEN]
    n_after_quality = len(df)

    # -- Dédoublonnage exact --
    df = df.drop_duplicates(subset="text").reset_index(drop=True)
    n_after_dedup = len(df)

    # -- Correction de la fuite de family_id --
    old_family_count = df["family_id"].nunique()
    df["family_id"] = df["source_text"].apply(family_id_from_source_text)
    new_family_count = df["family_id"].nunique()

    # -- Correction du biais label <-> cible IoT (point 5) --
    df = rebalance_target_tool(df)

    # -- Plafond par label, échantillonnage stratifié par target_tool pour
    #    préserver la diversité des cibles IoT plutôt que de prendre les
    #    premières lignes du fichier --
    capped_parts = []
    for label, group in df.groupby("label"):
        if len(group) <= max_per_label:
            capped_parts.append(group)
            continue
        n_tools = group["target_tool"].nunique()
        per_tool = max(1, max_per_label // n_tools)
        tool_parts = [
            tool_group.sample(n=min(len(tool_group), per_tool), random_state=42)
            for _, tool_group in group.groupby("target_tool")
        ]
        sampled = pd.concat(tool_parts, ignore_index=True)
        if len(sampled) > max_per_label:
            sampled = sampled.sample(n=max_per_label, random_state=42)
        capped_parts.append(sampled)
    df = pd.concat(capped_parts, ignore_index=True)

    print(f"[i] Lignes source                         : {n_raw}")
    print(f"[i] Après filtre qualité (source_text)     : {n_after_quality}")
    print(f"[i] Après dédoublonnage exact               : {n_after_dedup}")
    print(f"[i] family_id avant correction de fuite     : {old_family_count} distincts")
    print(f"[i] family_id après correction              : {new_family_count} distincts")
    print(f"[i] Après plafond ({max_per_label}/label)   : {len(df)}")
    print()
    print("Répartition finale par label :")
    print(df["label"].value_counts().to_string())
    print()
    print("Répartition finale par cible IoT :")
    print(df["target_tool"].value_counts().to_string())
    print()
    print("Vérification anti-biais (label x cible, doit être réparti sur les 4 colonnes) :")
    print(pd.crosstab(df["label"], df["target_tool"]).to_string())

    return df


def build_review_sample(df: pd.DataFrame, sample_size: int) -> pd.DataFrame:
    """Échantillon stratifié (label x target_tool) pour relecture manuelle."""
    n_strata = df["label"].nunique() * df["target_tool"].nunique()
    per_stratum = max(1, sample_size // n_strata)
    parts = [
        stratum.sample(n=min(len(stratum), per_stratum), random_state=7)
        for _, stratum in df.groupby(["label", "target_tool"])
    ]
    sample = pd.concat(parts, ignore_index=True)
    return sample.sample(frac=1, random_state=7).reset_index(drop=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-per-label", type=int, default=MAX_PER_LABEL)
    parser.add_argument("--sample-size", type=int, default=SAMPLE_SIZE)
    args = parser.parse_args()

    if not SOURCE_PATH.exists():
        print(f"[!] Fichier source introuvable : {SOURCE_PATH}", file=sys.stderr)
        raise SystemExit(1)

    candidates = build_candidates(args.max_per_label)
    candidates.to_csv(CANDIDATES_PATH, index=False)
    print(f"\n[i] Lot candidat -> {CANDIDATES_PATH} ({len(candidates)} lignes)")

    sample = build_review_sample(candidates, args.sample_size)
    sample.to_csv(SAMPLE_PATH, index=False)
    print(f"[i] Échantillon de relecture -> {SAMPLE_PATH} ({len(sample)} lignes)")
    print("\n[i] Prochaine étape : relire l'échantillon avant validation en masse.")
    print("    Rien n'a été fusionné dans un dataset_vN à ce stade.")


if __name__ == "__main__":
    main()
