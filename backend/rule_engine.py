from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from typing import Any


def equality_rule(expected: Any, actual: Any, *, rel_tol: float = 0.0, abs_tol: float = 0.0) -> str:
    if expected is None:
        return "unreviewable"
    if actual is None:
        return "extraction_failed"
    if isinstance(expected, (int, float)) and not isinstance(expected, bool) and isinstance(actual, (int, float)) and not isinstance(actual, bool):
        matches = math.isclose(float(expected), float(actual), rel_tol=rel_tol, abs_tol=abs_tol)
    else:
        matches = expected == actual
    return "pass" if matches else "finding"


def range_rule(expected: dict[str, float] | None, actual: float | None) -> str:
    if expected is None:
        return "unreviewable"
    if actual is None:
        return "extraction_failed"
    try:
        matches = float(expected["min"]) <= float(actual) <= float(expected["max"])
    except (KeyError, TypeError, ValueError):
        return "review_required"
    return "pass" if matches else "finding"


def set_membership_rule(expected: Iterable[Any] | None, actual: Any) -> str:
    if expected is None:
        return "unreviewable"
    if actual is None:
        return "extraction_failed"
    if isinstance(expected, (str, bytes)):
        return "review_required"
    try:
        matches = actual in set(expected)
    except TypeError:
        return "review_required"
    return "pass" if matches else "finding"


def presence_rule(required: bool | None, actual: bool | None) -> str:
    if required is None:
        return "unreviewable"
    if not required:
        return "not_applicable"
    if actual is None:
        return "extraction_failed"
    return "pass" if actual else "finding"


def spatial_relation_rule(expected: str | None, actual: str | None, *, expected_target: str | None = None, actual_target: str | None = None) -> str:
    if expected is None:
        return "unreviewable"
    if actual is None:
        return "extraction_failed"
    if actual == "ambiguous":
        return "review_required"
    matches = actual == expected and (expected_target is None or actual_target == expected_target)
    return "pass" if matches else "finding"


def derived_formula_rule(
    expected_inputs: list[float] | None,
    actual: float | None,
    *,
    formula: Callable[..., float],
    rel_tol: float = 0.0,
    abs_tol: float = 0.0,
) -> str:
    if expected_inputs is None or any(value is None for value in expected_inputs):
        return "unreviewable"
    if actual is None:
        return "extraction_failed"
    try:
        expected = formula(*expected_inputs)
    except (ArithmeticError, TypeError, ValueError):
        return "review_required"
    return equality_rule(expected, actual, rel_tol=rel_tol, abs_tol=abs_tol)


RULES = {
    "equality": equality_rule,
    "range": range_rule,
    "set_membership": set_membership_rule,
    "presence": presence_rule,
    "spatial_relation": spatial_relation_rule,
    "derived_formula": derived_formula_rule,
}


def run_rule(rule_type: str, expected: Any, actual: Any, **options: Any) -> str:
    try:
        rule = RULES[rule_type]
    except KeyError as exc:
        raise ValueError(f"Unsupported rule type: {rule_type}") from exc
    return rule(expected, actual, **options)
