from __future__ import annotations

import fnmatch
import re
from typing import Any

from .rule_engine import run_rule


def _normalize(value: Any, unit: str, name: str | None) -> Any:
    if name == "unit" and isinstance(value, (int, float)) and not isinstance(value, bool):
        scales = {"lb": 0.45359237, "lbs": 0.45359237, "kg": 1.0, "kgs": 1.0, "kg/post": 1.0, "mm": 1.0, "m": 1000.0, "kn": 1000.0, "n": 1.0}
        return float(value) * scales.get(unit.lower(), 1.0)
    if name == "material_alias":
        if isinstance(value, (list, tuple, set)):
            return [_normalize(item, "", name) for item in value]
        return re.sub(r"[^A-Z0-9]", "", str(value).upper())
    if name == "position":
        return str(value).strip().lower()
    if name == "tolerance_range" and isinstance(value, dict):
        try:
            return {"min": float(value["min"]), "max": float(value["max"])}
        except (KeyError, TypeError, ValueError):
            return value
    return value


def _resolve(source: dict, facts: list[dict], normalizer: str | None) -> tuple[dict[str, list[tuple[Any, dict | None]]], list[str]]:
    if "value" in source:
        return {"$": [(_normalize(source["value"], "", normalizer), None)]}, []
    patterns = tuple(source.get("attributes", (source.get("attribute"),)))
    patterns = tuple(pattern for pattern in patterns if pattern)
    selected: dict[str, list[tuple[Any, dict | None]]] = {}
    matched = {pattern: False for pattern in patterns}
    for fact in facts:
        if fact.get("role") != source.get("role") or (source.get("unit") and str(fact.get("unit", "")).lower() != str(source["unit"]).lower()) or not any(fnmatch.fnmatch(fact.get("attribute", ""), pattern) for pattern in patterns):
            continue
        for pattern in patterns:
            matched[pattern] |= fnmatch.fnmatch(fact.get("attribute", ""), pattern)
        field = source.get("field", "value")
        if field == "present":
            value = fact.get("present") is True
            if "value_equals" in source:
                value = value and fact.get("value") == source["value_equals"]
        elif fact.get("present") is not True:
            continue
        else:
            value = fact.get(field)
        selected.setdefault(fact["attribute"], []).append((_normalize(value, str(fact.get("unit", "")), normalizer), fact))
    return selected, [pattern for pattern, found in matched.items() if not found]


def execute_matrix_rule(definition: dict, facts: list[dict]) -> dict:
    rule = definition["rule"]
    if rule.get("applicability", "all") is False:
        return {"status": "not_applicable", "used_facts": []}
    expected, missing_expected = _resolve(rule["expected_source"], facts, rule.get("normalizer"))
    actual, missing_actual = _resolve(rule["actual_source"], facts, rule.get("normalizer"))
    if missing_expected or not expected:
        return {"status": rule["missing_expected"], "missing": missing_expected, "used_facts": []}
    if missing_actual or not actual:
        return {"status": rule["missing_actual"], "missing": missing_actual, "used_facts": []}

    results: list[str] = []
    used_facts: list[dict] = []
    if rule.get("match") == "attribute":
        for attribute, expected_values in expected.items():
            actual_values = actual.get(attribute, [])
            if not actual_values:
                return {"status": rule["missing_actual"], "missing": [attribute], "used_facts": used_facts}
            for expected_value, expected_fact in expected_values:
                for actual_value, actual_fact in actual_values:
                    results.append(run_rule(rule["type"], expected_value, actual_value, **rule.get("options", {})))
                    used_facts.extend(fact for fact in (expected_fact, actual_fact) if fact)
    else:
        expected_value, expected_fact = next(value for values in expected.values() for value in values)
        for actual_value, actual_fact in (value for values in actual.values() for value in values):
            options = dict(rule.get("options", {}))
            rule_expected = expected_value
            if rule["type"] == "derived_formula":
                formula_name = rule.get("formula")
                formulas = {"stacking_1_8g": lambda value: value * 4 / 1.8}
                if formula_name not in formulas:
                    return {"status": "review_required", "used_facts": used_facts}
                options["formula"] = formulas[formula_name]
                rule_expected = [expected_value]
            results.append(run_rule(rule["type"], rule_expected, actual_value, **options))
            used_facts.extend(fact for fact in (expected_fact, actual_fact) if fact)

    precedence = ("review_required", "extraction_failed", "unreviewable", "finding", "not_applicable", "pass")
    status = next((candidate for candidate in precedence if candidate in results), "review_required")
    return {"status": status, "results": results, "used_facts": used_facts}
