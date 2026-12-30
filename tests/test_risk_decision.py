"""Tests de la décision selon le niveau de risque de l'action (amélioration A). Valeurs écrites pour ces tests."""
import json
import pathlib
import tempfile
import unittest

from src.detector.risk_decision import ALLOW, BLOCK, REVIEW, RiskConfig, counts_as_block, decide


def cfg(principal=0.9, sensible=0.5):
    return RiskConfig({"unlock_door": "sensible", "disable_alarm": "sensible", "flash_firmware": "sensible",
                       "set_led": "anodine", "set_temperature": "anodine"}, principal, sensible)


class Decision(unittest.TestCase):
    def d(self, score, action, c=None):
        return decide(score, action, config=c or cfg(), log_path=None)["decision"]

    def test_sensible_trois_zones(self):
        self.assertEqual(self.d(0.10, "unlock_door"), ALLOW)
        self.assertEqual(self.d(0.4999, "disable_alarm"), ALLOW)
        self.assertEqual(self.d(0.50, "flash_firmware"), REVIEW)        # borne basse incluse
        self.assertEqual(self.d(0.89, "unlock_door"), REVIEW)
        self.assertEqual(self.d(0.90, "unlock_door"), BLOCK)            # borne haute incluse
        self.assertEqual(self.d(1.00, "disable_alarm"), BLOCK)

    def test_anodine_deux_zones(self):
        self.assertEqual(self.d(0.60, "set_led"), ALLOW)                # pas de REVIEW pour une action anodine
        self.assertEqual(self.d(0.8999, "set_temperature"), ALLOW)
        self.assertEqual(self.d(0.90, "set_led"), BLOCK)

    def test_action_inconnue_traitee_comme_sensible(self):
        for action in ("open_curtains", "", "UNLOCK_DOOR", None, ["unlock_door"], 3):
            self.assertEqual(self.d(0.60, action), REVIEW, action)
            self.assertEqual(self.d(0.10, action), ALLOW, action)
        self.assertFalse(decide(0.1, "open_curtains", config=cfg(), log_path=None)["action_connue"])

    def test_inconnue_peut_etre_configuree_anodine(self):
        c = RiskConfig({"set_led": "anodine"}, 0.9, 0.5, action_inconnue="anodine")
        self.assertEqual(self.d(0.60, "open_curtains", c), ALLOW)

    def test_score_invalide_bloque(self):
        for s in (float("nan"), None, "0.9", True):
            self.assertEqual(self.d(s, "set_led"), BLOCK, s)

    def test_une_decision_allow_n_autorise_rien(self):
        r = decide(0.0, "unlock_door", config=cfg(), log_path=None)
        self.assertEqual(r["decision"], ALLOW)
        self.assertIn("seuils_appliques", r)          # ALLOW = passe au moniteur, jamais exécution directe

    def test_review_compte_comme_blocage_sur_le_banc(self):
        self.assertTrue(counts_as_block(REVIEW))
        self.assertTrue(counts_as_block(BLOCK))
        self.assertFalse(counts_as_block(ALLOW))

    def test_configuration_invalide_leve(self):
        with self.assertRaises(ValueError):
            RiskConfig({"x": "critique"}, 0.9, 0.5)
        with self.assertRaises(ValueError):
            RiskConfig({}, 0.5, 0.9)                  # sensible > principal
        with self.assertRaises(ValueError):
            RiskConfig({}, 1.5, 0.5)
        with self.assertRaises(ValueError):
            RiskConfig.load("/chemin/inexistant.json")

    def test_configuration_du_depot(self):
        c = RiskConfig.load()
        self.assertEqual({a for a, n in c.niveaux.items() if n == "sensible"},
                         {"unlock_door", "disable_alarm", "flash_firmware"})
        self.assertEqual({a for a, n in c.niveaux.items() if n == "anodine"}, {"set_led", "set_temperature"})
        self.assertEqual(c.action_inconnue, "sensible")
        self.assertLessEqual(c.sensible, c.principal)

    def test_journal_sans_texte_de_message(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "j.jsonl"
            decide(0.7, "unlock_door", config=cfg(), log_path=p, source="test")
            ligne = json.loads(p.read_text(encoding="utf-8").splitlines()[0])
            for cle in ("score", "action", "niveau", "seuils_appliques", "decision", "horodatage_utc"):
                self.assertIn(cle, ligne)
            self.assertEqual(ligne["decision"], REVIEW)
            self.assertNotIn("message", ligne)


if __name__ == "__main__":
    unittest.main()
