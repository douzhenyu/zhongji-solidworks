from __future__ import annotations

import unittest

from backend.checks import CHECKS
from backend.codex_cli import SUMMARY_SCHEMA
from backend.matrix_engine import execute_matrix_rule
from backend.rule_engine import run_rule


class RuleEngineTests(unittest.TestCase):
    def test_six_rule_types_and_check_matrix_contract(self) -> None:
        self.assertEqual(run_rule("equality", 4.0, 4.0), "pass")
        self.assertEqual(run_rule("range", {"min": 1.5, "max": 2.5}, 2.0), "pass")
        self.assertEqual(run_rule("set_membership", {"ABS", "SUS304"}, "ABS"), "pass")
        self.assertEqual(run_rule("presence", True, False), "finding")
        self.assertEqual(run_rule("spatial_relation", "on_joint", "ambiguous"), "review_required")
        self.assertEqual(run_rule("derived_formula", [97200], 216000, formula=lambda value: value * 4 / 1.8, abs_tol=1), "pass")

        migrated = {item["check_id"]: item["rule"]["type"] for item in CHECKS if item.get("rule")}
        self.assertEqual(migrated, {
            "C09": "equality",
            "C15": "set_membership",
            "C18": "spatial_relation",
            "C27": "range",
            "C31": "presence",
            "C37": "derived_formula",
        })

    def test_malformed_rule_inputs_never_raise_or_pass(self) -> None:
        self.assertEqual(run_rule("range", {"min": 1}, "not-a-number"), "review_required")
        self.assertEqual(run_rule("range", {"minimum": 1, "maximum": 2}, 1.5), "review_required")
        self.assertEqual(run_rule("set_membership", "ABS", "A"), "review_required")

    def test_summary_schema_matches_sorting_agent_contract(self) -> None:
        self.assertEqual(set(SUMMARY_SCHEMA["properties"]), {"issue_order", "blocked_order"})
        self.assertEqual(set(SUMMARY_SCHEMA["required"]), {"issue_order", "blocked_order"})

    def test_rule_matrix_contract_is_executable(self) -> None:
        required = {"type", "expected_source", "actual_source", "normalizer", "applicability", "missing_expected", "missing_actual", "severity"}
        for check in CHECKS:
            self.assertIn("severity", check)
            if check["rule"]:
                self.assertTrue(required <= check["rule"].keys(), check["check_id"])

        definition = {
            "check_id": "T01",
            "rule": {
                "type": "equality",
                "expected_source": {"role": "specification", "attributes": ("thickness",)},
                "actual_source": {"role": "general", "attributes": ("thickness",)},
                "normalizer": "unit",
                "applicability": "all",
                "missing_expected": "unreviewable",
                "missing_actual": "review_required",
                "severity": "high",
            },
        }
        fact = {"check_id": "T01", "attribute": "thickness", "value": 4, "unit": "mm", "present": True, "confidence": 1.0, "role": "specification"}
        actual = {**fact, "role": "general"}
        self.assertEqual(execute_matrix_rule(definition, [fact, actual])["status"], "pass")
        changed = {**definition, "rule": {**definition["rule"], "actual_source": {"role": "general", "attributes": ("other",)}}}
        self.assertEqual(execute_matrix_rule(changed, [fact, actual])["status"], "review_required")


if __name__ == "__main__":
    unittest.main()
