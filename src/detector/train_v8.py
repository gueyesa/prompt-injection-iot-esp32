"""
Point d'entrée pour entraîner/calibrer/évaluer le baseline sur dataset_v8.csv.

Existe séparément de train_baseline.py car ce dernier est actuellement en
écriture bloquée pour ce compte (propriétaire BUILTIN\\Administrateurs -- voir
la commande icacls donnée dans README.md). Une fois les droits corrigés,
ce script peut être supprimé et DATA_PATH mis à jour directement dans
train_baseline.py.

Usage :
    python -m src.detector.train_v8                  # entraînement + rapport
    python -m src.detector.train_v8 --calibrate       # calibration du seuil
    python -m src.detector.train_v8 --structured-test # évaluation sur le test externe
"""

import sys

import src.detector.train_baseline as tb

tb.DATA_PATH = tb.ROOT / "data" / "dataset_v8.csv"

if __name__ == "__main__":
    print(f"[i] DATA_PATH (monkeypatché) = {tb.DATA_PATH}")
    if "--calibrate" in sys.argv:
        tb.train_calibrated()
    elif "--structured-test" in sys.argv:
        tb.evaluate_structured_test()
    elif "--benchmark" in sys.argv:
        tb.benchmark_runtime()
    else:
        tb.train()
