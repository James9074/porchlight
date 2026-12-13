"""Patterns whose matching time explodes: refused by the API, the same ones the UI refuses,
and never one that ships."""
import json
import re
from pathlib import Path

import pytest

from backend.app.engine.cashclass import DEFAULT_FLOW_RULES
from backend.app.engine.categorize import DEFAULT_RULES
from backend.app.engine.patterns import TOO_COMPLEX, pattern_problem

CASES = json.loads((Path(__file__).resolve().parents[2] / "ui" / "fixtures" / "patterns.json").read_text())
EVIL = "(a?b?)+$"


@pytest.mark.parametrize("pattern", CASES["refuse"])
def test_refused(pattern):
    assert pattern_problem(pattern) == TOO_COMPLEX


@pytest.mark.parametrize("pattern", CASES["allow"])
def test_allowed(pattern):
    re.compile(pattern)
    assert pattern_problem(pattern) is None


@pytest.mark.parametrize("pattern", [p for _, p, _ in DEFAULT_RULES] + [p for _, p, *_ in DEFAULT_FLOW_RULES])
def test_no_shipped_rule_is_refused(pattern):
    assert pattern_problem(pattern) is None


@pytest.mark.parametrize("pattern", ["(?P<shop>a?)+b", "(?i:a?)+b", "(?>a?)+b", "(?<n>x", "(?#note)(a+)+", "(?i)(a+)+b", "[]a?]+(x?)+"])
def test_python_groups_are_read_too(pattern):
    assert pattern_problem(pattern) == TOO_COMPLEX or pattern == "(?<n>x"


@pytest.mark.parametrize("pattern", ["(?P<shop>green) grocer", "(?i)coffee", "(?i:coffee) co", "a(?#why)b", "[]abc]+", "(?P<a>x)(?P=a)"])
def test_python_groups_that_are_fine(pattern):
    re.compile(pattern)
    assert pattern_problem(pattern) is None


@pytest.mark.parametrize("pattern", ["", "(", ")", "a)", "[", "[^", "\\", "{", "{2", "a{,}", "(?", "(?P<", "*", "+", "|", "(|)", "((((", "[a-", "a{99999}", "(" * 400 + ")" * 400])
def test_broken_or_odd_text_is_no_crash(pattern):
    pattern_problem(pattern)


def _counted(client):
    return len(client.get("/api/simplefin/category-rules").json()), len(client.get("/api/flow-rules").json())


@pytest.mark.parametrize("pattern", [EVIL, "(a+)+$", "((a|a)b)+!"])
def test_the_api_refuses_them(client, pattern):
    before = _counted(client)
    for r in (client.post("/api/simplefin/category-rules", json={"pattern": pattern, "category": "kids"}),
              client.post("/api/flow-rules", json={"pattern": pattern, "flow": "transfer"})):
        assert r.status_code == 400
        assert "Too complex" in r.json()["detail"]
    assert _counted(client) == before
    p = client.get("/api/flow-rules/preview", params={"pattern": pattern, "flow": "transfer"}).json()
    assert p["valid"] is False and "Too complex" in p["error"]


def test_nor_takes_one_in_an_edit(client):
    for path, body in (("/api/simplefin/category-rules", {"pattern": "puddle jump", "category": "kids"}), ("/api/flow-rules", {"pattern": "puddle jump", "flow": "transfer"})):
        row = client.post(path, json=body).json()
        try:
            r = client.patch(f"{path}/{row['id']}", json={**body, "pattern": EVIL})
            assert r.status_code == 400
            assert next(x for x in client.get(path).json() if x["id"] == row["id"])["pattern"] == "puddle jump"
            assert client.patch(f"{path}/{row['id']}", json={**body, "pattern": "puddle ?jump"}).status_code == 200
        finally:
            client.delete(f"{path}/{row['id']}")
