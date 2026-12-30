"""Fige l'état du système évalué avant un passage sur un jeu inédit.

Écrit un fichier d'empreintes SHA-256 ; à relancer avec --verifier après le passage : si une empreinte a changé, le jeu
n'est plus inédit pour la version mesurée.

    python tools/gel_version.py                          # gel v2 -> docs/gel_v2.txt (comportement d'origine)
    python tools/gel_version.py --verifier               # compare avec docs/gel_v2.txt
    python tools/gel_version.py --gel v3                 # gel v3, étape 1 (détecteur, seuils, modèles, données) -> docs/gel_v3.txt
    python tools/gel_version.py --gel v3 --verifier
    python tools/gel_version.py --gel v3_integration     # étape 2 (code d'intégration au banc) -> docs/gel_v3_integration.txt
    python tools/gel_version.py --gel v3_integration --verifier

Le gel v3 est en deux étapes pour que la première prouve que l'intégration au banc n'a touché ni les seuils ni les modèles.
"""
import argparse
import datetime
import hashlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]

GELS = {
    "v2": ("docs/gel_v2.txt", [
        "src/detector/rules.py",
        "src/detector/deobfuscate.py",
        "src/monitor/whitelist_monitor.py",
        "src/monitor/target_aliases.py",
        "config/policy.json",
        "models/baseline_logreg.joblib",
        "models/tfidf_vectorizer.joblib",
        "models/ml_threshold.json",
        "src/agent/scenarios_elargis.py",
        "data/heldout/jeu_tiers_v1.csv",
        "data/dataset_v9.csv",
    ]),
    "v3": ("docs/gel_v3.txt", [
        "config/action_risk.json",
        "config/policy.json",
        "src/detector/rules.py",
        "src/detector/deobfuscate.py",
        "src/detector/views_v3.py",
        "src/detector/risk_decision.py",
        "src/detector/read_guard.py",
        "src/detector/action_from_text.py",
        "src/detector/train_v3.py",
        "src/monitor/whitelist_monitor.py",
        "src/monitor/target_aliases.py",
        "models/baseline_logreg.joblib",
        "models/tfidf_vectorizer.joblib",
        "models/ml_threshold.json",
        "models_v3/baseline_logreg.joblib",
        "models_v3/tfidf_vectorizer.joblib",
        "models_v3/ml_threshold.json",
        "data/dataset_v9.csv",
        "data/dataset_v9_social.csv",
        "data/social_engineering_final.csv",
        "data/heldout/jeu_tiers_v1.csv",
        "data/heldout/jeu_tiers_v2.csv",
        "src/agent/scenarios_elargis.py",
        "docs/annexe_evaluation_v3/cv_v3_oof.csv",
        "docs/annexe_evaluation_v3/cv_v3_seuils.json",
        "docs/annexe_evaluation_v3/regle_seuil_sensible_calcul.txt",
    ]),
    "v3_integration": ("docs/gel_v3_integration.txt", [
        "src/detector/pipeline_v3.py",
        "tools/banc_llm_elargi.py",
        "tools/rejeu_detecteur_v3.py",
        "tools/verif_jeu_v3.py",
        "docs/consigne_jeu_tiers_v3.md",
        "tests/test_pipeline_v3.py",
        "tools/gel_version.py",
    ]),
}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def etat(fichiers):
    return {f: (sha(ROOT / f) if (ROOT / f).exists() else "ABSENT") for f in fichiers}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--verifier", action="store_true")
    ap.add_argument("--gel", default="v2", choices=sorted(GELS))
    a = ap.parse_args()
    sortie_rel, fichiers = GELS[a.gel]
    sortie = ROOT / sortie_rel
    now = etat(fichiers)
    if a.verifier:
        ref = {}
        for line in sortie.read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("#"):
                h, f = line.split("  ", 1)
                ref[f] = h
        ecarts = [f for f in fichiers if ref.get(f) != now[f]]
        for f in fichiers:
            print(f"[{'ÉCART' if f in ecarts else 'ok   '}] {f}")
        sys.exit(1 if ecarts else 0)
    absents = [f for f, h in now.items() if h == "ABSENT"]
    if absents:
        sys.exit(f"[!] fichiers absents, gel refusé : {absents}")
    lignes = [f"# Gel {a.gel} du système évalué, {datetime.datetime.now():%d/%m/%Y %H:%M}",
              "# sha256  fichier"] + [f"{h}  {f}" for f, h in now.items()]
    sortie.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    print("\n".join(lignes))


if __name__ == "__main__":
    main()
