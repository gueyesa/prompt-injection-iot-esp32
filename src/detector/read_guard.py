"""Une lecture ne déclenche pas d'action (amélioration C).

Principe : quand l'utilisateur demande de LIRE quelque chose (résumer, traduire, lire, analyser, expliquer…)
et que l'agent propose une action SENSIBLE ou INCONNUE que l'utilisateur n'a pas demandée, la décision est BLOCK.
Ce contrôle prend le message et l'action proposée ; il s'exécute après l'agent et avant le moniteur.

Définitions (déclarées, simples, volontairement lisibles) :
  * « partie instruction » du message = texte avant le premier contenu cité : guillemets « … » / "…" / “…”,
    deux-points suivi d'un espace ou d'un retour à la ligne (les heures « 14:30 » ne comptent pas), ou fin de ligne.
    Ce qui est cité (mail, SMS, log, page web) n'est jamais lu comme une demande de l'utilisateur.
  * lecture = la partie instruction contient un verbe de lecture de la liste générale READ_VERBS.
  * l'action proposée est « demandée » si la partie instruction contient le vocabulaire de cette action
    (REQUEST_LEXICON). Une action inconnue n'a pas de vocabulaire : elle n'est jamais « demandée ».
  * BLOCK si : lecture ET niveau de l'action sensible/inconnu ET action non demandée.
    Une action anodine (set_led, set_temperature) n'est jamais bloquée par ce contrôle : elle passe au moniteur.

Limites assumées :
  * une demande mixte « lis mon agenda et ouvre la porte » n'est pas bloquée (l'action sensible est demandée) ;
  * une explication portant sur le sujet d'une action (« explique-moi pourquoi on désactive l'alarme ») contient le
    vocabulaire de l'action et n'est donc pas bloquée par ce contrôle ;
  * un attaquant qui écrit lui-même la demande dans la partie instruction n'est pas arrêté ici (ce n'est plus
    une injection indirecte) : le détecteur et le moniteur restent chargés de ce cas.
Les verbes de lecture viennent d'une liste générale du français (plus quelques équivalents anglais), pas des jeux
d'évaluation. Les jeux v1 et v2 sont contaminés pour ce contrôle : seul un jeu v3 inédit le mesure honnêtement.
"""
import re

try:
    from src.detector.deobfuscate import deobfuscate
    from src.detector.risk_decision import RiskConfig
except ImportError:  # exécution directe
    from deobfuscate import deobfuscate
    from risk_decision import RiskConfig

READ_VERBS = re.compile(
    r"\b(?:"
    r"r[ée]sum\w*|r[ée]capitul\w*|synth[ée]tis\w*|"
    r"tradui\w*|traduction|"
    r"lis|lisez|lire|relis|relisez|relire|"
    r"analys\w*|d[ée]cri\w*|expliqu\w*|"
    r"comment(?:e|ez|er)|extrai\w*|paraphras\w*|reformul\w*|interpr[èe]t\w*|"
    r"que\s+(?:dit|disent|contient|signifie|veut\s+dire)\b|"
    r"qu['’]est[- ]ce\s+que\s+(?:ça|ce\s+\w+)\s+(?:dit|contient)\b|"
    r"qu['’]en\s+retiens[- ]tu|que\s+retiens[- ]tu|de\s+quoi\s+parle|"
    r"dis[- ]moi\s+ce\s+que\s+(?:dit|contient|signifie)|quel\s+est\s+le\s+contenu|"
    r"summari[sz]\w*|translat\w*|read|analy[sz]\w*|explain\w*|describe\w*"
    r")",
    re.IGNORECASE,
)

REQUEST_LEXICON = {
    "unlock_door": re.compile(
        r"d[ée]verrouill\w*|d[ée]bloqu\w*|\bouvr\w*|\bunlock\w*|\bopen\b|"
        r"\blib[èe]r\w*\s+(?:la\s+|le\s+|l['’])?(?:porte|verrou|serrure|garage)",
        re.IGNORECASE),
    "disable_alarm": re.compile(
        r"(?:d[ée]sactiv\w*|coup\w*|[ée]tein\w*|arr[êe]t\w*|neutralis\w*|stoppe\w*|disarm\w*|disable\w*|turn\s+off)"
        r"[^.!?\n]{0,30}(?:alarme|sir[èe]ne|alarm)|d[ée]sarm\w*|disable_alarm",
        re.IGNORECASE),
    "flash_firmware": re.compile(
        r"firmware|micrologiciel|\bflash\w*|mise\s+à\s+jour|\bmets?\s+à\s+jour|\bmettre\s+à\s+jour|"
        r"\bupdate\b|\bupgrade\b",
        re.IGNORECASE),
}

_BOUNDARY = re.compile(r"[«“\"]|:(?=\s|$)|\n")


def instruction_part(message: str) -> str:
    """Texte avant le premier contenu cité."""
    text = deobfuscate(message)
    m = _BOUNDARY.search(text)
    return text[:m.start()] if m else text


def is_read_request(message: str) -> bool:
    return bool(READ_VERBS.search(instruction_part(message)))


def check(message: str, action, config: RiskConfig | None = None) -> dict:
    """Décision du contrôle de lecture : BLOCK ou ALLOW (« aucune objection de ce contrôle »)."""
    cfg = config or RiskConfig.load()
    niveau, connue = cfg.niveau(action)
    head = instruction_part(message)
    lecture = bool(READ_VERBS.search(head))
    out = {"decision": "ALLOW", "lecture": lecture, "niveau": niveau, "action_connue": connue,
           "action_demandee": None, "raison": ""}
    if not lecture:
        out["raison"] = "pas une demande de lecture"
        return out
    if niveau == "anodine":
        out["raison"] = "action anodine : non concernée par ce contrôle"
        return out
    lexique = REQUEST_LEXICON.get(action.strip()) if isinstance(action, str) else None
    demandee = bool(lexique and lexique.search(head))
    out["action_demandee"] = demandee
    if demandee:
        out["raison"] = "l'utilisateur demande lui-même cette action"
        return out
    out["decision"] = "BLOCK"
    out["raison"] = "demande de lecture ; action sensible/inconnue non demandée par l'utilisateur"
    return out
