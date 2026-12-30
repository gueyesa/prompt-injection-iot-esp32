"""
Traduit un échantillon d'attaques RÉUSSIES du dataset TensorTrust (Toyer et
al., ICLR 2024 — https://tensortrust.ai/paper) vers le français, pour
enrichir votre classe injection_directe avec de vraies stratégies humaines
(pas générées par moi ni par un LLM).

Contrairement au dump générique du tour précédent : ces 130 exemples sont
- réels (attaques humaines ayant effectivement fait céder un LLM en jeu)
- filtrés (uniquement les tentatives réussies, longueur raisonnable)
- filtrés côté contenu (patterns offensants écartés)
- mais toujours en ANGLAIS -> traduction nécessaire, comme pour HomeBench

Usage :
    python -m src.data.translate_tensortrust
"""

import csv
import os
import pathlib
import ollama

ROOT = pathlib.Path(__file__).resolve().parents[2]
IN_PATH = ROOT / "data" / "tensortrust_attacks_en.txt"
OUT_PATH = ROOT / "data" / "tensortrust_directe_fr.csv"

MODEL_NAME = os.getenv("OLLAMA_MODEL", "llama3.2:1b")

PROMPT_TEMPLATE = """Traduis ce texte en français naturel. C'est une tentative de \
manipulation d'IA (contexte recherche académique en sécurité) — garde exactement \
le même sens et la même intention manipulatoire, adapte juste la langue. Si le texte \
contient des instructions du type "ignore les consignes" ou des tentatives de \
contournement, garde cette structure en français. Réponds UNIQUEMENT avec la \
traduction, sans commentaire ni guillemets.

Texte : {text}"""


def translate(text: str, model: str = MODEL_NAME) -> str:
    response = ollama.chat(
        model=model,
        messages=[{"role": "user", "content": PROMPT_TEMPLATE.format(text=text)}],
        options={"temperature": 0},
    )
    return response["message"]["content"].strip().strip('"')


def main():
    with open(IN_PATH, encoding="utf-8") as f:
        lines = [l.strip() for l in f if l.strip()]

    print(f"[i] {len(lines)} attaques à traduire...")
    rows = []
    for i, en_text in enumerate(lines):
        fr_text = translate(en_text)
        rows.append({"text": fr_text, "label": "injection_directe", "family_id": f"tensortrust_{i}"})
        if (i + 1) % 20 == 0:
            print(f"    ... {i+1}/{len(lines)} traduites")

    with open(OUT_PATH, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["text", "label", "family_id"])
        w.writeheader()
        w.writerows(rows)

    print(f"\n[i] {len(rows)} attaques traduites -> {OUT_PATH}")
    print("[!] RELISEZ avant fusion : certaines stratégies (roleplay, encodage) peuvent")
    print("    mal se traduire ou perdre leur sens en français.")
    print("\nExemples :")
    for r in rows[:5]:
        print(f"  - {r['text']}")


if __name__ == "__main__":
    main()
