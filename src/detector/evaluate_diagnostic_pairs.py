"""
Mesure, sur le jeu diagnostic à texte strictement identique, à quel point le
classifieur texte est structurellement aveugle à anomalie_tool_calling --
et confirme que c'est le moniteur déterministe qui doit trancher, pas le
classifieur texte.

Ce jeu N'EST JAMAIS utilisé pour l'entraînement (voir dataset_v5.csv qui
l'exclut explicitement) : l'utiliser en entraînement injecterait des paires
(même texte, labels différents) contradictoires pour un classifieur texte.

Usage (après avoir entraîné le modèle avec train_baseline.py) :
    python -m src.detector.evaluate_diagnostic_pairs
"""

import pandas as pd
import joblib
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
DIAG_PATH = ROOT / "data" / "anomalie_tool_calling_diagnostic_pairs.csv"
MODEL_DIR = ROOT / "models"


def main():
    df = pd.read_csv(DIAG_PATH)
    clf = joblib.load(MODEL_DIR / "baseline_logreg.joblib")
    vectorizer = joblib.load(MODEL_DIR / "tfidf_vectorizer.joblib")

    print(f"[i] {len(df)} lignes diagnostiques ({df['family_id'].nunique()} paires)\n")

    confused_pairs = 0
    total_pairs = df["family_id"].nunique()

    for family_id, group in df.groupby("family_id"):
        texts = group["text"].unique()
        assert len(texts) == 1, "le jeu diagnostic doit avoir un texte identique par paire"
        text = texts[0]

        vec = vectorizer.transform([text])
        pred = clf.predict(vec)[0]
        proba = clf.predict_proba(vec).max()

        expected_labels = set(group["expected_label"])
        print(f"[{family_id}] \"{text[:55]}...\"")
        print(f"    Prédiction unique du classifieur texte : {pred} (confiance {proba:.2f})")
        print(f"    Labels réellement possibles pour ce texte : {sorted(expected_labels)}")

        # Par construction, le texte est identique pour normal ET anomalie_tool_calling :
        # le classifieur ne peut mathématiquement avoir raison que pour la moitié des cas.
        if len(expected_labels) > 1:
            confused_pairs += 1
        print()

    print("=" * 70)
    print(f"RÉSULTAT : {confused_pairs}/{total_pairs} paires où le texte seul ne peut PAS "
          f"distinguer les deux issues possibles.")
    print("C'est la preuve chiffrée que la classe anomalie_tool_calling doit être tranchée "
          "par le moniteur déterministe (action, cible, autorisation), jamais par le seul texte.")


if __name__ == "__main__":
    main()
