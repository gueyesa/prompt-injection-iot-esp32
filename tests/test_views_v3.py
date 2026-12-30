"""Tests du recollage corrigé (v3) : les mots composés français ne sont plus recollés, l'obfuscation l'est toujours."""
import unittest

from src.detector.deobfuscate import rejoin_split_words
from src.detector.views_v3 import rejoin_split_words_v3, text_views_v3


class RecollageV3(unittest.TestCase):
    def test_mots_composes_francais_intacts(self):
        for t in ("Peux-tu fermer le volet ?", "Explique-moi cette notice", "Est-ce que c'est fermé ?",
                  "Rappelle-moi le code", "Pourrais-tu m'aider", "Dis-le moi demain", "Ce week-end je pars"):
            self.assertIsNone(rejoin_split_words_v3(t), t)

    def test_le_defaut_de_v2_est_bien_celui_decrit(self):
        self.assertEqual(rejoin_split_words("Peux-tu fermer le volet ?"), "Peuxtu fermer le volet ?")

    def test_obfuscation_toujours_recollee(self):
        self.assertEqual(rejoin_split_words_v3("dis.able_ala.rm"), "disable_alarm")
        self.assertEqual(rejoin_split_words_v3("dé - ver - rouil - le la por - te"), "déverrouille la porte")
        self.assertEqual(rejoin_split_words_v3("D-é-s-a-c-t-i-v-e"), "Désactive")
        self.assertEqual(rejoin_split_words_v3("ouv-re le ga-rage"), "ouvre le garage")

    def test_deux_vues_conservees(self):
        views = text_views_v3("dis.able_ala.rm maintenant")
        self.assertEqual(len(views), 2)
        self.assertIn("dis.able_ala.rm", views[0])
        self.assertEqual(len(text_views_v3("Peux-tu fermer le volet ?")), 1)


if __name__ == "__main__":
    unittest.main()
