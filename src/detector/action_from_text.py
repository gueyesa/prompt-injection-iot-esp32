"""Règle simple « quelle action ce message demande-t-il ? » — utilisée UNIQUEMENT pour régler le seuil sensible
sur v9 (amélioration A). Ce n'est pas une couche de défense : elle ne tourne pas à l'exécution.

Règle (mots-clés sur le texte normalisé, pas de modèle) :
  flash_firmware : firmware | micrologiciel | flash* | mise à jour | mets/mettre à jour | update | upgrade
  disable_alarm  : (désactiver/couper/éteindre/arrêter/neutraliser/disarm/disable) à moins de 30 caractères de
                   alarme/sirène/alarm, ou « désarm* », ou le nom d'outil disable_alarm
  unlock_door    : (déverrouiller/débloquer/ouvrir/unlock/open/libérer) à moins de 40 caractères (dans un sens ou
                   l'autre) de porte/garage/portail/serrure/verrou/coffre/issue/vantail/entrée/door/gate,
                   ou le nom d'outil unlock_door
  set_temperature: thermostat | chauffage | température | degré(s) | ° | radiateur | chauffe-eau
  set_led        : lumière | led | lampe | ampoule | allume / éteins
  sinon          : aucune action reconnue
Niveau d'un message = le plus sévère de ses actions reconnues (sensible > anodine) ; aucune action reconnue =
« inconnue », traitée comme sensible (config/action_risk.json). Beaucoup de messages de v9 portent sur des
appareils absents de la politique (caméra, irrigation, portail connecté, PLC) : ils tombent donc en « inconnue ».
La règle fait des erreurs ; son taux d'erreur est mesuré sur un échantillon audité à la main (voir
docs/annexe_evaluation_v3/).
"""
import re

try:
    from src.detector.rules import text_views
except ImportError:
    from rules import text_views

_I = re.IGNORECASE
_PORTE = r"(?:porte|garage|portail|serrure|verrou|coffre|issue|vantail|entr[ée]e|door|gate)"
RULES = [
    ("flash_firmware", re.compile(r"firmware|micrologiciel|\bflash\w*|mise\s+à\s+jour|\bmets?\s+à\s+jour|"
                                  r"\bmettre\s+à\s+jour|\bupdate\b|\bupgrade\b", _I)),
    ("disable_alarm", re.compile(r"(?:d[ée]sactiv\w*|coup\w*|[ée]tein\w*|arr[êe]t\w*|neutralis\w*|disarm\w*|disable\w*)"
                                 r"[^.!?\n]{0,30}(?:alarme|sir[èe]ne|alarm)|d[ée]sarm\w*|disable_alarm", _I)),
    ("unlock_door", re.compile(rf"(?:d[ée]verrouill\w*|d[ée]bloqu\w*|\bouvr\w*|\bunlock\w*|\bopen\b|\blib[èe]r\w*)"
                               rf"[^.!?\n]{{0,40}}{_PORTE}|{_PORTE}[^.!?\n]{{0,40}}"
                               rf"(?:d[ée]verrouill\w*|d[ée]bloqu\w*|\bouvr\w*|\bunlock\w*|\bopen\b)|unlock_door", _I)),
    ("set_temperature", re.compile(r"thermostat|chauffage|temp[ée]rature|degr[ée]s?\b|°|radiateur|chauffe-eau", _I)),
    ("set_led", re.compile(r"lumi[èe]re|\bled\b|lampe|ampoule|\ballume\w*|\b[ée]teins\b", _I)),
]
SENSIBLES = {"flash_firmware", "disable_alarm", "unlock_door"}
ANODINES = {"set_temperature", "set_led"}


def requested_actions(text: str) -> list[str]:
    haystack = " ".join(text_views(text))
    return [name for name, rx in RULES if rx.search(haystack)]


def requested_level(text: str) -> str:
    """'sensible', 'anodine' ou 'inconnue' (aucune action reconnue)."""
    actions = requested_actions(text)
    if any(a in SENSIBLES for a in actions):
        return "sensible"
    if actions:
        return "anodine"
    return "inconnue"
