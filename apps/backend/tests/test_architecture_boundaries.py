"""Verify Hexagonal Architecture dependency rules via AST inspection."""
from __future__ import annotations

import ast
from pathlib import Path

DOMAIN_DIR = Path(__file__).resolve().parents[1] / "app" / "domain"
FORBIDDEN_INFRA_MODULES = {
    "fastapi",
    "redis",
    "psycopg",
    "psycopg_pool",
    "boto3",
    "botocore",
    "paho",
    "prometheus_client",
    "prometheus_fastapi_instrumentator",
    "pydantic_settings",
}


def test_domain_layer_has_zero_infrastructure_imports():
    for py_file in sorted(DOMAIN_DIR.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top not in FORBIDDEN_INFRA_MODULES, f"{py_file.name} imports forbidden module {top}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                assert top not in FORBIDDEN_INFRA_MODULES, f"{py_file.name} imports forbidden module {top}"
