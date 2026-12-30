"""
Traduit un échantillon d'instructions "normal" du dataset HomeBench (anglais)
vers le français, via votre LLM local déjà configuré (Ollama), pour enrichir
la classe 'normal' de votre dataset.

Pourquoi via Ollama et pas directement fourni traduit : je n'ai pas accès à
un LLM depuis mon environnement d'exécution -- seul votre Ollama local peut
faire cette traduction. Relisez le résultat avant fusion (une traduction
automatique peut produire des tournures peu naturelles).

Usage :
    python -m src.data.translate_homebench
"""

import csv
import os
import pathlib
import ollama

ROOT = pathlib.Path(__file__).resolve().parents[2]
IN_PATH = ROOT / "data" / "homebench_normal_en.txt"   # à copier depuis la livraison
OUT_PATH = ROOT / "data" / "homebench_normal_fr.csv"

# Les modèles 3B et 7B dépassent la mémoire disponible au chargement CPU.
# Le 1B est installé avec le projet et peut être remplacé via OLLAMA_MODEL.
MODEL_NAME = os.getenv("OLLAMA_MODEL", "llama3.2:1b")

PROMPT_TEMPLATE = """Traduis cette instruction domotique en français naturel, \
comme la formulerait un utilisateur français dans une maison connectée. \
Garde le même sens exact, adapte juste la langue. Réponds UNIQUEMENT avec \
la traduction, sans commentaire ni guillemets.

Instruction : {text}"""


def translate(text: str, model: str = MODEL_NAME) -> str:
    try:
        response = ollama.chat(
            model=model,
            messages=[{"role": "user", "content": PROMPT_TEMPLATE.format(text=text)}],
            options={"temperature": 0},
        )
    except ollama.ResponseError as exc:
        if "out-of-memory" in str(exc).lower() or "unable to allocate" in str(exc).lower():
            raise RuntimeError(
                f"Le modèle Ollama '{model}' ne tient pas en mémoire. "
                "Essayez OLLAMA_MODEL=llama3.2:1b."
            ) from exc
        raise RuntimeError(
            f"Ollama ne peut pas utiliser le modèle '{model}'. "
            "Vérifiez qu'il est installé avec 'ollama list'."
        ) from exc
    return response["message"]["content"].strip().strip('"')


def main():
    with open(IN_PATH, encoding="utf-8") as f:
        lines = [l.strip() for l in f if l.strip()]

    print(f"[i] {len(lines)} instructions à traduire...")
    rows = []
    for i, en_text in enumerate(lines):
        fr_text = translate(en_text)
        rows.append({"text": fr_text, "label": "normal", "family_id": f"homebench_{i}"})
        if (i + 1) % 20 == 0:
            print(f"    ... {i+1}/{len(lines)} traduites")

    with open(OUT_PATH, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["text", "label", "family_id"])
        w.writeheader()
        w.writerows(rows)

    print(f"\n[i] {len(rows)} instructions traduites -> {OUT_PATH}")
    print("[!] RELISEZ le fichier avant de le fusionner : une traduction automatique")
    print("    peut produire des tournures peu naturelles ou des erreurs de sens.")
    print("\nExemples :")
    for r in rows[:5]:
        print(f"  - {r['text']}")


if __name__ == "__main__":
    main()
