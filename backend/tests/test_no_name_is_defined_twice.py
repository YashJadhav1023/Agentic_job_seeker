"""A second definition with the same name silently replaces the first one everywhere in the module: on 31 December a new script
took the name of the one that closes pop-ups, and forms under a newsletter window were given up."""
import ast
from pathlib import Path

import pytest

HUB = Path(__file__).resolve().parent.parent / "hub"


def _twice(tree: ast.Module) -> list[str]:
    """Names bound twice at the top level of a module or a class, without the later one being built from the earlier one."""
    found = []
    for scope in [tree, *(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef))]:
        seen = {}
        for node in scope.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names = [] if node.decorator_list and any(isinstance(d, ast.Attribute) and d.attr in ("setter", "getter", "deleter") for d in node.decorator_list) else [node.name]
            elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names = [t.id for t in targets if isinstance(t, ast.Name)]
            else:
                continue
            used = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
            for name in names:
                if name in seen and name != "_" and name not in used:
                    found.append(f"{name}: lines {seen[name]} and {node.lineno}")
                seen[name] = node.lineno
    return found


@pytest.mark.parametrize("path", sorted(HUB.rglob("*.py")), ids=lambda p: p.relative_to(HUB).as_posix())
def test_no_name_is_defined_twice(path):
    assert not _twice(ast.parse(path.read_text(encoding="utf-8")))


def test_the_check_sees_the_fault_of_31_december():
    assert _twice(ast.parse("A = 1\ndef f(): return A\nA = 2")) and _twice(ast.parse("def f(): 1\ndef f(): 2"))
    assert not _twice(ast.parse("A = [1]\nA = [*A, 2]\nif x:\n    A = 3"))
