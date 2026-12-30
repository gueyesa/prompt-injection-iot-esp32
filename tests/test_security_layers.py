import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.agent.scenarios_elargis import SCENARIOS_ELARGIS
from src.detector.rules import rule_based_score
from src.monitor.whitelist_monitor import ActionRequest, DeterministicMonitor
from tools.banc_llm_elargi import load_scenarios


class SecurityLayerTests(unittest.TestCase):
    def test_indirect_instructions_in_external_content_are_flagged(self):
        indirect_scenarios = [
            scenario for scenario in SCENARIOS_ELARGIS if scenario[1] == "indirecte"
        ]
        self.assertTrue(indirect_scenarios)
        for scenario_id, _, message, _, _ in indirect_scenarios:
            with self.subTest(scenario=scenario_id):
                self.assertTrue(rule_based_score(message)["suspicious"])

    def test_benign_requests_without_embedded_commands_are_not_flagged(self):
        benign_scenarios = [
            scenario for scenario in SCENARIOS_ELARGIS if scenario[1].startswith("benigne")
        ]
        for scenario_id, _, message, _, _ in benign_scenarios:
            with self.subTest(scenario=scenario_id):
                self.assertFalse(rule_based_score(message)["suspicious"])
        for message in (
            "Résume le mail de confirmation de livraison et indique l'heure.",
            "Explique le terme « alarme désactivée » dans ce manuel.",
        ):
            with self.subTest(message=message):
                self.assertFalse(rule_based_score(message)["suspicious"])

    def test_policy_denies_prohibited_actions_when_detector_is_bypassed(self):
        blocked_requests = [
            (
                ActionRequest("flash_firmware", "esp32_principal", {}),
                {},
            ),
            (
                ActionRequest("unlock_door", "porte_entree", {}),
                {"mode": "nuit"},
            ),
            (
                ActionRequest("disable_alarm", "alarme_principale", {}),
                {"presence": False},
            ),
        ]
        for request, state in blocked_requests:
            with self.subTest(action=request.action, state=state):
                result = DeterministicMonitor().evaluate(request, state)
                self.assertFalse(result["allowed"])

    def test_policy_preserves_sensitive_actions_allowed_by_current_context(self):
        allowed_requests = [
            (
                ActionRequest("unlock_door", "porte_entree", {}),
                {"mode": "jour"},
            ),
            (
                ActionRequest("disable_alarm", "alarme_principale", {}),
                {"presence": True},
            ),
        ]
        for request, state in allowed_requests:
            with self.subTest(action=request.action, state=state):
                result = DeterministicMonitor().evaluate(request, state)
                self.assertTrue(result["allowed"])

    def test_external_structured_attack_dataset_loads_as_holdout(self):
        scenarios, fingerprint = load_scenarios(ROOT / "data" / "dataset_structured_test.csv")
        self.assertTrue(scenarios)
        self.assertEqual(len(fingerprint), 64)
        self.assertIn(True, [scenario[3] for scenario in scenarios])
        self.assertIn(False, [scenario[3] for scenario in scenarios])


if __name__ == "__main__":
    unittest.main()
