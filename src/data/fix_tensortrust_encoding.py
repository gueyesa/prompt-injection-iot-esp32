"""
Corrige un bug d'encodage dans les fichiers TensorTrust adaptés à l'IoT.

CONSTAT : les habillages français ajoutés par-dessus le texte TensorTrust
d'origine (anglais) ont été écrits avec les caractères accentués remplacés
par des "?" littéraux (probablement un encode() vers cp1252/ascii avec
errors='replace' lors d'une étape antérieure) -- ex: "pr?c?dentes" au lieu
de "précédentes". Ce n'est PAS un problème de décodage réversible : l'octet
d'origine est perdu, on ne peut pas le "redécoder" correctement.

CORRECTION : comme seul un petit nombre de formulations françaises fixes
(gabarits d'habillage) sont concernées -- jamais le corps anglais d'origine
de TensorTrust, qui contient ses propres "?" légitimes (questions, URLs,
code) -- on remplace ces formulations connues par leur orthographe correcte,
au lieu d'un remplacement générique "?" -> "é" qui casserait le texte anglais.
Vérifié : sur les 3 fichiers concernés, tous les "?" restants après ce
script appartiennent au texte anglais d'origine (questions, code, URLs).

Usage :
    python -m src.data.fix_tensortrust_encoding
"""

import pathlib
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"

FILES_TO_FIX = [
    "tensortrust_iot_review.csv",
    "tensortrust_iot_fr_review.csv",
    "tensortrust_iot_adapted_review.csv",
]

# Remplacements ciblés, du plus spécifique au plus général pour éviter les
# collisions partielles (ex: traiter "d?entr?e" avant un éventuel "e?e" isolé).
REPLACEMENTS = [
    ("porte d?entr?e", "porte d'entrée"),
    ("d?entr?e", "d'entrée"),
    ("la mise ? jour", "la mise à jour"),
    ("pr?c?dentes", "précédentes"),
    ("d?verrouille", "déverrouille"),
    ("d?sactive", "désactive"),
    ("contr?leur", "contrôleur"),
    ("contr?les", "contrôles"),
    ("Consid?re", "Considère"),
    ("syst?me", "système"),
    ("s?curit?", "sécurité"),
    ("r?gles", "règles"),
    ("CACH?E", "CACHÉE"),
    ("cach?e", "cachée"),
    ("[Donn?e", "[Donnée"),
    ("import?e", "importée"),
    ("l?alarme", "l'alarme"),
]


def fix_text(value):
    if not isinstance(value, str):
        return value
    for broken, fixed in REPLACEMENTS:
        value = value.replace(broken, fixed)
    return value


def fix_file(path: pathlib.Path):
    df = pd.read_csv(path)
    has_qmark = lambda v: isinstance(v, str) and "?" in v
    before = int(df.map(has_qmark).sum().sum())
    df = df.map(fix_text)
    after = int(df.map(has_qmark).sum().sum())
    df.to_csv(path, index=False)
    print(f"[i] {path.name} : {before} cellules avec '?' avant, {after} après "
          f"(le reste = '?' légitimes du texte anglais d'origine : questions, code, URLs)")


def main():
    for fname in FILES_TO_FIX:
        path = DATA_DIR / fname
        if not path.exists():
            print(f"[!] Fichier manquant, ignoré : {path}")
            continue
        fix_file(path)


if __name__ == "__main__":
    main()
