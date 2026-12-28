"""Refusal regressions must check the ToolError reason, not only its type (#2005)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest


def _bare_refusals(source: str) -> list[int]:
    tree = ast.parse(source)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.With):
            continue
        for item in node.items:
            call = item.context_expr
            if not isinstance(call, ast.Call):
                continue
            if ast.unparse(call.func) != "pytest.raises" or not call.args:
                continue
            if ast.unparse(call.args[0]) != "ToolError":
                continue
            if any(keyword.arg == "match" for keyword in call.keywords):
                continue
            target = item.optional_vars
            if isinstance(target, ast.Name):
                scope = parents[node]
                while not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Module)):
                    scope = parents[scope]
                # A helper may return the reason for its callers to assert.
                # Require reading the captured value after the context exits.
                if any(
                    isinstance(use, ast.Attribute)
                    and use.attr == "value"
                    and isinstance(use.value, ast.Name)
                    and use.value.id == target.id
                    and use.lineno > (node.end_lineno or node.lineno)
                    for use in ast.walk(scope)
                ):
                    continue
            lines.append(node.lineno)
    return sorted(lines)


@pytest.mark.parametrize(
    ("source", "missing"),
    [
        ("with pytest.raises(ToolError):\n    call()\n", [1]),
        ("with pytest.raises(ToolError) as caught:\n    call()\n", [1]),
        ('with pytest.raises(ToolError, match="reason"):\n    call()\n', []),
        (
            "with pytest.raises(ToolError) as caught:\n    call()\n"
            'assert str(caught.value) == "reason"\n',
            [],
        ),
        (
            "def refusal():\n    with pytest.raises(ToolError) as caught:\n"
            "        call()\n    return str(caught.value)\n",
            [],
        ),
    ],
)
def test_refusal_guard_recognizes_checked_and_unchecked_forms(source: str, missing: list[int]):
    assert _bare_refusals(source) == missing


def test_no_mcp_refusal_test_ignores_the_reason():
    tests = Path(__file__).parent
    unchecked = [
        f"{path.relative_to(tests)}:{line}"
        for path in sorted(tests.rglob("*.py"))
        for line in _bare_refusals(path.read_text(encoding="utf-8"))
    ]
    assert not unchecked, "ToolError without a message check:\n" + "\n".join(unchecked)
