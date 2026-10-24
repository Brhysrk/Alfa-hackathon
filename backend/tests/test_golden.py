"""Решения по 12 демо-персонажам не должны меняться при рефакторинге расчёта.

Эталон снят скриптом scripts/make_golden.py с версии, где признаки считались прямо из CSV.
Если расчёт или правила менялись намеренно, пересоздайте файл и опишите причину в коммите.
"""
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from golden_flow import PERSONAS, run_persona
from helpers import PASSWORD

GOLDEN = json.loads((Path(__file__).parent / "golden/personas.json").read_text(encoding="utf-8"))


def test_golden_covers_all_personas():
    assert set(GOLDEN) == set(PERSONAS) and len(GOLDEN) == 12


@pytest.mark.parametrize("key", sorted(PERSONAS))
def test_persona_matches_golden(settings, key):
    with TestClient(create_app(settings)) as client:
        actual = json.loads(json.dumps(run_persona(client, PASSWORD, key)))
    assert_golden(actual, GOLDEN[key])


def assert_golden(actual, expected, path="root"):
    """Деньги-строки и решения сравниваются точно, float — с допуском на машинное округление."""
    if isinstance(expected, dict):
        assert isinstance(actual, dict) and actual.keys() == expected.keys(), path
        for key in expected:
            assert_golden(actual[key], expected[key], f"{path}.{key}")
    elif isinstance(expected, list):
        assert isinstance(actual, list) and len(actual) == len(expected), path
        for i, (a, e) in enumerate(zip(actual, expected)):
            assert_golden(a, e, f"{path}[{i}]")
    elif isinstance(expected, float):
        assert actual == pytest.approx(expected, rel=1e-12, abs=1e-12), path
    else:
        assert actual == expected, path
