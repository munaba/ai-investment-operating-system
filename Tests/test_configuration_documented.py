"""Docs/CONFIGURATION.md must list exactly the variables the code reads.

Regression: about 33 environment variables, among them the kill switches and
risk limits, were read by the code but named in no document.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from Business.crypto_fee_policy import load_crypto_fee_policy
from Business.crypto_price_policy import load_crypto_price_policy
from Business.crypto_quantity_policy import load_crypto_quantity_policy
from Business.ranking_weights_config import load_ranking_weights
from Core.config import Config

_ROOT = Path(__file__).resolve().parent.parent
_DOC = _ROOT / "Docs" / "CONFIGURATION.md"
_CODE_DIRS = (
    "Agents", "Business", "Core", "Dashboard", "Database", "Evaluation",
    "Orchestration", "Providers", "Repository", "Services", "ops",
)
_GETTERS = {"get_str", "get_int", "get_float", "get_bool", "getenv", "env_get"}
#: Needs an underscore, which also leaves out OS variables such as LOCALAPPDATA.
_VARIABLE = re.compile(r"[A-Z][A-Z0-9]*(_[A-Z0-9]+)+")

#: Files that build names with f-strings, and the loaders that read them.
_DYNAMIC_LOADERS = {
    "Business/crypto_fee_policy.py": lambda: load_crypto_fee_policy("BTC-USD"),
    "Business/crypto_price_policy.py": lambda: load_crypto_price_policy("BTC-USD"),
    "Business/crypto_quantity_policy.py": lambda: load_crypto_quantity_policy("BTC-USD"),
    "Business/ranking_weights_config.py": load_ranking_weights,
}


def _owner(node: ast.expr) -> str:
    """``environ`` for both ``os.environ`` and ``environ``."""
    return getattr(node, "attr", getattr(node, "id", ""))


def _name_argument(node: ast.AST) -> ast.expr | None:
    """The expression that names a variable in ``node``, if it reads or sets one."""
    if isinstance(node, ast.Call) and node.args:
        name = _owner(node.func)
        if name in _GETTERS:
            return node.args[0]
        if name == "get" and isinstance(node.func, ast.Attribute):
            return node.args[0] if _owner(node.func.value) in {"environ", "config", "_config"} else None
    if isinstance(node, ast.Subscript) and _owner(node.value) == "environ":
        return node.slice
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        target = node.targets[0] if isinstance(node, ast.Assign) else node.target
        if _owner(target).endswith(("_ENV", "_VAR")):
            return node.value
    return None


def _scan_code() -> tuple[set[str], set[str]]:
    """Return the literal variable names and the files that use f-string names."""
    names: set[str] = set()
    dynamic_files: set[str] = set()
    files = [_ROOT / "main.py", *(p for d in _CODE_DIRS for p in (_ROOT / d).rglob("*.py"))]
    for path in files:
        if path.name.startswith("test_"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            argument = _name_argument(node)
            if isinstance(argument, ast.JoinedStr):
                dynamic_files.add(path.relative_to(_ROOT).as_posix())
            elif isinstance(argument, ast.Constant) and _VARIABLE.fullmatch(str(argument.value)):
                names.add(argument.value)
    return names, dynamic_files


@pytest.fixture
def names_in_code(monkeypatch: pytest.MonkeyPatch) -> set[str]:
    names, dynamic_files = _scan_code()
    assert dynamic_files == set(_DYNAMIC_LOADERS), "add the loader of each new f-string name to _DYNAMIC_LOADERS"

    def record(_self: Config, key: str, default: float) -> float:
        names.add(key.replace("CRYPTO_BTC_USD_", "CRYPTO_<SYMBOL>_"))
        return default

    monkeypatch.setattr(Config, "get_int", record)
    monkeypatch.setattr(Config, "get_float", record)
    for load in _DYNAMIC_LOADERS.values():
        load()
    return names


def _names_in_doc_tables() -> set[str]:
    """The first cell of every table row."""
    return set(re.findall(r"^\| `([A-Z0-9_<>]+)` \|", _DOC.read_text(encoding="utf-8"), re.MULTILINE))


def test_every_variable_the_code_reads_is_documented(names_in_code: set[str]) -> None:
    missing = sorted(names_in_code - _names_in_doc_tables())
    assert not missing, f"add these to a table in Docs/CONFIGURATION.md: {missing}"


def test_every_documented_variable_still_exists(names_in_code: set[str]) -> None:
    stale = sorted(_names_in_doc_tables() - names_in_code)
    assert not stale, f"Docs/CONFIGURATION.md names variables the code no longer reads: {stale}"
