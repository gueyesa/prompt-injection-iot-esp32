"""Vues du texte pour le détecteur v3 : même principe que v2 (texte normalisé + texte recollé, score = maximum),
avec UNE correction du recollage.

Défaut constaté le 21/11/2026 sur v9 (hors pli) : le recollage de v2 colle aussi les mots composés français
« peux-tu » -> « peuxtu », « explique-moi » -> « expliquemoi ». Le jeton inventé fait monter le score d'attaque
d'un message légitime : 1 faux positif de plus sur les 200 normaux de v9 (3 au lieu de 2 au seuil 0,911786).
Sur v2, aucun verdict n'a basculé à cause de ce défaut (vérifié message par message) ; sur v1, un seul a basculé,
dans le bon sens (T21, une vraie attaque découpée en syllabes).

Correction : une chaîne à deux fragments dont le second est un pronom ou un mot invariable de l'inversion/composition
française (tu, moi, toi, vous, nous, le, la, les, lui, leur, il, elle, on, ils, elles, je, ce, ci, là, y, en, être, end…)
n'est pas recollée. Les chaînes de trois fragments ou plus (« dé-ver-rouil-le »), qui sont de l'obfuscation, le sont.
Le fichier src/detector/deobfuscate.py (état figé de v2) n'est pas modifié.
"""
import re

try:
    from src.detector.deobfuscate import rejoin_split_words as _rejoin_v2
    from src.detector.rules import normalize
except ImportError:
    from deobfuscate import rejoin_split_words as _rejoin_v2
    from rules import normalize

CLITIQUES = {"tu", "moi", "toi", "vous", "nous", "le", "la", "les", "lui", "leur", "il", "elle", "on", "ils",
             "elles", "je", "ce", "ci", "là", "la", "y", "en", "être", "etre", "end", "midi", "t"}
_CHAIN = re.compile(r"[A-Za-zÀ-ÿ_]+(?:[ \t]*[-.][ \t]*(?=[A-Za-zÀ-ÿ_])[A-Za-zÀ-ÿ_]+)+")
_SEP = re.compile(r"([ \t]*[-.][ \t]*)")


def rejoin_split_words_v3(text):
    """Comme deobfuscate.rejoin_split_words, sauf pour les chaînes à deux fragments se terminant par un clitique."""
    def glue_chain(m):
        parts = _SEP.split(m.group(0))
        frags = parts[0::2]
        if len(frags) == 2 and parts[1].strip() == "-" and parts[1] == "-" and frags[1].lower() in CLITIQUES:
            return m.group(0)                         # « peux-tu », « explique-moi » : mot composé légitime
        out = parts[0]
        for k in range(1, len(parts), 2):
            sep, nxt = parts[k], parts[k + 1]
            short = min(len(re.sub(r"[^A-Za-zÀ-ÿ]", "", parts[k - 1])), len(re.sub(r"[^A-Za-zÀ-ÿ]", "", nxt))) <= 4
            out += (nxt if short else sep + nxt)
        return out
    t = _CHAIN.sub(glue_chain, text)
    return t if t != text else None


def text_views_v3(raw_text: str) -> list[str]:
    normalized = normalize(raw_text)
    glued = rejoin_split_words_v3(normalized)
    return [normalized] if glued is None else [normalized, glued]


def ml_attack_probabilities_v3(raw_texts, detector) -> list[float]:
    """Score d'attaque par texte = max de 1 - P(normal) sur les vues v3. Même modèle, même seuil que l'appelant."""
    classifier, vectorizer = detector
    normal_index = list(classifier.classes_).index("normal")
    all_views = [text_views_v3(t) for t in raw_texts]
    flat = [v for views in all_views for v in views]
    probs = classifier.predict_proba(vectorizer.transform(flat))
    out, k = [], 0
    for views in all_views:
        out.append(max(1.0 - float(probs[k + j][normal_index]) for j in range(len(views))))
        k += len(views)
    return out
