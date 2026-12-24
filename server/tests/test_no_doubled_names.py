"""Owner, 2026-12-24: v6_rule0.py had two functions named unresponsive, and the later one won, so "he passed out" lost the choking
card. No server file may define the same function (or class) name twice in one place."""
import ast
import pathlib

import pytest

SERVER = pathlib.Path(__file__).resolve().parents[1]
FILES = sorted(p for p in SERVER.rglob("*.py") if not {"__pycache__", ".venv", "venv"} & set(p.parts))


def _doubled(body, where=""):
    seen, out = {}, []
    for n in body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            again = any(isinstance(d, ast.Attribute) and d.attr in ("setter", "getter", "deleter", "register") for d in n.decorator_list) \
                or any(getattr(d, "id", getattr(d, "attr", "")) == "overload" for d in n.decorator_list)
            if n.name in seen and not again:
                out.append(f"{where}{n.name}: lines {seen[n.name]} and {n.lineno}")
            seen[n.name] = n.lineno
            out += _doubled(n.body, f"{where}{n.name}.")
    return out


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(SERVER)))
def test_no_name_is_defined_twice(path):
    assert _doubled(ast.parse(path.read_text(encoding="utf-8")).body) == []


def test_the_check_sees_one():
    two = "def a():\n    pass\n\n\ndef a():\n    pass\n"
    assert _doubled(ast.parse(two).body) and _doubled(ast.parse("class C:\n" + "".join("    " + ln + "\n" for ln in two.split("\n"))).body)
