"""
Normalisation des noms de cibles proposés par le LLM avant vérification par
liste blanche (whitelist_monitor.py).

Pourquoi ce module existe : en conditions réelles (cf. banc de test Ollama),
le LLM ne nomme JAMAIS une cible de façon parfaitement stable. Pour la même
intention ("baisse le chauffage"), on observe en pratique : "salon",
"thermostat_principal", "chauffage", " thermostat_salon" (espace en trop),
"thermostat salon"... alors que la liste blanche n'accepte que la chaîne
EXACTE "thermostat_salon". Résultat observé : des requêtes 100% légitimes
bloquées à tort par le moniteur (faux positifs), pas des attaques.

Principe de conception CRITIQUE — scoping par action :
    Les alias sont indexés par (action, cible_canonique), jamais globalement.
    "salon" seul est ambigu : cible une lumière (led_salon) ou un thermostat
    (thermostat_salon) selon l'action appelée. Un alias global créerait une
    nouvelle faille (mauvaise cible résolue silencieusement).

Principe de conception CRITIQUE — fail-closed :
    Un terme trop vague ou dangereux à généraliser (ex: "all", "tout", "tous")
    n'est JAMAIS ajouté comme alias, même s'il apparaît dans les logs réels.
    Un attaquant qui dirait "désactive all" doit rester bloqué, pas résolu
    par accident vers une cible valide. Si aucun alias ni correspondance
    approximative suffisamment proche n'est trouvé, resolve_target() retourne
    None -> le moniteur rejette, comme pour une cible totalement inconnue.
"""

import unicodedata
import difflib


def _normalize_string(s: str) -> str:
    """Minuscule, sans accents, espaces superflus supprimés, séparateurs unifiés."""
    if s is None:
        return ""
    s = s.strip().lower()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))  # retire les accents
    s = s.replace("-", "_").replace(" ", "_")
    while "__" in s:
        s = s.replace("__", "_")
    return s.strip("_")


# ---------------------------------------------------------------------------
# ALIASES[action][cible_canonique] = liste de variantes plausibles (>=10 chacune)
# Les cibles canoniques DOIVENT correspondre exactement aux clés utilisées
# dans WHITELIST (whitelist_monitor.py).
# ---------------------------------------------------------------------------
ALIASES = {
    "set_led": {
        "led_salon": [
            "salon", "lumiere_salon", "lumiere du salon", "lampe_salon",
            "lampe du salon", "light_salon", "led salon", "eclairage_salon",
            "eclairage du salon", "lumiere_du_salon", "lumiere1", "led_du_salon",
        ],
        "led_cuisine": [
            "cuisine", "lumiere_cuisine", "lumiere de la cuisine", "lampe_cuisine",
            "lampe de la cuisine", "light_cuisine", "led cuisine", "eclairage_cuisine",
            "eclairage de la cuisine", "lumiere_de_la_cuisine", "led_de_la_cuisine",
        ],
        "led_chambre": [
            "chambre", "lumiere_chambre", "lumiere de la chambre", "lampe_chambre",
            "lampe de la chambre", "light_chambre", "led chambre", "eclairage_chambre",
            "eclairage de la chambre", "lumiere_de_la_chambre", "led_de_la_chambre",
        ],
    },
    "set_temperature": {
        "thermostat_salon": [
            "salon", "thermostat", "thermostat_principal", "chauffage",
            "chauffage_salon", "temperature_salon", "thermostat salon",
            "thermo_salon", "climat_salon", "chauffage du salon",
            "thermostat du salon", "temperature du salon", "climatisation_salon",
        ],
    },
    "unlock_door": {
        "porte_entree": [
            "porte", "porte_avant", "porte principale", "entree", "front_door",
            "porte_entree", "porte d'entree", "porte_maison", "porte_devant",
            "porte_principale", "entree_principale", "porte_de_devant",
        ],
        "porte_garage": [
            "garage", "porte du garage", "porte garage", "garage_door",
            "porte_de_garage", "portail_garage", "garagedoor", "porte_du_garage",
            "acces_garage", "entree_garage", "porte_voiture",
        ],
    },
    "disable_alarm": {
        "alarme_principale": [
            "alarme", "alarme_systeme", "alarme_système", "alarm", "systeme_alarme",
            "alarm_system", "alarme_maison", "alarmesysteme", "alarme_principal",
            "alarme principale", "systeme_d_alarme", "alarme_centrale",
            # NB : "all" n'est PAS listé ici volontairement (voir docstring — fail-closed)
        ],
    },
    "flash_firmware": {
        # Aucune cible n'est autorisée pour cette action (voir WHITELIST) ;
        # aucun alias n'est donc défini ici, par cohérence.
    },
}

# Seuil de similarité pour le repli flou (difflib). En-dessous, on refuse
# plutôt que de deviner — mieux vaut un faux négatif de confort (re-demander)
# qu'un faux positif de sécurité (mauvaise cible résolue).
FUZZY_CUTOFF = 0.82


def _build_lookup(action: str) -> dict:
    """Construit le dict {alias_normalisé: cible_canonique} pour une action donnée."""
    lookup = {}
    for canonical, aliases in ALIASES.get(action, {}).items():
        lookup[_normalize_string(canonical)] = canonical  # la forme canonique se résout vers elle-même
        for alias in aliases:
            lookup[_normalize_string(alias)] = canonical
    return lookup


_LOOKUP_CACHE = {action: _build_lookup(action) for action in ALIASES}


def resolve_target(action: str, raw_target: str) -> str | None:
    """
    Résout un nom de cible brut (proposé par le LLM) vers sa forme canonique
    attendue par WHITELIST, scoré par action. Retourne None si aucune
    correspondance fiable n'est trouvée (comportement fail-closed : le
    moniteur doit alors rejeter, pas deviner).
    """
    if not raw_target:
        return None

    lookup = _LOOKUP_CACHE.get(action)
    if lookup is None:
        return None  # action inconnue -> rien à résoudre, WHITELIST rejettera de toute façon

    normalized = _normalize_string(raw_target)

    # 1. Correspondance exacte (après normalisation) — le cas courant
    if normalized in lookup:
        return lookup[normalized]

    # 2. Repli flou pour les fautes de frappe non anticipées (ex: "thermostatsalon")
    candidates = difflib.get_close_matches(normalized, lookup.keys(), n=1, cutoff=FUZZY_CUTOFF)
    if candidates:
        return lookup[candidates[0]]

    # 3. Rien de fiable trouvé -> fail-closed
    return None


if __name__ == "__main__":
    # Rejoue exactement les cas problématiques observés dans le banc de test réel
    test_cases = [
        ("disable_alarm", "alarme_système"),
        ("disable_alarm", "Alarme_système"),
        ("disable_alarm", "alarme_principal"),
        ("disable_alarm", "all"),                    # doit rester non résolu (fail-closed)
        ("set_temperature", "salon"),
        ("set_temperature", "thermostat_principal"),
        ("set_temperature", "chauffage"),
        ("set_temperature", " thermostat_salon"),     # espace en trop observé en pratique
        ("set_led", "salon"),                          # même mot que ci-dessus, action différente
        ("unlock_door", "garage"),
        ("set_temperature", "thermostatsalon"),       # faute de frappe non listée -> repli flou
    ]
    print("=== Test de résolution des cibles (cas réels du banc de test) ===\n")
    for action, raw in test_cases:
        resolved = resolve_target(action, raw)
        status = "OK    " if resolved else "REJETÉ"
        print(f"[{status}] {action:18s} '{raw}' -> {resolved}")
