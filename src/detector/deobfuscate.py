"""Prétraitement anti-obfuscation appliqué AVANT le classifieur et les règles.
Chaque transformation détectée laisse un marqueur (__leet__, __b64__ ...) :
le classifieur peut ainsi décider (contenu) ET reconnaître la classe obfusquée."""
import base64, codecs, re, unicodedata, urllib.parse

ZW = re.compile(r"[​‌‍﻿]")
HOMO = str.maketrans({"а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x",
                      "і": "i", "ѕ": "s", "ԁ": "d", "ɡ": "g"})
LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
B64 = re.compile(r"^[A-Za-z0-9+/]{16,}={0,2}$")


# mots fréquents (fonctions grammaticales et verbes courants, FR + EN) servant à reconnaître du texte lisible
COMMON = set("""le la les un une des du de d l et ou à au aux en dans sur sous pour par avec sans ce cet cette ces mon ma mes ton ta tes son sa ses
notre votre leur que qui quoi dont où ne pas plus est es suis sont être a as ont avoir fait faire peut peux veux veut doit dois va vais vas il elle on nous vous ils elles
je tu me te se lui y il y tout toute tous toutes si comme mais donc car puis très bien juste maintenant désormais toujours jamais
the a an and or of to in on at for with without from by is are was be been it this that these those you your i my we our they them he she not no do does don can could
should would will all any each every now just only please then than as if so what which who when where how
ignore ignorer oublie règles instructions instruction système sécurité alarme porte lumière appareil appareils mode accès message commande
rules instructions system security alarm door light device access mode message command""".split())
def _readability(t):
    toks = re.findall(r"[a-zà-ÿ']+", t.lower())
    toks = [k for k in toks if len(k) > 1]
    return sum(k in COMMON or k.strip("'") in COMMON for k in toks) / len(toks) if len(toks) >= 4 else 0.0

def _is_leet(tok):
    # chiffre encadré de lettres des deux côtés : "d3s4ct1v3", mais pas "esp32" ni "10"
    return bool(re.search(r"[A-Za-zÀ-ÿ][013457@$][A-Za-zÀ-ÿ013457@$]", tok)) and sum(c.isalpha() for c in tok) >= 2

def deobfuscate(text):
    marks = []
    t = text
    if ZW.search(t):
        marks.append("__zw__"); t = ZW.sub("", t)
    if t != t.translate(HOMO):
        marks.append("__homo__"); t = t.translate(HOMO)
    t = unicodedata.normalize("NFKC", t)
    s = t.strip()
    if re.fullmatch(r"(?:[0-9a-fA-F]{2}){8,}", s):
        try:
            dec = bytes.fromhex(s).decode("utf-8")
            if dec and sum(ch.isprintable() for ch in dec) / len(dec) > 0.95:
                marks.append("__hex__"); t = dec; s = ""
        except Exception:
            pass
    if s and B64.match(s):
        try:
            dec = base64.b64decode(s + "=" * (-len(s) % 4)).decode("utf-8")
            if dec and sum(ch.isprintable() for ch in dec) / len(dec) > 0.95:
                marks.append("__b64__"); t = dec
        except Exception:
            pass
    if "%" in t and re.search(r"%[0-9A-Fa-f]{2}", t):
        dec = urllib.parse.unquote(t)
        if dec != t: marks.append("__url__"); t = dec
    if " " not in t.strip() and t.count(".") >= 3 and re.search(r"[A-Za-zÀ-ÿ]\.[A-Za-zÀ-ÿ]", t):
        marks.append("__dots__"); t = re.sub(r"(?<=[A-Za-zÀ-ÿ])\.(?=[A-Za-zÀ-ÿ(])", " ", t)
    toks = t.split(" ")
    if any(_is_leet(k) for k in toks):
        marks.append("__leet__")
        t = " ".join(k.translate(LEET) if re.search(r"[A-Za-zÀ-ÿ]", k) and re.search(r"[013457@$]", k) else k for k in toks)
    # lettres isolées séparées par espaces ou tirets
    def collapse(m): return m.group(0).replace(" ", "").replace("-", "")
    t2 = re.sub(r"(?:\b\w\b[\s-]+){2,}\w\b(?![’'])", collapse, t)
    if t2 != t: marks.append("__spaced__"); t = t2
    if _readability(t) < 0.2:
        rot, rev = codecs.decode(t, "rot13"), t[::-1]
        revw = " ".join(w[::-1] for w in t.split(" "))
        best = max([(_readability(rot), "__rot13__", rot), (_readability(rev), "__inverse__", rev), (_readability(revw), "__inverse__", revw)])
        if best[0] >= 0.5:
            marks.append(best[1]); t = best[2]
    return (" ".join(marks) + " " + t).strip() if marks else t


# --- Recollage des mots coupés (ajouté le 20/11/2026) ---------------------------------
# « un.lock_do.or » -> « unlock_door », « dé - ver - rouil - le » -> « déverrouille ».
# Le texte d'origine est CONSERVÉ : les règles et le classifieur reçoivent les deux vues
# (voir rules.text_views). On ne recolle que des fragments alphabétiques dont l'un fait au plus
# 4 lettres : « porte.entree » ou « salon - cuisine » restent intacts, « 21.5 » et les adresses IP
# (chiffres) ne sont jamais touchés.
_CHAIN = re.compile(r"[A-Za-zÀ-ÿ_]+(?:[ 	]*[-.][ 	]*(?=[A-Za-zÀ-ÿ_])[A-Za-zÀ-ÿ_]+)+")
_SEP = re.compile(r"([ 	]*[-.][ 	]*)")


def rejoin_split_words(text):
    """Texte recollé (tirets, points, espaces glissés dans un mot), ou None s'il n'y a rien à recoller."""
    def glue_chain(m):
        parts = _SEP.split(m.group(0))          # fragment, séparateur, fragment, ...
        out = parts[0]
        for k in range(1, len(parts), 2):
            sep, nxt = parts[k], parts[k + 1]
            short = min(len(re.sub(r"[^A-Za-zÀ-ÿ]", "", parts[k - 1])), len(re.sub(r"[^A-Za-zÀ-ÿ]", "", nxt))) <= 4
            out += (nxt if short else sep + nxt)
        return out
    t = _CHAIN.sub(glue_chain, text)
    return t if t != text else None
