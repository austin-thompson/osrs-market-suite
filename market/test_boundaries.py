"""Keep catalogue.py independent of fastapi."""

import ast
import json
import unittest
from pathlib import Path


def violations(text):
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules = [node.module] if node.module else [a.name for a in node.names]
        else:
            continue
        for module in modules:
            if set(module.split(".")) & {"app", "wiki", "store", "fastapi"}:
                yield f"imports:market/catalogue.py:{module}", node.lineno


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
        source = Path(__file__).resolve().parent / "catalogue.py"
        found = dict(violations(source.read_text(encoding="utf8")))
        self.assertEqual(set(found), allowed_imports(), f"Import lines {found}")
        self.assertTrue(list(violations("from fastapi import example")))


if __name__ == "__main__":
    unittest.main()
