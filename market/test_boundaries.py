"""Enforce module import boundaries across market modules."""

import ast
import json
import unittest
from pathlib import Path

RULES: dict[str, set[str]] = {
    "catalogue.py": {
        "app",
        "wiki",
        "store",
        "fastapi",
        "sqlite3",
        "http",
        "urllib.request",
        "urllib.error",
    },
    "store.py": {"app", "wiki", "wikitext", "fastapi", "http", "urllib.request", "urllib.error"},
    "wikitext.py": {
        "app",
        "wiki",
        "store",
        "fastapi",
        "sqlite3",
        "http",
        "urllib.request",
        "urllib.error",
    },
    "wiki.py": {"app", "fastapi", "portfolio", "portfolio_store"},
    "portfolio.py": {
        "app",
        "wiki",
        "wikitext",
        "store",
        "portfolio_store",
        "fastapi",
        "sqlite3",
        "http",
        "urllib.request",
        "urllib.error",
    },
    "portfolio_store.py": {
        "app",
        "wiki",
        "wikitext",
        "store",
        "fastapi",
        "http",
        "urllib.request",
        "urllib.error",
    },
}


def _is_forbidden(module: str, forbidden: set[str]) -> bool:
    return any(module == rule or module.startswith(f"{rule}.") for rule in forbidden)


def violations(filename: str, text: str, forbidden: set[str]):
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules = [node.module] if node.module else [a.name for a in node.names]
        else:
            continue
        for module in modules:
            if _is_forbidden(module, forbidden):
                yield f"imports:market/{filename}:{module}", node.lineno


def allowed_imports():
    record = Path(__file__).resolve().parents[1] / "debt.json"
    data = json.loads(record.read_text(encoding="utf8"))
    if (
        type(data["schema"]) is not int
        or data["schema"] != 1
        or not isinstance(data["exceptions"], list)
    ):
        raise ValueError("Invalid debt schema")
    allowed = set()
    for row in data["exceptions"]:
        if (
            any(
                not isinstance(row[k], str) or not row[k].strip()
                for k in ("id", "owner", "reason", "review")
            )
            or row["id"] in allowed
        ):
            raise ValueError("Invalid or duplicate exception")
        allowed.add(row["id"])
    return allowed


class Boundaries(unittest.TestCase):
    def test_dependencies(self):
        market_dir = Path(__file__).resolve().parent
        found = {}
        for filename, forbidden in RULES.items():
            text = (market_dir / filename).read_text(encoding="utf8")
            found.update(violations(filename, text, forbidden))
        self.assertEqual(set(found), allowed_imports(), f"Import lines {found}")
        self.assertTrue(
            list(violations("catalogue.py", "from fastapi import example", RULES["catalogue.py"]))
        )
        self.assertTrue(list(violations("catalogue.py", "import sqlite3", RULES["catalogue.py"])))
        self.assertTrue(list(violations("store.py", "import app", RULES["store.py"])))
        self.assertTrue(
            list(violations("wiki.py", "from fastapi import APIRouter", RULES["wiki.py"]))
        )


if __name__ == "__main__":
    unittest.main()
