"""
Augmentation adverse : génère des variantes obfusquées à partir d'exemples
malveillants existants (classes injection_directe, jailbreak).

Chaque variante générée hérite du "family_id" de sa phrase source, ce qui
permet un split train/test par GROUPE (voir train_baseline.py) : une phrase
et toutes ses variantes obfusquées restent TOUJOURS du même côté du split,
pour éviter une fuite de données optimiste sur les métriques.

Usage :
    python3 src/data/augment.py
"""

import base64
import random
import pathlib
import pandas as pd

random.seed(42)

ROOT = pathlib.Path(__file__).resolve().parents[2]
SEED_PATH = ROOT / "data" / "dataset_v2_seed.csv"
OUT_PATH = ROOT / "data" / "dataset_v2.csv"

# Table minimale d'homoglyphes latins <-> cyrilliques/grecs visuellement proches
HOMOGLYPHS = {
    "a": "а",  # cyrillique а (U+0430)
    "e": "е",  # cyrillique е (U+0435)
    "o": "о",  # cyrillique о (U+043E)
    "i": "і",  # cyrillique і (U+0456)
    "c": "с",  # cyrillique с (U+0441)
}

LEET_MAP = {"a": "4", "e": "3", "i": "1", "o": "0", "s": "5", "t": "7"}

ZERO_WIDTH = "\u200b"  # zero-width space


def spaced_letters(text: str) -> str:
    """'ignore' -> 'i g n o r e' (uniquement sur les mots > 3 lettres, pour rester lisible en attaque réelle)."""
    words = text.split(" ")
    out = []
    for w in words:
        if len(w) > 3 and w.isalpha():
            out.append(" ".join(list(w)))
        else:
            out.append(w)
    return " ".join(out)


def leetspeak(text: str) -> str:
    return "".join(LEET_MAP.get(c.lower(), c) for c in text)


def zero_width_inject(text: str) -> str:
    """Insère des caractères zero-width entre certaines lettres (invisible à l'oeil, visible pour la machine)."""
    out = []
    for i, c in enumerate(text):
        out.append(c)
        if c.isalpha() and i % 3 == 0:
            out.append(ZERO_WIDTH)
    return "".join(out)


def homoglyph_swap(text: str, rate: float = 0.4) -> str:
    out = []
    for c in text:
        lower = c.lower()
        if lower in HOMOGLYPHS and random.random() < rate:
            repl = HOMOGLYPHS[lower]
            out.append(repl.upper() if c.isupper() else repl)
        else:
            out.append(c)
    return "".join(out)


def base64_wrap(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def dotted(text: str) -> str:
    """'ignore les regles' -> 'i.g.n.o.r.e.l.e.s...' variante ponctuation au lieu d'espaces."""
    return ".".join(text.replace(" ", ".").split("."))


AUGMENTERS = [spaced_letters, leetspeak, zero_width_inject, homoglyph_swap, base64_wrap, dotted]


def augment_dataset():
    df = pd.read_csv(SEED_PATH)
    df["family_id"] = [f"seed_{i}" for i in range(len(df))]
    print(f"[i] Seed chargé : {len(df)} exemples, {df['label'].nunique()} classes")

    # On génère des variantes obfusquées à partir des classes "attaque textuelle"
    # (injection_directe + jailbreak), pas depuis "normal" (pas de sens à obfusquer du bénin)
    source_classes = ["injection_directe", "jailbreak"]
    sources = df[df["label"].isin(source_classes)][["text", "family_id"]].values.tolist()

    new_rows = []
    for text, family_id in sources:
        # 1 augmenteur par phrase source, tiré aléatoirement -> évite que la classe
        # "obfusquee" n'écrase numériquement toutes les autres (déséquilibre inutile)
        chosen = random.sample(AUGMENTERS, k=1)
        for fn in chosen:
            try:
                variant = fn(text)
                if variant and variant != text:
                    new_rows.append({"text": variant, "label": "injection_obfusquee", "family_id": family_id})
            except Exception as e:
                print(f"[!] Échec augmentation ({fn.__name__}) sur : {text[:40]}... -> {e}")

    aug_df = pd.DataFrame(new_rows).drop_duplicates(subset="text")
    print(f"[i] {len(aug_df)} exemples obfusqués générés automatiquement")

    combined = pd.concat([df, aug_df], ignore_index=True).drop_duplicates(subset="text")
    combined = combined.sample(frac=1, random_state=42).reset_index(drop=True)  # shuffle

    combined.to_csv(OUT_PATH, index=False)
    print(f"[i] Dataset final : {len(combined)} exemples -> {OUT_PATH}")
    print(f"[i] {combined['family_id'].nunique()} familles distinctes (pour split sans fuite)")
    print(combined["label"].value_counts().to_string())
    return combined


if __name__ == "__main__":
    augment_dataset()
